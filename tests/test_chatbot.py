import json
from unittest import IsolatedAsyncioTestCase

from backend.app import ChatRateLimiter, Repositories, Request
from backend.chatbot import (
    ChatContext,
    ChatRequestDTO,
    ChatService,
    DEFAULT_GEMINI_MODEL,
    ExternalLLMResponder,
    GEMINI_OPENAI_URL,
    RuleBasedTourResponder,
    build_chat_responder,
    extract_day_bounds,
    extract_price_bounds,
    extract_query,
    normalize_vi,
)
from backend.domain import ValidationError
from backend.pricing import PercentageDiscount
from scripts.sqlite_worker import LocalWorker
from tests.fixtures import GUEST, ORIGIN, TODAY, api, cookie


FAKE_TOURS = [
    {
        "id": "dn-3d",
        "title": "Đà Nẵng & Hội An — nắng bên hiên",
        "province": "Đà Nẵng",
        "place": "Phố cổ Hội An",
        "days": 3,
        "price": 4_200_000,
        "bookingPrice": 4_200_000,
        "hidden": False,
        "stops": ["Phố cổ Hội An", "Ngũ Hành Sơn"],
        "departures": [
            {"day": "2028-02-20", "capacity": 20, "remaining": 10},  # past
            {"day": "2028-03-01", "capacity": 10, "remaining": 0},   # sold out
            {"day": "2028-03-05", "capacity": 20, "remaining": 8},   # nearest open
            {"day": "2028-03-12", "capacity": 20, "remaining": 15},
        ],
    },
    {
        "id": "hue-4d",
        "title": "Huế — di sản bên sông Hương",
        "province": "Thành phố Huế",
        "place": "Đại Nội Huế",
        "days": 4,
        "price": 5_600_000,
        "bookingPrice": 5_600_000,
        "hidden": False,
        "stops": ["Đại Nội Huế", "Chùa Thiên Mụ"],
        "departures": [
            {"day": "2028-03-04", "capacity": 15, "remaining": 6},
        ],
    },
    {
        "id": "hl-3d",
        "title": "Hạ Long — một khoảng trời xanh",
        "province": "Quảng Ninh",
        "place": "Vịnh Hạ Long",
        "days": 3,
        "price": 3_290_000,
        "bookingPrice": 3_290_000,
        "hidden": False,
        "stops": ["Vịnh Hạ Long"],
        "departures": [
            {"day": "2028-03-03", "capacity": 16, "remaining": 4},
        ],
    },
    {
        "id": "pq-soldout",
        "title": "Phú Quốc — hẹn với biển xanh",
        "province": "An Giang",
        "place": "Phú Quốc",
        "days": 4,
        "price": 4_900_000,
        "bookingPrice": 4_900_000,
        "hidden": False,
        "stops": ["Phú Quốc"],
        "departures": [
            {"day": "2028-02-28", "capacity": 12, "remaining": 5},  # past (< 2028-02-29)
            {"day": "2028-03-10", "capacity": 12, "remaining": 0},  # sold out
        ],
    },
    {
        "id": "secret-hidden",
        "title": "Tour Đà Nẵng nội bộ đang ẩn",
        "province": "Đà Nẵng",
        "place": "Bà Nà",
        "days": 3,
        "price": 2_000_000,
        "bookingPrice": 2_000_000,
        "hidden": True,
        "stops": ["Bà Nà"],
        "departures": [
            {"day": "2028-03-02", "capacity": 20, "remaining": 20},
        ],
    },
]

FAKE_ENTRIES = [
    {"id": "21-a-0", "province_id": 21, "kind": "attractions", "name": "Phố cổ Hội An", "description": ""},
    {"id": "21-a-1", "province_id": 21, "kind": "attractions", "name": "Ngũ Hành Sơn", "description": ""},
    {"id": "21-s-0", "province_id": 21, "kind": "specialties", "name": "Mì Quảng", "description": ""},
    {"id": "21-s-1", "province_id": 21, "kind": "specialties", "name": "Cao lầu Hội An", "description": ""},
    {"id": "15-s-0", "province_id": 15, "kind": "specialties", "name": "Chả mực Hạ Long", "description": ""},
]


