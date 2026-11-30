"""Tour advisory chatbot service with Strategy-based responders and strict DTOs."""

from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen

from .domain import ValidationError, text_length
from .ports import DestinationsPort, Row, TourCatalogPort

MAX_MESSAGE_LENGTH = 500
MAX_HISTORY_ITEMS = 6
MAX_TOUR_CARDS = 4
DEFAULT_LLM_TIMEOUT = 5.0
DEFAULT_LLM_MODEL = "gpt-4o-mini"
GEMINI_OPENAI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

DEFAULT_SUGGESTIONS: tuple[str, ...] = (
    "Tour miền Trung dưới 5 triệu 3 ngày",
    "Lịch khởi hành còn chỗ sắp tới",
    "Đặc sản nổi bật ở Đà Nẵng",
    "Quy định đặt giữ chỗ và hủy đơn",
)

# 34-province reference directory matching dist/Resource/dia-danh.js.
PROVINCE_DIRECTORY: tuple[tuple[int, str, str, tuple[str, ...]], ...] = (
    (1, "Hà Nội", "Miền Bắc", ("ha noi", "hanoi", "thu do", "ho guom", "ho hoan kiem")),
    (2, "Hải Phòng", "Miền Bắc", ("hai phong", "cat ba", "lan ha", "hai duong")),
    (3, "Lai Châu", "Miền Bắc", ("lai chau", "o quy ho", "sin suoi ho", "pu ta leng")),
    (4, "Lào Cai", "Miền Bắc", ("lao cai", "sa pa", "sapa", "fansipan", "mu cang chai", "yen bai")),
    (5, "Điện Biên", "Miền Bắc", ("dien bien", "muong thanh", "doi a1", "pa khoang")),
    (6, "Sơn La", "Miền Bắc", ("son la", "moc chau", "ta xua", "dai yem")),
    (7, "Cao Bằng", "Miền Bắc", ("cao bang", "ban gioc", "pac bo", "nguom ngao")),
    (8, "Lạng Sơn", "Miền Bắc", ("lang son", "mau son", "tam thanh", "chi lang")),
    (9, "Tuyên Quang", "Miền Bắc", ("tuyen quang", "ha giang", "dong van", "ma pi leng", "tan trao")),
    (10, "Thái Nguyên", "Miền Bắc", ("thai nguyen", "nui coc", "ba be", "bac kan")),
    (11, "Phú Thọ", "Miền Bắc", ("phu tho", "den hung", "tam dao", "mai chau", "hoa binh", "vinh phuc")),
    (12, "Bắc Ninh", "Miền Bắc", ("bac ninh", "bac giang", "chua dau", "but thap")),
    (13, "Hưng Yên", "Miền Bắc", ("hung yen", "thai binh", "pho hien", "chua keo")),
    (14, "Ninh Bình", "Miền Bắc", ("ninh binh", "trang an", "tam coc", "bich dong", "tam chuc", "nam dinh", "ha nam")),
    (15, "Quảng Ninh", "Miền Bắc", ("quang ninh", "ha long", "halong", "yen tu", "co to")),
    (16, "Thanh Hóa", "Miền Trung", ("thanh hoa", "pu luong", "sam son", "thanh nha ho")),
    (17, "Nghệ An", "Miền Trung", ("nghe an", "cua lo", "lang sen", "pu mat", "vinh")),
    (18, "Hà Tĩnh", "Miền Trung", ("ha tinh", "thien cam", "dong loc")),
    (19, "Quảng Trị", "Miền Trung", ("quang tri", "quang binh", "phong nha", "ke bang", "vinh moc")),
    (20, "Huế", "Miền Trung", ("hue", "thua thien hue", "dai noi", "thien mu", "song huong")),
    (21, "Đà Nẵng", "Miền Trung", ("da nang", "danang", "hoi an", "quang nam", "my son", "ngu hanh son", "ba na")),
    (22, "Quảng Ngãi", "Miền Trung", ("quang ngai", "ly son", "mang den", "kon tum")),
    (23, "Gia Lai", "Miền Trung", ("gia lai", "pleiku", "quy nhon", "binh dinh", "ky co", "eo gio")),
    (24, "Khánh Hòa", "Miền Trung", ("khanh hoa", "nha trang", "vinh hy", "ninh thuan", "cam ranh")),
    (25, "Lâm Đồng", "Miền Trung", ("lam dong", "da lat", "dalat", "mui ne", "phan thiet", "binh thuan", "ta dung", "dak nong")),
    (26, "Đắk Lắk", "Miền Trung", ("dak lak", "daklak", "buon don", "buon ma thuot", "phu yen", "ganh da dia")),
    (27, "Thành phố Hồ Chí Minh", "Miền Nam", ("ho chi minh", "tphcm", "tp hcm", "hcm", "sai gon", "saigon", "vung tau", "cu chi", "binh duong")),
    (28, "Đồng Nai", "Miền Nam", ("dong nai", "cat tien", "bien hoa", "binh phuoc")),
    (29, "Tây Ninh", "Miền Nam", ("tay ninh", "ba den", "long an", "tan lap")),
    (30, "Cần Thơ", "Miền Nam", ("can tho", "cai rang", "soc trang", "hau giang", "lung ngoc hoang")),
    (31, "Vĩnh Long", "Miền Nam", ("vinh long", "ben tre", "tra vinh", "con phung", "an binh", "ao ba om")),
    (32, "Đồng Tháp", "Miền Nam", ("dong thap", "sa dec", "tram chim", "tien giang", "my tho", "thoi son")),
    (33, "An Giang", "Miền Nam", ("an giang", "phu quoc", "phuquoc", "kien giang", "chau doc", "tra su", "long xuyen")),
    (34, "Cà Mau", "Miền Nam", ("ca mau", "dat mui", "u minh", "bac lieu")),
)

