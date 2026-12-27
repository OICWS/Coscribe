const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { existsSync } = require('node:fs');
const { createRequire } = require('node:module');
const { join } = require('node:path');
const { observe } = require('./image.cjs');

const viewport = { width: 1920, height: 1200 };
const assets = ['index.html', 'app.js', 'app.css'];
const editor = ['document', 'geometry', 'history', 'persistence', 'pixels', 'renderer', 'tools'];
const policy = "default-src 'none'; img-src data:; script-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'none'; base-uri 'none'";

function labResources(name) {
  if (!['kanban', 'booking', 'paint'].includes(name)) throw new Error('Unknown synthetic lab.');
  const url = 'https://' + name + '.invalid/index.html';
  const files = name === 'paint' ? [...assets, ...editor.map(file => 'editor/' + file + '.js')] : assets;
  const resources = new Map(files.map(file => [
    new URL(file, url).href, join(__dirname, 'labs', name + '-lab-template', file),
  ]));
  return { url, resources };
}

// A Playwright session supplies Electron's debugger transport only. The isolated-world
// snapshot, input, batch form handling and HTML5 drag are Coscribe's own implementations.
async function driver(page, check) {
  const { TabCdp } = require('../../dist/main/browserCdp');
  const session = await page.context().newCDPSession(page);
  const transport = new EventEmitter();
  for (const method of ['Input.dragIntercepted', 'Page.frameNavigated', 'Page.frameDetached']) {
    session.on(method, params => transport.emit('message', {}, method, params));
  }
  let attached = false;
  transport.isAttached = () => attached;
  transport.attach = () => { attached = true; };
  transport.sendCommand = async (method, params) => {
    check();
    return session.send(method, params);
  };
  const cdp = new TabCdp({ debugger: transport });
  await cdp.ensure();
  return cdp;
}

async function withLab(name, run, { signal, check = () => {} } = {}) {
  const { url, resources } = labResources(name);
  const frontend = createRequire(join(__dirname, '../../../office-agent/frontend/package.json'));
  const { chromium } = frontend('@playwright/test');
  check();
  const browser = await chromium.launch({
    headless: true, chromiumSandbox: true, handleSIGINT: false, handleSIGTERM: false,
    env: Object.fromEntries(Object.entries(process.env).filter(([name]) =>
      /^(path|home|systemroot|windir|tmp|temp|tmpdir|userprofile|appdata|localappdata|lang|lc_all)$/i.test(name))),
    executablePath: existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined,
  });
  const close = () => { void browser.close().catch(() => {}); };
  signal?.addEventListener('abort', close, { once: true });
  try {
    check();
    const context = await browser.newContext({
      viewport, offline: true, acceptDownloads: false, serviceWorkers: 'block', permissions: [],
    });
    assert.deepEqual(await context.cookies(), []);
    context.setDefaultTimeout(6000);
    await context.route('**/*', route => {
      const request = route.request();
      const path = resources.get(request.url());
      if (!path || request.method() !== 'GET') return route.abort();
      return route.fulfill({ path, headers: { 'content-security-policy': policy } });
    });
    const page = await context.newPage();
    context.on('page', popup => { void popup.close(); });
    const guard = () => {
      check();
      if (page.url() !== url || page.isClosed()) throw new Error('The lab is no longer active.');
    };
    await page.goto(url);
    await page.waitForFunction(id => window['__' + id + 'LabReady'] === true, name);
    assert.equal(await page.evaluate(() => navigator.onLine), false);
    // Even a fetch for an otherwise allowed local asset must fail under the CSP.
    assert.equal(await page.evaluate(() => fetch('./app.css').then(() => true, () => false)), false);
    guard();
    const cdp = await driver(page, guard);
    return await run(page, cdp, guard);
  } finally {
    signal?.removeEventListener('abort', close);
    await browser.close();
  }
}

async function point(page, id, x = 0.5, y = 0.5) {
  const box = await page.getByTestId(id).boundingBox();
  assert.ok(box, id + ' must be visible');
  return { x: box.x + x * box.width, y: box.y + y * box.height };
}

async function click(cdp, location) {
  for (const type of ['mousePressed', 'mouseReleased']) {
    await cdp.input('Input.dispatchMouseEvent', { type, ...location, button: 'left', clickCount: 1 });
  }
}

