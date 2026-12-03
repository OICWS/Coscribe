// A saved login's password (decision 0064) in a real tab: typed only into an input of an https
// frame on one of the login's hosts, and never in a result or an error.
const assert = require('node:assert/strict');
const { mkdtempSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const electron = require('electron');
if (!process.versions.electron) {
  const scratch = mkdtempSync(join(tmpdir(), 'coscribe-secret-'));
  try {
    const result = require('node:child_process').spawnSync(electron,
      [...(process.platform === 'linux' ? ['--no-sandbox', '--disable-gpu'] : []), __filename],
      { stdio: 'inherit', timeout: 80000, env: { ...process.env, COSCRIBE_SECRET_DATA: scratch } });
    if (result.error) console.error(result.error.message);
    process.exitCode = result.status === 0 ? 0 : 1;
  } finally { rmSync(scratch, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); }
} else {
  const { app, BrowserWindow, session } = electron;
  app.setPath('userData', process.env.COSCRIBE_SECRET_DATA);
  const timeout = setTimeout(() => { console.error('Saved login test timed out'); app.exit(1); }, 70000);
  const PASSWORD = 'correct-horse-battery';
  const secret = { name: 'OA_LOGIN', value: PASSWORD, hosts: ['oa.example.com', '*.sso.example.com'] };
  const FORM = '<title>Sign in</title><input id="u" aria-label="User"><input id="p" type="password" aria-label="Password">'
    + '<textarea id="t" aria-label="Notes"></textarea>';
  app.whenReady().then(async () => {
    const tabs = session.fromPartition('persist:coscribe-browser');
    for (const scheme of ['https', 'http']) {
      tabs.protocol.handle(scheme, () => new Response(FORM, { headers: { 'content-type': 'text/html' } }));
    }
    const panel = require('../dist/main/browserPanel');
    const { cdpFor } = require('../dist/main/browserCdp');
    const { typeSecret, hostAllowed } = require('../dist/main/browserAgentSecret');
    const window = new BrowserWindow({ show: false, width: 900, height: 700 });
    panel.registerBrowserPanelHandlers(window);
    const tab = panel.createTab(undefined, 'secret-test');
    panel.selectTab(tab.id);
    const wc = tab.view.webContents;
    window.contentView.addChildView(tab.view);
    tab.view.setBounds({ x: 0, y: 0, width: 800, height: 600 });
    window.show();
    const cdp = cdpFor(wc);
    const input = {
      // Focus as a click would; the protocol's mouse events need a painted window, which a
      // headless run may not have.
      async click(_wc, _c, point) {
        await wc.executeJavaScript(`document.elementFromPoint(${point.x}, ${point.y}).focus()`);
      },
      async pressKey() {},
      async settle() {},
    };
    const refOf = async (label) => {
      await cdp.drive('t1', undefined, false, { width: 800, height: 600 });
      const { lines } = await cdp.agent(cdp.main, 'snapshot');
      const line = lines.find(l => l.includes(`"${label}"`));
      assert.ok(line, `${label} in the snapshot: ${lines.join('\n')}`);
      return /\[ref=(e\d+)\]/.exec(line)[1];
    };
    const value = id => wc.executeJavaScript(`document.getElementById(${JSON.stringify(id)}).value`);
    const refused = async (url, label, words) => {
      await wc.loadURL(url);
      const error = await typeSecret(input, wc, cdp, { ref: await refOf(label), secret }).then(() => null, e => e);
      assert.ok(error, `${url} ${label} must be refused`);
      assert.match(error.message, words);
      assert.ok(error.message.includes('OA_LOGIN') && !error.message.includes(PASSWORD));
    };

    assert.ok(hostAllowed('*.sso.example.com', 'id.sso.example.com'));
    assert.ok(!hostAllowed('*.sso.example.com', 'sso.example.com'));
    assert.ok(!hostAllowed('oa.example.com', 'oa.example.com.evil.test'));

    await wc.loadURL('https://oa.example.com/login');
    const result = await typeSecret(input, wc, cdp, { ref: await refOf('Password'), secret });
    assert.ok(!JSON.stringify(result).includes(PASSWORD), 'the result never holds the value');
    assert.equal(await value('p'), PASSWORD);

    await refused('https://evil.example.net/login', 'Password', /may only be typed on/);
    assert.equal(await value('p'), '');
    await refused('http://oa.example.com/login', 'Password', /only over https/);
    await refused('https://oa.example.com/login', 'Notes', /isn't a one-line/);
    assert.equal(await value('t'), '');

    panel.closeTab(tab.id);
    clearTimeout(timeout);
    app.exit(0);
  }).catch(error => { console.error(error); app.exit(1); });
}
