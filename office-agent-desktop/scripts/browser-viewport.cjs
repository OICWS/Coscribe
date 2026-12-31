const assert = require('node:assert/strict');

// Both breakpoints matter. The button is deliberately outside the small panel.
const html = `<!doctype html><title>Responsive report</title>
  <style>
    button { position:fixed; right:44px; bottom:42px; width:138px; height:44px }
    #export { display:none }
    @media (min-width:1400px) and (min-height:840px) {
      #export { display:block } #more { display:none }
    }
  </style>
  <button id="export">Export report</button><button id="more">More</button>
  <script>
    window.hits = [];
    window.initial = [innerWidth, innerHeight];
    document.onclick = e => hits.push([e.target.id, e.clientX, e.clientY, e.isTrusted]);
  </script>`;

module.exports = async ({ panel, invoke, command, window, source, group, release }) => {
  const server = require('node:http').createServer((_, res) => {
    res.setHeader('content-type', 'text/html; charset=utf-8');
    res.end(html);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const page = `http://127.0.0.1:${server.address().port}/`;
  try {
    window.showInactive();
    panel.viewGroup(group);
    const rect = { x: 10, y: 50, width: 700, height: 400 };
    await invoke(panel.BROWSER_PANEL_OPEN_CHANNEL, rect);
    const chat = { tab_id: source.id, browser_sites: { '127.0.0.1': 'allow' } };
    await checkLayout({ panel, invoke, command, window, source, group, release, page, chat, rect });
    await checkRelease({ panel, invoke, command, group, release, page, chat, rect });
    await checkZoomAndTakeover({ panel, invoke, command, group, window, source, page, chat, rect });
  } finally {
    server.close();
  }
};

async function checkLayout({ panel, invoke, command, window, source, group, release, page, chat, rect }) {
  const wc = source.view.webContents;
  const size = (width, height) => invoke(panel.BROWSER_PANEL_REPOSITION_CHANNEL, { ...rect, width, height });
  const hide = hidden => invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, hidden);
  const read = expression => wc.executeJavaScript(expression);
  const run = async (viewport, action, args = {}) => {
    const reply = await command(action, { ...chat, ...args }, viewport);
    assert.equal(reply.ok, true, reply.error);
    return reply.result;
  };
  const fixed = { width: 1440, height: 900 };
  await run(fixed, 'navigate', { url: page + 'responsive', saved_workflow: true, allowed_sites: ['127.0.0.1'] });
  assert.deepEqual(await read('initial'), [1440, 900]);
  await read('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))');
  await read('window.sizes = []; window.onresize = () => sizes.push([innerWidth, innerHeight]); void 0');
  for (const [width, height] of [[1440, 900], [1700, 1000], [510, 320]]) {
    await size(width, height);
    assert.deepEqual(await read('[innerWidth, innerHeight]'), [1440, 900]);
  }
  const { nativeBounds } = require("../dist/main/browserBounds");
  for (const zoom of [1.25, 1]) {
    window.webContents.setZoomFactor(zoom);
    panel.refreshBrowserPanelBounds();
    assert.deepEqual(source.crop.frame.getBounds(), nativeBounds({ ...rect, width: 510, height: 320 }, zoom));
    assert.deepEqual(await read("[innerWidth, innerHeight]"), [1440, 900]);
  }
  window.setSize(750, 460);
  window.minimize();
  await hide(true);
  assert.deepEqual((await run(fixed, 'snapshot')).viewport, fixed);
  assert.equal((await run(fixed, 'snapshot', { saved_workflow: true })).viewport, undefined);
  const image = await run(fixed, 'look');
  assert.deepEqual([image.width, image.height], [1280, 800], 'the picture belongs to the page, not the panel');
  await run(fixed, 'click_at', { x: 1180, y: 743 });
  assert.deepEqual(await read('hits.map(([id, x, y, trusted]) => [id, Math.abs(x-1327) <= 1, Math.abs(y-836) <= 1, trusted])'),
    [['export', true, true, true]]);
  window.restore();
  await hide(false);
  assert.deepEqual(await read('sizes'), [], 'matching the fixed size once must not expose the next native resize');
  // Simulate a Chromium layout that the display cannot represent exactly.
  await wc.debugger.sendCommand('Emulation.setDeviceMetricsOverride', { width: 1436, height: 900, deviceScaleFactor: 0, mobile: false });
  const stopped = await command('click_at', { ...chat, x: 1180, y: 743 }, fixed);
  assert.equal(stopped.ok, false);
  assert.match(stopped.error, /1440 × 900.*1436 × 900/);
  assert.equal(await read('hits.length'), 1);
  panel.releaseTabs(group);

  // A timed prompt gets its own dimensions without the approvals of a reviewed workflow.
  for (const [width, height] of [[1440, 640], [1024, 900]]) {
    await run({ width, height }, 'navigate', { url: page + 'responsive' });
    assert.deepEqual(await read('initial'), [width, height]);
    assert.equal(await read('document.querySelector("#more").offsetWidth'), 138);
    panel.releaseTabs(group);
  }
  // Repeat the same run after release. The target stays outside the shrunken panel.
  const replay = { width: 1280, height: 720 };
  for (let pass = 0; pass < 2; pass++) {
    await run(replay, 'navigate', { url: page + 'replay' + pass, saved_workflow: true, allowed_sites: ['127.0.0.1'] });
    assert.deepEqual(await read('initial'), [1280, 720]);
    for (const change of [() => size(1700, 1000), () => size(510, 320), () => hide(true), () => hide(false)]) {
      await change();
      assert.deepEqual(await read('[innerWidth, innerHeight]'), [1280, 720]);
      await run(replay, 'click_at', { x: 1167, y: 656 });
      assert.deepEqual(await read('hits.at(-1)'), ['more', 1167, 656, true]);
    }
    assert.equal(await read('hits.length'), 4);
    // TestWorkflow releases the layout while the same conversation is still active.
    release();
    assert.deepEqual((await run(undefined, 'snapshot')).viewport, { width: 510, height: 320 });
  }
  await size(710, 400);
  await run(undefined, 'navigate', { url: page });
  assert.deepEqual(await read('[innerWidth, innerHeight]'), [710, 400]);
  assert.deepEqual((await run(undefined, 'snapshot')).viewport, { width: 710, height: 400 });
  await size(920, 560);
  assert.deepEqual((await run(undefined, 'snapshot')).viewport, { width: 920, height: 560 });
  panel.releaseTabs(group);
}

// A page first opened under a lock has no previous native panel size. Reopen
// at exactly the same bounds so a resize cannot mask stale emulation.
async function checkRelease({ panel, invoke, command, group, release, page, chat, rect }) {
  const fixed = { width: 1280, height: 768 };
  const panelSize = { width: 620, height: 700 };
  const bounds = { ...rect, ...panelSize };
  await invoke(panel.BROWSER_PANEL_REPOSITION_CHANNEL, bounds);
  for (const mode of ['covered', 'closed', 'away', 'background']) {
    const tab = panel.createTab(undefined, group);
    panel.selectTab(tab.id);
    const wc = tab.view.webContents;
    await wc.executeJavaScript('0');
    if (mode === 'background') panel.viewGroup('outside');
    const args = { ...chat, tab_id: tab.id };
    const opened = await command('navigate', { ...args, url: page + mode }, fixed);
    assert.equal(opened.ok, true, opened.error);
    assert.deepEqual(await wc.executeJavaScript('initial'), [1280, 768]);
    if (mode === 'covered') await invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, true);
    if (mode === 'closed') await invoke(panel.BROWSER_PANEL_CLOSE_CHANNEL);
    if (mode === 'away') panel.viewGroup('outside');
    release(mode === 'closed' || mode === 'background' ? 'activity' : 'release_viewport');
    await wc.executeJavaScript('0');
    assert.equal(tab.crop, undefined);
    if (mode === 'covered') await invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, false);
    if (mode === 'closed') await invoke(panel.BROWSER_PANEL_OPEN_CHANNEL, bounds);
    panel.viewGroup(group);
    const normal = await command('snapshot', args);
    assert.deepEqual(normal.result?.viewport, panelSize, mode);
    panel.closeTab(tab.id);
  }
}

