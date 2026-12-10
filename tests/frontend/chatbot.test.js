import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../../dist/chatbot.js', import.meta.url), 'utf8');

function createFakeDocument() {
  class FakeElement {
    constructor(tagName) {
      this.tagName = tagName.toUpperCase();
      this.className = '';
      this.children = [];
      this.attributes = new Map();
      this.listeners = new Map();
      this._textContent = '';
      this.hidden = false;
      this.disabled = false;
      this.value = '';
      this.classList = {
        add: (cls) => {
          const parts = new Set(this.className.split(/\s+/).filter(Boolean));
          parts.add(cls);
          this.className = [...parts].join(' ');
        },
      };
    }
    get textContent() { return this._textContent; }
    set textContent(val) { this._textContent = String(val ?? ''); }
    set innerHTML(_val) { throw new Error('innerHTML must never be used in chatbot.js'); }
    set outerHTML(_val) { throw new Error('outerHTML must never be used in chatbot.js'); }
    insertAdjacentHTML() { throw new Error('insertAdjacentHTML must never be used in chatbot.js'); }
    setAttribute(name, value) { this.attributes.set(name, String(value)); }
    getAttribute(name) { return this.attributes.get(name) ?? null; }
    appendChild(child) { this.children.push(child); return child; }
    removeChild(child) {
      const idx = this.children.indexOf(child);
      if (idx >= 0) this.children.splice(idx, 1);
      return child;
    }
    get firstChild() { return this.children[0] ?? null; }
    addEventListener(type, fn) {
      const list = this.listeners.get(type) || [];
      list.push(fn);
      this.listeners.set(type, list);
    }
    click() {
      if (this.disabled) return;
      for (const fn of this.listeners.get('click') || []) fn({ preventDefault() {} });
    }
    focus() {}
    querySelectorAll(selector) {
      const parts = selector.split(',').map((part) => part.trim());
      return this.findAll((node) => parts.some((part) => part.startsWith('.')
        ? node.className.split(/\s+/).includes(part.slice(1))
        : node.tagName === part.toUpperCase()));
    }
    querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
    findAll(predicate) {
      const out = [];
      const walk = (node) => {
        if (predicate(node)) out.push(node);
        for (const child of node.children) walk(child);
      };
      walk(this);
      return out;
    }
  }

  const doc = new FakeElement('document');
  doc.body = new FakeElement('body');
  doc.createElement = (tag) => new FakeElement(tag);
  doc.getElementById = (id) => doc.body.findAll((node) => node.id === id)[0] || null;
  doc.dispatchEvent = (event) => {
    for (const listener of doc.listeners.get(event.type) || []) listener(event);
  };
  return doc;
}

function loadContext(extra = {}) {
  const ctx = vm.createContext({
    encodeURIComponent,
    Number,
    String,
    Array,
    Boolean,
    Math,
    JSON,
    Error,
    ...extra,
  });
  vm.runInContext(source, ctx);
  return ctx;
}

test('Client-side message validation enforces non-empty and 500-char limit', () => {
  const ctx = loadContext();
  assert.equal(ctx.validateChatMessage('').ok, false);
  assert.equal(ctx.validateChatMessage('    ').ok, false);
  assert.equal(ctx.validateChatMessage(null).ok, false);
  assert.equal(ctx.validateChatMessage('a'.repeat(501)).ok, false);

  const valid = ctx.validateChatMessage('  Tour miền Trung 3 ngày  ');
  assert.equal(valid.ok, true);
  assert.equal(valid.text, 'Tour miền Trung 3 ngày');
  assert.equal(ctx.validateChatMessage('b'.repeat(500)).ok, true);
});

