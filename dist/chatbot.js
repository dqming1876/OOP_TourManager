/* Floating tour advisory chatbot widget — strict DOM/textContent rendering (XSS-safe). */

const CHAT_MAX_LENGTH = 500;
const CHAT_WELCOME =
  "Xin chào! Mình là trợ lý tư vấn tour Mingo. Bạn muốn tìm tour theo miền, ngân sách, số ngày, đặt tour hộ hay xem lịch khởi hành, địa danh và đặc sản 34 tỉnh?";

function validateChatMessage(raw) {
  if (typeof raw !== "string") {
    return { ok: false, error: "Vui lòng nhập câu hỏi trước khi gửi." };
  }
  const text = raw.trim();
  if (!text) {
    return { ok: false, error: "Vui lòng nhập câu hỏi trước khi gửi." };
  }
  if (text.length > CHAT_MAX_LENGTH) {
    return { ok: false, error: `Tin nhắn tối đa ${CHAT_MAX_LENGTH} ký tự.` };
  }
  return { ok: true, text };
}

function formatChatPrice(amount) {
  const value = Number(amount);
  if (!Number.isFinite(value) || value <= 0) return "Liên hệ";
  return Math.round(value).toLocaleString("vi-VN") + " ₫";
}

function formatChatDate(isoDay) {
  if (typeof isoDay !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(isoDay)) {
    return "Đang cập nhật";
  }
  const [y, m, d] = isoDay.split("-");
  return `${d}/${m}/${y}`;
}

function safeChatImageUrl(raw) {
  if (typeof raw !== "string") return "";
  const url = raw.trim();
  if (!url) return "";
  if (url.startsWith("/") && !url.startsWith("//")) return url;
  if (url.startsWith("https://")) return url;
  return "";
}

function createDestinationGridElement(doc, destinations) {
  const grid = doc.createElement("div");
  grid.className = "chat-dest-grid";
  (Array.isArray(destinations) ? destinations : []).slice(0, 6).forEach((dest) => {
    const card = doc.createElement("article");
    card.className = "chat-dest-card";

    const imgUrl = safeChatImageUrl(dest?.imageUrl);
    if (imgUrl) {
      const img = doc.createElement("img");
      img.className = "chat-dest-img";
      img.setAttribute("src", imgUrl);
      img.setAttribute("alt", String(dest?.name || "Điểm đến Mingo"));
      img.setAttribute("loading", "lazy");
      card.appendChild(img);
    }

    const body = doc.createElement("div");
    body.className = "chat-dest-body";

    const badge = doc.createElement("span");
    badge.className = "chat-dest-badge";
    badge.textContent = dest?.kind === "specialties" ? "Đặc sản" : "Địa danh";
    if (dest?.province) {
      badge.textContent += ` · ${String(dest.province)}`;
    }
    body.appendChild(badge);

    const title = doc.createElement("h4");
    title.className = "chat-dest-title";
    title.textContent = String(dest?.name || "");
    body.appendChild(title);

    if (dest?.description) {
      const desc = doc.createElement("p");
      desc.className = "chat-dest-desc";
      desc.textContent = String(dest.description);
      body.appendChild(desc);
    }

    card.appendChild(body);
    grid.appendChild(card);
  });
  return grid;
}

function createTourCardElement(doc, tour, handlers = {}) {
  const onNavigate = typeof handlers === "function" ? handlers : handlers.onNavigate;
  const onBookTour = typeof handlers === "function" ? null : handlers.onBookTour;

  const card = doc.createElement("article");
  card.className = "chat-tour-card";

  const imgUrl = safeChatImageUrl(tour?.imageUrl);
  if (imgUrl) {
    const thumb = doc.createElement("img");
    thumb.className = "chat-tour-thumb";
    thumb.setAttribute("src", imgUrl);
    thumb.setAttribute("alt", String(tour?.title || "Tour Mingo"));
    thumb.setAttribute("loading", "lazy");
    card.appendChild(thumb);
  }

  const title = doc.createElement("h4");
  title.className = "chat-tour-title";
  title.textContent = String(tour?.title || "Tour Mingo");
  card.appendChild(title);

  const meta = doc.createElement("p");
  meta.className = "chat-tour-meta";
  const days = Number(tour?.days) > 0 ? `${tour.days} ngày` : "";
  const seats = Number(tour?.remainingSeats);
  const seatsLabel = Number.isFinite(seats) && seats > 0 ? `Còn ${seats} chỗ` : "Còn chỗ";
  const dateLabel = tour?.nextDeparture ? `Khởi hành ${formatChatDate(tour.nextDeparture)}` : "";
  meta.textContent = [days, dateLabel, seatsLabel].filter(Boolean).join(" · ");
  card.appendChild(meta);

  const footer = doc.createElement("div");
  footer.className = "chat-tour-footer";

  const price = doc.createElement("span");
  price.className = "chat-tour-price";
  price.textContent = `${formatChatPrice(tour?.price)} / khách`;
  footer.appendChild(price);

  const actions = doc.createElement("div");
  actions.className = "chat-tour-actions";

  if (typeof onBookTour === "function") {
    const bookBtn = doc.createElement("button");
    bookBtn.type = "button";
    bookBtn.className = "chat-tour-book";
    bookBtn.textContent = "Đặt qua chat";
    bookBtn.addEventListener("click", () => onBookTour(tour));
    actions.appendChild(bookBtn);
  }

  const link = doc.createElement("a");
  link.className = "chat-tour-link";
  const safeId = encodeURIComponent(String(tour?.id || ""));
  link.setAttribute("href", `#tour/${safeId}`);
  link.textContent = "Xem chi tiết →";
  if (typeof onNavigate === "function") {
    link.addEventListener("click", () => onNavigate(String(tour?.id || "")));
  }
  actions.appendChild(link);

  footer.appendChild(actions);
  card.appendChild(footer);
  return card;
}

