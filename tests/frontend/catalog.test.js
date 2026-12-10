import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const app = readFileSync(new URL('../../dist/app.js', import.meta.url), 'utf8').split('const creditButton')[0];

function catalog() {
  const province = { id: 1, name: 'Hà Nội', attractions: [], specialties: [], region: 'Miền Bắc' };
  const tour = { id: 't', title: 'Một ngày khám phá', place: 'Hồ Tây', province: province.name, days: 1,
    dates: ['2030-01-05', '2030-02-05'], price: 1000000,
    departures: [{ day: '2030-01-05', remaining: 10 }, { day: '2030-02-05', remaining: 3 }] };
  const fields = Object.fromEntries(Object.entries({
    '#q': 'hồ tây', '#p': '', '#from-date': '2030-02-01', '#sort': 'date', '#results': '', '#count': '',
  }).map(([key, value]) => [key, { value }]));
  const context = vm.createContext({
    document: { querySelector: key => fields[key] }, window: { addEventListener() {} },
    URLSearchParams, PROVINCES: [province], IMAGE_MAP: {}, wholeNumber: String, tour,
  });
  vm.runInContext(app, context);
  vm.runInContext("tours = [tour]; readTourRange = () => ({mode: '0', valid: true});", context);
  return { fields, context };
}

test('Place and date search show the matching departure and open booking on that day', () => {
  const { fields, context } = catalog();
  vm.runInContext('filterTours()', context);
  assert.match(fields['#count'].textContent, /^1 hành trình/);
  const result = fields['#results'].innerHTML;
  assert.match(result, /1 ngày khởi hành · Còn 3 chỗ/);
  assert.doesNotMatch(result, /05\/01\/2030/);
  const href = result.match(/<a href="#tour\/t\?([^"]+)"/)[1];
  const detail = vm.runInContext("detail('t', new URLSearchParams(" + JSON.stringify(href) + '))', context);
  assert.match(detail, /value="2030-02-05" selected/);
  vm.runInContext("tour.dates.pop()", context);
  const soldOut = vm.runInContext("detail('t', new URLSearchParams('day=2030-02-05'))", context);
  assert.match(soldOut, /<option value="" disabled selected>/);
});

test('Tours sharing a place use their own cover and source in cards and details', () => {
  const { context } = catalog();
  vm.runInContext(`tours = [
    {...tour, id: 'a', cover: '/first.jpg', coverSource: 'Ảnh A'},
    {...tour, id: 'b', cover: '/second.jpg', coverSource: 'Ảnh B'}
  ];`, context);
  const card = vm.runInContext('card(tours[1])', context);
  const detail = vm.runInContext("detail('b')", context);
  assert.match(card, /src="\/second.jpg"/);
  assert.match(card, /Nguồn ảnh: Ảnh B/);
  assert.match(detail, /class="detail-photo"><img src="\/second.jpg"/);
  assert.match(detail, /id="tour-photo-source">Nguồn ảnh: Ảnh B/);
});

test('Refreshing the same tour retains its booking draft and pending request only for the same account', () => {
  const { fields, context } = catalog();
  const formId = '#frm003_nv_dat_tour';
  function makeForm() {
    const button = { disabled: false };
    return {
      dataset: { price: '1000000' },
      elements: { day: { innerHTML: 'same options' }, name: { value: '' } },
      querySelector: () => button,
      contains: () => false,
      replaceWith: oldForm => { fields[formId] = oldForm; },
    };
  }
  fields['#app'] = { set innerHTML(_html) { fields[formId] = makeForm(); } };
  fields['#account'] = {};
  context.location = { hash: '#tour/t' };
  context.document.querySelectorAll = () => [];
  vm.runInContext("quote = () => {}; user = {id: 'first'}; render()", context);
  const original = fields[formId];
  original.elements.name.value = 'Tên người đi';
  original.dataset.requestId = 'previous-attempt';
  original.dataset.submitting = 'true';
  vm.runInContext('render()', context);
  assert.equal(fields[formId], original);
  assert.equal(fields[formId].elements.name.value, 'Tên người đi');
  assert.equal(fields[formId].dataset.requestId, 'previous-attempt');
  assert.equal(fields[formId].querySelector('button[type="submit"]').disabled, true);
  vm.runInContext("user = {id: 'second'}; render()", context);
  assert.notEqual(fields[formId], original);
  assert.equal(fields[formId].elements.name.value, '');
  assert.equal(fields[formId].dataset.requestId, undefined);
});
