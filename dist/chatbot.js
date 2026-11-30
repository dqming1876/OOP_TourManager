/* Floating tour advisory chatbot widget — strict DOM/textContent rendering (XSS-safe). */

const CHAT_MAX_LENGTH = 500;
const CHAT_WELCOME =
  "Xin chào! Mình là trợ lý tư vấn tour Mingo. Bạn muốn tìm tour theo miền, ngân sách, số ngày, đặt tour hộ hay xem lịch khởi hành và đặc sản?";
const CHAT_QUICK_REPLIES = [
  "Tour miền Trung dưới 5 triệu 3 ngày",
  "Đặt tour Đà Lạt giúp mình",
  "Lịch khởi hành còn chỗ sắp tới",
  "Đặc sản nổi bật ở Đà Nẵng",
];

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

function createTourCardElement(doc, tour, handlers = {}) {
  const onNavigate = typeof handlers === "function" ? handlers : handlers.onNavigate;
  const onBookTour = typeof handlers === "function" ? null : handlers.onBookTour;

  const card = doc.createElement("article");
  card.className = "chat-tour-card";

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

function createQuickRepliesElement(doc, suggestions, onSelect) {
  const wrap = doc.createElement("div");
  wrap.className = "chat-quick-list";
  (Array.isArray(suggestions) ? suggestions : []).slice(0, 4).forEach((label) => {
    if (typeof label !== "string" || !label.trim()) return;
    const btn = doc.createElement("button");
    btn.type = "button";
    btn.className = "chat-quick-btn";
    btn.textContent = label.trim();
    if (typeof onSelect === "function") {
      btn.addEventListener("click", () => onSelect(label.trim()));
    }
    wrap.appendChild(btn);
  });
  return wrap;
}

function createChatMessageElement(
  doc,
  { role, text, tours = [], suggestions = [], bookingDraft = null, receiptId = null, isError = false },
  handlers = {},
) {
  const item = doc.createElement("div");
  item.className = `chat-msg chat-msg--${role === "user" ? "user" : "bot"}${isError ? " chat-msg--error" : ""}`;

  const bubble = doc.createElement("div");
  bubble.className = "chat-bubble";

  const lines = String(text || "").split("\n");
  lines.forEach((line, index) => {
    const p = doc.createElement("p");
    p.className = "chat-line";
    p.textContent = line;
    if (index === 0) p.classList.add("chat-line--first");
    bubble.appendChild(p);
  });
  item.appendChild(bubble);

  if (role !== "user" && bookingDraft && bookingDraft.ready === true) {
    item.appendChild(createBookingConfirmElement(doc, bookingDraft, handlers));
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
    item.appendChild(receiptWrap);
  }

  if (role !== "user" && Array.isArray(tours) && tours.length > 0) {
    const cardsWrap = doc.createElement("div");
    cardsWrap.className = "chat-tour-list";
    tours.forEach((tour) => {
      cardsWrap.appendChild(createTourCardElement(doc, tour, handlers));
    });
    item.appendChild(cardsWrap);
  }

  if (role !== "user" && Array.isArray(suggestions) && suggestions.length > 0) {
    item.appendChild(createQuickRepliesElement(doc, suggestions, handlers.onQuickReply));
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

  const closeBtn = doc.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "chat-header-btn chat-close-btn";
  closeBtn.textContent = "×";
  closeBtn.setAttribute("aria-label", "Đóng hộp thoại tư vấn");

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

  function mergedDraftForRequest() {
    const prefill = currentCustomerPrefill();
    if (!state.bookingDraft) {
      return Object.keys(prefill).length > 0 ? prefill : null;
    }
    return { ...prefill, ...state.bookingDraft };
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
        suggestions: CHAT_QUICK_REPLIES,
      });
    } catch (error) {
      confirmBtn.disabled = false;
      cancelBtn.disabled = false;
      confirmBtn.textContent = "Xác nhận đặt tour";
      appendMessage({
        role: "assistant",
        text: error?.message || "Chưa thể lưu đơn đặt tour. Bạn vui lòng kiểm tra lại và thử lại nhé.",
        isError: true,
      });
    } finally {
      state.busy = false;
    }
  }

  function handleCancelBooking(confirmBtn, cancelBtn) {
    if (state.busy) return;
    state.bookingDraft = null;
    state.confirmSig = null;
    state.confirmKey = null;
    confirmBtn.disabled = true;
    cancelBtn.disabled = true;
    cancelBtn.textContent = "Đã hủy";
    appendMessage({
      role: "assistant",
      text: "Đã hủy bản nháp đặt tour. Nếu muốn đặt lại hoặc tìm tour khác, bạn cứ nhắn mình nhé!",
      suggestions: CHAT_QUICK_REPLIES,
    });
  }

  function appendMessage(payload) {
    const node = createChatMessageElement(doc, payload, {
      onQuickReply: (prompt) => {
        if (!state.busy) sendPrompt(prompt);
      },
      onBookTour: (tour) => {
        if (state.busy || !tour?.id) return;
        state.bookingDraft = { ...currentCustomerPrefill(), tourId: String(tour.id) };
        sendPrompt(`Đặt tour ${tour.title}`);
      },
      onConfirmBooking: handleConfirmBooking,
      onCancelBooking: handleCancelBooking,
      onNavigate: handleNavigate,
    });
    messagesEl.appendChild(node);
    scrollBottom();
  }

  function renderWelcome() {
    while (messagesEl.firstChild) {
      messagesEl.removeChild(messagesEl.firstChild);
    }
    state.history = [];
    state.bookingDraft = null;
    state.confirmSig = null;
    state.confirmKey = null;
    errorEl.textContent = "";
    appendMessage({
      role: "assistant",
      text: CHAT_WELCOME,
      suggestions: CHAT_QUICK_REPLIES,
    });
  }

  async function sendPrompt(rawText) {
    if (state.busy) return;
    errorEl.textContent = "";
    const checked = validateChatMessage(rawText);
    if (!checked.ok) {
      errorEl.textContent = checked.error;
      input.focus();
      return;
    }

    const message = checked.text;
    input.value = "";
    appendMessage({ role: "user", text: message });

    const historySnapshot = state.history.slice(-6);
    const draftPayload = mergedDraftForRequest();
    state.busy = true;
    sendBtn.disabled = true;
    input.disabled = true;
    typingEl.hidden = false;
    scrollBottom();

    try {
      const data = await requestChatApi(fetch, message, historySnapshot, draftPayload);
      state.history.push({ role: "user", text: message });
      state.history.push({ role: "assistant", text: data.reply.slice(0, CHAT_MAX_LENGTH) });
      if (state.history.length > 6) {
        state.history = state.history.slice(-6);
      }
      if (data.bookingDraft && typeof data.bookingDraft === "object") {
        const nextDraft = {};
        for (const key of ["tourId", "day", "adults", "children", "name", "phone"]) {
          if (data.bookingDraft[key] !== null && data.bookingDraft[key] !== undefined && data.bookingDraft[key] !== "") {
            nextDraft[key] = data.bookingDraft[key];
          }
        }
        state.bookingDraft = nextDraft;
      } else {
        state.bookingDraft = null;
      }
      appendMessage({
        role: "assistant",
        text: data.reply,
        tours: Array.isArray(data.tours) ? data.tours : [],
        suggestions: Array.isArray(data.suggestions) ? data.suggestions : [],
        bookingDraft: data.bookingDraft || null,
      });
    } catch (error) {
      appendMessage({
        role: "assistant",
        text: error?.message || "Mạng không ổn định, chưa thể nhận câu trả lời. Bạn vui lòng thử lại.",
        suggestions: CHAT_QUICK_REPLIES,
        isError: true,
      });
    } finally {
      state.busy = false;
      sendBtn.disabled = false;
      input.disabled = false;
      typingEl.hidden = true;
      if (state.open) input.focus();
    }
  }

  toggleBtn.addEventListener("click", () => setOpen(!state.open));
  closeBtn.addEventListener("click", () => setOpen(false));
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