REGION_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Miền Bắc", ("mien bac", "bac bo", "tay bac", "dong bac", "phia bac")),
    ("Miền Trung", ("mien trung", "trung bo", "tay nguyen", "duyen hai mien trung", "phia trung")),
    ("Miền Nam", ("mien nam", "nam bo", "mien tay", "dong nam bo", "tay nam bo", "phia nam", "dong bang song cuu long")),
)

POLICY_KEYWORDS = (
    "dat tour", "giu cho", "huy don", "huy tour", "hoan tien", "thanh toan",
    "hanh trinh cua toi", "kiem tra don", "xem don", "trang thai don",
    "xac nhan", "chinh sach", "quy dinh", "quy tac", "cach dat", "dang ky dat",
)
SCHEDULE_KEYWORDS = (
    "lich khoi hanh", "ngay khoi hanh", "ngay di", "con cho", "cho trong",
    "het cho", "suc chua", "dot khoi hanh", "dot di", "sap di", "sap toi", "lich di",
)
SPECIALTY_KEYWORDS = (
    "dac san", "am thuc", "mon ngon", "mon an", "an gi", "an uong", "thuong thuc",
)
ATTRACTION_KEYWORDS = (
    "dia danh", "diem den", "tham quan", "choi gi", "di choi", "canh dep", "nen ghe", "ghe tham",
)
TOUR_INTENT_KEYWORDS = (
    "tour", "du lich", "hanh trinh", "chuyen di", "lu trinh",
    "goi y", "tu van", "de xuat", "gia tour", "tim tour",
    "di choi", "di dau", "ngan sach", "kinh phi",
)
GREETING_PHRASES = (
    "xin chao", "chao ban", "chao mingo", "chao", "hello", "hi", "hey",
    "ban la ai", "ban giup duoc gi", "giup minh", "ho tro",
)
PRIVATE_OR_ADMIN_KEYWORDS = (
    "doanh thu", "tong tien da thu", "bao cao quan tri", "don cua khach khac",
    "danh sach khach", "mat khau", "tai khoan admin", "thong tin khach hang khac",
    "so dien thoai khach", "email khach",
)


def normalize_vi(value: str) -> str:
    """Lowercase and strip Vietnamese diacritics (including đ/Đ) for matching."""
    text = value.replace("đ", "d").replace("Đ", "d").lower()
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.,/<>=\-]+", " ", stripped)).strip()


def _normalize_province_key(name: str) -> str:
    norm = normalize_vi(name)
    for prefix in ("thanh pho ", "tp. ", "tp ", "tinh "):
        if norm.startswith(prefix):
            norm = norm[len(prefix):]
    return norm.strip()


PROVINCE_BY_ID: dict[int, tuple[str, str]] = {
    pid: (name, region) for pid, name, region, _ in PROVINCE_DIRECTORY
}
PROVINCE_ID_BY_KEY: dict[str, int] = {}
for _pid, _pname, _pregion, _aliases in PROVINCE_DIRECTORY:
    PROVINCE_ID_BY_KEY[_normalize_province_key(_pname)] = _pid
    for _alias in _aliases:
        PROVINCE_ID_BY_KEY[_alias] = _pid


def province_id_for_name(name: str) -> int | None:
    if not isinstance(name, str) or not name.strip():
        return None
    key = _normalize_province_key(name)
    if key in PROVINCE_ID_BY_KEY:
        return PROVINCE_ID_BY_KEY[key]
    for alias, pid in PROVINCE_ID_BY_KEY.items():
        if alias and (alias in key or key in alias):
            return pid
    return None


def region_for_province(name: str) -> str | None:
    pid = province_id_for_name(name)
    return PROVINCE_BY_ID[pid][1] if pid is not None else None


def format_vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".") + " đ"


def format_vn_date(iso_day: str) -> str:
    try:
        parsed = date.fromisoformat(iso_day)
        return parsed.strftime("%d/%m/%Y")
    except ValueError:
        return iso_day


def contains_phrase(normalized_text: str, phrase: str) -> bool:
    if not phrase:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", normalized_text) is not None


