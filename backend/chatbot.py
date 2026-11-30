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
from types import MappingProxyType
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen

from .domain import ValidationError, contact_phone, text_length, valid_day
from .ports import DestinationsPort, Row, TourCatalogPort

MAX_MESSAGE_LENGTH = 500
MAX_HISTORY_ITEMS = 6
MAX_TOUR_CARDS = 4
DEFAULT_LLM_TIMEOUT = 5.0
DEFAULT_LLM_MODEL = "gpt-4o-mini"
GEMINI_OPENAI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

DEFAULT_SUGGESTIONS: tuple[str, ...] = ()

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
    "quy dinh", "chinh sach", "quy tac", "cach dat", "huy don", "huy tour",
    "hoan tien", "thanh toan", "hanh trinh cua toi", "kiem tra don",
    "xem don", "trang thai don", "xac nhan", "giu cho",
)
BOOKING_ACTION_KEYWORDS = (
    "dat tour", "dat giup", "dat ho", "muon dat", "book tour", "book giup",
    "dang ky tour", "giu cho giup", "giu cho ho", "dat chuyen", "dat lich",
    "dat cho",
)
BOOKING_CANCEL_DRAFT_KEYWORDS = (
    "huy dat", "thoi khong dat", "khong dat nua", "dung dat", "bo qua dat", "huy thao tac",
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
    "co gi", "noi tieng", "gioi thieu",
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
class BookingDraftDTO:
    tour_id: str | None = None
    tour_title: str | None = None
    day: str | None = None
    adults: int | None = None
    children: int | None = None
    name: str | None = None
    phone: str | None = None
    unit_price: int | None = None
    total: int | None = None
    remaining_seats: int | None = None
    ready: bool = False
    missing: tuple[str, ...] = ()
    available_departures: tuple[tuple[str, int], ...] = ()
    available_tours: tuple[tuple[str, str, int, tuple[tuple[str, int], ...]], ...] = ()

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "tourId": self.tour_id,
            "tourTitle": self.tour_title,
            "day": self.day,
            "adults": self.adults,
            "children": self.children,
            "name": self.name,
            "phone": self.phone,
            "unitPrice": self.unit_price,
            "total": self.total,
            "remainingSeats": self.remaining_seats,
            "ready": self.ready,
            "missing": list(self.missing),
        }
        if self.available_departures:
            payload["availableDepartures"] = [
                {"day": dep_day, "remaining": rem}
                for dep_day, rem in self.available_departures
            ]
        if self.available_tours:
            payload["availableTours"] = [
                {
                    "id": tid,
                    "title": title,
                    "price": price,
                    "departures": [{"day": dep_day, "remaining": rem} for dep_day, rem in deps],
                }
                for tid, title, price, deps in self.available_tours
            ]
        return payload


def _clean_draft_input(raw: object) -> MappingProxyType:
    if raw is None:
        return MappingProxyType({})
    if not isinstance(raw, dict):
        raise ValidationError("Thông tin đặt tour tạm không hợp lệ.", "bookingDraft")
    cleaned: dict[str, object] = {}
    for key, limit in (("tourId", 70), ("day", 10), ("name", 80), ("phone", 20)):
        val = raw.get(key)
        if isinstance(val, str):
            val = val.strip()
            if val and text_length(val) <= limit:
                cleaned[key] = val
    for key, low, high in (("adults", 1, 100), ("children", 0, 99)):
        val = raw.get(key)
        if type(val) is int and low <= val <= high:
            cleaned[key] = val
    return MappingProxyType(cleaned)


@dataclass(frozen=True)
class ChatRequestDTO:
    message: str
    history: tuple[tuple[str, str], ...] = ()
    booking_draft: MappingProxyType = MappingProxyType({})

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
        draft = _clean_draft_input(body.get("bookingDraft"))
        return cls(message=message, history=tuple(turns), booking_draft=draft)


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
    image_url: str = ""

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
            "imageUrl": self.image_url,
        }


@dataclass(frozen=True)
class DestinationCardDTO:
    name: str
    kind: str
    province: str
    description: str = ""
    image_url: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "kind": self.kind,
            "province": self.province,
            "description": self.description,
            "imageUrl": self.image_url,
        }