function createBookingFormElement(doc, draft, handlers = {}) {
  const form = doc.createElement("form");
  form.className = "chat-booking-form";
  form.setAttribute("novalidate", "");
  form.setAttribute("aria-label", "Phiếu thông tin đặt tour");

  const heading = doc.createElement("div");
  heading.className = "chat-confirm-heading";
  heading.textContent = "PHIẾU THÔNG TIN ĐẶT TOUR";
  form.appendChild(heading);

  const availableTours = Array.isArray(draft?.availableTours) ? draft.availableTours : [];
  let selectedTourId = String(draft?.tourId || (availableTours[0]?.id || ""));
  let selectedUnitPrice = Number(draft?.unitPrice || availableTours[0]?.price || 0);
  let currentDepartures = Array.isArray(draft?.availableDepartures) && draft.availableDepartures.length > 0
    ? draft.availableDepartures
    : (Array.isArray(availableTours[0]?.departures) ? availableTours[0].departures : []);

  let tourSelect = null;
  if (draft?.tourId && draft?.tourTitle) {
    const tourInfo = doc.createElement("p");
    tourInfo.className = "chat-booking-tour-title";
    tourInfo.textContent = `${String(draft.tourTitle)} · ${formatChatPrice(draft.unitPrice)}/khách`;
    form.appendChild(tourInfo);
  } else if (availableTours.length > 0) {
    const tourField = doc.createElement("label");
    tourField.className = "chat-field";
    const tourLbl = doc.createElement("span");
    tourLbl.textContent = "Chọn tour";
    tourSelect = doc.createElement("select");
    tourSelect.name = "tourId";
    tourSelect.className = "chat-field-input";
    availableTours.forEach((t) => {
      const opt = doc.createElement("option");
      opt.value = String(t.id || "");
      opt.textContent = `${String(t.title || "")} (${formatChatPrice(t.price)})`;
      if (opt.value === selectedTourId) opt.selected = true;
      tourSelect.appendChild(opt);
    });
    tourField.appendChild(tourLbl);
    tourField.appendChild(tourSelect);
    form.appendChild(tourField);
  }

  // Departure date select
  const dayField = doc.createElement("label");
  dayField.className = "chat-field";
  const dayLbl = doc.createElement("span");
  dayLbl.textContent = "Ngày khởi hành";
  const daySelect = doc.createElement("select");
  daySelect.name = "day";
  daySelect.className = "chat-field-input";

  function populateDepartures(deps, preferredDay) {
    while (daySelect.firstChild) daySelect.removeChild(daySelect.firstChild);
    (Array.isArray(deps) ? deps : []).forEach((dep, idx) => {
      const opt = doc.createElement("option");
      opt.value = String(dep.day || "");
      const rem = Number(dep.remaining);
      opt.textContent = Number.isFinite(rem)
        ? `${formatChatDate(dep.day)} (còn ${rem} chỗ)`
        : formatChatDate(dep.day);
      if (preferredDay ? opt.value === preferredDay : idx === 0) {
        opt.selected = true;
      }
      daySelect.appendChild(opt);
    });
  }
  populateDepartures(currentDepartures, draft?.day || "");
  dayField.appendChild(dayLbl);
  dayField.appendChild(daySelect);
  form.appendChild(dayField);

  // Guest counts row (adults + children)
  const guestRow = doc.createElement("div");
  guestRow.className = "chat-field-row";

  const adultsField = doc.createElement("label");
  adultsField.className = "chat-field";
  const adultsLbl = doc.createElement("span");
  adultsLbl.textContent = "Người lớn";
  const adultsInput = doc.createElement("input");
  adultsInput.type = "number";
  adultsInput.name = "adults";
  adultsInput.className = "chat-field-input";
  adultsInput.setAttribute("min", "1");
  adultsInput.setAttribute("max", "100");
  adultsInput.value = Number.isInteger(draft?.adults) && draft.adults >= 1 ? String(draft.adults) : "1";
  adultsField.appendChild(adultsLbl);
  adultsField.appendChild(adultsInput);

  const childrenField = doc.createElement("label");
  childrenField.className = "chat-field";
  const childrenLbl = doc.createElement("span");
  childrenLbl.textContent = "Trẻ em";
  const childrenInput = doc.createElement("input");
  childrenInput.type = "number";
  childrenInput.name = "children";
  childrenInput.className = "chat-field-input";
  childrenInput.setAttribute("min", "0");
  childrenInput.setAttribute("max", "99");
  childrenInput.value = Number.isInteger(draft?.children) && draft.children >= 0 ? String(draft.children) : "0";
  childrenField.appendChild(childrenLbl);
  childrenField.appendChild(childrenInput);

  guestRow.appendChild(adultsField);
  guestRow.appendChild(childrenField);
  form.appendChild(guestRow);

  // Contact name
  const nameField = doc.createElement("label");
  nameField.className = "chat-field";
  const nameLbl = doc.createElement("span");
  nameLbl.textContent = "Họ tên người đại diện";
  const nameInput = doc.createElement("input");
  nameInput.type = "text";
  nameInput.name = "name";
  nameInput.className = "chat-field-input";
  nameInput.setAttribute("maxlength", "80");
  nameInput.setAttribute("placeholder", "VD: Nguyễn Văn A");
  nameInput.value = typeof draft?.name === "string" ? draft.name : "";
  nameField.appendChild(nameLbl);
  nameField.appendChild(nameInput);
  form.appendChild(nameField);

  // Phone
  const phoneField = doc.createElement("label");
  phoneField.className = "chat-field";
  const phoneLbl = doc.createElement("span");
  phoneLbl.textContent = "Số điện thoại liên hệ";
  const phoneInput = doc.createElement("input");
  phoneInput.type = "tel";
  phoneInput.name = "phone";
  phoneInput.className = "chat-field-input";
  phoneInput.setAttribute("maxlength", "16");
  phoneInput.setAttribute("placeholder", "VD: 0912345678");
  phoneInput.value = typeof draft?.phone === "string" ? draft.phone : "";
  phoneField.appendChild(phoneLbl);
  phoneField.appendChild(phoneInput);
  form.appendChild(phoneField);

  // Live total preview
  const previewRow = doc.createElement("div");
  previewRow.className = "chat-booking-preview";
  const previewLabel = doc.createElement("span");
  previewLabel.textContent = "Tạm tính:";
  const previewAmount = doc.createElement("strong");
  previewRow.appendChild(previewLabel);
  previewRow.appendChild(previewAmount);
  form.appendChild(previewRow);

  function updatePreview() {
    const a = Number(adultsInput.value);
    const c = Number(childrenInput.value);
    const totalGuests = Math.max(0, a) + Math.max(0, c);
    previewAmount.textContent = Number.isInteger(a) && Number.isInteger(c) && a >= 1 && c >= 0 && selectedUnitPrice > 0 && totalGuests > 0
      ? formatChatPrice(totalGuests * selectedUnitPrice)
      : "—";
  }
  updatePreview();

  if (tourSelect) {
    tourSelect.addEventListener("change", () => {
      const chosen = availableTours.find((t) => String(t.id) === tourSelect.value);
      selectedTourId = chosen ? String(chosen.id) : "";
      selectedUnitPrice = chosen ? Number(chosen.price || 0) : 0;
      currentDepartures = chosen && Array.isArray(chosen.departures) ? chosen.departures : [];
      populateDepartures(currentDepartures, "");
      updatePreview();
    });
  }
  adultsInput.addEventListener("input", updatePreview);
  childrenInput.addEventListener("input", updatePreview);

  const errEl = doc.createElement("p");
  errEl.className = "chat-booking-error";
  errEl.setAttribute("role", "alert");
  form.appendChild(errEl);

  const btnRow = doc.createElement("div");
  btnRow.className = "chat-confirm-actions";

  const submitBtn = doc.createElement("button");
  submitBtn.type = "submit";
  submitBtn.className = "chat-confirm-submit";
  submitBtn.textContent = "Tiếp tục xác nhận";

  const cancelBtn = doc.createElement("button");
  cancelBtn.type = "button";
  cancelBtn.className = "chat-confirm-cancel";
  cancelBtn.textContent = "Hủy";

  btnRow.appendChild(submitBtn);
  btnRow.appendChild(cancelBtn);
  form.appendChild(btnRow);

  function setFormDisabled(disabled) {
    [tourSelect, daySelect, adultsInput, childrenInput, nameInput, phoneInput, submitBtn, cancelBtn].forEach((el) => {
      if (el) el.disabled = disabled;
    });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    errEl.textContent = "";
    const tid = tourSelect ? tourSelect.value : selectedTourId;
    const dayVal = daySelect.value;
    const adultsVal = Number(adultsInput.value);
    const childrenVal = childrenInput.value === "" ? NaN : Number(childrenInput.value);
    const nameVal = nameInput.value.trim();
    const phoneVal = phoneInput.value.trim().replace(/\./g, "");

    if (!tid) {
      errEl.textContent = "Vui lòng chọn tour muốn đặt.";
      return;
    }
    if (!dayVal) {
      errEl.textContent = "Vui lòng chọn ngày khởi hành.";
      return;
    }
    if (!Number.isInteger(adultsVal) || adultsVal < 1 || adultsVal > 100) {
      errEl.textContent = "Số người lớn phải từ 1 đến 100.";
      return;
    }
    if (!Number.isInteger(childrenVal) || childrenVal < 0 || childrenVal > 99) {
      errEl.textContent = "Số trẻ em phải từ 0 đến 99.";
      return;
    }
    const chosenDep = currentDepartures.find((d) => String(d.day) === dayVal);
    if (chosenDep && Number.isFinite(Number(chosenDep.remaining)) && adultsVal + childrenVal > Number(chosenDep.remaining)) {
      errEl.textContent = `Ngày ${formatChatDate(dayVal)} chỉ còn ${chosenDep.remaining} chỗ (bạn đang chọn ${adultsVal + childrenVal} khách).`;
      return;
    }
    if (nameVal.length < 2) {
      errEl.textContent = "Vui lòng nhập họ tên người đại diện.";
      return;
    }
    if (!/^[0-9+ ()-]{9,16}$/.test(phoneVal) || phoneVal.replace(/\D/g, "").length < 8) {
      errEl.textContent = "Số điện thoại chưa hợp lệ (ví dụ: 0912345678).";
      return;
    }

    if (typeof handlers.onSubmitBookingForm === "function") {
      setFormDisabled(true);
      submitBtn.textContent = "Đang kiểm tra...";
      handlers.onSubmitBookingForm(
        {
          tourId: tid,
          day: dayVal,
          adults: adultsVal,
          children: childrenVal,
          name: nameVal,
          phone: phoneVal,
        },
        () => {
          setFormDisabled(false);
          submitBtn.textContent = "Tiếp tục xác nhận";
        },
        () => {
          submitBtn.textContent = "Đã gửi thông tin";
        },
      );
    }
  });

  if (typeof handlers.onCancelBooking === "function") {
    cancelBtn.addEventListener("click", () => {
      setFormDisabled(true);
      handlers.onCancelBooking(submitBtn, cancelBtn);
    });
  }

  return form;
}