class FakeCatalogPort:
    def __init__(self, tours=None):
        self.tours = list(FAKE_TOURS if tours is None else tours)
        self.include_hidden_calls = []

    async def catalog(self, include_hidden: bool):
        self.include_hidden_calls.append(include_hidden)
        return [t for t in self.tours if include_hidden or not t.get("hidden")]


class FakeDestinationsPort:
    def __init__(self, entries=None):
        self.entries = list(FAKE_ENTRIES if entries is None else entries)

    async def list_entries(self):
        return list(self.entries)


class ChatbotUnitTests(IsolatedAsyncioTestCase):
    def test_vietnamese_normalization_and_slot_extraction(self):
        self.assertEqual(normalize_vi("Đà Nẵng — dưới 5 triệu 3N2Đ!"), "da nang duoi 5 trieu 3n2d")
        self.assertEqual(extract_price_bounds(normalize_vi("Tour dưới 5 triệu")), (None, 5_000_000))
        self.assertEqual(extract_price_bounds(normalize_vi("từ 2 đến 4,5 triệu")), (2_000_000, 4_500_000))
        self.assertEqual(extract_price_bounds(normalize_vi("trên 3tr5")), (3_500_000, None))
        self.assertEqual(extract_day_bounds(normalize_vi("tour 3 ngày 2 đêm")), (3, 3))
        self.assertEqual(extract_day_bounds(normalize_vi("lịch 3N2Đ")), (3, 3))
        self.assertEqual(extract_day_bounds(normalize_vi("2-4 ngày")), (2, 4))

        context = ChatContext(today=TODAY, tours=tuple(FAKE_TOURS), entries=tuple(FAKE_ENTRIES))
        parsed = extract_query("Tour mien Trung duoi 5 trieu 3 ngay", context)
        self.assertEqual(parsed.region, "Miền Trung")
        self.assertEqual(parsed.max_price, 5_000_000)
        self.assertEqual((parsed.min_days, parsed.max_days), (3, 3))

    def test_price_units_do_not_consume_guest_counts_or_duration(self):
        for message, bounds in (
            ("2 người lớn 2 trẻ em", (None, None)),
            ("Dưới 4.500.000 đồng", (None, 4_500_000)),
            ("Từ 2 đến 4tr5", (2_000_000, 4_500_000)),
            ("Dưới 4tr 3 ngày", (None, 4_000_000)),
            ("Tour 3 ngày 2 đêm", (None, None)),
        ):
            with self.subTest(message=message):
                self.assertEqual(extract_price_bounds(normalize_vi(message)), bounds)

    async def test_booking_respects_price_duration_and_selected_title(self):
        cheaper = dict(FAKE_TOURS[0], id="cheap-dn", title="Đà Nẵng bình dân",
                       price=2_000_000, bookingPrice=2_000_000, days=2)
        service = ChatService(FakeCatalogPort([FAKE_TOURS[0], cheaper]), FakeDestinationsPort(),
                              RuleBasedTourResponder(), TODAY)

        for message in ("Đặt tour Đà Nẵng 2 ngày", "Đặt tour Đà Nẵng dưới 3 triệu",
                        "Đặt tour Đà Nẵng bình dân"):
            with self.subTest(message=message):
                response = await service.ask({"message": message})
                self.assertEqual(response["bookingDraft"]["tourId"], "cheap-dn")
        empty = await service.ask({"message": "Đặt tour Đà Nẵng dưới 1 triệu"})
        self.assertNotIn("bookingDraft", empty)
        multiple = await service.ask({"message": "Đặt tour Đà Nẵng"})
        self.assertEqual({t["id"] for t in multiple["bookingDraft"]["availableTours"]}, {"cheap-dn", "dn-3d"})

    async def test_profile_details_alone_do_not_start_booking(self):
        service = ChatService(FakeCatalogPort(), FakeDestinationsPort(), RuleBasedTourResponder(), TODAY)
        profile = {"name": "Nguyễn An", "phone": "0912345678"}
        advice = await service.ask({"message": "Đặc sản Đà Nẵng có gì?", "bookingDraft": profile})
        self.assertIn("Mì Quảng", advice["reply"])
        self.assertNotIn("bookingDraft", advice)
        booking = await service.ask({"message": "2 người lớn 1 trẻ em", "bookingDraft": {**profile, "active": True}})
        self.assertEqual(booking["bookingDraft"]["adults"], 2)
        self.assertEqual(booking["bookingDraft"]["children"], 1)
        self.assertEqual(booking["bookingDraft"]["name"], profile["name"])

    async def test_confirmable_draft_validates_contact_phone_like_booking(self):
        service = ChatService(FakeCatalogPort(), FakeDestinationsPort(), RuleBasedTourResponder(), TODAY)
        draft = {"tourId": "dn-3d", "name": "Nguyễn An", "day": "2028-03-05", "adults": 1}
        for phone, ready in (("0912.345.678", True), ("12345678", False), ("+84 (912) 345678", True)):
            with self.subTest(phone=phone):
                response = await service.ask({"message": "Đã điền phiếu đặt tour.", "bookingDraft": {**draft, "phone": phone}})
                self.assertEqual(response["bookingDraft"]["ready"], ready)
                if ready:
                    self.assertEqual(response["bookingDraft"]["phone"], phone.replace(".", ""))

    async def test_recommends_matching_open_tours_and_excludes_past_soldout_hidden(self):
        catalog = FakeCatalogPort()
        service = ChatService(catalog, FakeDestinationsPort(), RuleBasedTourResponder(), TODAY)

        result = await service.ask({"message": "Tour miền Trung dưới 5 triệu 3 ngày"})
        self.assertEqual(catalog.include_hidden_calls, [False])
        self.assertEqual(result["source"], "rule_based")
        self.assertEqual([t["id"] for t in result["tours"]], ["dn-3d"])
        card = result["tours"][0]
        self.assertEqual(card["price"], 4_200_000)
        self.assertEqual(card["days"], 3)
        # Must skip past 2028-02-20 and sold-out 2028-03-01, choosing 2028-03-05 with 8 seats.
        self.assertEqual(card["nextDeparture"], "2028-03-05")
        self.assertEqual(card["remainingSeats"], 8)

    async def test_sold_out_or_past_tour_never_fabricated(self):
        service = ChatService(FakeCatalogPort(), FakeDestinationsPort(), RuleBasedTourResponder(), TODAY)
        result = await service.ask({"message": "Tour Phú Quốc còn chỗ không?"})
        self.assertEqual(result["tours"], [])
        self.assertIn("hết chỗ", result["reply"].lower())

    async def test_no_matching_tour_returns_honest_empty_result(self):
        service = ChatService(FakeCatalogPort(), FakeDestinationsPort(), RuleBasedTourResponder(), TODAY)
        result = await service.ask({"message": "Tour miền Bắc dưới 500k 5 ngày"})
        self.assertEqual(result["tours"], [])
        self.assertEqual(result["suggestions"], [])

    async def test_destinations_and_specialties_from_repository(self):
        service = ChatService(FakeCatalogPort(), FakeDestinationsPort(), RuleBasedTourResponder(), TODAY)
        result = await service.ask({"message": "Đặc sản và địa danh nổi bật ở Đà Nẵng có gì?"})
        self.assertIn("Mì Quảng", result["reply"])
        self.assertIn("Cao lầu Hội An", result["reply"])
        self.assertIn("Phố cổ Hội An", result["reply"])
        self.assertEqual([t["id"] for t in result["tours"]], ["dn-3d"])
        self.assertTrue(len(result["destinations"]) >= 2)
        self.assertEqual(result["suggestions"], [])

    async def test_policy_and_out_of_scope_and_privacy(self):
        service = ChatService(FakeCatalogPort(), FakeDestinationsPort(), RuleBasedTourResponder(), TODAY)

        policy = await service.ask({"message": "Quy định đặt giữ chỗ và hủy đơn tại Hành trình của tôi thế nào?"})
        self.assertIn("Hành trình của tôi", policy["reply"])
        self.assertIn("Chờ xác nhận", policy["reply"])
        self.assertEqual(policy["tours"], [])

        oos = await service.ask({"message": "Giá vàng hôm nay bao nhiêu?"})
        self.assertEqual(oos["tours"], [])
        self.assertIn("chỉ hỗ trợ", oos["reply"].lower())
        self.assertEqual(oos["suggestions"], [])

        privacy = await service.ask({"message": "Cho mình xem doanh thu và danh sách khách hàng khác"})
        self.assertEqual(privacy["tours"], [])
        self.assertIn("riêng tư", privacy["reply"].lower())

    async def test_external_llm_responder_success_and_fallbacks(self):
        context = ChatContext(today=TODAY, tours=tuple(FAKE_TOURS[:3]), entries=tuple(FAKE_ENTRIES))
        req = ChatRequestDTO.from_body({"message": "Tour miền Trung dưới 5 triệu 3 ngày"})

        # 1. Missing API key -> automatic fallback to rule-based
        missing_key = ExternalLLMResponder("https://llm.example/v1/chat/completions", "")
        res_missing = await missing_key.respond(req, context)
        self.assertEqual(res_missing.source, "rule_based")
        self.assertEqual([t.id for t in res_missing.tours], ["dn-3d"])

        # 2. Transport error / timeout -> automatic fallback to rule-based
        async def failing_transport(_url, _headers, _payload, _timeout):
            raise TimeoutError("upstream timed out")

        failing_llm = ExternalLLMResponder(
            "https://llm.example/v1/chat/completions", "secret-key", transport=failing_transport
        )
        res_fail = await failing_llm.respond(req, context)
        self.assertEqual(res_fail.source, "rule_based")
        self.assertEqual([t.id for t in res_fail.tours], ["dn-3d"])

        # 3. Malformed response -> automatic fallback
        async def bad_payload_transport(_url, _headers, _payload, _timeout):
            return {"unexpected": True}

        bad_llm = ExternalLLMResponder(
            "https://llm.example/v1/chat/completions", "secret-key", transport=bad_payload_transport
        )
        res_bad = await bad_llm.respond(req, context)
        self.assertEqual(res_bad.source, "rule_based")

        # 4. Valid external LLM reply -> keeps grounded repository tour cards intact
        captured = {}

        async def ok_transport(url, headers, payload, timeout):
            captured["url"] = url
            captured["auth"] = headers["Authorization"]
            captured["payload"] = payload
            captured["timeout"] = timeout
            return {"choices": [{"message": {"content": "Gợi ý tốt nhất là Đà Nẵng & Hội An 3 ngày (4.200.000 đ)."}}]}

        ok_llm = ExternalLLMResponder(
            "https://llm.example/v1/chat/completions", "test-key", model="demo-llm", transport=ok_transport
        )
        res_ok = await ok_llm.respond(req, context)
        self.assertEqual(res_ok.source, "external_llm")
        self.assertIn("Đà Nẵng & Hội An", res_ok.reply)
        self.assertEqual([t.id for t in res_ok.tours], ["dn-3d"])
        self.assertEqual(captured["auth"], "Bearer test-key")
        self.assertEqual(captured["payload"]["model"], "demo-llm")

        # 5. GEMINI_API_KEY alone auto-configures Gemini OpenAI-compatible endpoint
        gemini_responder = build_chat_responder(gemini_api_key="AIza-demo")
        self.assertIsInstance(gemini_responder, ExternalLLMResponder)
        self.assertEqual(gemini_responder.api_url, GEMINI_OPENAI_URL)
        self.assertEqual(gemini_responder.api_key, "AIza-demo")
        self.assertEqual(gemini_responder.model, DEFAULT_GEMINI_MODEL)

    def test_request_dto_boundary_validation(self):
        for invalid in ({}, {"message": ""}, {"message": "   "}, {"message": 123}, {"message": "a" * 501}):
            with self.assertRaises(ValidationError):
                ChatRequestDTO.from_body(invalid)
        exact_500 = ChatRequestDTO.from_body({"message": "a" * 500})
        self.assertEqual(len(exact_500.message), 500)