@dataclass(frozen=True)
class ChatRequestDTO:
    message: str
    history: tuple[tuple[str, str], ...] = ()

    @classmethod
    def from_body(cls, body: dict) -> ChatRequestDTO:
        raw_message = body.get("message")
        if not isinstance(raw_message, str):
            raise ValidationError("Vui lòng nhập nội dung câu hỏi.", "message")
        message = raw_message.strip()
        if not message:
            raise ValidationError("Vui lòng nhập nội dung câu hỏi.", "message")
        if text_length(message) > MAX_MESSAGE_LENGTH:
            raise ValidationError(f"Tin nhắn tối đa {MAX_MESSAGE_LENGTH} ký tự.", "message")

        raw_history = body.get("history")
        turns: list[tuple[str, str]] = []
        if raw_history is not None:
            if not isinstance(raw_history, list):
                raise ValidationError("Lịch sử hội thoại không hợp lệ.", "history")
            for item in raw_history[-MAX_HISTORY_ITEMS:]:
                if not isinstance(item, dict):
                    raise ValidationError("Lịch sử hội thoại không hợp lệ.", "history")
                role = item.get("role")
                text = item.get("text")
                if role not in ("user", "assistant") or not isinstance(text, str):
                    raise ValidationError("Lịch sử hội thoại không hợp lệ.", "history")
                cleaned = text.strip()
                if cleaned and text_length(cleaned) <= MAX_MESSAGE_LENGTH:
                    turns.append((role, cleaned))
        return cls(message=message, history=tuple(turns))


@dataclass(frozen=True)
class TourSuggestionDTO:
    id: str
    title: str
    province: str
    place: str
    days: int
    price: int
    next_departure: str
    remaining_seats: int

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "province": self.province,
            "place": self.place,
            "days": self.days,
            "price": self.price,
            "nextDeparture": self.next_departure,
            "remainingSeats": self.remaining_seats,
        }


@dataclass(frozen=True)
class ChatResponseDTO:
    reply: str
    tours: tuple[TourSuggestionDTO, ...] = ()
    suggestions: tuple[str, ...] = ()
    source: str = "rule_based"

    def to_dict(self) -> dict[str, object]:
        return {
            "reply": self.reply,
            "tours": [tour.to_dict() for tour in self.tours],
            "suggestions": list(self.suggestions),
            "source": self.source,
        }


@dataclass(frozen=True)
class ChatContext:
    today: str
    tours: tuple[Row, ...]
    entries: tuple[Row, ...]


@dataclass(frozen=True)
class ParsedQuery:
    normalized: str
    region: str | None = None
    province_ids: tuple[int, ...] = ()
    matched_tour_ids: tuple[str, ...] = ()
    min_price: int | None = None
    max_price: int | None = None
    min_days: int | None = None
    max_days: int | None = None
    wants_schedule: bool = False
    wants_specialties: bool = False
    wants_attractions: bool = False
    wants_policy: bool = False
    wants_private: bool = False
    is_greeting: bool = False
    has_tour_intent: bool = False


def open_departures(tour: Row, today: str) -> list[dict[str, object]]:
    """Return departures on or after today (Vietnam date) that still have seats."""
    raw = tour.get("departures")
    if not isinstance(raw, list):
        return []
    valid = [
        item for item in raw
        if isinstance(item, dict)
        and isinstance(item.get("day"), str)
        and item["day"] >= today
        and isinstance(item.get("remaining"), int)
        and item["remaining"] > 0
    ]
    valid.sort(key=lambda item: str(item["day"]))
    return valid


def effective_price(tour: Row) -> int:
    booking_price = tour.get("bookingPrice")
    if isinstance(booking_price, int) and booking_price > 0:
        return booking_price
    raw_price = tour.get("price")
    return raw_price if isinstance(raw_price, int) and raw_price > 0 else 0


def to_suggestion(tour: Row, today: str) -> TourSuggestionDTO | None:
    departures = open_departures(tour, today)
    if not departures:
        return None
    nearest = departures[0]
    return TourSuggestionDTO(
        id=str(tour.get("id", "")),
        title=str(tour.get("title", "")),
        province=str(tour.get("province", "")),
        place=str(tour.get("place", "")),
        days=int(tour.get("days", 1)),
        price=effective_price(tour),
        next_departure=str(nearest["day"]),
        remaining_seats=int(nearest["remaining"]),
    )


def _parse_vnd_amount(number_str: str, unit: str, tail_str: str = "") -> int | None:
    unit = unit.lower().strip()
    cleaned = number_str.strip()
    if unit in ("tr", "trieu", "m"):
        if tail_str:
            value = float(f"{cleaned}.{tail_str}")
        else:
            value = float(cleaned.replace(",", "."))
        return int(round(value * 1_000_000))
    if unit in ("k", "nghin", "ngan"):
        value = float(cleaned.replace(",", "."))
        return int(round(value * 1_000))
    if unit in ("d", "vnd", "dong"):
        digits = re.sub(r"[.,]", "", cleaned)
        return int(digits) if digits.isdigit() else None
    digits = re.sub(r"[.,]", "", cleaned)
    if digits.isdigit():
        amount = int(digits)
        return amount if amount >= 100_000 else None
    return None


