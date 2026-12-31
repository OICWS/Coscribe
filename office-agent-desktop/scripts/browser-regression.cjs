// Exercises the actual panel and command queue with an in-process Electron transport double.
// The Windows desktop smoke additionally checks native WebContents popup behavior.
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const Module = require('node:module');
const { existsSync, mkdtempSync, readFileSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const scratch = mkdtempSync(join(tmpdir(), 'coscribe-browser-'));
const handlers = new Map();
const session = new EventEmitter();
let beforeRequest = (_details, go) => go({});
const requests = new Set();
const redirects = {};
Object.assign(session, {
  setPermissionRequestHandler() {}, setPermissionCheckHandler() {},
  webRequest: { onBeforeRequest: (_filter, fn) => { beforeRequest = fn; }, onSendHeaders() {} },
});
let onEvaluate = () => ({});
let granted = false;
let asked = async () => {};
const contents = [];
const external = [];
class Contents extends EventEmitter {
  constructor() { super(); contents.push(this); }
  navigationHistory = { canGoBack: () => false, canGoForward: () => false };
  url = 'about:blank';
  destroyed = false;
  getURL() { return this.url; }
  getTitle() { return this.url; }
  isLoading() { return false; }
  isDestroyed() { return this.destroyed; }
  stop() {}
  async loadURL(url) {
    for (let next = url; next; url = next, next = redirects[next]) {
      const { cancel } = await new Promise(go => beforeRequest({ webContents: this, url: next, method: 'GET' }, go));
      if (cancel) throw new Error('ERR_ABORTED');
      requests.add(next);
    }
    this.url = url;
    this.emit('did-start-navigation', { isMainFrame: true, isSameDocument: false, url });
    this.emit('did-navigate');
  }
  setWindowOpenHandler(fn) {
    this.open = ({ url }) => {
      const response = fn({ url });
      if (response.createWindow) {
        const guest = new Contents();
        const adopted = response.createWindow({ webContents: guest, webPreferences: {} });
        assert.equal(adopted, guest, "native popup must adopt Electron's guest WebContents");
        void adopted.loadURL(url);
      }
      return response;
    };
  }
  send() {}
  setBackgroundThrottling() {}
  async executeJavaScriptInIsolatedWorld() { return {}; }
  async executeJavaScript() { return this.empty !== false; }
  close() { this.destroyed = true; this.emit('destroyed'); }
}
const cdps = new WeakMap();
const cdpMock = {
  existingCdp: wc => cdps.get(wc),
  cdpFor(wc) {
    if (!cdps.has(wc)) cdps.set(wc, {
      threadId: '', main: {}, dialog: null, driving: false, downloads: [],
      async drive(threadId, dir) { this.threadId = threadId; this.downloadDir = dir; this.driving = true; },
      release() { this.driving = false; },
      async fit() {}, async idle() {}, async verifyViewport() {},
      async evaluateInPage(expression) { return { value: await onEvaluate(wc, expression) }; },
    });
    return cdps.get(wc);
  },
};
const load = Module._load;
Module._load = function(name, ...rest) {
  if (name === 'electron') return {
    shell: { openExternal: async url => { external.push(url); } },
    ipcMain: { on: () => {}, handle: (channel, fn) => handlers.set(channel, fn) },
    BrowserWindow: { getAllWindows: () => [], fromWebContents: wc => wc.window },
    webContents: { getAllWebContents: () => contents },
    app: { getPath: () => scratch, getApplicationNameForProtocol: url => new URL(url).protocol === 'https:' ? 'Secure browser' : 'Web browser' },
    session: { fromPartition: () => session },
    // Like Electron, the view drops its webContents before "destroyed" reaches other listeners.
    WebContentsView: class {
      constructor(options) {
        this.webContents = options.webContents ?? new Contents();
        this.webContents.prependOnceListener('destroyed', () => { this.webContents = undefined; });
      }
      setBorderRadius() {}
      setBounds(rect) { this.bounds = rect; }
    },
  };
  if (name === './browserCdp') return cdpMock;
  if (name === './browserPermissions') return {
    checkSite(site) { if (site === 'off.example') throw new Error('off.example is kept out.'); },
    isAllowed: site => site !== 'ask.example' || granted, requestPermission: site => asked(site),
    browserSettings: () => ({}), normalizeSite: x => x,
    async stepDesktopLayout() { return false; },
  };
  return load.call(this, name, ...rest);
};
const panel = require('../dist/main/browserPanel');
const { startBrowserAgent } = require('../dist/main/browserAgent');
const { commandTab } = require('../dist/main/browserAgentTabs');
const steps = require('../dist/main/browserAgentSteps');
// The real module (the agent above gets a stand-in): the workspace's site levels.
const permissions = require('../dist/main/browserPermissions.js');
Module._load = load;
let stream;
const replies = new Map();
const questions = new Set();
global.fetch = async (url, options) => {
  if (url.endsWith('/result')) {
    const reply = JSON.parse(options.body);
    if (reply.asking) { questions.add(reply.id); return { ok: true }; }
    replies.get(reply.id)?.(reply);
    replies.delete(reply.id);
    return { ok: true };
  }
  return { ok: true, body: new ReadableStream({ start(c) { stream = c; } }) };
};
let nextId = 0;
function emit(command) { stream.enqueue(Buffer.from(`data: ${JSON.stringify(command)}\n\n`)); }
function request(action, args = {}, thread_id = 'a') {
  const id = String(++nextId);
  const result = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`No reply to ${action}`)), 5000);
    replies.set(id, reply => { clearTimeout(timer); resolve(reply); });
  });
  emit({ id, thread_id, action, args: { ...args, download_dir: scratch } });
  return { id, result };
}
async function call(action, args, thread) {
  const reply = await request(action, args, thread).result;
  assert.equal(reply.ok, true, reply.error);
  return reply.result;
}
function download(wc, name, state = 'completed') {
  const item = new EventEmitter();
  Object.assign(item, { getFilename: () => name, setSavePath(path) { this.path = path; } });
  session.emit('will-download', {}, item, wc);
  if (state !== 'progressing') item.emit('done', {}, state);
  assert.ok(item.path, 'download must bypass the system save dialog');
  return item;
}