test('Renders messages, tour cards, detail links, and quick replies safely without innerHTML (XSS-proof)', () => {
  const ctx = loadContext();
  const doc = createFakeDocument();
  const clickedQuick = [];
  const navigated = [];

  const xssTitle = '<img src=x onerror=alert(1)> Tour Đà Nẵng';
  const xssReply = '<script>alert("xss")</script>\nDòng 2 an toàn';
  const maliciousId = '"><script>alert(1)</script>';

  const msgNode = ctx.createChatMessageElement(
    doc,
    {
      role: 'assistant',
      text: xssReply,
      tours: [{
        id: maliciousId,
        title: xssTitle,
        days: 3,
        price: 3290000,
        nextDeparture: '2028-03-09',
        remainingSeats: 7,
      }],
      suggestions: ['<b>Gợi ý 1</b>', 'Lịch khởi hành còn chỗ'],
    },
    {
      onQuickReply: (q) => clickedQuick.push(q),
      onNavigate: (id) => navigated.push(id),
    },
  );

  // Verify reply lines stored strictly as textContent (no script element created).
  assert.equal(msgNode.findAll((n) => n.tagName === 'SCRIPT').length, 0);
  assert.equal(msgNode.findAll((n) => n.tagName === 'IMG').length, 0);
  const lines = msgNode.findAll((n) => n.className.includes('chat-line'));
  assert.equal(lines.length, 2);
  assert.equal(lines[0].textContent, '<script>alert("xss")</script>');
  assert.equal(lines[1].textContent, 'Dòng 2 an toàn');

  // Verify tour card details and URL-encoded safe href.
  const titles = msgNode.findAll((n) => n.className === 'chat-tour-title');
  assert.equal(titles[0].textContent, xssTitle);
  const meta = msgNode.findAll((n) => n.className === 'chat-tour-meta')[0];
  assert.match(meta.textContent, /3 ngày/);
  assert.match(meta.textContent, /09\/03\/2028/);
  assert.match(meta.textContent, /Còn 7 chỗ/);

  const links = msgNode.findAll((n) => n.className === 'chat-tour-link');
  assert.equal(links.length, 1);
  assert.equal(links[0].getAttribute('href'), `#tour/${encodeURIComponent(maliciousId)}`);
  links[0].click();
  assert.deepEqual(navigated, [maliciousId]);

  // Verify quick reply chips are not rendered and destination images are sanitized.
  const quickBtns = msgNode.findAll((n) => n.className === 'chat-quick-btn');
  assert.equal(quickBtns.length, 0);

  const destMsg = ctx.createChatMessageElement(
    doc,
    {
      role: 'assistant',
      text: 'Thông tin Đà Nẵng',
      destinations: [
        { name: 'Phố cổ Hội An', kind: 'attractions', province: 'Đà Nẵng', description: 'Di sản văn hóa', imageUrl: '/images/hoi-an-ancient-town.jpg' },
        { name: 'Mì Quảng', kind: 'specialties', province: 'Đà Nẵng', description: 'Đặc sản', imageUrl: 'javascript:alert(1)' },
      ],
    },
  );
  const imgs = destMsg.findAll((n) => n.className === 'chat-dest-img');
  assert.equal(imgs.length, 1);
  assert.equal(imgs[0].getAttribute('src'), '/images/hoi-an-ancient-town.jpg');
});

test('requestChatApi handles success, API error, and network failure', async () => {
  const ctx = loadContext();

  const ok = await ctx.requestChatApi(
    async () => ({ ok: true, json: async () => ({ reply: 'Xin chào', tours: [] }) }),
    'Xin chào',
    [],
  );
  assert.equal(ok.reply, 'Xin chào');

  await assert.rejects(
    () => ctx.requestChatApi(
      async () => ({ ok: false, json: async () => ({ error: 'Tin nhắn quá dài.' }) }),
      'abc',
      [],
    ),
    /Tin nhắn quá dài/,
  );

  await assert.rejects(
    () => ctx.requestChatApi(async () => { throw new Error('offline'); }, 'abc', []),
    /offline/,
  );
});

test('Renders booking confirmation card safely (XSS-proof) and submits to /api/ops/bookings', async () => {
  const ctx = loadContext();
  const doc = createFakeDocument();
  const confirmed = [];
  const cancelled = [];

  const draft = {
    tourId: 'dalat',
    tourTitle: '<script>alert(1)</script> Đà Lạt 3N2Đ',
    day: '2028-03-08',
    adults: 2,
    children: 1,
    name: '<img onerror=alert(1)> Nguyễn An',
    phone: '0912345678',
    unitPrice: 2890000,
    total: 8670000,
    ready: true,
  };

  const msgNode = ctx.createChatMessageElement(
    doc,
    { role: 'assistant', text: 'Vui lòng xác nhận đơn:', bookingDraft: draft },
    {
      onConfirmBooking: (d) => confirmed.push(d.tourId),
      onCancelBooking: () => cancelled.push(true),
    },
  );

  assert.equal(msgNode.findAll((n) => n.tagName === 'SCRIPT').length, 0);
  const submitBtn = msgNode.findAll((n) => n.className === 'chat-confirm-submit')[0];
  const cancelBtn = msgNode.findAll((n) => n.className === 'chat-confirm-cancel')[0];
  assert.ok(submitBtn);
  assert.ok(cancelBtn);
  submitBtn.click();
  cancelBtn.click();
  assert.deepEqual(confirmed, ['dalat']);
  assert.deepEqual(cancelled, [true]);

  const sent = [];
  const receipt = await ctx.confirmChatBookingApi(
    async (url, opts) => {
      sent.push({ url, body: JSON.parse(opts.body) });
      return { ok: true, json: async () => ({ id: 'MGCHAT123' }) };
    },
    draft,
    'req-chat-1',
  );
  assert.equal(receipt.id, 'MGCHAT123');
  assert.equal(sent[0].url, '/api/ops/bookings');
  assert.equal(sent[0].body.adults, 2);
  assert.equal(sent[0].body.children, 1);
  assert.equal(sent[0].body.expectedPrice, 2890000);
  assert.equal(sent[0].body.requestId, 'req-chat-1');
});