def extract_price_bounds(norm: str) -> tuple[int | None, int | None]:
    # Range: "tu 2 den 5 trieu", "2 - 4tr", "2tr5 - 4tr"
    range_match = re.search(
        r"(?:tu\s+)?(\d+(?:[.,]\d+)?)\s*(tr|trieu|k|nghin|ngan|vnd|d|dong)?\s*(\d)?\s*"
        r"(?:den|toi|-)\s*(\d+(?:[.,]\d+)?)\s*(tr|trieu|k|nghin|ngan|vnd|d|dong)\s*(\d)?",
        norm,
    )
    if range_match:
        u2 = range_match.group(5)
        u1 = range_match.group(2) or u2
        low = _parse_vnd_amount(range_match.group(1), u1, range_match.group(3) or "")
        high = _parse_vnd_amount(range_match.group(4), u2, range_match.group(6) or "")
        if low is not None and high is not None:
            return (min(low, high), max(low, high))

    min_price: int | None = None
    max_price: int | None = None

    max_match = re.search(
        r"(?:duoi|toi da|khong qua|khong vuot qua|nho hon|it hon|<=|<)\s*"
        r"(\d+(?:[.,]\d+)?)\s*(tr|trieu|k|nghin|ngan|vnd|d|dong)?(?:\s*(\d)(?![0-9]))?",
        norm,
    )
    if max_match:
        unit = max_match.group(2) or ""
        tail = max_match.group(3) or "" if unit in ("tr", "trieu") else ""
        max_price = _parse_vnd_amount(max_match.group(1), unit, tail)

    min_match = re.search(
        r"(?:tren|tu|toi thieu|lon hon|nhieu hon|>=|>)\s*"
        r"(\d+(?:[.,]\d+)?)\s*(tr|trieu|k|nghin|ngan|vnd|d|dong)?(?:\s*(\d)(?![0-9]))?",
        norm,
    )
    if min_match:
        unit = min_match.group(2) or ""
        tail = min_match.group(3) or "" if unit in ("tr", "trieu") else ""
        candidate = _parse_vnd_amount(min_match.group(1), unit, tail)
        if candidate is not None and (max_price is None or candidate <= max_price):
            min_price = candidate

    if min_price is None and max_price is None:
        approx_match = re.search(
            r"(?:tam|khoang|ngan sach|gia|kinh phi)?\s*"
            r"(\d+(?:[.,]\d+)?)\s*(tr|trieu|k|nghin|ngan|vnd|dong)(?:\s*(\d)(?![0-9]))?",
            norm,
        )
        if approx_match:
            unit = approx_match.group(2)
            tail = approx_match.group(3) or "" if unit in ("tr", "trieu") else ""
            amount = _parse_vnd_amount(approx_match.group(1), unit, tail)
            if amount is not None:
                if contains_phrase(norm, "tam") or contains_phrase(norm, "khoang"):
                    min_price = max(1, int(amount * 0.75))
                    max_price = int(amount * 1.25)
                else:
                    max_price = amount

    return min_price, max_price


def extract_day_bounds(norm: str) -> tuple[int | None, int | None]:
    range_match = re.search(r"(?:tu\s+)?(\d{1,2})\s*(?:den|toi|-)\s*(\d{1,2})\s*ngay", norm)
    if range_match:
        d1, d2 = int(range_match.group(1)), int(range_match.group(2))
        if 1 <= d1 <= 30 and 1 <= d2 <= 30:
            return (min(d1, d2), max(d1, d2))

    compact_match = re.search(r"\b(\d{1,2})\s*n\s*\d{1,2}\s*d\b", norm)
    if compact_match:
        d = int(compact_match.group(1))
        if 1 <= d <= 30:
            return (d, d)

    under_match = re.search(r"(?:duoi|toi da|<=)\s*(\d{1,2})\s*ngay", norm)
    if under_match:
        d = int(under_match.group(1))
        if 1 <= d <= 30:
            return (1, d)

    over_match = re.search(r"(?:tren|tu|>=)\s*(\d{1,2})\s*ngay", norm)
    if over_match:
        d = int(over_match.group(1))
        if 1 <= d <= 30:
            return (d, 30)

    exact_match = re.search(r"\b(\d{1,2})\s*ngay\b", norm)
    if exact_match:
        d = int(exact_match.group(1))
        if 1 <= d <= 30:
            return (d, d)

    if contains_phrase(norm, "ngan ngay") or contains_phrase(norm, "cuoi tuan"):
        return (1, 2)
    if contains_phrase(norm, "dai ngay"):
        return (4, 30)
    return None, None