@dataclass(frozen=True)
class ChatResponseDTO:
    reply: str
    tours: tuple[TourSuggestionDTO, ...] = ()
    destinations: tuple[DestinationCardDTO, ...] = ()
    suggestions: tuple[str, ...] = ()
    source: str = "rule_based"
    booking_draft: BookingDraftDTO | None = None

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "reply": self.reply,
            "tours": [tour.to_dict() for tour in self.tours],
            "destinations": [dest.to_dict() for dest in self.destinations],
            "suggestions": list(self.suggestions),
            "source": self.source,
        }
        if self.booking_draft is not None:
            payload["bookingDraft"] = self.booking_draft.to_dict()
        return payload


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
        image_url=str(tour.get("cover") or ""),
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


def extract_booking_date(raw_message: str, norm: str, departures: list[dict[str, object]], today: str) -> str | None:
    if any(contains_phrase(norm, kw) for kw in ("ngay gan nhat", "dot gan nhat", "som nhat")):
        return str(departures[0]["day"]) if departures else None

    iso_match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", raw_message)
    if iso_match:
        candidate = iso_match.group(0)
        if valid_day(candidate):
            return candidate

    dmy_match = re.search(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})\b", raw_message)
    if dmy_match:
        d, m, y = int(dmy_match.group(1)), int(dmy_match.group(2)), int(dmy_match.group(3))
        candidate = f"{y:04d}-{m:02d}-{d:02d}"
        if valid_day(candidate):
            return candidate

    dm_match = re.search(r"(?:ngay\s+|dot\s+)?\b(\d{1,2})[/\-](\d{1,2})\b(?![/\-]\d)", raw_message)
    if dm_match:
        d, m = int(dm_match.group(1)), int(dm_match.group(2))
        if 1 <= m <= 12 and 1 <= d <= 31:
            suffix = f"-{m:02d}-{d:02d}"
            for dep in departures:
                if str(dep["day"]).endswith(suffix):
                    return str(dep["day"])
            year = int(today[:4])
            candidate = f"{year:04d}{suffix}"
            if valid_day(candidate) and candidate >= today:
                return candidate
            next_candidate = f"{year + 1:04d}{suffix}"
            if valid_day(next_candidate):
                return next_candidate
    return None


def extract_guest_counts(norm: str) -> tuple[int | None, int | None]:
    adults: int | None = None
    children: int | None = None

    adult_match = re.search(r"\b(\d{1,3})\s*(?:nguoi lon|ng lon|nl|lon)\b", norm)
    if adult_match:
        val = int(adult_match.group(1))
        if 1 <= val <= 100:
            adults = val

    child_match = re.search(r"\b(\d{1,3})\s*(?:tre em|tre nho|be|em be|te)\b", norm)
    if child_match:
        val = int(child_match.group(1))
        if 0 <= val <= 99:
            children = val
    elif re.search(r"\b(?:khong|ko|k)\s*(?:co\s*)?(?:tre em|tre nho|be|em be)\b", norm):
        children = 0

    if adults is None:
        generic = re.search(r"\b(\d{1,3})\s*(?:nguoi|khach|ve|suat|cho)\b", norm)
        if generic:
            val = int(generic.group(1))
            if 1 <= val <= 100:
                adults = val
                if children is None:
                    children = 0

    return adults, children


def extract_phone(raw_message: str) -> str | None:
    match = re.search(r"(?<!\d)(\+?84|0)[0-9 .\-]{8,14}(?!\d)", raw_message)
    if not match:
        return None
    cleaned = re.sub(r"\s+", "", match.group(0)).strip(".-")
    if 9 <= len(cleaned) <= 16 and contact_phone(cleaned, r"[0-9+ ()-]{9,16}"):
        return cleaned
    return None


def extract_contact_name(raw_message: str) -> str | None:
    patterns = (
        r"(?:họ\s*và\s*tên|họ\s*tên|tên\s*người\s*đặt|người\s*đại\s*diện|tên\s*mình\s*là|mình\s*tên(?:\s*là)?|tôi\s*tên(?:\s*là)?|tên)\s*[:\-]?\s*([^\n,;.0-9]{2,60})",
    )
    stop_words = re.compile(
        r"\b(?:sđt|sdt|điện\s*thoại|phone|số|ngày|người\s*lớn|trẻ\s*em|bé|khách|tour|đặt|nhé|nha|ạ)\b",
        re.IGNORECASE,
    )
    for pattern in patterns:
        match = re.search(pattern, raw_message, re.IGNORECASE)
        if not match:
            continue
        candidate = stop_words.split(match.group(1))[0].strip(" :,-.")
        if 2 <= text_length(candidate) <= 80:
            return candidate
    return None


