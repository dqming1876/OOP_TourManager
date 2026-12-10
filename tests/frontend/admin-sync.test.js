import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../../dist/admin.js', import.meta.url), 'utf8');

test('Admin overview reflects shared live orders and only bookable tours', async () => {
  const status = { textContent: '' };
  const content = {
    isConnected: true,
    querySelector: () => null,
    replaceChildren(next) { this.html = next.innerHTML; },
  };
  const tours = [
    { id: 'open', title: 'Tour open', departures: [{ day: '2026-11-22', remaining: 3 }] },
    { id: 'past', title: 'Tour past', departures: [{ day: '2026-11-21', remaining: 3 }] },
    { id: 'full', title: 'Tour full', departures: [{ day: '2026-11-23', remaining: 0 }] },
    { id: 'hidden', title: 'Tour hidden', hidden: true, departures: [{ day: '2026-11-23', remaining: 3 }] },
  ];
  const context = vm.createContext({
    document: {
      hidden: false,
      addEventListener() {},
      createElement() {
        return { set innerHTML(value) { this.content.innerHTML = value; }, content: { querySelector: () => null } };
      },
    },
    location: { hash: '#admin' },
    $: id => ({ '#admin-live-data': content, '#admin-sync-status': status })[id],
    adminTab: 'overview',
    bookings: [],
    tours: [],
    todayInVietnam: () => '2026-11-22',
    date: String, wholeNumber: String, money: String, esc: String,
    bookingStatusLabel: booking => booking.status,
  });
  vm.runInContext(source, context);
  assert.match(vm.runInContext("adminLiveContent('overview')", context), /Chưa có đơn/);

  context.refreshOperations = async ({ includeBookings }) => {
    assert.equal(includeBookings, true);
    context.tours = tours;
    context.bookings = [
      { id: 'ORDER-NEW', title: 'Tour open', date: '2026-11-22', status: 'pending' },
      { id: 'ORDER-PAST', title: 'Tour past', date: '2026-11-21', status: 'pending' },
    ];
    return true;
  };
  await vm.runInContext('syncAdmin()', context);
  assert.match(content.html, /Tour đang bán<\/small><b>1/);
  assert.match(content.html, /Đơn chờ xác nhận<\/small><b>1/);
  assert.match(content.html, /ORDER-NEW/);
  assert.doesNotMatch(content.html, /ORDER-PAST|Tour past|Tour full|Tour hidden/);
  assert.match(status.textContent, /Đã cập nhật/);
});

test('Resizing an itinerary keeps existing stops even after a catalog rename', () => {
  const editor = { dataset: {}, innerHTML: '' };
  const form = { elements: { province: { value: 'Hà Nội' } } };
  const fields = { '[data-stop]': [{ value: 'Điểm cũ' }], '[data-day]': [{ value: 'Nội dung đã sửa' }] };
  const context = vm.createContext({
    document: { addEventListener() {}, querySelectorAll: selector => fields[selector] },
    $: selector => ({ '#modal form': form, '#itinerary-editor': editor, '#stop-count': {} })[selector],
    province: name => ({ attractions: [name === 'Hà Nội' ? 'Điểm mới' : 'Đà Lạt'] }),
    esc: value => String(value ?? ''),
  });
  vm.runInContext(source, context);
  context.renderItinerary(1, ['Nội dung ban đầu'], ['Điểm cũ']);
  context.renderItinerary(2);
  assert.match(editor.innerHTML, /<option selected>Điểm cũ<\/option>/);
  assert.match(editor.innerHTML, /Nội dung đã sửa/);
  const before = editor.innerHTML;
  context.renderItinerary('');
  assert.equal(editor.innerHTML, before);
  form.elements.province.value = 'Lâm Đồng';
  context.renderItinerary(2);
  assert.doesNotMatch(editor.innerHTML, /Điểm cũ/);
  assert.match(editor.innerHTML, /Đà Lạt/);
});

test('Only the last order selected opens when payment histories arrive out of order', async () => {
  const pending = new Map();
  const opened = [];
  const panel = { isConnected: true };
  const context = vm.createContext({
    document: { addEventListener() {} }, location: { hash: '#admin' },
    adminTab: 'payments', $: selector => selector === '#admin-content' ? panel : null,
    bookings: ['MG1', 'MG2'].map(id => ({ id, title: id, status: 'confirmed', total: 100 })),
    operationsApi: path => new Promise(resolve => pending.set(path, resolve)),
    modal: html => opened.push(html), esc: String, date: String, money: String,
    todayInVietnam: () => '2026-12-10', bookingStatusLabel: booking => booking.status,
  });
  vm.runInContext(source, context);
  const first = context.editBooking('MG1', true);
  const second = context.editBooking('MG2', true);
  pending.get('bookings/MG2/payments')({ payments: [] });
  await second;
  pending.get('bookings/MG1/payments')({ payments: [] });
  await first;
  assert.equal(opened.length, 1);
  assert.match(opened[0], /MG2/);
});