def extract_query(message: str, context: ChatContext) -> ParsedQuery:
    norm = normalize_vi(message)

    region: str | None = None
    for region_name, aliases in REGION_PATTERNS:
        if any(contains_phrase(norm, alias) for alias in aliases):
            region = region_name
            break

    province_ids: list[int] = []
    for pid, name, _reg, aliases in PROVINCE_DIRECTORY:
        keys = (_normalize_province_key(name), *aliases)
        if any(contains_phrase(norm, key) for key in keys):
            if pid not in province_ids:
                province_ids.append(pid)

    # Also match dynamically against real destination_entries names (attractions & specialties).
    for entry in context.entries:
        entry_name = entry.get("name")
        pid = entry.get("province_id")
        if isinstance(entry_name, str) and isinstance(pid, int):
            entry_norm = normalize_vi(entry_name)
            if len(entry_norm) >= 4 and contains_phrase(norm, entry_norm) and pid not in province_ids:
                province_ids.append(pid)

    # Match against real tour titles / places / stops directly.
    matched_tour_ids: list[str] = []
    for tour in context.tours:
        tid = str(tour.get("id", ""))
        fields = [
            str(tour.get("title", "")),
            str(tour.get("place", "")),
            str(tour.get("province", "")),
            *(str(s) for s in (tour.get("stops") or ())),
        ]
        for field in fields:
            field_norm = normalize_vi(field)
            if len(field_norm) >= 3 and contains_phrase(norm, field_norm):
                if tid and tid not in matched_tour_ids:
                    matched_tour_ids.append(tid)
                pid = province_id_for_name(str(tour.get("province", "")))
                if pid is not None and pid not in province_ids:
                    province_ids.append(pid)
                break

    min_price, max_price = extract_price_bounds(norm)
    min_days, max_days = extract_day_bounds(norm)

    wants_private = any(contains_phrase(norm, kw) for kw in PRIVATE_OR_ADMIN_KEYWORDS)
    wants_policy = any(contains_phrase(norm, kw) for kw in POLICY_KEYWORDS)
    wants_schedule = any(contains_phrase(norm, kw) for kw in SCHEDULE_KEYWORDS)
    wants_specialties = any(contains_phrase(norm, kw) for kw in SPECIALTY_KEYWORDS)
    wants_attractions = any(contains_phrase(norm, kw) for kw in ATTRACTION_KEYWORDS)
    is_greeting = any(contains_phrase(norm, kw) for kw in GREETING_PHRASES) and not (
        region or province_ids or matched_tour_ids or min_price or max_price or min_days or max_days
        or wants_policy or wants_schedule or wants_specialties or wants_attractions
    )
    has_tour_intent = bool(
        region or province_ids or matched_tour_ids or min_price is not None or max_price is not None
        or min_days is not None or max_days is not None
        or wants_schedule or wants_specialties or wants_attractions
        or any(contains_phrase(norm, kw) for kw in TOUR_INTENT_KEYWORDS)
    )

    return ParsedQuery(
        normalized=norm,
        region=region,
        province_ids=tuple(province_ids),
        matched_tour_ids=tuple(matched_tour_ids),
        min_price=min_price,
        max_price=max_price,
        min_days=min_days,
        max_days=max_days,
        wants_schedule=wants_schedule,
        wants_specialties=wants_specialties,
        wants_attractions=wants_attractions,
        wants_policy=wants_policy,
        wants_private=wants_private,
        is_greeting=is_greeting,
        has_tour_intent=has_tour_intent,
    )


class ChatResponder(ABC):
    """Strategy interface for generating tour chatbot responses (OCP)."""

    @abstractmethod
    async def respond(self, request: ChatRequestDTO, context: ChatContext) -> ChatResponseDTO:
        """Build a grounded chatbot response from real catalog/destination context."""


