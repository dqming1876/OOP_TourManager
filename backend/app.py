"""HTTP boundary, shared by Cloudflare and the Python demo server."""

import json
import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from time import monotonic
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

from .auth import ADMIN_COOKIE, CUSTOMER_COOKIE, clear_cookie, create_session, derive_password, session_identity
from .chatbot import ChatResponder, ChatService, RuleBasedTourResponder
from .domain import ADMIN, CUSTOMER, AccessError, AppError, ValidationError, text_length
from .destinations import DestinationsService
from .pricing import PricingPolicy, StandardPrice
from .repositories import DestinationsRepository, AccountsRepository, BookingRepository, ReportsRepository, TourCatalogRepository
from .services import AccessPolicy, AccountsService, BookingService, ReportsService, TourCatalogService

LOGGER = logging.getLogger(__name__)
VIETNAM = timezone(timedelta(hours=7))
NOT_FOUND = "Không tìm thấy chức năng."
JSON_HEADERS = [("Content-Type", "application/json"), ("Cache-Control", "no-store")]


@dataclass
class Request:
    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: str = ""

    def header(self, name):
        key = name.lower()
        return next((value for header, value in self.headers.items() if header.lower() == key), None)

    async def text(self, limit):
        return self.body


@dataclass
class Response:
    body: bytes | str = ""
    status: int = 200
    headers: list[tuple[str, str]] = field(default_factory=list)


def json_response(data, status=200, cookies=()):
    return Response(
        json.dumps(data, ensure_ascii=True, separators=(",", ":")), status,
        [*JSON_HEADERS, *(("Set-Cookie", cookie) for cookie in cookies)],
    )


def require_post(request):
    if request.method != "POST":
        raise AppError(405, "Phương thức không hợp lệ.")
    url = urlsplit(request.url)
    if request.header("Origin") != f"{url.scheme}://{url.netloc}":
        raise AccessError(403, "Nguồn yêu cầu không hợp lệ.")


def reject_constant(_value):
    raise ValueError("Non-JSON constant")


async def read_object(request, limit):
    raw = await request.text(limit)
    if text_length(raw) > limit:
        raise AppError(413, "Dữ liệu quá lớn.")
    try:
        body = json.loads(raw, parse_constant=reject_constant)
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise ValidationError("Dữ liệu không hợp lệ.")
    return body


def request_identity(request, settings):
    return (session_identity(request, settings.secret, ADMIN_COOKIE)
            or session_identity(request, settings.secret, CUSTOMER_COOKIE))


async def accounts_route(request, path, accounts, settings):
    if request.method == "GET":
        if path == "/api/auth/me":
            user = await accounts.current_account(request_identity(request, settings))
            return json_response({"user": user.public() if user else None})
        if path == "/api/admin/session":
            actor = await accounts.current_account(request_identity(request, settings))
            return json_response({"authenticated": bool(actor and actor.manages_catalog)})
    login = path in ("/api/auth/login", "/api/admin/login")
    logout = path in ("/api/auth/logout", "/api/admin/logout")
    if not (login or logout or path in ("/api/profile", "/api/auth/register")):
        raise AppError(404, NOT_FOUND)
    require_post(request)
    secure = urlsplit(request.url).scheme == "https"
    if logout:
        cookies = [clear_cookie(ADMIN_COOKIE, secure=secure)]
        if path == "/api/auth/logout":
            cookies.append(clear_cookie(CUSTOMER_COOKIE, secure=secure))
        return json_response({"ok": True}, cookies=cookies)
    body = await read_object(request, 8192)
    if path == "/api/profile":
        return json_response({"user": await accounts.save_customer_profile(request_identity(request, settings), body)})
    if path == "/api/auth/register":
        await accounts.register_account(request.header("CF-Connecting-IP") or "local", body)
        return json_response({"ok": True}, 201)
    legacy = path == "/api/admin/login"
    user = await accounts.login_account(request.header("CF-Connecting-IP") or "local", body, legacy)
    cookie = ADMIN_COOKIE if user["role"] == ADMIN else CUSTOMER_COOKIE
    token = create_session(cookie, settings.secret, user["id"] if user["role"] == CUSTOMER else None, secure=secure)
    return json_response({"ok": True} if legacy else {"user": user}, cookies=(
        clear_cookie(CUSTOMER_COOKIE if cookie == ADMIN_COOKIE else ADMIN_COOKIE, secure=secure), token,
    ))