function createBookingConfirmElement(doc, draft, handlers = {}) {
  const card = doc.createElement("section");
  card.className = "chat-confirm-card";
  card.setAttribute("aria-label", "Xác nhận đơn đặt tour");

  const heading = doc.createElement("div");
  heading.className = "chat-confirm-heading";
  heading.textContent = "TÓM TẮT ĐƠN ĐẶT TOUR";
  card.appendChild(heading);

  const list = doc.createElement("dl");
  list.className = "chat-confirm-list";

  const rows = [
    ["Tour", String(draft?.tourTitle || "")],
    ["Ngày khởi hành", formatChatDate(draft?.day)],
    ["Số khách", `${Number(draft?.adults || 0)} người lớn, ${Number(draft?.children || 0)} trẻ em`],
    ["Người liên hệ", `${String(draft?.name || "")} · ${String(draft?.phone || "")}`],
    ["Đơn giá", `${formatChatPrice(draft?.unitPrice)} / khách`],
    ["Tổng tạm tính", formatChatPrice(draft?.total)],
  ];
  rows.forEach(([label, value], index) => {
    const row = doc.createElement("div");
    row.className = index === rows.length - 1 ? "chat-confirm-row chat-confirm-row--total" : "chat-confirm-row";
    const dt = doc.createElement("dt");
    dt.textContent = label;
    const dd = doc.createElement("dd");
    dd.textContent = value;
    row.appendChild(dt);
    row.appendChild(dd);
    list.appendChild(row);
  });
  card.appendChild(list);

  const btnRow = doc.createElement("div");
  btnRow.className = "chat-confirm-actions";

  const confirmBtn = doc.createElement("button");
  confirmBtn.type = "button";
  confirmBtn.className = "chat-confirm-submit";
  confirmBtn.textContent = "Xác nhận đặt tour";

  const cancelBtn = doc.createElement("button");
  cancelBtn.type = "button";
  cancelBtn.className = "chat-confirm-cancel";
  cancelBtn.textContent = "Hủy";

  if (typeof handlers.onConfirmBooking === "function") {
    confirmBtn.addEventListener("click", () => handlers.onConfirmBooking(draft, confirmBtn, cancelBtn));
  }
  if (typeof handlers.onCancelBooking === "function") {
    cancelBtn.addEventListener("click", () => handlers.onCancelBooking(confirmBtn, cancelBtn));
  }

  btnRow.appendChild(confirmBtn);
  btnRow.appendChild(cancelBtn);
  card.appendChild(btnRow);
  return card;
}