class RuleBasedTourResponder(ChatResponder):
    """Offline rule-based Vietnamese responder grounded strictly in repository data."""

    async def respond(self, request: ChatRequestDTO, context: ChatContext) -> ChatResponseDTO:
        query = extract_query(request.message, context)

        if query.wants_private:
            return ChatResponseDTO(
                reply=(
                    "Mình không truy cập dữ liệu quản trị hay thông tin đơn đặt của khách hàng khác để đảm bảo riêng tư. "
                    "Để xem đơn cá nhân, bạn hãy đăng nhập và mở mục \"Hành trình của tôi\". "
                    "Mình có thể hỗ trợ bạn tìm tour, xem lịch khởi hành còn chỗ hoặc gợi ý địa danh, đặc sản 34 tỉnh."
                ),
                suggestions=DEFAULT_SUGGESTIONS,
                source="rule_based",
            )

        if query.is_greeting:
            return ChatResponseDTO(
                reply=(
                    "Chào bạn! Mình là trợ lý tư vấn tour của Mingo. "
                    "Bạn có thể hỏi mình gợi ý tour theo miền, ngân sách, số ngày, kiểm tra lịch khởi hành còn chỗ, "
                    "tìm địa danh/đặc sản vùng miền hoặc hỏi quy định đặt giữ chỗ và hủy đơn."
                ),
                suggestions=DEFAULT_SUGGESTIONS,
                source="rule_based",
            )

        if query.wants_policy and not (
            query.region or query.province_ids or query.matched_tour_ids
            or query.min_price is not None or query.max_price is not None
            or query.min_days is not None or query.max_days is not None
            or query.wants_specialties or query.wants_attractions
        ):
            return self._policy_response()

        if not query.has_tour_intent and not query.wants_policy:
            return ChatResponseDTO(
                reply=(
                    "Xin lỗi, mình chỉ hỗ trợ tư vấn về tour du lịch Mingo, lịch khởi hành còn chỗ, "
                    "địa danh/đặc sản 34 tỉnh thành và quy định đặt hoặc hủy tour. "
                    "Bạn thử hỏi theo miền, mức giá hoặc số ngày mong muốn nhé!"
                ),
                suggestions=DEFAULT_SUGGESTIONS,
                source="rule_based",
            )

        if (query.wants_specialties or query.wants_attractions) and not (
            query.min_price is not None or query.max_price is not None
            or query.min_days is not None or query.max_days is not None
        ):
            return self._destination_response(query, context)

        return self._tour_and_schedule_response(query, context)

    def _policy_response(self) -> ChatResponseDTO:
        return ChatResponseDTO(
            reply=(
                "Quy định đặt tour và hủy đơn tại Mingo:\n"
                "• Đặt giữ chỗ: Đăng nhập tài khoản khách hàng, mở trang chi tiết tour, chọn ngày khởi hành còn chỗ, số khách và nhập liên hệ. Hệ thống chốt giá tại thời điểm đặt, giữ chỗ ngay và cấp mã đơn (MG...).\n"
                "• Theo dõi đơn: Vào mục \"Hành trình của tôi\" để xem trạng thái đơn (Chờ xác nhận, Đã xác nhận, Đã hủy) và biên nhận chi tiết.\n"
                "• Hủy đơn: Khách hàng có thể tự hủy đơn khi đơn đang ở trạng thái Chờ xác nhận và chỗ sẽ được tự động trả về lịch khởi hành. Đơn đã xác nhận chỉ có thể hủy qua quản trị viên khi chưa thu tiền hoặc đã hoàn tiền."
            ),
            suggestions=(
                "Lịch khởi hành còn chỗ sắp tới",
                "Tour miền Bắc 2 đến 3 ngày",
                "Tour miền Trung dưới 5 triệu 3 ngày",
                "Đặc sản nổi bật ở Đà Nẵng",
            ),
            source="rule_based",
        )

    def _destination_response(self, query: ParsedQuery, context: ChatContext) -> ChatResponseDTO:
        target_pids = list(query.province_ids)
        scope_label = ""
        if target_pids:
            names = [PROVINCE_BY_ID[pid][0] for pid in target_pids if pid in PROVINCE_BY_ID]
            scope_label = ", ".join(names[:3])
        elif query.region:
            target_pids = [pid for pid, _name, reg, _aliases in PROVINCE_DIRECTORY if reg == query.region]
            scope_label = query.region

        entries = [
            e for e in context.entries
            if not target_pids or e.get("province_id") in target_pids
        ]
        attractions = [e for e in entries if e.get("kind") == "attractions"]
        specialties = [e for e in entries if e.get("kind") == "specialties"]

        lines: list[str] = []
        if scope_label:
            lines.append(f"Thông tin điểm đến nổi bật tại {scope_label}:")
        else:
            lines.append("Một số địa danh và đặc sản nổi bật trên Mingo:")

        if query.wants_attractions or not query.wants_specialties:
            if attractions:
                sample = [str(e["name"]) for e in attractions[:6]]
                lines.append("• Địa danh nên ghé: " + ", ".join(sample) + ".")
            else:
                lines.append("• Hiện chưa có dữ liệu địa danh cho khu vực này.")

        if query.wants_specialties or not query.wants_attractions:
            if specialties:
                sample = [str(e["name"]) for e in specialties[:6]]
                lines.append("• Đặc sản nổi bật: " + ", ".join(sample) + ".")
            else:
                lines.append("• Hiện chưa có dữ liệu đặc sản cho khu vực này.")

        matching_tours = self._select_tours(query, context, ignore_price_days=True)
        if matching_tours:
            lines.append("Các tour đang mở lịch khởi hành còn chỗ phù hợp:")
        else:
            lines.append("Hiện khu vực này chưa có đợt khởi hành còn chỗ mở bán.")

        next_suggestions = (
            f"Lịch khởi hành {scope_label} còn chỗ" if scope_label else "Lịch khởi hành còn chỗ sắp tới",
            "Tour miền Trung dưới 5 triệu 3 ngày",
            "Tour miền Nam 3 đến 4 ngày",
            "Quy định đặt giữ chỗ và hủy đơn",
        )
        return ChatResponseDTO(
            reply="\n".join(lines),
            tours=matching_tours,
            suggestions=next_suggestions,
            source="rule_based",
        )

    def _tour_and_schedule_response(self, query: ParsedQuery, context: ChatContext) -> ChatResponseDTO:
        cards = self._select_tours(query, context)
        criteria = self._describe_criteria(query)

        if not cards:
            # Distinguish between "tour exists but has no open seats" vs "no tour matches".
            catalog_matches = self._matching_raw_tours(query, context)
            if catalog_matches:
                reason = (
                    f"Các tour khớp tiêu chí ({criteria}) hiện đã hết chỗ hoặc chưa có đợt khởi hành mới từ ngày "
                    f"{format_vn_date(context.today)}."
                    if criteria
                    else f"Hiện chưa có đợt khởi hành còn chỗ từ ngày {format_vn_date(context.today)}."
                )
            else:
                reason = (
                    f"Hiện Mingo chưa có tour còn chỗ khớp với tiêu chí ({criteria})."
                    if criteria
                    else "Hiện chưa có tour mở lịch khởi hành còn chỗ để gợi ý."
                )
            return ChatResponseDTO(
                reply=reason + " Bạn có thể thử nới rộng mức giá, số ngày hoặc chọn miền khác nhé!",
                tours=(),
                suggestions=(
                    "Lịch khởi hành còn chỗ sắp tới",
                    "Tour miền Bắc dưới 4 triệu",
                    "Tour miền Trung dưới 5 triệu",
                    "Tour miền Nam còn chỗ",
                ),
                source="rule_based",
            )

        if query.wants_schedule and not (
            query.min_price is not None or query.max_price is not None
            or query.min_days is not None or query.max_days is not None
        ):
            header = (
                f"Lịch khởi hành còn chỗ ({criteria}, tính từ {format_vn_date(context.today)}):"
                if criteria
                else f"Các tour có lịch khởi hành còn chỗ gần nhất (từ {format_vn_date(context.today)}):"
            )
            details = [
                f"• {c.title}: gần nhất {format_vn_date(c.next_departure)} (còn {c.remaining_seats} chỗ, {format_vnd(c.price)}/khách)."
                for c in cards
            ]
            reply = "\n".join([header, *details])
        else:
            header = (
                f"Mình tìm thấy {len(cards)} tour còn chỗ phù hợp ({criteria}):"
                if criteria
                else f"Dưới đây là {len(cards)} gợi ý tour đang mở lịch còn chỗ trên Mingo:"
            )
            details = [
                f"• {c.title} ({c.days} ngày) — {format_vnd(c.price)}/khách, khởi hành gần nhất {format_vn_date(c.next_departure)} (còn {c.remaining_seats} chỗ)."
                for c in cards
            ]
            if query.wants_policy:
                details.append("Lưu ý: Bạn cần đăng nhập tài khoản khách để đặt giữ chỗ và có thể tự hủy đơn khi đang Chờ xác nhận.")
            reply = "\n".join([header, *details])

        first = cards[0]
        next_suggestions = (
            f"Đặc sản và địa danh ở {first.province}",
            f"Lịch khởi hành {first.province} còn chỗ",
            "Tour miền Bắc 2 đến 3 ngày",
            "Quy định đặt giữ chỗ và hủy đơn",
        )
        return ChatResponseDTO(
            reply=reply,
            tours=cards,
            suggestions=next_suggestions,
            source="rule_based",
        )

    def _matching_raw_tours(
        self, query: ParsedQuery, context: ChatContext, *, ignore_price_days: bool = False
    ) -> list[tuple[int, Row]]:
        scored: list[tuple[int, Row]] = []
        for tour in context.tours:
            if tour.get("hidden"):
                continue
            tid = str(tour.get("id", ""))
            province = str(tour.get("province", ""))
            pid = province_id_for_name(province)
            tour_region = region_for_province(province)
            days = int(tour.get("days", 1))
            price = effective_price(tour)

            if query.province_ids or query.matched_tour_ids:
                matches_location = (pid in query.province_ids) or (tid in query.matched_tour_ids)
                if not matches_location:
                    continue
            elif query.region and tour_region != query.region:
                continue

            if not ignore_price_days:
                if query.min_price is not None and price < query.min_price:
                    continue
                if query.max_price is not None and price > query.max_price:
                    continue
                if query.min_days is not None and days < query.min_days:
                    continue
                if query.max_days is not None and days > query.max_days:
                    continue

            score = 0
            if tid in query.matched_tour_ids:
                score += 10
            if pid in query.province_ids:
                score += 5
            if query.region and tour_region == query.region:
                score += 2
            scored.append((score, tour))
        return scored

    def _select_tours(
        self, query: ParsedQuery, context: ChatContext, *, ignore_price_days: bool = False
    ) -> tuple[TourSuggestionDTO, ...]:
        candidates: list[tuple[int, str, int, TourSuggestionDTO]] = []
        for score, tour in self._matching_raw_tours(query, context, ignore_price_days=ignore_price_days):
            dto = to_suggestion(tour, context.today)
            if dto is not None:
                candidates.append((-score, dto.next_departure, dto.price, dto))
        candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3].id))
        return tuple(item[3] for item in candidates[:MAX_TOUR_CARDS])

    @staticmethod
    def _describe_criteria(query: ParsedQuery) -> str:
        parts: list[str] = []
        if query.province_ids:
            names = [PROVINCE_BY_ID[pid][0] for pid in query.province_ids if pid in PROVINCE_BY_ID]
            if names:
                parts.append(", ".join(names[:2]))
        elif query.region:
            parts.append(query.region)
        if query.min_price is not None and query.max_price is not None:
            parts.append(f"{format_vnd(query.min_price)} – {format_vnd(query.max_price)}")
        elif query.max_price is not None:
            parts.append(f"dưới {format_vnd(query.max_price)}")
        elif query.min_price is not None:
            parts.append(f"từ {format_vnd(query.min_price)}")
        if query.min_days is not None and query.max_days is not None:
            if query.min_days == query.max_days:
                parts.append(f"{query.min_days} ngày")
            elif query.max_days >= 30:
                parts.append(f"từ {query.min_days} ngày")
            elif query.min_days <= 1:
                parts.append(f"tối đa {query.max_days} ngày")
            else:
                parts.append(f"{query.min_days}–{query.max_days} ngày")
        return ", ".join(parts)