function checkZoomAfterRelease() {
  const zoom = require('../dist/main/browserPageZoom');
  const profile = { storagePath: scratch };
  const file = join(scratch, 'pending-page-zoom.json');
  const page = url => ({
    getURL: () => url, session: profile, isDestroyed: () => false,
    getZoomFactor: () => 0.9, setZoomFactor(value) { this.zoom = value; }, send() {},
  });
  const wc = page('https://reports.test/private?report=1');
  zoom.loadPendingZoom(profile);
  zoom.rememberPageZoom(wc);
  zoom.restorePageZoom(wc);
  zoom.savePendingZoom();
  assert.equal(existsSync(file), false, 'running a task saves no zoom preference');

  // The user changes zoom on the released document and exits without
  // opening a regular tab where Chromium can remember that choice.
  zoom.setUserZoom(wc, 1.1, [{ view: { webContents: wc } }]);
  zoom.savePendingZoom();
  assert.deepEqual(JSON.parse(readFileSync(file, 'utf8')), { 'reports.test': 1.1 });
  zoom.loadPendingZoom(profile);
  const different = page('https://mail.reports.test/');
  zoom.onPageNavigation(different);
  assert.equal(different.zoom, undefined);
  const next = page('https://reports.test/');
  zoom.onPageNavigation(next);
  assert.equal(next.zoom, 1.1);
  zoom.savePendingZoom();
  assert.equal(existsSync(file), false, 'Chromium now owns the preference');
}