async def operations_route(request, url, catalog, bookings, reports, access, destinations):
    parts = url.path.split("/")[3:]
    if len(parts) > 3:
        raise AppError(404, NOT_FOUND)
    resource, item_id, action = (parts + [""] * 3)[:3]
    if request.method == "GET" and not item_id:
        if resource == "destinations":
            return json_response({"entries": await destinations.entries()})
        if resource == "tours":
            return json_response({"tours": await catalog.catalog()})
        if resource == "bookings":
            return json_response({"bookings": await bookings.bookings()})
        if resource == "reports":
            params = {}
            for key, value in parse_qsl(url.query, keep_blank_values=True):
                params.setdefault(key, value)
            return json_response(await reports.load(params))
        raise AppError(404, NOT_FOUND)
    if request.method == "GET" and resource == "bookings" and item_id and action == "payments":
        return json_response({"payments": await bookings.payment_history(item_id)})
    require_post(request)
    customer_action = resource == "bookings" and (
        not item_id or (action == "cancel" and access.actor and access.actor.cancellation_owner() is not None)
    )
    access.require_role(CUSTOMER if customer_action else ADMIN)
    body = await read_object(request, 3_000_000)
    if resource == "destinations":
        if action == "remove" and item_id:
            await destinations.remove(item_id, body)
        elif not action:
            await destinations.save(item_id, body)
        else:
            raise AppError(404, NOT_FOUND)
        return json_response({"ok": True})
    if resource == "tours" and not action:
        return json_response(await catalog.save_tour(item_id, body), 200 if item_id else 201)
    if resource == "tours" and item_id and action == "visibility":
        await catalog.set_visibility(item_id, body.get("hidden"))
    elif resource == "tours" and item_id and action == "departures":
        await catalog.save_departure(item_id, body)
    elif resource == "tours" and item_id and action == "remove-departure":
        await catalog.remove_departure(item_id, body.get("day"))
    elif resource == "bookings" and not item_id:
        return json_response(await bookings.place_booking(body), 201)
    elif resource == "bookings" and action:
        await bookings.update_booking(item_id, action)
    else:
        raise AppError(404, NOT_FOUND)
    return json_response({"ok": True})


class ChatRateLimiter:
    """Lightweight sliding-window rate limiter dedicated to /api/chat."""

    def __init__(self, limit=30, window_seconds=60.0, clock=monotonic):
        self.limit = limit
        self.window_seconds = window_seconds
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}

    def check(self, address: str) -> None:
        now = self.clock()
        cutoff = now - self.window_seconds
        if len(self._hits) > 512:
            expired = [key for key, q in self._hits.items() if not q or q[-1] <= cutoff]
            for key in expired:
                del self._hits[key]
        bucket = self._hits.setdefault(address, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.limit:
            raise AppError(429, "Bạn đang gửi tin nhắn quá nhanh. Vui lòng thử lại sau ít phút.")
        bucket.append(now)


async def chat_route(request, chat_service, limiter):
    require_post(request)
    limiter.check(request.header("CF-Connecting-IP") or "local")
    body = await read_object(request, 8192)
    return json_response(await chat_service.ask(body))


def local_day():
    return datetime.now(VIETNAM).date().isoformat()


@dataclass(frozen=True)
class Repositories:
    accounts: type = AccountsRepository
    bookings: type = BookingRepository
    catalog: type = TourCatalogRepository
    reports: type = ReportsRepository
    destinations: type = DestinationsRepository


class Application:
    def __init__(
        self,
        repositories=None,
        today=local_day,
        derive=derive_password,
        pricing: PricingPolicy | None = None,
        chat_responder: ChatResponder | None = None,
        chat_limiter: ChatRateLimiter | None = None,
    ):
        self.repositories = repositories or Repositories()
        self.today = today
        self.derive = derive
        self.pricing = StandardPrice() if pricing is None else pricing
        self.chat_responder = RuleBasedTourResponder() if chat_responder is None else chat_responder
        self.chat_limiter = ChatRateLimiter() if chat_limiter is None else chat_limiter

    async def fetch(
        self,
        request,
        db,
        settings,
        assets,
        pricing: PricingPolicy | None = None,
        chat_responder: ChatResponder | None = None,
    ):
        url = urlsplit(request.url)
        policy = self.pricing if pricing is None else pricing
        responder = self.chat_responder if chat_responder is None else chat_responder
        try:
            if url.path.startswith("/api/"):
                repo = self.repositories
                if url.path == "/api/chat":
                    if db is None:
                        raise AppError(503, "Hệ thống tư vấn tour chưa sẵn sàng.")
                    catalog_repo = (
                        repo.catalog(db, policy) if repo.catalog is TourCatalogRepository else repo.catalog(db)
                    )
                    chat_service = ChatService(catalog_repo, repo.destinations(db), responder, self.today())
                    return await chat_route(request, chat_service, self.chat_limiter)
                accounts = AccountsService(repo.accounts(db) if db is not None else None, settings, self.derive)
                if not url.path.startswith("/api/ops/"):
                    return await accounts_route(request, url.path, accounts, settings)
                access = AccessPolicy(await accounts.current_account(request_identity(request, settings)))
                day = self.today()
                catalog_repo = (
                    repo.catalog(db, policy) if repo.catalog is TourCatalogRepository else repo.catalog(db)
                )
                booking_repo = (
                    repo.bookings(db, policy) if repo.bookings is BookingRepository else repo.bookings(db)
                )
                return await operations_route(
                    request, url, TourCatalogService(catalog_repo, access, day),
                    BookingService(booking_repo, access, day), ReportsService(repo.reports(db), access, day), access,
                    DestinationsService(repo.destinations(db), access),
                )
            if url.path == "/admin.js":
                accounts = AccountsService(self.repositories.accounts(db), settings, self.derive)
                actor = await accounts.current_account(request_identity(request, settings))
                if not actor or not actor.manages_catalog:
                    return Response("Unauthorized", 401, [("Cache-Control", "no-store")])
            if request.method not in ("GET", "HEAD"):
                return Response("Method not allowed", 405)
            return await assets(request)
        except AppError as error:
            data = {"error": str(error)}
            if error.field is not None:
                data["field"] = error.field
            return json_response(data, error.status)
        except Exception as error:
            request_id = str(uuid4())
            LOGGER.error("Unexpected Worker error %s %s", request_id, type(error).__name__)
            return json_response({"error": "Không thể xử lý yêu cầu lúc này.", "requestId": request_id}, 500)