// Native mouse input and the renderer's zoom update can each arrive after
// the next paint. Wait for the page itself, without forcing a layout change.
async function waitForPage(read, expression) {
  const until = Date.now() + 3000;
  while (!await read(expression)) {
    assert.ok(Date.now() < until, `Page did not reach: ${expression}`);
    await new Promise(resolve => setTimeout(resolve, 20));
  }
}

async function checkZoomAndTakeover({ panel, invoke, command, group, window, source, page, chat, rect }) {
  const fixed = { width: 1280, height: 768 };
  const other = source.view.webContents;
  panel.selectTab(source.id);
  const small = { ...rect, width: 640, height: 384 };
  await invoke(panel.BROWSER_PANEL_REPOSITION_CHANNEL, small);
  const zoom = 1 / 1.1;
  other.setZoomFactor(zoom);
  await waitForPage(expression => other.executeJavaScript(expression), 'innerWidth === 704');
  const original = await other.executeJavaScript('[innerWidth, innerHeight]');
  const tab = panel.createTab(undefined, group);
  panel.selectTab(tab.id);
  const wc = tab.view.webContents;
  const read = expression => wc.executeJavaScript(expression);
  const args = { ...chat, tab_id: tab.id };
  await read('0');
  const opened = await command('navigate', { ...args, url: page + 'zoom' }, fixed);
  assert.equal(opened.ok, true, opened.error);
  assert.deepEqual(await read('initial'), [1280, 768]);
  assert.equal(other.getZoomFactor(), zoom);

  await invoke(panel.BROWSER_PANEL_REPOSITION_CHANNEL, { ...rect, width: 700, height: 500 });
  await invoke('browser-panel:take-over', tab.id, true);
  await invoke(panel.BROWSER_PANEL_REPOSITION_CHANNEL, small);
  window.focus();
  wc.focus();
  await read('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))');
  assert.deepEqual(await read('[innerWidth, innerHeight]'), [1280, 768]);
  for (const type of ['mouseMove', 'mouseDown', 'mouseUp']) {
    wc.sendInputEvent({ type, x: 584, y: 352, button: 'left', clickCount: 1 });
  }
  await waitForPage(read, 'hits.length');
  assert.deepEqual(await read('hits.map(h => h[0])'), ['more']);
  await invoke('browser-panel:take-over', tab.id, false);
  const click = await command('click_at', { ...args, x: 1167, y: 704 }, fixed);
  assert.equal(click.ok, true, click.error);
  assert.deepEqual(await read('hits[1]'), ['more', 1167, 704, true]);
  panel.releaseTabs(group);
  await waitForPage(read, `innerWidth === ${original[0]} && innerHeight === ${original[1]}`);
  assert.equal(wc.getZoomFactor(), zoom);

  // Release synchronously, while drive is still waiting for the debugger.
  const starting = panel.driveTab(tab, undefined, fixed);
  panel.releaseTabs(group);
  await assert.rejects(starting, /Stopped/);
  assert.equal(tab.crop, undefined);
  assert.deepEqual(await read('[innerWidth, innerHeight]'), original);
  wc.emit('before-input-event', { preventDefault() {} }, { type: 'keyDown', key: '0', control: true });
  assert.equal(other.getZoomFactor(), 1, 'a user zoom change after release still applies to the site');
  panel.closeTab(tab.id);
}