HttpPostTransport = Callable[[str, dict[str, str], dict[str, object], float], Awaitable[dict[str, object]]]


def _urllib_post_sync(url: str, headers: dict[str, str], payload: dict[str, object], timeout: float) -> dict[str, object]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = UrlRequest(url, data=data, headers=headers, method="POST")
    with urlopen(req, timeout=timeout) as response:
        if getattr(response, "status", 200) >= 400:
            raise OSError(f"HTTP {response.status}")
        raw = response.read(262_144).decode("utf-8", errors="replace")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Invalid JSON object from LLM endpoint")
    return parsed


async def default_http_post(
    url: str, headers: dict[str, str], payload: dict[str, object], timeout: float
) -> dict[str, object]:
    return await asyncio.to_thread(_urllib_post_sync, url, headers, payload, timeout)


class ExternalLLMResponder(ChatResponder):
    """Optional LLM responder grounded on real repository context with automatic fallback."""

    def __init__(
        self,
        api_url: str | None,
        api_key: str | None,
        *,
        model: str | None = None,
        fallback: ChatResponder | None = None,
        timeout: float = DEFAULT_LLM_TIMEOUT,
        transport: HttpPostTransport | None = None,
    ):
        self.api_url = (api_url or "").strip()
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip() or DEFAULT_LLM_MODEL
        self.fallback = fallback or RuleBasedTourResponder()
        self.timeout = timeout
        self.transport = transport or default_http_post

    async def respond(self, request: ChatRequestDTO, context: ChatContext) -> ChatResponseDTO:
        grounded = await self.fallback.respond(request, context)
        if not self.api_url or not self.api_key:
            return grounded
        try:
            reply_text = await self._call_llm(request, context, grounded)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, RuntimeError, KeyError, TypeError):
            return grounded
        if not reply_text:
            return grounded
        return ChatResponseDTO(
            reply=reply_text,
            tours=grounded.tours,
            suggestions=grounded.suggestions,
            source="external_llm",
        )

    async def _call_llm(
        self, request: ChatRequestDTO, context: ChatContext, grounded: ChatResponseDTO
    ) -> str:
        tour_facts = [
            {
                "id": item.id,
                "title": item.title,
                "province": item.province,
                "place": item.place,
                "days": item.days,
                "price": item.price,
                "nextDeparture": item.next_departure,
                "remainingSeats": item.remaining_seats,
            }
            for item in grounded.tours
        ]
        system_prompt = (
            "Bạn là trợ lý tư vấn tour tiếng Việt của Mingo — Travel & Tours. "
            "CHỈ sử dụng dữ liệu thật trong ngữ cảnh dưới đây; tuyệt đối KHÔNG tự bịa tên tour, giá, ngày khởi hành hay số chỗ còn. "
            "Trả lời ngắn gọn, lịch sự, tối đa 5 dòng.\n"
            f"Ngày hiện tại (giờ VN): {context.today}\n"
            f"Danh sách tour thật khớp yêu cầu: {json.dumps(tour_facts, ensure_ascii=False)}\n"
            f"Thông tin đối chiếu từ hệ thống: {grounded.reply}"
        )
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for role, text in request.history[-4:]:
            messages.append({"role": role, "content": text})
        messages.append({"role": "user", "content": request.message})

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        payload: dict[str, object] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 350,
        }
        data = await asyncio.wait_for(
            self.transport(self.api_url, headers, payload, self.timeout),
            timeout=self.timeout + 0.5,
        )
        return self._extract_text(data)

    @staticmethod
    def _extract_text(data: dict[str, object]) -> str:
        # Support standard OpenAI-compatible choices[0].message.content or simple {"reply": "..."}.
        choices = data.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0]
            if isinstance(first, dict):
                message = first.get("message")
                if isinstance(message, dict) and isinstance(message.get("content"), str):
                    return message["content"].strip()
                if isinstance(first.get("text"), str):
                    return first["text"].strip()
        if isinstance(data.get("reply"), str):
            return data["reply"].strip()
        return ""