async function verifyBrowser(evidence) {
  const { dragBetween } = require('../../dist/main/browserAgentMoves');
  const { fillBatch } = require('../../dist/main/browserAgentBatch');
  const { board, boardObservation } = await withLab('kanban', async (page, cdp) => {
    const { width, height, target } = await observe(page, cdp, viewport);
    const from = await target(await point(page, 'card-bug_triage'));
    const to = await target(await point(page, 'card-tooltips', 0.5, 0.2));
    const kind = await dragBetween(cdp, from, to);
    assert.equal(kind, 'html5');
    await evidence?.('kanban', await page.screenshot());
    const board = await page.evaluate(() => window.__kanbanReadBoardState());
    return { board, boardObservation: [width, height] };
  });
  const confirmation = await withLab('booking', async (page, cdp, guard) => {
    const { lines } = await cdp.agent(cdp.main, 'snapshot');
    const actions = {
      checkStop: guard,
      resolveTarget(_, title) {
        const line = lines.find(text => text.includes('"' + title + '"'));
        const ref = line?.match(/\[ref=(e\d+)\]/)?.[1];
        assert.ok(ref, 'Missing field: ' + title);
        return ref;
      },
      settle: () => cdp.idle(),
    };
    const fill = fields => fillBatch(actions, null, cdp, Object.entries(fields).map(([ref, text]) => ({ ref, text })), 2);
    await fill({ 'Breakfast included': 'checked', 'Workspace desk': 'checked' });
    await click(cdp, await point(page, 'apply-search-filters'));
    assert.equal(await page.getByTestId('filter-status').textContent(), '1 stay');
    await click(cdp, await point(page, 'hotel-luma_harbor-select'));
    const fields = await fill({
      'Guest name': 'Ada Lovelace', 'Guest email': 'ada.lovelace@example.com',
      'Check-in': '2027-04-18', 'Check-out': '2027-04-21', 'Special request': 'Late arrival after 9pm',
    });
    assert.ok(fields.every(field => !field.changed));
    assert.equal(await page.evaluate(() => window.__bookingReadConfirmation()), null);
    await click(cdp, await point(page, 'confirm-reservation'));
    assert.equal(await page.getByTestId('booking-status').textContent(), 'Reservation recorded');
    await evidence?.('booking', await page.screenshot());
    return page.evaluate(() => window.__bookingReadConfirmation());
  });
  return { board, boardObservation, confirmation };
}

async function drawAndSave({ signal, step, check, evidence }) {
  return withLab('paint', async (page, cdp) => {
    const { dragBetween } = require('../../dist/main/browserAgentMoves');
    step('observing');
    assert.equal(await page.evaluate(() => window.__paintReadSaveRecord()), null);
    const { width, height, target } = await observe(page, cdp, viewport);
    step('drawing');
    const first = await target(await point(page, 'paint-canvas', 0.3, 0.48));
    const middle = await target(await point(page, 'paint-canvas', 0.45, 0.65));
    const last = await target(await point(page, 'paint-canvas', 0.72, 0.32));
    await dragBetween(cdp, first, middle);
    await dragBetween(cdp, middle, last);
    const inspect = () => page.evaluate(async () => {
      const snapshot = await window.__paintReadDocumentSnapshot();
      return { pixels: snapshot.paintedPixelCount, hash: snapshot.compositePixelHash };
    });
    const drawing = await inspect();
    assert.ok(drawing.pixels > 0);
    assert.equal(await page.evaluate(() => window.__paintReadSaveRecord()), null);
    step('drawn');
    const next = await observe(page, cdp, viewport);
    await evidence?.('paint-observation', next.png);
    step('saving');
    await click(cdp, await next.target(await point(page, 'save-poster')));
    await page.waitForFunction(() => window.__paintReadSaveRecord() !== null);
    step('verifying');
    await page.reload();
    await page.waitForFunction(() => window.__paintLabReady);
    assert.deepEqual(await inspect(), drawing);
    assert.equal(await page.evaluate(() => window.__paintReadSaveRecord().document.compositePixelHash), drawing.hash);
    assert.equal(await page.locator('#save-indicator').textContent(), 'Saved draft');
    await evidence?.('paint', await page.screenshot());
    return { width, height, paintedPixels: drawing.pixels };
  }, { signal, check });
}

module.exports = { labResources, verifyBrowser, drawAndSave };