test('Renders inline booking form card when bookingDraft is incomplete and submits filled data', () => {
  const ctx = loadContext();
  const doc = createFakeDocument();
  const submitted = [];

  const draft = {
    tourId: 'dn-3d',
    tourTitle: 'Đà Nẵng & Hội An — nắng bên hiên',
    unitPrice: 4590000,
    ready: false,
    missing: ['day', 'adults', 'name', 'phone'],
    availableDepartures: [
      { day: '2026-12-05', remaining: 24 },
      { day: '2026-12-12', remaining: 10 },
    ],
  };

  const msgNode = ctx.createChatMessageElement(
    doc,
    { role: 'assistant', text: 'Mình đã mở phiếu đặt tour bên dưới.', bookingDraft: draft },
    { onSubmitBookingForm: (filled) => submitted.push(filled) },
  );

  const formNode = msgNode.findAll((n) => n.className === 'chat-booking-form')[0];
  assert.ok(formNode);
  const daySelect = formNode.findAll((n) => n.name === 'day')[0];
  const adultsInput = formNode.findAll((n) => n.name === 'adults')[0];
  const childrenInput = formNode.findAll((n) => n.name === 'children')[0];
  const nameInput = formNode.findAll((n) => n.name === 'name')[0];
  const phoneInput = formNode.findAll((n) => n.name === 'phone')[0];

  daySelect.value = '2026-12-05';
  adultsInput.value = '2';
  childrenInput.value = '1';
  nameInput.value = 'Nguyễn An';
  phoneInput.value = '0912345678';

  const submitListeners = formNode.listeners.get('submit') || [];
  assert.equal(submitListeners.length, 1);
  adultsInput.value = '2.5';
  submitListeners[0]({ preventDefault() {} });
  assert.equal(submitted.length, 0);
  adultsInput.value = '2';

  phoneInput.value = '0--------';
  submitListeners[0]({ preventDefault() {} });
  assert.equal(submitted.length, 0);
  phoneInput.value = '0912.345.678';
  submitListeners[0]({ preventDefault() {} });

  assert.equal(submitted.length, 1);
  assert.deepEqual({ ...submitted[0] }, {
    tourId: 'dn-3d',
    day: '2026-12-05',
    adults: 2,
    children: 1,
    name: 'Nguyễn An',
    phone: '0912345678',
  });
});

test('Customer advice omits profile data and logout clears forms and in-flight replies', async () => {
  const doc = createFakeDocument();
  const calls = [];
  const reply = (data) => ({ ok: true, json: async () => data });
  let resolvePending;
  const fetch = async (_url, options) => {
    calls.push(JSON.parse(options.body));
    switch (calls.length) {
      case 1:
        return reply({ reply: 'Địa danh ở Huế' });
      case 2:
        return reply({
          reply: 'Mời điền phiếu',
          bookingDraft: { ready: false, tourId: 'hue', tourTitle: 'Huế', name: null, phone: null },
        });
      case 3:
        return new Promise((resolve) => { resolvePending = resolve; });
      default:
        return reply({ reply: 'Xin chào khách mới' });
    }
  };
  const ctx = loadContext({ document: doc, user: { role: 'customer', name: 'An', phone: '0912345678' }, fetch });
  const widget = ctx.initMingoChatbot();
  await widget.sendPrompt('Địa danh ở Huế?');
  assert.equal(calls[0].bookingDraft, undefined);
  await widget.sendPrompt('Đặt tour Huế');
  const find = (predicate) => widget.panel.findAll(predicate);
  assert.equal(find((node) => node.name === 'name')[0].value, 'An');
  assert.equal(find((node) => node.name === 'phone')[0].value, '0912345678');
  const pending = widget.sendPrompt('2 người lớn');
  assert.equal(calls[2].bookingDraft.tourId, 'hue');

  ctx.user = null;
  doc.dispatchEvent({ type: 'mingo:logout' });
  assert.equal(find((node) => node.name === 'phone').length, 0);
  await widget.sendPrompt('Xin chào');
  assert.deepEqual(calls[3].history, []);
  assert.equal(calls[3].bookingDraft, undefined);
  resolvePending(reply({ reply: 'Thông tin của khách trước' }));
  assert.equal(await pending, false);
  assert.equal(find((node) => node.textContent === 'Thông tin của khách trước').length, 0);
});

test('Cancelling by message retires the earlier confirmation card', async () => {
  const doc = createFakeDocument();
  const urls = [];
  const fetch = async (url) => {
    urls.push(url);
    const draft = { tourId: 'hue', day: '2028-03-04', adults: 1, ready: true };
    const data = urls.length === 1 ? { reply: 'Xác nhận?', bookingDraft: draft } : { reply: 'Đã hủy' };
    return { ok: true, json: async () => data };
  };
  const ctx = loadContext({ document: doc, user: { role: 'customer', id: 'alice' }, fetch });
  const widget = ctx.initMingoChatbot();
  await widget.sendPrompt('Đặt tour Huế');
  const confirm = widget.panel.querySelector('.chat-confirm-submit');
  assert.equal(confirm.disabled, false);
  await widget.sendPrompt('Hủy đặt tour');
  assert.equal(confirm.disabled, true);
  confirm.click();
  assert.deepEqual(urls, ['/api/chat', '/api/chat']);
});
