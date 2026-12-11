'use strict';

// Real model, real HTTP: the engine loads on the first page and unloads after idle.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createApp } = require('../src/app');
const { ProcessEngine } = require('../src/engine');

const fixture = path.join(__dirname, 'fixtures', 'invoice.png');

async function withServer(config, fn) {
  const engine = new ProcessEngine(config);
  const server = createApp(engine, { maxConcurrentUploads: config.queueCapacity }).listen(0);
  await new Promise((r) => server.once('listening', r));
  const base = `http://127.0.0.1:${server.address().port}/api/v1`;
  try {
    await fn(base, engine);
  } finally {
    await engine.close();
    await new Promise((r) => server.close(r));
  }
}

const ocr = (base, bytes, type = 'image/png') => {
  const form = new FormData();
  form.append('image', new Blob([bytes], { type }), 'page.png');
  return fetch(`${base}/ocr`, { method: 'POST', body: form });
};

test('loads on demand, reads the page and unloads when idle', { timeout: 60000 }, async () => {
  await withServer({ executionMode: 'cpu', queueCapacity: 2, threads: 2, idleUnloadSeconds: 1 }, async (base, engine) => {
    let info = await (await fetch(`${base}/info`)).json();
    assert.equal(info.execution.loaded, false);
    assert.equal(engine.worker, null);

    const response = await ocr(base, fs.readFileSync(fixture));
    assert.equal(response.status, 200);
    const { lines } = await response.json();
    const text = lines.map((l) => l.text).join('\n');
    assert.match(text, /SE\/25-26\/1741/);
    assert.match(text, /27AAPFU0939F1ZV/);
    assert.ok(lines.every((l) => l.box.length === 4 && l.confidence > 0.5));

    info = await (await fetch(`${base}/info`)).json();
    assert.equal(info.execution.loaded, true);

    await new Promise((r) => setTimeout(r, 2500));
    assert.equal(engine.worker, null, 'model unloaded after idle');

    const again = await ocr(base, fs.readFileSync(fixture));
    assert.equal(again.status, 200, 'reloads on the next page');
  });
});

test('a page arriving while the idle child shuts down still gets read', { timeout: 90000 }, async () => {
  await withServer({ executionMode: 'cpu', queueCapacity: 2, threads: 2, idleUnloadSeconds: 0 }, async (base, engine) => {
    const page = fs.readFileSync(fixture);
    assert.equal((await ocr(base, page)).status, 200);
    // Unload, then send at once: the old child is still exiting when the request lands.
    for (let i = 0; i < 5; i += 1) {
      engine.unload();
      const response = await ocr(base, page);
      assert.equal(response.status, 200, `request ${i} right after unload`);
    }
  });
});

test('a child that dies under a request is replaced and the request retried', { timeout: 90000 }, async () => {
  await withServer({ executionMode: 'cpu', queueCapacity: 2, threads: 2, idleUnloadSeconds: 0 }, async (base, engine) => {
    const page = fs.readFileSync(fixture);
    assert.equal((await ocr(base, page)).status, 200);
    const pending = ocr(base, page);
    await new Promise((r) => setTimeout(r, 50));
    engine.worker.child.kill('SIGKILL');
    assert.equal((await pending).status, 200);
  });
});

test('maps engine errors to HTTP statuses', { timeout: 60000 }, async () => {
  await withServer({ executionMode: 'cpu', queueCapacity: 2, threads: 1, idleUnloadSeconds: 0 }, async (base) => {
    const bad = await ocr(base, Buffer.from('not an image'));
    assert.equal(bad.status, 422);
    assert.equal((await bad.json()).error, 'invalid_image');
    const missing = await fetch(`${base}/ocr`, { method: 'POST', body: new FormData() });
    assert.equal(missing.status, 400);
  });
});
