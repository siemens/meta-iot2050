// SPDX-License-Identifier: MIT
'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { test } = require('node:test');
const { setImmediate } = require('node:timers/promises');
const vm = require('node:vm');

const script = readFileSync(`${__dirname}/files/firmware.js`, 'utf8');
const key = 'iot2050FirmwareTask';

// Run the page with a simulated Cockpit helper and a manually advanced clock.
function page (saved, replies) {
  const storage = new Map(saved ? [[key, saved]] : []);
  const elements = {};
  const timers = [];
  const calls = [];
  let now = 0;
  function element (id) {
    return elements[id] ||= {
      files: [], addEventListener () {}, setAttribute () {},
      classList: { add () {}, remove () {}, toggle () {} },
    };
  }
  const context = {
    Date: { now: () => now },
    document: { documentElement: { ...element('html'), dataset: {}, style: {} }, getElementById: element },
    window: {
      crypto: { randomUUID: () => 'new-id' },
      localStorage: { getItem () {} },
      sessionStorage: {
        getItem: k => storage.get(k), setItem: (k, v) => storage.set(k, v), removeItem: k => storage.delete(k),
      },
      matchMedia: () => ({ addEventListener () {} }), addEventListener () {},
      setTimeout: (fn, ms) => timers.push(() => { now += ms; fn(); }),
    },
    cockpit: {
      async spawn ([, command, id]) {
        if (command === 'capabilities') return JSON.stringify({ ok: true, data: [] });
        calls.push([command, id]);
        const data = replies.shift();
        if (typeof data === 'string') return JSON.stringify({ ok: false, error: { code: data } });
        assert.ok(data, `Unexpected ${command}`);
        return JSON.stringify({ ok: true, data });
      },
    },
  };
  vm.runInNewContext(script, context);
  return { context, calls, storage, element, tick: async () => { timers.shift()(); await setImmediate(); } };
}

test('reload follows a pending UUID through preparation and completion', async () => {
  const p = page('saved-id', ['NOT_FOUND', { state: 'running', phase: 'preparing-inputs' }, { state: 'succeeded' }]);
  await setImmediate();
  for (let i = 0; i < 2; i++) {
    assert.equal(p.storage.get(key), 'saved-id');
    assert.equal(p.element('update-system').disabled, true);
    await p.tick();
  }
  assert.deepEqual(p.calls, Array(3).fill(['task', 'saved-id']));
  assert.equal(p.storage.has(key), false);
  assert.equal(p.element('update-system').disabled, false);
});

test('a lost acknowledgement triggers a lookup without repeating the write', async () => {
  const p = page(null, ['UNAVAILABLE', { state: 'succeeded' }]);
  await setImmediate();
  await p.context.submitTask(['start', 'system']);
  assert.deepEqual(p.calls, [['start', 'system'], ['task', 'new-id']]);
  assert.equal(p.storage.has(key), false);
});

test('a stale UUID stops polling after the recovery window', async () => {
  const p = page('old-id', Array(36).fill('NOT_FOUND'));
  await setImmediate();
  for (let i = 0; i < 35; i++) await p.tick();
  assert.equal(p.storage.has(key), false);
  assert.equal(p.element('update-system').disabled, false);
  assert.equal(p.element('error').textContent, 'NOT_FOUND');
});

test('a rejected submission immediately releases the controls', async () => {
  const p = page(null, ['RESOURCE_EXHAUSTED']);
  await setImmediate();
  await assert.rejects(p.context.submitTask(['start', 'system']), { code: 'RESOURCE_EXHAUSTED' });
  assert.equal(p.storage.has(key), false);
  assert.equal(p.element('update-system').disabled, false);
});