function renderLinesIntoBubble(doc, bubble, text) {
  while (bubble.firstChild) bubble.removeChild(bubble.firstChild);
  const lines = String(text || "").split("\n");
  lines.forEach((line, index) => {
    const p = doc.createElement("p");
    p.className = "chat-line";
    p.textContent = line;
    if (index === 0) p.classList.add("chat-line--first");
    bubble.appendChild(p);
  });
}

function createChatMessageElement(
  doc,
  { role, text, tours = [], destinations = [], bookingDraft = null, receiptId = null, isError = false },
  handlers = {},
) {
  const item = doc.createElement("div");
  item.className = `chat-msg chat-msg--${role === "user" ? "user" : "bot"}${isError ? " chat-msg--error" : ""}`;

  const bubble = doc.createElement("div");
  bubble.className = "chat-bubble";
  const fullText = String(text || "");
  const shouldAnimate =
    role !== "user" &&
    handlers.animate === true &&
    fullText.length > 0 &&
    typeof setInterval === "function";

  if (!shouldAnimate) {
    renderLinesIntoBubble(doc, bubble, fullText);
  }
  item.appendChild(bubble);

  const extras = doc.createElement("div");
  extras.className = "chat-msg-extras";

  if (role !== "user" && Array.isArray(destinations) && destinations.length > 0) {
    extras.appendChild(createDestinationGridElement(doc, destinations));
  }

  if (role !== "user" && bookingDraft && bookingDraft.ready === true) {
    extras.appendChild(createBookingConfirmElement(doc, bookingDraft, handlers));
  } else if (
    role !== "user" &&
    bookingDraft &&
    bookingDraft.ready === false &&
    (bookingDraft.tourId || (Array.isArray(bookingDraft.availableTours) && bookingDraft.availableTours.length > 0))
  ) {
    extras.appendChild(createBookingFormElement(doc, bookingDraft, handlers));
  }

  if (role !== "user" && typeof receiptId === "string" && receiptId) {
    const receiptWrap = doc.createElement("div");
    receiptWrap.className = "chat-receipt-actions";
    const bookingsLink = doc.createElement("a");
    bookingsLink.className = "chat-tour-link";
    bookingsLink.setAttribute("href", "#bookings");
    bookingsLink.textContent = "Xem Hành trình của tôi →";
    if (typeof handlers.onNavigate === "function") {
      bookingsLink.addEventListener("click", () => handlers.onNavigate("bookings"));
    }
    receiptWrap.appendChild(bookingsLink);
    extras.appendChild(receiptWrap);
  }

  if (role !== "user" && Array.isArray(tours) && tours.length > 0) {
    const cardsWrap = doc.createElement("div");
    cardsWrap.className = "chat-tour-list";
    tours.forEach((tour) => {
      cardsWrap.appendChild(createTourCardElement(doc, tour, handlers));
    });
    extras.appendChild(cardsWrap);
  }

  if (extras.children.length > 0) {
    if (shouldAnimate) extras.hidden = true;
    item.appendChild(extras);
  }

  if (shouldAnimate) {
    const tokens = fullText.match(/\S+\s*|\n+/g) || [fullText];
    const step = Math.max(1, Math.ceil(tokens.length / 55));
    let cursor = 0;
    bubble.classList.add("chat-bubble--streaming");
    const timer = setInterval(() => {
      cursor = Math.min(tokens.length, cursor + step);
      renderLinesIntoBubble(doc, bubble, tokens.slice(0, cursor).join(""));
      if (typeof handlers.onStreamStep === "function") {
        handlers.onStreamStep();
      }
      if (cursor >= tokens.length) {
        clearInterval(timer);
        bubble.classList.remove("chat-bubble--streaming");
        if (extras.children.length > 0) {
          extras.hidden = false;
        }
        if (typeof handlers.onStreamStep === "function") {
          handlers.onStreamStep();
        }
      }
    }, 22);
  }

  return item;
}

