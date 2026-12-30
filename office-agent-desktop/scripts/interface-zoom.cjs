// Run in browser-native.cjs's disposable Electron profile, with the same
// sandboxed bridge used by the main window and detached panels.
const assert = require('node:assert/strict');
const { readFileSync, writeFileSync } = require('node:fs');
const { join } = require('node:path');
const { app, BrowserWindow, Menu } = require('electron');
const { registerWindowChromeHandlers, titleBarWindowOptions } = require('../dist/main/windowChrome');
const { interfaceZoomFactor } = require('../dist/main/interfaceZoom');

async function host() {
  const win = new BrowserWindow({
    show: false, ...titleBarWindowOptions(),
    webPreferences: { preload: join(__dirname, '../dist/preload/index.js'), sandbox: true, zoomFactor: interfaceZoomFactor() },
  });
  await win.loadURL('data:text/html,<title>Coscribe</title>');
  return win;
}

function request(win, value) {
  return win.webContents.executeJavaScript(`new Promise(resolve => {
    const stop = window.coscribeDesktop.onInterfaceZoom(state => { stop(); resolve(state); });
    window.coscribeDesktop.changeInterfaceZoom(${JSON.stringify(value)});
  })`);
}

module.exports = async function checkInterfaceZoom() {
  const file = join(app.getPath('userData'), 'interface-zoom.json');
  writeFileSync(file, '0.75');
  registerWindowChromeHandlers();
  const main = await host();
  const detached = await host();
  try {
    assert.deepEqual(await request(main, 'sync'), { percent: 75, notify: false });
    assert.deepEqual(await request(main, 100), { percent: 100, notify: true });
    assert.equal((await request(main, 'out')).percent, 91);
    assert.equal((await request(main, 'out')).percent, 83);
    assert.deepEqual(await request(detached, 'sync'), { percent: 83, notify: false });
    assert.equal((await request(detached, 'out')).percent, 76);
    assert.equal((await request(detached, 'in')).percent, 83);
    assert.equal(main.webContents.getZoomFactor(), detached.webContents.getZoomFactor());
    const view = Menu.getApplicationMenu().items.find(item => item.label === 'View');
    view.submenu.items.find(item => item.label === 'Actual Size').click({}, main);
    assert.equal(detached.webContents.getZoomFactor(), 1);
    await request(main, 50);
    assert.equal((await request(main, 'out')).percent, 50);
    await request(main, 200);
    assert.equal((await request(main, 'in')).percent, 200);
    await request(main, 125);
    for (let n = 0; n < 100 && readFileSync(file, 'utf8') !== '1.25'; n++) {
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.equal(readFileSync(file, 'utf8'), '1.25');
    console.log('Desktop zoom passed: restored preference, menu, steps, limits and shared windows.');
  } finally {
    detached.destroy();
    main.destroy();
  }
};