async function tabActions() {
  const published = [];
  const sender = Object.assign(new EventEmitter(), {
    mainFrame: {},
    getZoomFactor: () => 1,
    send(channel, data) { if (channel === panel.BROWSER_PANEL_TABS_EVENT) published.push(data.activeId); },
  });
  const event = { sender, senderFrame: sender.mainFrame };
  const host = sender.window = {
    webContents: sender, isDestroyed: () => false,
    contentView: {
      children: [],
      addChildView(view) { this.children.push(view); },
      removeChildView(view) { this.children = this.children.filter(other => other !== view); },
    },
  };
  panel.registerBrowserPanelHandlers(host);
  panel.viewGroup('menu');
  handlers.get(panel.BROWSER_PANEL_OPEN_CHANNEL)(event, { x: 32, y: 12, width: 320, height: 400 });
  const action = (tab, command, from = event) => handlers.get('browser-panel:tab-action')(from, tab.id, command);
  const name = tab => handlers.get('browser-panel:default-browser')(event, tab.id);
  const order = () => panel.allTabs().map(tab => tab.id);
  const first = panel.activeTab();
  const other = panel.createTab('https://other.example/', 'unrelated');
  const second = panel.createTab('https://two.example/path');
  const third = panel.createTab('http://three.example/');
  // The mocked request gate completes the initial navigations asynchronously.
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(name(first), '');
  assert.equal(name(second), 'Secure browser');
  assert.equal(name(third), 'Web browser');
  assert.equal(name(other), '');
  action(second, 'openExternal');
  action(first, 'openExternal');
  action(other, 'openExternal');
  await first.view.webContents.loadURL('file:///local.html');
  action(first, 'openExternal');
  await first.view.webContents.loadURL('data:text/html,<title>Document</title>');
  action(first, 'openExternal');
  assert.deepEqual(external, ['https://two.example/path']);
  assert.equal(panel.activeTab(), first, 'opening a background tab externally must not focus it');
  action(first, 'moveLeft');
  action(third, 'moveRight');
  action(first, 'closeAll', { ...event, senderFrame: {} });
  action(first, 'closeAll', { ...event, sender: other.view.webContents });
  action(other, 'closeAll');
  action(second, 'unknown');
  assert.deepEqual(order(), [first.id, second.id, third.id]);
  action(second, 'moveLeft');
  assert.deepEqual(order(), [second.id, first.id, third.id]);
  action(first, 'moveRight');
  assert.deepEqual(order(), [second.id, third.id, first.id]);
  assert.equal(panel.activeTab(), first);
  action(third, 'closeRight');
  assert.deepEqual(order(), [second.id, third.id]);
  assert.equal(panel.activeTab(), third);
  action(first, 'closeAll');
  assert.deepEqual(order(), [second.id, third.id], 'a stale menu must not close live tabs');
  const last = panel.createTab();
  published.length = 0;
  action(last, 'closeOthers');
  assert.deepEqual(order(), [last.id]);
  assert.deepEqual(published, [last.id], 'batch close publishes only the surviving tab');
  const extra = panel.createTab();
  action(extra, 'close');
  assert.equal(panel.activeTab(), last);
  cdpMock.cdpFor(last.view.webContents).driving = true;
  last.view.webContents.open({ url: 'https://first-child.example/' });
  last.view.webContents.open({ url: 'https://second-child.example/' });
  const newest = panel.allTabs().at(-1);
  action(newest, 'moveLeft');
  assert.equal(commandTab({ thread_id: 'menu', args: { tab_id: 'last_opened', source_tab: last.id } }), newest);
  published.length = 0;
  action(last, 'closeAll');
  const replacement = panel.activeTab();
  assert.ok(replacement.blank && replacement !== last);
  assert.deepEqual(order(), [replacement.id]);
  assert.deepEqual([...new Set(published)], [replacement.id]);
  assert.equal(panel.activeTab('unrelated'), other);
  assert.equal(other.view.webContents.isDestroyed(), false);
  handlers.get(panel.BROWSER_PANEL_CLOSE_CHANNEL)(event);
  action(replacement, 'close');
  assert.equal(panel.activeTab(), replacement);
}