def build_chat_responder(
    api_url: str | None = None,
    api_key: str | None = None,
    *,
    model: str | None = None,
    gemini_api_key: str | None = None,
    timeout: float = DEFAULT_LLM_TIMEOUT,
    transport: HttpPostTransport | None = None,
) -> ChatResponder:
    """Create ExternalLLMResponder (with offline fallback) when configured, else RuleBasedTourResponder."""
    rule_based = RuleBasedTourResponder()
    resolved_url = (api_url or "").strip()
    resolved_key = (api_key or "").strip()
    resolved_model = (model or "").strip()
    if resolved_url and resolved_key:
        return ExternalLLMResponder(
            resolved_url,
            resolved_key,
            model=resolved_model or None,
            fallback=rule_based,
            timeout=timeout,
            transport=transport,
        )
    gemini_key = (gemini_api_key or "").strip()
    if gemini_key:
        return ExternalLLMResponder(
            resolved_url or GEMINI_OPENAI_URL,
            gemini_key,
            model=resolved_model or DEFAULT_GEMINI_MODEL,
            fallback=rule_based,
            timeout=timeout,
            transport=transport,
        )
    return rule_based


class ChatService:
    """Application service orchestrating chatbot queries through read-only catalog ports."""

    def __init__(
        self,
        catalog: TourCatalogPort,
        destinations: DestinationsPort,
        responder: ChatResponder,
        today: str,
    ):
        self.catalog = catalog
        self.destinations = destinations
        self.responder = responder
        self.today = today

    async def ask(self, body: dict) -> dict[str, object]:
        request = ChatRequestDTO.from_body(body)
        tours = await self.catalog.catalog(False)
        entries = await self.destinations.list_entries()
        context = ChatContext(
            today=self.today,
            tours=tuple(tour for tour in tours if not tour.get("hidden")),
            entries=tuple(entries),
        )
        response = await self.responder.respond(request, context)
        return response.to_dict()
