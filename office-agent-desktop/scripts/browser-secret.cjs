// A saved login's password (decision 0064) in a real tab: typed only into an input of an https
// frame on one of the login's hosts, and never in a result or an error; and a sign-in the person
// types by hand is offered for saving, but not one the AI makes or one over http.
const assert = require('node:assert/strict');
const { mkdtempSync, rmSync, writeSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const electron = require('electron');
// Record only synthetic smoke milestones; defer output until an existing terminal path.
const evidence = [];
const note = (stage, flags) => evidence.push({ stage, ...flags });
const report = () => {
  try {
    for (const event of evidence) writeSync(2, `[saved-login-smoke] ${JSON.stringify(event)}\n`);
  } catch { /* Diagnostics must not change the test result. */ }
};
if (!process.versions.electron) {
  const scratch = mkdtempSync(join(tmpdir(), 'coscribe-secret-'));
  note('temporary-profile-created', { completed: true });
  try {
    const result = require('node:child_process').spawnSync(electron,
      [...(process.platform === 'linux' ? ['--no-sandbox', '--disable-gpu'] : []), __filename],
      { stdio: 'inherit', timeout: 80000, env: { ...process.env, COSCRIBE_SECRET_DATA: scratch } });
    note('child-returned', { returned: true, exitSucceeded: result.status === 0, spawnError: !!result.error, signaled: !!result.signal });
    if (result.error) console.error(result.error.message);
    process.exitCode = result.status === 0 ? 0 : 1;
  } finally {
    let completed = false;
    try {
      rmSync(scratch, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
      completed = true;
    } finally {
      note('temporary-profile-cleanup', { completed });
      report();
    }
  }
} else {
  const { app, BrowserWindow, session } = electron;
  app.setPath('userData', process.env.COSCRIBE_SECRET_DATA);
  note('temporary-profile-configured', { configured: !!process.env.COSCRIBE_SECRET_DATA });
  const timeout = setTimeout(() => {
    note('child-exit', { success: false, timedOut: true });
    report();
    console.error('Saved login test timed out');
    app.exit(1);
  }, 70000);
  const PASSWORD = 'correct-horse-battery';
  const secret = { name: 'OA_LOGIN', value: PASSWORD, hosts: ['oa.example.com', '*.sso.example.com'] };
  const FORM = '<title>Sign in</title><input id="u" aria-label="User"><input id="p" type="password" aria-label="Password" oninput="document.title = \'typed\'">'
    + '<textarea id="t" aria-label="Notes"></textarea><button type="button" id="show">Show password</button><button type="button" id="go">Sign in</button>';
  app.whenReady().then(async () => {
    note('electron-ready', { ready: true });
    const tabs = session.fromPartition('persist:coscribe-browser');
    for (const scheme of ['https', 'http']) {
      tabs.protocol.handle(scheme, () => new Response(FORM, { headers: { 'content-type': 'text/html' } }));
    }
    note('fixture-registration-called', { completed: true });
    const panel = require('../dist/main/browserPanel');
    const { cdpFor } = require('../dist/main/browserCdp');
    const { typeSecret, hostAllowed } = require('../dist/main/browserAgentSecret');
    const window = new BrowserWindow({ show: false, width: 900, height: 700, webPreferences: { nodeIntegration: true, contextIsolation: false } });
    panel.registerBrowserPanelHandlers(window);
    const tab = panel.createTab(undefined, 'secret-test');
    panel.selectTab(tab.id);
    const wc = tab.view.webContents;
    window.contentView.addChildView(tab.view);
    tab.view.setBounds({ x: 0, y: 0, width: 800, height: 600 });
    window.show();
    const cdp = cdpFor(wc);
    const input = { async pressKey() {}, async settle() {} };
    const refOf = async (label) => {
      await cdp.drive('t1', undefined, false, { width: 800, height: 600 });
      const { lines } = await cdp.agent(cdp.main, 'snapshot');
      const line = lines.find(l => l.includes(`"${label}"`));
      note('expected-snapshot', { returned: true, expectedPresent: !!line, assertionAboutToRun: true });
      assert.ok(line, `${label} in the snapshot: ${lines.join('\n')}`);
      note('snapshot-assertion-passed', { passed: true });
      return /\[ref=(e\d+)\]/.exec(line)[1];
    };
    const value = id => wc.executeJavaScript(`document.getElementById(${JSON.stringify(id)}).value`);
    const refused = async (url, label, words) => {
      await wc.loadURL(url);
      note('refusal-fixture-navigation', { fulfilled: true });
      const error = await typeSecret(input, wc, cdp, { ref: await refOf(label), secret }).then(() => null, e => e);
      assert.ok(error, `${url} ${label} must be refused`);
      assert.match(error.message, words);
      assert.ok(error.message.includes('OA_LOGIN') && !error.message.includes(PASSWORD));
    };

    assert.ok(hostAllowed('*.sso.example.com', 'id.sso.example.com'));
    assert.ok(!hostAllowed('*.sso.example.com', 'sso.example.com'));
    assert.ok(!hostAllowed('oa.example.com', 'oa.example.com.evil.test'));

    await wc.loadURL('https://oa.example.com/login');
    note('initial-fixture-navigation', { fulfilled: true });
    const result = await typeSecret(input, wc, cdp, { ref: await refOf('Password'), secret });
    assert.ok(!JSON.stringify(result).includes(PASSWORD), 'the result never holds the value');
    assert.equal(await value('p'), PASSWORD);
    assert.equal(wc.getTitle(), 'typed', "the page's own input handler sees the typing");

    await refused('https://evil.example.net/login', 'Password', /may only be typed on/);
    assert.equal(await value('p'), '');
    await refused('http://oa.example.com/login', 'Password', /only over https/);
    await refused('https://oa.example.com/login', 'Notes', /isn't a one-line/);
    assert.equal(await value('t'), '');

    const offers = [];
    window.webContents.send = (channel, offer) => { if (channel === 'browser-panel:offer-login') offers.push(offer); };
    // A key or click sent here sometimes doesn't arrive in the headless window: each is sent
    // again until the page has one.
    const until = async (seen, send, what) => {
      for (let tries = 0; tries < 20 && !(await wc.executeJavaScript(seen)); tries++) {
        await send();
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      assert.ok(await wc.executeJavaScript(seen), what);
    };
    const press = () => until('window.entered === true', async () => {
      for (const type of ['rawKeyDown', 'char', 'keyUp']) {
        await wc.debugger.sendCommand('Input.dispatchKeyEvent', { type, key: 'Enter', code: 'Enter', text: '\r', windowsVirtualKeyCode: 13 });
      }
    }, 'Enter reached the page');
    const click = async (id) => {
      const [x, y] = await wc.executeJavaScript(`(() => { const r = document.getElementById('${id}').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()`);
      await until('window.clicked === true', async () => {
        for (const type of ['mousePressed', 'mouseReleased']) {
          await wc.debugger.sendCommand('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
        }
      }, `the click on ${id} reached the page`);
    };
    const signInByHand = async (url, send = press) => {
      await wc.loadURL(url);
      // xvfb has no window manager to focus the window, and an unfocused page takes no keys.
      await wc.debugger.sendCommand('Emulation.setFocusEmulationEnabled', { enabled: true });
      for (const [id, text] of [['u', 'collins'], ['p', 'by-hand-pass-1']]) {
        await wc.executeJavaScript(`document.getElementById('${id}').focus()`);
        await wc.insertText(text);
      }
      await wc.executeJavaScript(`addEventListener('keydown', e => { if (e.isTrusted && e.key === 'Enter') window.entered = true; });
        addEventListener('click', e => { if (e.isTrusted) window.clicked = true; })`);
      await send();
      await new Promise(resolve => setTimeout(resolve, 200));
    };
    // A hidden tab takes no input: the panel shows this one, as the app's page would ask.
    await window.webContents.loadURL('about:blank');
    await window.webContents.executeJavaScript(`(async () => { const { ipcRenderer } = require('electron');
      await ipcRenderer.invoke('browser-panel:view-group', 'secret-test');
      await ipcRenderer.invoke('browser-panel:open', { x: 0, y: 0, width: 800, height: 600 }); })()`);
    await signInByHand('https://oa.example.com/login');
    assert.equal(offers.length, 0, 'no offer while the AI drives the tab');
    panel.releaseTabs('secret-test');
    await signInByHand('http://oa.example.com/login');
    assert.equal(offers.length, 0, 'no offer over http');
    await signInByHand('https://id.sso.example.com/login');
    assert.deepEqual(offers, [{ threadId: 'secret-test', host: 'id.sso.example.com', username: 'collins', password: 'by-hand-pass-1' }]);
    await signInByHand('https://oa.example.com/login', () => click('show'));
    assert.equal(offers.length, 1, 'Show password is not a sign-in');
    await signInByHand('https://oa.example.com/login', () => click('go'));
    assert.equal(offers.length, 2, 'a Sign in button is');
    assert.equal(offers[1].host, 'oa.example.com');

    panel.destroyBrowserPanel();
    note('native-panel-cleanup', { completed: true });
    clearTimeout(timeout);
    note('child-exit', { success: true, timedOut: false });
    report();
    app.exit(0);
  }).catch(error => {
    note('child-exit', { success: false, timedOut: false });
    report();
    console.error(error);
    app.exit(1);
  });
}