(async () => {
  startBrowserAgent(1, 'test', () => undefined);
  await new Promise(resolve => setImmediate(resolve));
  emit({ action: 'activity', thread_id: 'a', args: { active: true } });
  await call('navigate', { url: 'https://first.example/' });
  const source = panel.activeTab('a');
  await call('navigate', { url: 'https://second.example/' });
  assert.equal(panel.allTabs('a').length, 1, 'navigation reuses the current page');
  assert.equal(panel.activeTab('a').id, source.id);

  // Run the exact function injected into the page against a synthetic DOM, through
  // the desktop queue. No site, provider or user data is involved.
  const vm = require('node:vm');
  const headline = 'Label (synthetic)';
  const blockText = headline + ' ' + '中'.repeat(1980) + '🙂' + '尾'.repeat(7);
  const pageText = 'a'.repeat(19999) + '🙂' + 'b'.repeat(20000) + 'end';
  const body = { innerText: pageText };
  const parent = { innerText: blockText, parentElement: body, getClientRects: () => [1] };
  const fixture = { document: { body, createTreeWalker: () => {
    let done = false;
    return { nextNode: () => done ? null : (done = true, { textContent: headline, parentElement: parent }) };
  } }, NodeFilter: { SHOW_TEXT: 4 }, getComputedStyle: () => ({ display: 'block' }) };
  const cdp = cdpMock.cdpFor(source.view.webContents);
  cdp.agent = async (_frame, action, args, fn) =>
    vm.runInNewContext('(' + fn.toString() + ')(action, args)', { ...fixture, action, args });
  for (const [near, expected, limit] of [['', pageText, 20000], [headline, blockText, 2000]]) {
    let start = 0, collected = '';
    for (;;) {
      const part = await call('read_text', { near, start, tab_id: source.id, timeout: 1 });
      assert.equal(part.start, start);
      assert.equal(part.total_chars, expected.length);
      assert.ok(part.text.length <= limit);
      assert.equal(part.end - part.start, part.text.length);
      assert.doesNotMatch(part.text, /[\uD800-\uDBFF]$|^[\uDC00-\uDFFF]/, 'no broken surrogate boundary');
      collected += part.text;
      if (part.end === part.total_chars) break;
      assert.ok(part.end > start);
      start = part.end;
    }
    assert.equal(collected, expected);
  }
  const end = await call('read_text', { start: pageText.length + 1, tab_id: source.id });
  assert.equal(end.text, '');
  assert.equal(end.start, pageText.length);
  const deniedOffset = await request('read_text', { start: -1, tab_id: source.id }).result;
  assert.equal(deniedOffset.ok, false);
  const exact = 'x'.repeat(20000);
  body.innerText = exact;
  const atLimit = await call('read_text', { tab_id: source.id });
  assert.equal(atLimit.end, atLimit.total_chars);
  assert.equal(atLimit.text, exact);
  body.innerText = '短文本';
  const short = await call('read_text', { tab_id: source.id });
  assert.equal(short.text, '短文本');
  assert.equal(short.total_chars, 3);

  onEvaluate = wc => { wc.open({ url: 'https://login.example/' }); return 'opened'; };
  const opened = await call('evaluate', { expression: 'open' });
  const popup = panel.allTabs('a').find(t => t.id !== source.id);
  assert.equal(panel.activeTab('a').id, source.id, 'AI popup must not steal its source');
  assert.equal(opened.tabs.find(t => t.id === popup.id).opener_id, source.id);
  await call('tabs', { op: 'select', tab_id: popup.id });
  assert.equal(panel.activeTab('a').id, source.id, 'automation selection must not move the user view');

  // The wait is on the popup, but the download belongs to the source tab.
  download(source.view.webContents, 'report.xlsx');
  cdpMock.cdpFor(popup.view.webContents).drive = () => { throw new Error('renderer unavailable'); };
  const finished = await call('wait_for', { download: true, timeout: 1 });
  assert.equal(finished.downloads[0].name, 'report.xlsx');
  assert.equal((await call('tabs', { op: 'list' })).tabs.length, 2, 'content popups are retained');
  await call('tabs', { op: 'close', tab_id: popup.id });
  assert.equal(panel.activeTab('a').id, source.id, 'closing a popup restores its source');

  source.view.webContents.open({ url: 'about:blank' });
  const blank = panel.allTabs('a').find(t => t.openerId === source.id);
  download(blank.view.webContents, 'empty-popup.xlsx');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(panel.allTabs('a').length, 1, 'completed untouched empty popup is closed');
  const retained = await call('wait_for', { download: true, timeout: 1 });
  assert.equal(retained.downloads[0].name, 'empty-popup.xlsx', 'closing popup cannot lose its download');

  source.view.webContents.open({ url: 'about:blank' });
  const written = panel.allTabs('a').find(t => t.openerId === source.id);
  assert.equal(written.blank, false, 'native about:blank popups can contain actionable content');
  written.view.webContents.empty = false;
  download(written.view.webContents, 'form-report.xlsx');
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(panel.allTabs('a').includes(written), 'never close a nonempty about:blank form');
  await call('wait_for', { download: true, timeout: 1 });
  panel.closeTab(written.id);

  await call('tabs', { op: 'new', name: 'reports', url: 'https://reports.example/' });
  const named = await call('tabs', { op: 'info', tab_id: 'reports' });
  const reports = panel.allTabs('a').find(t => t.name === 'reports');
  assert.equal(named.tab.id, reports.id);
  assert.equal(panel.activeTab('a').id, source.id);
  source.view.webContents.open({ url: 'https://source-child.example/' });
  reports.view.webContents.open({ url: 'https://reports-child.example/' });
  const reportChild = await call('tabs', { op: 'info', tab_id: 'last_opened', source_tab: 'reports' });
  const sourceChild = await call('tabs', { op: 'info', tab_id: 'last_opened', source_tab: source.id });
  assert.equal(reportChild.tab.opener_id, reports.id);
  assert.equal(sourceChild.tab.opener_id, source.id);
  await call('tabs', { op: 'close', tab_id: reportChild.tab.id });
  await call('tabs', { op: 'close', tab_id: sourceChild.tab.id });
  let concurrent = 0;
  let maximum = 0;
  onEvaluate = async () => {
    concurrent++; maximum = Math.max(maximum, concurrent);
    await new Promise(resolve => setTimeout(resolve, 80));
    concurrent--;
    return 'independent';
  };
  await Promise.all([call('evaluate', { expression: 'read', tab_id: source.id }), call('evaluate', { expression: 'read', tab_id: 'reports' })]);
  assert.equal(maximum, 2, 'different tabs must actually overlap');
  maximum = 0;
  await Promise.all([call('evaluate', { expression: 'read', tab_id: 'reports' }), call('evaluate', { expression: 'read', tab_id: 'reports' })]);
  assert.equal(maximum, 1, 'one page must remain serialized');
  assert.equal(panel.activeTab('a').id, source.id, 'background work must not change user focus');
  onEvaluate = () => 'unchanged';
  await call('tabs', { op: 'select', tab_id: source.id });
  const sourceDownload = download(source.view.webContents, 'source-only.xlsx', 'progressing');
  const reportDownload = download(reports.view.webContents, 'reports-only.xlsx', 'progressing');
  const sourceWait = call('wait_for', { download: true, timeout: 1, tab_id: source.id });
  const reportWait = call('wait_for', { download: true, timeout: 1, tab_id: 'reports' });
  reportDownload.emit('done', {}, 'completed');
  sourceDownload.emit('done', {}, 'completed');
  const [sourceFiles, reportFiles] = await Promise.all([sourceWait, reportWait]);
  assert.deepEqual(sourceFiles.downloads.map(file => file.name), ['source-only.xlsx']);
  assert.deepEqual(reportFiles.downloads.map(file => file.name), ['reports-only.xlsx']);
  const pendingDownloads = [];
  for (let n = 0; n < 3; n++) {
    source.view.webContents.open({ url: 'https://forward.example/' });
    const temporary = panel.allTabs('a').at(-1);
    temporary.view.webContents.empty = false;
    pendingDownloads.push(download(temporary.view.webContents, `export-${n}.xlsx`, 'progressing'));
  }
  await call('tabs', { op: 'close_downloads' });
  assert.equal(panel.allTabs('a').filter(t => t.openerId === source.id).length, 3, 'incomplete downloads retain all popup pages');
  for (const index of [2, 0, 1]) pendingDownloads[index].emit('done', {}, 'completed');
  await call('wait_for', { download: true, tab_id: source.id, timeout: 1 });
  await call('tabs', { op: 'close_downloads' });
  assert.equal(panel.allTabs('a').filter(t => t.openerId === source.id).length, 0);
  assert.ok(panel.allTabs('a').includes(source) && panel.allTabs('a').includes(reports), 'cleanup protects normal pages');
  // A user-visible forwarding page is retained even after its download completes.
  source.view.webContents.open({ url: 'https://forward.example/' });
  const inspected = panel.allTabs('a').at(-1);
  inspected.view.webContents.empty = false;
  panel.selectTab(inspected.id);
  download(inspected.view.webContents, 'inspected.xlsx');
  await call('wait_for', { download: true, tab_id: source.id, timeout: 1 });
  await call('tabs', { op: 'close_downloads' });
  assert.ok(panel.allTabs('a').includes(inspected));
  panel.selectTab(source.id);
  await call('tabs', { op: 'close_downloads' });
  source.view.webContents.open({ url: 'https://failed-export.example/' });
  const failedPopup = panel.allTabs('a').at(-1);
  failedPopup.view.webContents.empty = false;
  download(failedPopup.view.webContents, 'failed-export.xlsx', 'interrupted');
  assert.equal((await request('wait_for', { download: true, tab_id: source.id, timeout: 1 }).result).ok, false);
  await call('tabs', { op: 'close_downloads' });
  assert.ok(panel.allTabs('a').includes(failedPopup), 'failed downloads keep their page');
  panel.closeTab(failedPopup.id);
  await call('tabs', { op: 'close', tab_id: 'reports' });

  const emptyOther = await request('wait_for', { download: true, timeout: 0.01 }, 'empty').result;
  assert.match(emptyOther.error, /No download started/);
  assert.equal(panel.allTabs('empty').length, 0);

  await call('navigate', { url: 'https://other.example/' }, 'b');
  const other = await request('wait_for', { download: true, timeout: 0.01 }, 'b').result;
  assert.equal(other.ok, false, 'downloads must not leak across conversations');

  source.view.webContents.open({ url: 'https://late.example/' });
  onEvaluate = () => 'unchanged';
  const late = await call('evaluate', { expression: 'read' });
  assert.ok(late.tabs.some(t => t.url === 'https://late.example/'), 'report popups opened between commands');
  const latePopup = panel.allTabs('a').find(t => t.openerId === source.id);
  latePopup.view.webContents.close();
  assert.ok(!panel.allTabs('a').includes(latePopup), 'site-closed pages leave no stale tabs');
  while (panel.allTabs('a').length < panel.MAX_TABS) panel.createTab(undefined, 'a');
  const url = source.view.webContents.getURL();
  assert.equal(source.view.webContents.open({ url: 'https://overflow.example/' }).action, 'deny');
  assert.equal(source.view.webContents.getURL(), url, 'popup overflow cannot overwrite its source');
  assert.match((await call('evaluate', { expression: 'read' })).note, /all tabs/);

  download(source.view.webContents, 'broken.xlsx', 'interrupted');
  const interrupted = await request('wait_for', { download: true, timeout: 1 }).result;
  assert.equal(interrupted.ok, false);
  assert.match(interrupted.error, /broken.xlsx: interrupted/);

  const pending = request('wait_for', { download: true, timeout: 60 });
  await new Promise(resolve => setImmediate(resolve));
  emit({ action: 'cancel_request', thread_id: 'a', args: { request_id: pending.id } });
  assert.equal((await pending.result).ok, false);
  // Closing several pages: the person's pages and busy ones stay, each with its reason.
  await call('navigate', { url: 'https://first.example/' }, 'c');
  for (const name of ['one', 'two', 'used', 'busy']) await call('tabs', { op: 'new', name, url: `https://${name}.example/` }, 'c');
  const byName = name => panel.allTabs('c').find(t => t.name === name);
  byName('used').userTouched = true;
  let release;
  steps.enqueue(`c:${byName('busy').id}`, () => new Promise(resolve => { release = resolve; }));
  await assert.rejects(call('tabs', { op: 'close', tab_ids: ['one', 'missing'] }, 'c'), /No browser tab matches missing/);
  assert.ok(byName('one'), 'an unknown page closes nothing');
  const some = await call('tabs', { op: 'close', tab_ids: ['one', 'used', 'one'] }, 'c');
  assert.deepEqual(some.closed.map(t => t.url), ['https://one.example/']);
  assert.deepEqual(some.kept.map(t => t.reason), ['the user has used it']);
  await call('tabs', { op: 'select', tab_id: 'two' }, 'c');
  const rest = await call('tabs', { op: 'close_all', keep: ['current'] }, 'c');
  assert.deepEqual(rest.closed.map(t => t.url), ['https://first.example/']);
  assert.deepEqual(rest.kept.map(t => t.reason).sort(), ['another step is still working in it', 'the user has used it']);
  assert.deepEqual(panel.allTabs('c').map(t => t.name).sort(), ['busy', 'two', 'used']);
  release();
  await new Promise(resolve => setImmediate(resolve));
  const last = await call('tabs', { op: 'close_all' }, 'c');
  assert.deepEqual(last.closed.map(t => t.url).sort(), ['https://busy.example/', 'https://two.example/']);
  assert.deepEqual(panel.allTabs('c').map(t => t.name), ['used']);

  // Where a redirect takes a step's page is decided before it is asked for (decision 0104).
  const pageUrl = () => panel.activeTab('a').view.webContents.getURL();
  await call('navigate', { url: 'https://first.example/' });
  redirects['https://first.example/off'] = 'https://off.example/';
  redirects['https://first.example/ask'] = 'https://ask.example/';
  assert.match((await request('navigate', { url: 'https://first.example/off' }).result).error, /kept out/);
  assert.ok(!requests.has('https://off.example/'));
  assert.equal(pageUrl(), 'https://first.example/', 'the page stays where it was');
  let yes;
  asked = () => new Promise(resolve => { yes = () => { granted = true; resolve(); }; });
  const { id: asking, result: held } = request('navigate', { url: 'https://first.example/ask' });
  while (!yes) await new Promise(resolve => setTimeout(resolve, 10));
  assert.ok(!requests.has('https://ask.example/'), 'the request waits for the answer');
  assert.ok(questions.has(asking), 'the server hears that the person is being asked');
  yes();
  assert.equal((await held).ok, true);
  assert.equal(pageUrl(), 'https://ask.example/');
  // The person's own moves are theirs.
  while (steps.runningSteps.size) await new Promise(resolve => setImmediate(resolve));
  await panel.activeTab('a').view.webContents.loadURL('https://off.example/');
  assert.equal(pageUrl(), 'https://off.example/');
  await panel.activeTab('a').view.webContents.loadURL('https://first.example/');

  await call('tabs', { op: 'list' });
  await assert.rejects(steps.browserOperation(new Promise(() => {}), 1), /stopped responding/);
  const step = { threadId: 'a', requestId: 'cancel', stop: false };
  // A wait doesn't run out while the person is asked about a site.
  const asks = { threadId: 'a', requestId: 'asks', stop: false, asking: Promise.resolve() };
  const over = steps.stepContext.run(asks, () => steps.waitLimit(30));
  for (let n = 0; n < 5; n++, await new Promise(resolve => setTimeout(resolve, 20))) assert.equal(over(), false);
  asks.asking = undefined;
  await new Promise(resolve => setTimeout(resolve, 60));
  assert.equal(over(), true);
  const cancelled = steps.stepContext.run(step, () => steps.browserOperation(new Promise(() => {})));
  step.stop = true;
  await assert.rejects(cancelled, /Stopped/);
  for (const thread of ['a', 'b', 'c']) steps.cancelFrameOff(thread);

  const levels = { 'example.com': 'allow', 'admin.example.com': 'off', 'news.org': 'ask' };
  assert.equal(permissions.siteLevel('https://www.example.com/a', levels), 'allow');
  assert.equal(permissions.siteLevel('admin.example.com', levels), 'off');
  assert.equal(permissions.siteLevel('x.admin.example.com', levels), 'off');
  assert.equal(permissions.siteLevel('notexample.com', levels), 'ask');
  assert.equal(permissions.siteLevel('news.org', levels), 'ask');
  const pendingLevels = { 'example.com': 'off', 'docs.example.com': 'ask' };
  permissions.checkSite('docs.example.com', undefined, pendingLevels);
  assert.equal(permissions.siteLevel('a.docs.example.com', pendingLevels), 'ask');
  assert.equal(permissions.isAllowed('docs.example.com', 'a', pendingLevels), false);
  assert.equal(permissions.siteLevel('admin.example.com', pendingLevels), 'off');
  assert.equal(permissions.siteLevel('example.com', undefined), 'ask');
  assert.throws(() => permissions.checkSite('admin.example.com', undefined, levels), /isn't used in the browser/);
  permissions.checkSite('example.com', ['example.com'], levels);
  assert.equal(permissions.isAllowed('docs.example.com', 'a', levels), true);
  assert.equal(permissions.isAllowed('news.org', 'a', levels), false);

  const prompts = [];
  let answer = 'once';
  const win = { isDestroyed: () => false, webContents: { send(channel, prompt) {
    if (channel !== permissions.BROWSER_PERMISSION_EVENT) return;
    prompts.push([prompt.threadId, prompt.host]);
    invoke('permission-answer', prompt.requestId, answer);
  } } };
  const invoke = (name, ...args) => handlers.get('browser-panel:' + name)({ sender: win.webContents }, ...args);
  permissions.registerBrowserPermissionHandlers(win);
  assert.throws(() => handlers.get('browser-panel:chat-site-grants')({ sender: {} }), /main window/);
  const ask = { 'mail.example.com': 'ask' };
  await permissions.requestPermission('https://www.Example.com/', 'a', win, ask);
  assert.equal(permissions.isAllowed('docs.example.com', 'a', ask), true);
  assert.equal(permissions.isAllowed('mail.example.com', 'a', ask), false);
  assert.equal(permissions.isAllowed('inbox.mail.example.com', 'a', ask), false);
  // The workspace omits default Ask levels when it sends the listed domains.
  const listed = ['example.com', 'mail.example.com'];
  assert.equal(permissions.isAllowed('mail.example.com', 'a', {}, listed), false);
  await permissions.requestPermission('mail.example.com', 'a', win, {}, listed);
  assert.equal(permissions.isAllowed('mail.example.com', 'a', {}, listed), true);
  assert.equal(permissions.isAllowed('mail.example.com', 'a', ask), true);
  assert.equal(permissions.isAllowed('inbox.mail.example.com', 'a', ask), true);
  // Chat b's workspace also lists the mail site. Only a's chat has granted it so far.
  assert.equal(permissions.isAllowed('mail.example.com', 'b', ask), false);
  await permissions.requestPermission('mail.example.com', 'b', win, ask);
  assert.deepEqual(prompts, [['a', 'example.com'], ['a', 'mail.example.com'], ['b', 'mail.example.com']]);
  assert.throws(() => permissions.checkSite('mail.example.com', ['other.org'], ask), /outside/);
  assert.throws(() => permissions.checkSite('admin.example.com', listed, levels), /isn't used/);
  const grants = () => invoke('chat-site-grants');
  assert.throws(() => handlers.get('browser-panel:revoke-chat-site-grant')({ sender: {} }, 'b', 'mail.example.com'), /main window/);
  await invoke('revoke-chat-site-grant', 'a', 'mail.example.com');
  assert.deepEqual(await grants(), [{ threadId: 'a', host: 'example.com' }, { threadId: 'b', host: 'mail.example.com' }]);
  assert.equal(permissions.isAllowed('mail.example.com', 'a', levels), true, 'the other workspace allows this site');
  assert.equal(permissions.isAllowed('mail.example.com', 'a', {}, listed), false);
  assert.equal(permissions.isAllowed('mail.example.com', 'b', ask), true);
  answer = 'workspace';
  await permissions.requestPermission('mail.example.com', 'a', win, ask);
  assert.equal(prompts.length, 4);
  assert.equal((await grants()).length, 2, 'saving Always allow does not create a chat grant');
  await invoke('revoke-chat-site-grant', 'a', 'example.com');
  await invoke('revoke-chat-site-grant', 'b', 'mail.example.com');
  assert.deepEqual(await grants(), []);

  // A child granted before its parent can be revoked without also revoking its siblings.
  answer = 'once';
  await permissions.requestPermission('mail.example.com', 'c', win);
  await permissions.requestPermission('example.com', 'c', win);
  await invoke('revoke-chat-site-grant', 'c', 'mail.example.com');
  assert.deepEqual(await grants(), [{ threadId: 'c', host: 'example.com' }]);
  assert.equal(permissions.isAllowed('docs.example.com', 'c'), true);
  assert.equal(permissions.isAllowed('mail.example.com', 'c'), false);
  await permissions.requestPermission('mail.example.com', 'c', win);
  assert.equal(permissions.isAllowed('mail.example.com', 'c'), true);
  console.log('Browser regressions passed: reuse, popup feedback/select/close, closing several pages, download ownership/cleanup/isolation, cancellation, protocol timeout, redirects within a step, site levels and chat grants.');
  await tabActions();
  checkZoomAfterRelease();
  console.log('Browser regressions passed: reuse, popup feedback/select/close, closing several pages, desktop tab actions, download ownership/cleanup/isolation, cancellation, protocol timeout and site levels.');
})().then(() => { rmSync(scratch, { recursive: true, force: true }); process.exit(0); }, error => {
  console.error(error); rmSync(scratch, { recursive: true, force: true }); process.exit(1);
});
