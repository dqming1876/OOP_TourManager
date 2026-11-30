/* Floating tour advisory chatbot widget — strict DOM/textContent rendering (XSS-safe). */

const CHAT_MAX_LENGTH = 500;
const CHAT_WELCOME =
  "Xin chào! Mình là trợ lý tư vấn tour Mingo. Bạn muốn tìm tour theo miền, ngân sách, số ngày, xem lịch khởi hành còn chỗ hay hỏi đặc sản và quy định đặt tour?";
const CHAT_QUICK_REPLIES = [
  "Tour miền Trung dưới 5 triệu 3 ngày",
  "Lịch khởi hành còn chỗ sắp tới",
  "Đặc sản nổi bật ở Đà Nẵng",
  "Quy định đặt giữ chỗ và hủy đơn",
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

function createTourCardElement(doc, tour, onNavigate) {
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

  const link = doc.createElement("a");
  link.className = "chat-tour-link";
  const safeId = encodeURIComponent(String(tour?.id || ""));
  link.setAttribute("href", `#tour/${safeId}`);
  link.textContent = "Xem chi tiết →";
  if (typeof onNavigate === "function") {
    link.addEventListener("click", () => onNavigate(String(tour?.id || "")));
  }
  footer.appendChild(link);

  card.appendChild(footer);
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

function createChatMessageElement(doc, { role, text, tours = [], suggestions = [], isError = false }, handlers = {}) {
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

  if (role !== "user" && Array.isArray(tours) && tours.length > 0) {
    const cardsWrap = doc.createElement("div");
    cardsWrap.className = "chat-tour-list";
    tours.forEach((tour) => {
      cardsWrap.appendChild(createTourCardElement(doc, tour, handlers.onNavigate));
    });
    item.appendChild(cardsWrap);
  }

  if (role !== "user" && Array.isArray(suggestions) && suggestions.length > 0) {
    item.appendChild(createQuickRepliesElement(doc, suggestions, handlers.onQuickReply));
  }

  return item;
}

async function requestChatApi(fetchImpl, message, history) {
  const response = await fetchImpl("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, history }),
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

function initMingoChatbot() {
  if (typeof document === "undefined" || !document.body) return null;
  if (document.getElementById("mingo-chatbot")) return null;

  const doc = document;
  const state = { open: false, busy: false, history: [] };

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
  subtitleEl.textContent = "Gợi ý tour & lịch khởi hành thật";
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
  input.setAttribute("placeholder", "Hỏi về tour, giá, ngày đi, đặc sản...");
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

  function appendMessage(payload) {
    const node = createChatMessageElement(doc, payload, {
      onQuickReply: (prompt) => {
        if (!state.busy) sendPrompt(prompt);
      },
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
    state.busy = true;
    sendBtn.disabled = true;
    input.disabled = true;
    typingEl.hidden = false;
    scrollBottom();

    try {
      const data = await requestChatApi(fetch, message, historySnapshot);
      state.history.push({ role: "user", text: message });
      state.history.push({ role: "assistant", text: data.reply.slice(0, CHAT_MAX_LENGTH) });
      if (state.history.length > 6) {
        state.history = state.history.slice(-6);
      }
      appendMessage({
        role: "assistant",
        text: data.reply,
        tours: Array.isArray(data.tours) ? data.tours : [],
        suggestions: Array.isArray(data.suggestions) ? data.suggestions : [],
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