def _is_booking_request(norm: str, has_active_draft: bool) -> bool:
    if any(contains_phrase(norm, kw) for kw in BOOKING_CANCEL_DRAFT_KEYWORDS):
        return False
    if has_active_draft:
        return True
    if not any(contains_phrase(norm, kw) for kw in BOOKING_ACTION_KEYWORDS):
        return False
    # Keep pure policy questions ("quy định đặt tour", "cách đặt tour") in policy handler.
    pure_policy = any(
        contains_phrase(norm, kw)
        for kw in ("quy dinh", "chinh sach", "quy tac", "cach dat", "huy don", "hoan tien", "hanh trinh cua toi")
    )
    if pure_policy and not re.search(r"\d", norm):
        return False
    return True


class ChatResponder(ABC):
    """Strategy interface for generating tour chatbot responses (OCP)."""

    @abstractmethod
    async def respond(self, request: ChatRequestDTO, context: ChatContext) -> ChatResponseDTO:
        """Build a grounded chatbot response from real catalog/destination context."""


class RuleBasedTourResponder(ChatResponder):
    """Offline rule-based Vietnamese responder grounded strictly in repository data."""

    async def respond(self, request: ChatRequestDTO, context: ChatContext) -> ChatResponseDTO:
        query = extract_query(request.message, context)
        has_draft = bool(request.booking_draft)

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

        if has_draft and any(contains_phrase(query.normalized, kw) for kw in BOOKING_CANCEL_DRAFT_KEYWORDS):
            return ChatResponseDTO(
                reply="Đã hủy thao tác đặt tour hiện tại. Khi nào cần tìm tour hoặc đặt lại, bạn cứ nhắn mình nhé!",
                suggestions=DEFAULT_SUGGESTIONS,
                source="rule_based",
            )

        if _is_booking_request(query.normalized, has_draft):
            return self._booking_response(request, query, context)

        if query.is_greeting:
            return ChatResponseDTO(
                reply=(
                    "Chào bạn! Mình là trợ lý tư vấn tour của Mingo. "
                    "Bạn có thể hỏi mình gợi ý tour theo miền, ngân sách, số ngày, kiểm tra lịch khởi hành còn chỗ, "
                    "tìm địa danh/đặc sản vùng miền, đặt tour hộ hoặc hỏi quy định đặt giữ chỗ và hủy đơn."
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
                    "Xin lỗi, mình chỉ hỗ trợ tư vấn về tour du lịch Mingo, đặt tour hộ, lịch khởi hành còn chỗ, "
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

    def _resolve_booking_tour(self, request: ChatRequestDTO, query: ParsedQuery, context: ChatContext) -> Row | None:
        draft_tour_id = request.booking_draft.get("tourId")
        by_id = {str(t.get("id", "")): t for t in context.tours if not t.get("hidden")}

        # Allow switching tour if user explicitly names another tour in the new message.
        if query.matched_tour_ids:
            for tid in query.matched_tour_ids:
                if tid in by_id:
                    return by_id[tid]

        if query.province_ids and not draft_tour_id:
            candidates = [
                t for t in by_id.values()
                if province_id_for_name(str(t.get("province", ""))) in query.province_ids
            ]
            open_candidates = [t for t in candidates if open_departures(t, context.today)]
            if open_candidates:
                return open_candidates[0]
            if candidates:
                return candidates[0]

        if isinstance(draft_tour_id, str) and draft_tour_id in by_id:
            return by_id[draft_tour_id]

        if query.province_ids:
            for t in by_id.values():
                if province_id_for_name(str(t.get("province", ""))) in query.province_ids:
                    return t
        return None

    def _booking_response(
        self, request: ChatRequestDTO, query: ParsedQuery, context: ChatContext
    ) -> ChatResponseDTO:
        prev = request.booking_draft
        tour = self._resolve_booking_tour(request, query, context)

        new_adults, new_children = extract_guest_counts(query.normalized)
        adults = new_adults if new_adults is not None else (prev.get("adults") if isinstance(prev.get("adults"), int) else None)
        if new_children is not None:
            children = new_children
        elif isinstance(prev.get("children"), int):
            children = prev["children"]
        elif adults is not None:
            children = 0
        else:
            children = None

        name = extract_contact_name(request.message) or (prev.get("name") if isinstance(prev.get("name"), str) else None)
        phone = extract_phone(request.message) or (prev.get("phone") if isinstance(prev.get("phone"), str) else None)
        if name is None and prev.get("tourId"):
            stripped = re.sub(r"(?<!\d)(\+?84|0)[0-9 .\-]{8,14}(?!\d)", " ", request.message)
            stripped = re.sub(r"\b\d{1,4}[/\-]\d{1,2}(?:[/\-]\d{2,4})?\b", " ", stripped)
            stripped = re.sub(r"\b\d{1,3}\s*(?:người\s*lớn|trẻ\s*em|bé|khách|người|nl|te)\b", " ", stripped, flags=re.IGNORECASE)
            stripped = re.sub(r"\b(?:sđt|sdt|điện\s*thoại|phone|và|,|;|-|:)\b", " ", stripped, flags=re.IGNORECASE)
            candidate = re.sub(r"\s+", " ", stripped).strip(" ,.-:;")
            words = candidate.split()
            if (
                2 <= len(words) <= 5
                and 4 <= text_length(candidate) <= 60
                and re.fullmatch(r"[A-Za-zÀ-ỹ\s]+", candidate)
                and not any(
                    contains_phrase(normalize_vi(candidate), kw)
                    for kw in ("chon ngay", "doi ngay", "sua so", "dat tour", "huy", "mien", "gia", "ngay")
                )
            ):
                name = candidate

        if tour is None:
            scored = self._matching_raw_tours(query, context)
            open_tour_options: list[tuple[str, str, int, tuple[tuple[str, int], ...]]] = []
            for _score, t in sorted(
                scored,
                key=lambda item: (-item[0], effective_price(item[1]), str(item[1].get("id", ""))),
            ):
                t_deps = open_departures(t, context.today)
                if not t_deps:
                    continue
                open_tour_options.append((
                    str(t.get("id", "")),
                    str(t.get("title", "")),
                    effective_price(t),
                    tuple((str(d["day"]), int(d["remaining"])) for d in t_deps),
                ))

            criteria = self._describe_criteria(query)
            if not open_tour_options:
                reason = (
                    f"Hiện chưa có tour còn chỗ khớp tiêu chí ({criteria}) để đặt."
                    if criteria
                    else "Hiện chưa có tour nào mở đợt khởi hành còn chỗ để đặt."
                )
                return ChatResponseDTO(
                    reply=reason + " Bạn thử nới rộng khoảng giá, số ngày hoặc chọn miền khác nhé!",
                    tours=(),
                    suggestions=(),
                    source="rule_based",
                )

            draft = BookingDraftDTO(
                adults=adults, children=children, name=name, phone=phone,
                ready=False, missing=("tourId",),
                available_tours=tuple(open_tour_options),
            )
            reply_msg = (
                f"Mình đã lọc các tour khớp tiêu chí ({criteria}) vào phiếu đặt tour bên dưới. "
                "Bạn chọn tour, ngày khởi hành và điền thông tin khách rồi bấm \"Tiếp tục xác nhận\" nhé!"
                if criteria
                else "Mình đã mở phiếu đặt tour bên dưới. Bạn chọn tour, ngày khởi hành "
                "và điền thông tin khách rồi bấm \"Tiếp tục xác nhận\" nhé!"
            )
            return ChatResponseDTO(
                reply=reply_msg,
                tours=(),
                suggestions=(),
                source="rule_based",
                booking_draft=draft,
            )

        departures = open_departures(tour, context.today)
        tour_id = str(tour.get("id", ""))
        tour_title = str(tour.get("title", ""))
        unit_price = effective_price(tour)

        if not departures:
            return ChatResponseDTO(
                reply=(
                    f"Rất tiếc, tour \"{tour_title}\" hiện chưa có đợt khởi hành còn chỗ từ ngày {format_vn_date(context.today)}. "
                    "Bạn có muốn chọn một tour khác đang còn chỗ không?"
                ),
                suggestions=(),
                source="rule_based",
            )

        extracted_day = extract_booking_date(request.message, query.normalized, departures, context.today)
        prev_day = prev.get("day") if isinstance(prev.get("day"), str) else None
        # Reset day if user switched to a different tour.
        if prev.get("tourId") and prev.get("tourId") != tour_id and extracted_day is None:
            prev_day = None
        day = extracted_day or prev_day

        dep_by_day = {str(d["day"]): d for d in departures}
        date_error = ""
        remaining_seats: int | None = None
        if day is not None:
            if day not in dep_by_day:
                open_list = ", ".join(f"{format_vn_date(str(d['day']))} (còn {d['remaining']} chỗ)" for d in departures[:4])
                date_error = (
                    f"Ngày {format_vn_date(day)} hiện không mở bán hoặc đã hết chỗ. "
                    f"Các đợt còn chỗ của tour này: {open_list}."
                )
                day = None
            else:
                remaining_seats = int(dep_by_day[day]["remaining"])

        seat_error = ""
        if day is not None and adults is not None and remaining_seats is not None:
            total_guests = adults + (children or 0)
            if total_guests > remaining_seats:
                seat_error = (
                    f"Đợt ngày {format_vn_date(day)} chỉ còn {remaining_seats} chỗ (bạn đang chọn {total_guests} khách). "
                    "Vui lòng giảm số khách hoặc chọn đợt khởi hành khác."
                )

        phone_error = ""
        if phone and not contact_phone(phone, r"[0-9+\-.() ]{8,20}"):
            phone_error = "Số điện thoại chưa đúng định dạng (ví dụ: 0912345678). Vui lòng kiểm tra lại."
            phone = None

        missing: list[str] = []
        if not day:
            missing.append("day")
        if adults is None:
            missing.append("adults")
        if not name:
            missing.append("name")
        if not phone:
            missing.append("phone")

        total_price = (adults + (children or 0)) * unit_price if adults is not None else None
        ready = (not missing) and (not date_error) and (not seat_error) and (not phone_error)
        dep_options = tuple((str(d["day"]), int(d["remaining"])) for d in departures)

        draft = BookingDraftDTO(
            tour_id=tour_id,
            tour_title=tour_title,
            day=day,
            adults=adults,
            children=children if children is not None else (0 if adults is not None else None),
            name=name,
            phone=phone,
            unit_price=unit_price,
            total=total_price,
            remaining_seats=remaining_seats,
            ready=ready,
            missing=tuple(missing),
            available_departures=dep_options,
        )

        if ready:
            return ChatResponseDTO(
                reply=(
                    "Mình đã tổng hợp đầy đủ thông tin đơn đặt tour. "
                    "Bạn vui lòng kiểm tra lại bảng tóm tắt bên dưới và bấm \"Xác nhận đặt tour\" để lưu đơn vào hệ thống:"
                ),
                suggestions=(),
                source="rule_based",
                booking_draft=draft,
            )

        lines: list[str] = []
        if date_error:
            lines.append(date_error)
        if seat_error:
            lines.append(seat_error)
        if phone_error:
            lines.append(phone_error)
        if lines:
            lines.append("Bạn vui lòng điều chỉnh thông tin trong phiếu đặt tour bên dưới rồi bấm \"Tiếp tục xác nhận\" nhé!")
        else:
            lines.append(
                f"Mình đã mở phiếu đặt tour \"{tour_title}\" ({format_vnd(unit_price)}/khách). "
                "Bạn điền thông tin bên dưới rồi bấm \"Tiếp tục xác nhận\" nhé!"
            )

        return ChatResponseDTO(
            reply="\n".join(lines),
            suggestions=(),
            source="rule_based",
            booking_draft=draft,
        )

    def _policy_response(self) -> ChatResponseDTO:
        return ChatResponseDTO(
            reply=(
                "Quy định đặt tour và hủy đơn tại Mingo:\n"
                "• Đặt giữ chỗ: Đăng nhập tài khoản khách hàng, mở trang chi tiết tour, chọn ngày khởi hành còn chỗ, số khách và nhập liên hệ. Hệ thống chốt giá tại thời điểm đặt, giữ chỗ ngay và cấp mã đơn (MG...).\n"
                "• Theo dõi đơn: Vào mục \"Hành trình của tôi\" để xem trạng thái đơn (Chờ xác nhận, Đã xác nhận, Đã hủy) và biên nhận chi tiết.\n"
                "• Hủy đơn: Khách hàng có thể tự hủy đơn khi đơn đang ở trạng thái Chờ xác nhận và chỗ sẽ được tự động trả về lịch khởi hành. Đơn đã xác nhận chỉ có thể hủy qua quản trị viên khi chưa thu tiền hoặc đã hoàn tiền."
            ),
            suggestions=(),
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
            lines.append(f"Thông tin địa danh và đặc sản nổi bật tại {scope_label}:")
        else:
            lines.append("Một số địa danh và đặc sản nổi bật trên Mingo:")

        def _format_entry(entry: Row) -> str:
            ename = str(entry.get("name", "")).strip()
            desc = str(entry.get("description") or "").strip()
            return f"{ename} ({desc})" if desc else ename

        selected_cards: list[DestinationCardDTO] = []
        show_attractions = query.wants_attractions or not query.wants_specialties
        show_specialties = query.wants_specialties or not query.wants_attractions

        if show_attractions:
            if attractions:
                sample = [_format_entry(e) for e in attractions[:4]]
                lines.append("• Địa danh nên ghé: " + "; ".join(sample) + ".")
                for e in sorted(attractions, key=lambda x: 0 if x.get("url") else 1)[:3]:
                    pid = e.get("province_id")
                    prov_name = PROVINCE_BY_ID[pid][0] if pid in PROVINCE_BY_ID else ""
                    selected_cards.append(DestinationCardDTO(
                        name=str(e.get("name", "")),
                        kind="attractions",
                        province=prov_name,
                        description=str(e.get("description") or "").strip(),
                        image_url=str(e.get("url") or "").strip(),
                    ))
            else:
                lines.append("• Hiện chưa có dữ liệu địa danh cho khu vực này.")

        if show_specialties:
            if specialties:
                sample = [_format_entry(e) for e in specialties[:4]]
                lines.append("• Đặc sản nổi bật: " + "; ".join(sample) + ".")
                for e in sorted(specialties, key=lambda x: 0 if x.get("url") else 1)[:3]:
                    pid = e.get("province_id")
                    prov_name = PROVINCE_BY_ID[pid][0] if pid in PROVINCE_BY_ID else ""
                    selected_cards.append(DestinationCardDTO(
                        name=str(e.get("name", "")),
                        kind="specialties",
                        province=prov_name,
                        description=str(e.get("description") or "").strip(),
                        image_url=str(e.get("url") or "").strip(),
                    ))
            else:
                lines.append("• Hiện chưa có dữ liệu đặc sản cho khu vực này.")

        matching_tours = self._select_tours(query, context, ignore_price_days=True)
        if matching_tours:
            lines.append("Các tour đang mở lịch khởi hành còn chỗ phù hợp:")
        else:
            lines.append("Hiện khu vực này chưa có đợt khởi hành còn chỗ mở bán.")

        return ChatResponseDTO(
            reply="\n".join(lines),
            tours=matching_tours,
            destinations=tuple(selected_cards),
            suggestions=(),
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
                suggestions=(),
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

        return ChatResponseDTO(
            reply=reply,
            tours=cards,
            suggestions=(),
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
        if grounded.booking_draft is not None:
            return grounded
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
            destinations=grounded.destinations,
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
        dest_facts = [
            {
                "name": d.name,
                "kind": d.kind,
                "province": d.province,
                "description": d.description,
            }
            for d in grounded.destinations
        ]
        system_prompt = (
            "Bạn là trợ lý tư vấn tour tiếng Việt của Mingo — Travel & Tours. "
            "CHỈ sử dụng dữ liệu thật trong ngữ cảnh dưới đây; tuyệt đối KHÔNG tự bịa tên tour, giá, ngày khởi hành hay số chỗ còn. "
            "Trả lời ngắn gọn, lịch sự, tối đa 5 dòng.\n"
            f"Ngày hiện tại (giờ VN): {context.today}\n"
            f"Danh sách tour thật khớp yêu cầu: {json.dumps(tour_facts, ensure_ascii=False)}\n"
            f"Địa danh & đặc sản thật: {json.dumps(dest_facts, ensure_ascii=False)}\n"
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