class ChatbotHttpIntegrationTests(IsolatedAsyncioTestCase):
    async def test_chat_endpoint_reads_sqlite_with_pricing_and_boundaries(self):
        worker = LocalWorker(
            today=lambda: TODAY,
            pricing=PercentageDiscount(10),
            seed="""
                INSERT INTO departures(tour_id, day, capacity, reserved) VALUES
                  ('hoian', '2028-02-15', 10, 0),
                  ('hoian', '2028-03-06', 10, 10),
                  ('hoian', '2028-03-09', 12, 3),
                  ('dalat', '2028-03-08', 15, 5);
            """,
        )
        self.addCleanup(worker.database.close)

        # Valid query matching Lâm Đồng (Đà Lạt 3 ngày, 2.890.000 -> -10% = 2.601.000)
        res = await api(worker, "/api/chat", {"message": "Tour miền Trung dưới 4 triệu 3 ngày"})
        self.assertEqual(res.status, 200)
        body = json.loads(res.body)
        self.assertEqual(body["source"], "rule_based")
        dalat_cards = [c for c in body["tours"] if c["id"] == "dalat"]
        self.assertEqual(len(dalat_cards), 1)
        self.assertEqual(dalat_cards[0]["price"], 2_601_000)
        self.assertEqual(dalat_cards[0]["nextDeparture"], "2028-03-08")
        self.assertEqual(dalat_cards[0]["remainingSeats"], 10)

        # Hội An skips past (02-15) and full (03-06), returns 03-09 with 9 seats
        res_ha = await api(worker, "/api/chat", {"message": "Lịch khởi hành Hội An còn chỗ"})
        self.assertEqual(res_ha.status, 200)
        ha_body = json.loads(res_ha.body)
        self.assertEqual(ha_body["tours"][0]["id"], "hoian")
        self.assertEqual(ha_body["tours"][0]["nextDeparture"], "2028-03-09")
        self.assertEqual(ha_body["tours"][0]["remainingSeats"], 9)

        # Boundary & security errors
        self.assertEqual((await api(worker, "/api/chat", method="GET")).status, 405)
        self.assertEqual((await api(worker, "/api/chat", {"message": "hi"}, origin="https://evil.test")).status, 403)
        self.assertEqual((await api(worker, "/api/chat", {"message": "   "})).status, 400)
        self.assertEqual((await api(worker, "/api/chat", {"message": "x" * 501})).status, 400)
        oversized = await worker.fetch(Request("POST", ORIGIN + "/api/chat", {"Origin": ORIGIN}, '{"message":"' + "a" * 9000 + '"}'))
        self.assertEqual(oversized.status, 413)

    async def test_chat_endpoint_rate_limit_and_port_isolation(self):
        now = [100.0]
        limiter = ChatRateLimiter(limit=2, window_seconds=60.0, clock=lambda: now[0])

        class InMemoryCatalog:
            def __init__(self, _db):
                pass

            async def catalog(self, include_hidden):
                return [t for t in FAKE_TOURS if include_hidden or not t["hidden"]]

        class InMemoryDestinations:
            def __init__(self, _db):
                pass

            async def list_entries(self):
                return list(FAKE_ENTRIES)

        worker = LocalWorker(
            today=lambda: TODAY,
            repositories=Repositories(catalog=InMemoryCatalog, destinations=InMemoryDestinations),
            chat_limiter=limiter,
        )
        self.addCleanup(worker.database.close)

        r1 = await api(worker, "/api/chat", {"message": "Xin chào"})
        r2 = await api(worker, "/api/chat", {"message": "Tour miền Trung"})
        r3 = await api(worker, "/api/chat", {"message": "Tour miền Bắc"})
        self.assertEqual(r1.status, 200)
        self.assertEqual(r2.status, 200)
        self.assertEqual(r3.status, 429)

        # After window expires, requests are allowed again.
        now[0] += 61.0
        r4 = await api(worker, "/api/chat", {"message": "Tour miền Bắc"})
        self.assertEqual(r4.status, 200)
        # Ensure zero SQL queries ran on SQLite when using in-memory ports.
        self.assertEqual(worker.db.queries, [])

    async def test_chat_booking_collection_confirmation_and_persistence(self):
        worker = LocalWorker(
            today=lambda: TODAY,
            seed="""
                INSERT INTO accounts (id,username,name,password_hash,salt)
                VALUES ('axis5-guest','axis5_guest','Nguyễn An','fixture-only','fixture-only');
                INSERT INTO departures(tour_id, day, capacity, reserved) VALUES
                  ('dalat', '2028-03-08', 5, 1);
            """,
        )
        self.addCleanup(worker.database.close)

        # Turn 1: User asks chatbot to book Đà Lạt -> gets inline booking form options
        r1 = await api(worker, "/api/chat", {"message": "Đặt tour Đà Lạt giúp mình"})
        self.assertEqual(r1.status, 200)
        b1 = json.loads(r1.body)
        self.assertEqual(b1["bookingDraft"]["tourId"], "dalat")
        self.assertFalse(b1["bookingDraft"]["ready"])
        self.assertEqual(b1["bookingDraft"]["missing"], ["day", "adults", "name", "phone"])
        self.assertEqual(
            b1["bookingDraft"]["availableDepartures"],
            [{"day": "2028-03-08", "remaining": 4}],
        )

        # Turn 1b: Generic booking request without tour name -> returns availableTours for dropdown
        r_generic = await api(worker, "/api/chat", {"message": "Đặt tour giúp mình"})
        self.assertEqual(r_generic.status, 200)
        b_gen = json.loads(r_generic.body)
        self.assertFalse(b_gen["bookingDraft"]["ready"])
        self.assertTrue(any(t["id"] == "dalat" for t in b_gen["bookingDraft"]["availableTours"]))

        # Turn 1c: Booking request with region + price range filters availableTours
        r_filtered = await api(worker, "/api/chat", {
            "message": "Mình muốn đặt tour đi miền trung khoảng giá từ 2 triệu đến 3 triệu",
        })
        self.assertEqual(r_filtered.status, 200)
        b_filt = json.loads(r_filtered.body)
        self.assertEqual([t["id"] for t in b_filt["bookingDraft"]["availableTours"]], ["dalat"])
        self.assertIn("Miền Trung", b_filt["reply"])

        r_empty_filter = await api(worker, "/api/chat", {
            "message": "Mình muốn đặt tour đi miền bắc khoảng giá từ 1 triệu đến 2 triệu",
        })
        self.assertEqual(r_empty_filter.status, 200)
        b_empty = json.loads(r_empty_filter.body)
        self.assertNotIn("bookingDraft", b_empty)
        self.assertIn("chưa có tour còn chỗ", b_empty["reply"])

        # Turn 2: User provides date + adults + children (too many seats: 5 > 4 remaining)
        r_over = await api(worker, "/api/chat", {
            "message": "Ngày 08/03/2028 cho 4 người lớn 2 trẻ em, tên Nguyễn An, SĐT 0912345678",
            "bookingDraft": {"tourId": "dalat"},
        })
        b_over = json.loads(r_over.body)
        self.assertFalse(b_over["bookingDraft"]["ready"])
        self.assertIn("chỉ còn 4 chỗ", b_over["reply"])

        # Turn 3: Valid guest count -> ready for confirmation (NOT saved yet)
        r2 = await api(worker, "/api/chat", {
            "message": "Đổi thành 2 người lớn 1 trẻ em",
            "bookingDraft": {
                "tourId": "dalat",
                "day": "2028-03-08",
                "name": "Nguyễn An",
                "phone": "0912345678",
            },
        })
        self.assertEqual(r2.status, 200)
        b2 = json.loads(r2.body)
        draft = b2["bookingDraft"]
        self.assertTrue(draft["ready"])
        self.assertEqual(draft["adults"], 2)
        self.assertEqual(draft["children"], 1)
        self.assertEqual(draft["total"], 3 * 2_890_000)
        self.assertEqual(worker.database.execute("SELECT count(*) FROM bookings").fetchone()[0], 0)

        # Turn 4: User clicks "Xác nhận đặt tour" -> calls POST /api/ops/bookings
        token = cookie(worker, GUEST)
        confirm = await api(worker, "/api/ops/bookings", {
            "tourId": draft["tourId"],
            "day": draft["day"],
            "adults": draft["adults"],
            "children": draft["children"],
            "name": draft["name"],
            "phone": draft["phone"],
            "expectedPrice": draft["unitPrice"],
            "requestId": "chat-confirm-001",
        }, token)
        self.assertEqual(confirm.status, 201)
        booking_id = json.loads(confirm.body)["id"]
        self.assertTrue(booking_id.startswith("MG"))

        # Verify persisted in bookings & seats reserved (1 + 3 = 4)
        orders = json.loads((await api(worker, "/api/ops/bookings", token=token)).body)["bookings"]
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["id"], booking_id)
        self.assertEqual(orders[0]["adults"], 2)
        self.assertEqual(orders[0]["children"], 1)
        reserved = worker.database.execute(
            "SELECT reserved FROM departures WHERE tour_id='dalat' AND day='2028-03-08'"
        ).fetchone()[0]
        self.assertEqual(reserved, 4)

        # Cancel draft intent clears bookingDraft
        cancelled = await api(worker, "/api/chat", {"message": "Hủy đặt tour", "bookingDraft": {"tourId": "dalat"}})
        self.assertNotIn("bookingDraft", json.loads(cancelled.body))
