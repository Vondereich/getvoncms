const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'js/hero-time.js'), 'utf8');
const nativeDate = Date;
let checks = 0;

function fixture(time, hidden = false) {
  let clock = +new nativeDate(time);
  let nextTimer = 0;
  const timers = new Map();
  const events = {};
  const elements = [];
  const container = { children: [], appendChild(child) { this.children.push(child); } };
  class LocalDate extends nativeDate {
    constructor(...args) { super(...(args.length ? args : [clock])); }
    static now() { return clock; }
  }
  const document = {
    hidden,
    head: { children: [], appendChild(child) { this.children.push(child); } },
    createElement(tag) {
      const element = { tag, dataset: {}, writes: 0, removeAttribute(name) { delete this[name]; } };
      for (const attr of ['src', 'srcset', 'href', 'imageSrcset']) {
        Object.defineProperty(element, attr, {
          get() { return this[`_${attr}`]; },
          set(value) { this[`_${attr}`] = value; this.writes++; },
          configurable: true,
        });
      }
      elements.push(element);
      return element;
    },
    addEventListener(name, callback) { events[name] = callback; },
  };
  const window = { addEventListener(name, callback) { events[name] = callback; } };
  vm.runInNewContext(script, { window, document, Date: LocalDate,
    setTimeout(callback, delay) { const id = ++nextTimer; timers.set(id, { callback, delay }); return id; },
    clearTimeout(id) { timers.delete(id); },
  });
  return { document, window, events, timers, elements, container,
    setTime(time) { clock = +new nativeDate(time); },
    tick() { const timer = timers.values().next().value; assert.ok(timer); timer.callback(); },
    mount() { window.VonCMSHero.mount(container); return container.children[0]; },
  };
}

const expectedBase = { day: 'journalism-day', sunset: 'journalism-sunset-v2', night: 'journalism-night-v2' };
const previousTimezone = process.env.TZ;
try {
  for (const zone of ['Asia/Kuala_Lumpur', 'Europe/London', 'America/New_York']) {
    process.env.TZ = zone;
    for (let hour = 0; hour < 24; hour++) {
      for (const minute of [0, 59]) {
        const time = new nativeDate(2026, 11, 11, hour, minute, 59);
        const test = fixture(time);
        const image = test.mount();
        const period = hour >= 7 && hour < 17 ? 'day' : hour >= 17 && hour < 19 ? 'sunset' : 'night';
        const preload = test.document.head.children[0];
        assert.equal(image.dataset.heroPeriod, period, `${zone} ${hour}:${minute}`);
        assert.equal(image.src, `upload/hero/${expectedBase[period]}.webp`);
        assert.equal(image.src, preload.href);
        assert.equal(image.srcset, preload.imageSrcset);
        assert.equal(image.sizes, preload.imageSizes);
        assert.equal(image.fetchPriority, 'high');
        assert.equal(image.width, 1200);
        assert.equal(image.height, 675);
        assert.equal(test.timers.size, 1);
        assert.ok([...test.timers.values()][0].delay > 0);
        for (const candidate of image.srcset.split(', ')) {
          assert.ok(fs.existsSync(path.join(root, candidate.split(' ')[0])));
        }
        checks++;
      }
    }
  }
  // The same UTC instant must select different art using the visitor's local timezone.
  for (const [zone, expected] of [['Asia/Kuala_Lumpur', 'sunset'], ['Europe/London', 'day'], ['America/New_York', 'night']]) {
    process.env.TZ = zone;
    assert.equal(fixture('2026-12-11T10:00:00Z').mount().dataset.heroPeriod, expected);
    checks++;
  }
  process.env.TZ = 'Asia/Kuala_Lumpur';
  const lifecycle = fixture('2026-12-11T06:59:59+08:00');
  const image = lifecycle.mount();
  lifecycle.window.VonCMSHero.mount(lifecycle.container);
  assert.equal(lifecycle.container.children.length, 1, 'Mount is idempotent');
  assert.equal([...lifecycle.timers.values()][0].delay, 1000);
  for (const [time, period] of [['07:00:00', 'day'], ['17:00:00', 'sunset'], ['19:00:00', 'night']]) {
    lifecycle.setTime(`2026-12-11T${time}+08:00`);
    lifecycle.tick();
    assert.equal(image.dataset.heroPeriod, period);
    const writes = image.writes;
    lifecycle.tick();
    assert.equal(image.writes, writes, 'Unchanged period must not reset image sources');
    checks++;
  }
  lifecycle.document.hidden = true;
  lifecycle.events.visibilitychange();
  assert.equal(lifecycle.timers.size, 0);
  lifecycle.setTime('2026-12-12T09:00:00+08:00');
  lifecycle.document.hidden = false;
  lifecycle.events.visibilitychange();
  assert.equal(image.dataset.heroPeriod, 'day');
  assert.equal(lifecycle.timers.size, 1);
  lifecycle.events.pagehide();
  assert.equal(lifecycle.timers.size, 0);
  lifecycle.setTime('2026-12-12T17:30:00+08:00');
  lifecycle.events.pageshow();
  assert.equal(image.dataset.heroPeriod, 'sunset');
  assert.equal(lifecycle.timers.size, 1);
  image.onerror();
  assert.equal(image.src, 'upload/hero/journalism.webp');
  assert.equal(image.dataset.heroPeriod, 'fallback');
  assert.equal(image.srcset, undefined);
  assert.equal(image.onerror, null, 'No repeated fallback loop');
  lifecycle.setTime('2026-12-12T19:00:00+08:00');
  lifecycle.tick();
  assert.equal(image.dataset.heroPeriod, 'night');
  assert.equal(image.src, 'upload/hero/journalism-night-v2.webp');
  checks += 5;

  const hidden = fixture('2026-12-11T11:00:00+08:00', true);
  assert.equal(hidden.mount().dataset.heroPeriod, 'day');
  assert.equal(hidden.timers.size, 0);
  hidden.document.hidden = false;
  hidden.events.visibilitychange();
  assert.equal(hidden.timers.size, 1);
  checks++;
} finally {
  if (previousTimezone === undefined) delete process.env.TZ;
  else process.env.TZ = previousTimezone;
}
console.log(`Hero time checks passed: ${checks}`);