async function requestChatApi(fetchImpl, message, history, bookingDraft = null) {
  const payload = { message, history };
  if (bookingDraft && typeof bookingDraft === "object") {
    payload.bookingDraft = bookingDraft;
  }
  const response = await fetchImpl("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    throw new Error(data?.error || "Không thể kết nối trợ lý tư vấn lúc này. Vui lòng thử lại.");
  }
  if (!data || typeof data.reply !== "string") {
    throw new Error("Phản hồi từ trợ lý tư vấn không hợp lệ.");
  }
  return data;
}

async function confirmChatBookingApi(fetchImpl, draft, requestId) {
  const payload = {
    tourId: String(draft.tourId || ""),
    day: String(draft.day || ""),
    adults: Number(draft.adults),
    children: Number(draft.children || 0),
    name: String(draft.name || ""),
    phone: String(draft.phone || ""),
    expectedPrice: Number(draft.unitPrice),
    requestId: String(requestId),
  };
  const response = await fetchImpl("/api/ops/bookings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    throw new Error(data?.error || "Không thể tạo đơn đặt tour lúc này. Vui lòng thử lại.");
  }
  if (!data || typeof data.id !== "string") {
    throw new Error("Hệ thống không trả về mã đơn hợp lệ.");
  }
  return data;
}

function generateChatRequestId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return "chat-" + Date.now() + "-" + Math.random().toString(16).slice(2, 10);
}

function initMingoChatbot() {
  if (typeof document === "undefined" || !document.body) return null;
  if (document.getElementById("mingo-chatbot")) return null;

  const doc = document;
  let conversation = 0;
  let activeBookingCard = null;
  const state = { open: false, busy: false, history: [], bookingDraft: null, confirmKey: null, confirmSig: null };

  const root = doc.createElement("aside");
  root.id = "mingo-chatbot";
  root.className = "chat-widget";
  root.setAttribute("aria-label", "Trợ lý tư vấn tour Mingo");

  // Toggle button
  const toggleBtn = doc.createElement("button");
  toggleBtn.id = "mingo-chat-toggle";
  toggleBtn.type = "button";
  toggleBtn.className = "chat-toggle";
  toggleBtn.setAttribute("aria-expanded", "false");
  toggleBtn.setAttribute("aria-controls", "mingo-chat-panel");
  toggleBtn.textContent = "Tư vấn tour";

  // Panel
  const panel = doc.createElement("section");
  panel.id = "mingo-chat-panel";
  panel.className = "chat-panel";
  panel.setAttribute("role", "region");
  panel.setAttribute("aria-label", "Hộp thoại tư vấn tour");
  panel.hidden = true;

  // Header
  const header = doc.createElement("div");
  header.className = "chat-header";

  const titleWrap = doc.createElement("div");
  const titleEl = doc.createElement("strong");
  titleEl.className = "chat-title";
  titleEl.textContent = "Trợ lý tư vấn Mingo";
  const subtitleEl = doc.createElement("span");
  subtitleEl.className = "chat-subtitle";
  subtitleEl.textContent = "Tư vấn & hỗ trợ đặt tour thật";
  titleWrap.appendChild(titleEl);
  titleWrap.appendChild(subtitleEl);

  const actionsWrap = doc.createElement("div");
  actionsWrap.className = "chat-header-actions";

  const resetBtn = doc.createElement("button");
  resetBtn.type = "button";
  resetBtn.className = "chat-header-btn";
  resetBtn.textContent = "Làm mới";
  resetBtn.setAttribute("aria-label", "Làm mới cuộc trò chuyện");

  const expandBtn = doc.createElement("button");
  expandBtn.type = "button";
  expandBtn.className = "chat-header-btn";
  expandBtn.textContent = "Phóng to";
  expandBtn.setAttribute("aria-label", "Phóng to hoặc thu nhỏ hộp thoại");
  expandBtn.setAttribute("aria-pressed", "false");

  const closeBtn = doc.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "chat-header-btn chat-close-btn";
  closeBtn.textContent = "×";
  closeBtn.setAttribute("aria-label", "Đóng hộp thoại tư vấn");

  actionsWrap.appendChild(expandBtn);
  actionsWrap.appendChild(resetBtn);
  actionsWrap.appendChild(closeBtn);
  header.appendChild(titleWrap);
  header.appendChild(actionsWrap);

  // Messages feed
  const messagesEl = doc.createElement("div");
  messagesEl.id = "mingo-chat-messages";
  messagesEl.className = "chat-messages";
  messagesEl.setAttribute("aria-live", "polite");

  // Typing indicator
  const typingEl = doc.createElement("div");
  typingEl.className = "chat-typing";
  typingEl.hidden = true;
  typingEl.textContent = "Trợ lý Mingo đang tra cứu thông tin tour...";

  // Form
  const form = doc.createElement("form");
  form.className = "chat-form";
  form.setAttribute("novalidate", "");

  const errorEl = doc.createElement("p");
  errorEl.className = "chat-error";
  errorEl.setAttribute("role", "alert");

  const inputRow = doc.createElement("div");
  inputRow.className = "chat-input-row";

  const input = doc.createElement("input");
  input.id = "mingo-chat-input";
  input.type = "text";
  input.className = "chat-input";
  input.setAttribute("maxlength", String(CHAT_MAX_LENGTH));
  input.setAttribute("autocomplete", "off");
  input.setAttribute("placeholder", "Hỏi về tour, giá, ngày đi hoặc đặt tour hộ...");
  input.setAttribute("aria-label", "Nhập câu hỏi tư vấn tour");

  const sendBtn = doc.createElement("button");
  sendBtn.type = "submit";
  sendBtn.className = "chat-send";
  sendBtn.textContent = "Gửi";

  inputRow.appendChild(input);
  inputRow.appendChild(sendBtn);
  form.appendChild(errorEl);
  form.appendChild(inputRow);

  panel.appendChild(header);
  panel.appendChild(messagesEl);
  panel.appendChild(typingEl);
  panel.appendChild(form);

  root.appendChild(panel);
  root.appendChild(toggleBtn);
  doc.body.appendChild(root);

  function scrollBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function setOpen(nextOpen) {
    state.open = Boolean(nextOpen);
    panel.hidden = !state.open;
    toggleBtn.setAttribute("aria-expanded", String(state.open));
    toggleBtn.textContent = state.open ? "Thu gọn" : "Tư vấn tour";
    if (state.open) {
      scrollBottom();
      input.focus();
    }
  }

  function handleNavigate() {
    if (typeof window !== "undefined" && window.innerWidth <= 900) {
      setOpen(false);
    }
  }

  function currentCustomerPrefill() {
    if (typeof user === "object" && user && user.role === "customer") {
      const prefill = {};
      if (typeof user.name === "string" && user.name.trim()) prefill.name = user.name.trim();
      if (typeof user.phone === "string" && user.phone.trim()) prefill.phone = user.phone.trim();
      return prefill;
    }
    return {};
  }

  async function handleConfirmBooking(draft, confirmBtn, cancelBtn) {
    if (state.busy || confirmBtn.disabled) return;
    if (typeof user === "undefined" || !user) {
      appendMessage({
        role: "assistant",
        text: "Bạn cần đăng nhập tài khoản khách hàng trước khi lưu đơn đặt tour. Sau khi đăng nhập xong, hãy bấm lại \"Xác nhận đặt tour\" ngay ở trên nhé!",
        isError: true,
      });
      if (typeof account === "function") account();
      return;
    }
    if (user.role !== "customer") {
      appendMessage({
        role: "assistant",
        text: "Vui lòng đăng nhập bằng tài khoản khách hàng để đặt tour (tài khoản quản trị không thể tạo đơn).",
        isError: true,
      });
      return;
    }

    const startedIn = conversation;
    const sig = JSON.stringify({
      userId: user.id,
      tourId: draft.tourId,
      day: draft.day,
      adults: draft.adults,
      children: draft.children || 0,
      name: draft.name,
      phone: draft.phone,
      unitPrice: draft.unitPrice,
    });
    if (state.confirmSig !== sig) {
      state.confirmSig = sig;
      state.confirmKey = generateChatRequestId();
    }

    state.busy = true;
    confirmBtn.disabled = true;
    cancelBtn.disabled = true;
    confirmBtn.textContent = "Đang lưu đơn...";
    try {
      const receipt = await confirmChatBookingApi(fetch, draft, state.confirmKey);
      if (startedIn !== conversation) return;
      retireBookingCard();
      state.bookingDraft = null;
      state.confirmSig = null;
      state.confirmKey = null;
      confirmBtn.textContent = "Đã đặt thành công";
      if (typeof refreshOperations === "function") {
        refreshOperations({ includeBookings: true }).then(() => {
          if (typeof render === "function") render();
        }).catch(() => {});
      }
      appendMessage({
        role: "assistant",
        text:
          `Đặt tour thành công! Mã đơn của bạn là ${receipt.id}.\n` +
          `Tour: ${draft.tourTitle} · Khởi hành ${formatChatDate(draft.day)} · Tổng tiền ${formatChatPrice(draft.total)}.\n` +
          `Đơn đang ở trạng thái Chờ xác nhận và đã giữ chỗ trong hệ thống.`,
        receiptId: receipt.id,
      });
    } catch (error) {
      if (startedIn !== conversation) return;
      confirmBtn.disabled = false;
      cancelBtn.disabled = false;
      confirmBtn.textContent = "Xác nhận đặt tour";
      appendMessage({
        role: "assistant",
        text: error?.message || "Chưa thể lưu đơn đặt tour. Bạn vui lòng kiểm tra lại và thử lại nhé.",
        isError: true,
      });
    } finally {
      if (startedIn === conversation) state.busy = false;
    }
  }

  function handleCancelBooking(confirmBtn, cancelBtn) {
    if (state.busy) return;
    retireBookingCard();
    state.bookingDraft = null;
    state.confirmSig = null;
    state.confirmKey = null;
    confirmBtn.disabled = true;
    cancelBtn.disabled = true;
    cancelBtn.textContent = "Đã hủy";
    appendMessage({
      role: "assistant",
      text: "Đã hủy bản nháp đặt tour. Nếu muốn đặt lại hoặc tìm tour khác, bạn cứ nhắn mình nhé!",
    });
  }

  async function handleSubmitBookingForm(filledDraft, onRecover, onDone) {
    if (state.busy) {
      if (typeof onRecover === "function") onRecover();
      return;
    }
    state.bookingDraft = { ...filledDraft };
    const ok = await sendPrompt("Đã điền phiếu đặt tour.");
    if (ok) {
      if (typeof onDone === "function") onDone();
    } else if (typeof onRecover === "function") {
      onRecover();
    }
  }

  function retireBookingCard() {
    if (!activeBookingCard) return;
    for (const control of activeBookingCard.querySelectorAll("button, input, select")) {
      control.disabled = true;
    }
    activeBookingCard = null;
  }

  function appendMessage(payload, { animate = true } = {}) {
    const node = createChatMessageElement(doc, payload, {
      animate: animate && payload?.role !== "user",
      onStreamStep: scrollBottom,
      onBookTour: (tour) => {
        if (state.busy || !tour?.id) return;
        state.bookingDraft = { ...currentCustomerPrefill(), tourId: String(tour.id) };
        sendPrompt(`Đặt tour ${tour.title}`);
      },
      onSubmitBookingForm: handleSubmitBookingForm,
      onConfirmBooking: handleConfirmBooking,
      onCancelBooking: handleCancelBooking,
      onNavigate: handleNavigate,
    });
    if (payload.bookingDraft) {
      activeBookingCard = node.querySelector(".chat-confirm-card, .chat-booking-form");
    }
    messagesEl.appendChild(node);
    scrollBottom();
  }

  function renderWelcome() {
    while (messagesEl.firstChild) {
      messagesEl.removeChild(messagesEl.firstChild);
    }
    conversation += 1;
    activeBookingCard = null;
    state.busy = false;
    sendBtn.disabled = false;
    input.disabled = false;
    input.value = "";
    typingEl.hidden = true;
    state.history = [];
    state.bookingDraft = null;
    state.confirmSig = null;
    state.confirmKey = null;
    errorEl.textContent = "";
    appendMessage({
      role: "assistant",
      text: CHAT_WELCOME,
    }, { animate: false });
  }

  async function sendPrompt(rawText) {
    if (state.busy) return false;
    errorEl.textContent = "";
    const checked = validateChatMessage(rawText);
    if (!checked.ok) {
      errorEl.textContent = checked.error;
      input.focus();
      return false;
    }

    const message = checked.text;
    input.value = "";
    appendMessage({ role: "user", text: message });

    const historySnapshot = state.history.slice(-6);
    const startedIn = conversation;
    const draftPayload = state.bookingDraft;
    state.busy = true;
    sendBtn.disabled = true;
    input.disabled = true;
    typingEl.hidden = false;
    scrollBottom();

    let ok = false;
    try {
      const data = await requestChatApi(fetch, message, historySnapshot, draftPayload);
      if (startedIn !== conversation) return false;
      retireBookingCard();
      state.history.push({ role: "user", text: message });
      state.history.push({ role: "assistant", text: data.reply.slice(0, CHAT_MAX_LENGTH) });
      if (state.history.length > 6) {
        state.history = state.history.slice(-6);
      }
      if (data.bookingDraft && typeof data.bookingDraft === "object") {
        const nextDraft = { ...currentCustomerPrefill(), active: true };
        for (const key of ["tourId", "day", "adults", "children", "name", "phone"]) {
          if (data.bookingDraft[key] !== null && data.bookingDraft[key] !== undefined && data.bookingDraft[key] !== "") {
            nextDraft[key] = data.bookingDraft[key];
          }
        }
        state.bookingDraft = nextDraft;
        data.bookingDraft = { ...data.bookingDraft, ...nextDraft };
      } else {
        state.bookingDraft = null;
      }
      appendMessage({
        role: "assistant",
        text: data.reply,
        tours: Array.isArray(data.tours) ? data.tours : [],
        destinations: Array.isArray(data.destinations) ? data.destinations : [],
        bookingDraft: data.bookingDraft || null,
      });
      ok = true;
    } catch (error) {
      if (startedIn !== conversation) return false;
      appendMessage({
        role: "assistant",
        text: error?.message || "Mạng không ổn định, chưa thể nhận câu trả lời. Bạn vui lòng thử lại.",
        isError: true,
      });
    } finally {
      if (startedIn === conversation) {
        state.busy = false;
        sendBtn.disabled = false;
        input.disabled = false;
        typingEl.hidden = true;
        if (state.open) input.focus();
      }
    }
    return ok;
  }

  toggleBtn.addEventListener("click", () => setOpen(!state.open));
  closeBtn.addEventListener("click", () => setOpen(false));
  expandBtn.addEventListener("click", () => {
    const expanded = panel.classList.toggle("chat-panel--expanded");
    expandBtn.textContent = expanded ? "Thu nhỏ" : "Phóng to";
    expandBtn.setAttribute("aria-pressed", String(expanded));
    scrollBottom();
  });
  resetBtn.addEventListener("click", () => {
    if (!state.busy) renderWelcome();
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    sendPrompt(input.value);
  });
  input.addEventListener("input", () => {
    if (errorEl.textContent) errorEl.textContent = "";
  });
  doc.addEventListener("mingo:logout", renderWelcome);
  doc.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.open) {
      setOpen(false);
      toggleBtn.focus();
    }
  });

  renderWelcome();
  return { root, panel, toggleBtn, sendPrompt, setOpen, renderWelcome };
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initMingoChatbot);
  } else {
    initMingoChatbot();
  }
}
