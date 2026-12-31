// Real WebContents popups must run without Playwright's automatic debugger attachment.
const assert = require('node:assert/strict');
const { mkdtempSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const electron = require('electron');

async function checkPanelZoom(panel, window, view, invoke) {
  const host = window.webContents;
  const page = view.webContents;
  const rect = { x: 12, y: 42, width: 302, height: 152 };
  host.setZoomFactor(1.2);
  await invoke(panel.BROWSER_PANEL_OPEN_CHANNEL, rect);
  const enlarged = { x: 14, y: 50, width: 363, height: 183 };
  assert.deepEqual(view.getBounds(), enlarged, 'round the two edges, not the width and height');
  assert.deepEqual(panel.hiddenTabSize(), { width: 363, height: 183 });

  const popup = electron.Menu.prototype.popup;
  let anchor;
  try {
    electron.Menu.prototype.popup = ({ x, y }) => { anchor = { x, y }; };
    await host.executeJavaScript("require('electron').ipcRenderer.send('browser-panel:show-menu', { x: 70.4, y: 49.5 })");
    await invoke(panel.BROWSER_PANEL_REPOSITION_CHANNEL, rect);
    assert.deepEqual(anchor, { x: 84, y: 59 }, 'menu coordinates use the same host zoom as the panel');
  } finally {
    electron.Menu.prototype.popup = popup;
  }

  // A hidden test window has no keyboard focus. Deliver the input at the
  // same WebContents boundary as Electron, including its menu cancellation.
  const controlKey = key => {
    let prevented = false;
    page.emit('before-input-event', { preventDefault() { prevented = true; } }, { type: 'keyDown', key, control: true });
    return prevented;
  };
  assert.ok(!controlKey('a'));
  for (const key of ['=', '+', '-', '0']) assert.ok(controlKey(key), `Ctrl+${key} must not reach the app menu`);
  assert.equal(page.getZoomFactor(), 1);
  controlKey('=');
  assert.ok(page.getZoomFactor() > 1);
  assert.deepEqual(view.getBounds(), enlarged, 'page zoom leaves the host viewport unchanged');

  host.setZoomFactor(0.8);
  panel.refreshBrowserPanelBounds();
  assert.deepEqual(view.getBounds(), { x: 10, y: 34, width: 241, height: 121 }, 'host zoom alone can change the bounds');
  assert.ok(page.getZoomFactor() > 1, 'host zoom preserves the page zoom');
  controlKey('0');
  await invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, true);
  const hidden = view.getBounds();
  assert.ok(hidden.x < 0);
  host.setZoomFactor(1);
  panel.refreshBrowserPanelBounds();
  assert.deepEqual(view.getBounds(), hidden, 'keep the background viewport stable while covered');
  await invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, false);
  assert.deepEqual(view.getBounds(), rect, 'restore from CSS coordinates without accumulating rounding');
}

if (!process.versions.electron) {
  const scratch = mkdtempSync(join(tmpdir(), 'coscribe-native-'));
  try {
    const result = require('node:child_process').spawnSync(electron,
      [...(process.platform === 'linux' ? ['--no-sandbox', '--disable-gpu'] : []), '--host-resolver-rules=MAP *.test 127.0.0.1', __filename],
      { stdio: 'inherit', timeout: 140000, env: { ...process.env, COSCRIBE_NATIVE_DATA: scratch } });
    if (result.error) console.error(result.error.message);
    process.exitCode = result.status === 0 ? 0 : 1;
  } finally { rmSync(scratch, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); }
} else {
  const { app, BrowserWindow } = electron;
  app.setPath('userData', process.env.COSCRIBE_NATIVE_DATA);
  const timeout = setTimeout(() => { console.error('Native popup test timed out'); app.exit(1); }, 130000);
  app.whenReady().then(async () => {
    const panel = require('../dist/main/browserPanel');
    const { cdpFor } = require('../dist/main/browserCdp');
    const window = new BrowserWindow({ show: false, webPreferences: { nodeIntegration: true, contextIsolation: false } });
    panel.registerBrowserPanelHandlers(window);
    await window.loadURL('data:text/html,<title>Host</title>');
    const invoke = (channel, ...args) => window.webContents.executeJavaScript(`require('electron').ipcRenderer.invoke(${JSON.stringify(channel)}, ...${JSON.stringify(args)})`);
    const group = 'browser-smoke';
    const source = panel.createTab(undefined, group);
    panel.selectTab(source.id);
    await source.view.webContents.loadURL('data:text/html,<title>Source</title><p>Source page</p>');
    cdpFor(source.view.webContents).driving = true;
    const handle = await source.view.webContents.executeJavaScript(
      "(() => { const p = window.open('about:blank'); if (p) p.document.body.textContent = 'Popup form'; return Boolean(p); })()", true);
    assert.ok(handle, 'window.open must retain its WindowProxy');
    const popup = panel.allTabs(group).find(t => t.id !== source.id);
    assert.ok(popup && !popup.blank && popup.openerId === source.id, 'popup must retain its source');
    const preferences = popup.view.webContents.getLastWebPreferences();
    assert.equal(preferences.nodeIntegration, false);
    assert.equal(preferences.contextIsolation, true);
    assert.equal(preferences.sandbox, true);
    assert.equal(popup.view.webContents.getBackgroundThrottling(), false);
    const zoom = popup.view.webContents.getZoomFactor();
    await popup.view.webContents.executeJavaScript("window.dispatchEvent(new WheelEvent('wheel', { ctrlKey: true, deltaY: -100 }))");
    for (let n = 0; n < 250 && popup.view.webContents.getZoomFactor() === zoom; n++) {
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.ok(popup.view.webContents.getZoomFactor() > zoom, 'popup must retain the panel preload zoom handler');
    assert.equal(await popup.view.webContents.executeJavaScript('document.body.textContent'), 'Popup form');
    assert.equal(panel.activeTab(group).id, source.id, 'popup must not steal the AI page');
    const neighbour = panel.createTab(undefined, group);
    await neighbour.view.webContents.loadURL('about:blank');
    panel.selectTab(popup.id);
    panel.closeTab(popup.id);
    assert.equal(panel.activeTab(group).id, source.id, 'closing must restore the source, not a neighbour');
    panel.closeTab(neighbour.id);
    // Electron has already cleared view.webContents when a page that closed itself reports it.
    const uncaught = [];
    const onUncaught = error => uncaught.push(error);
    process.on('uncaughtException', onUncaught);
    await source.view.webContents.executeJavaScript("void window.open('about:blank')", true);
    const selfClosing = panel.allTabs(group).find(t => t.openerId === source.id);
    assert.ok(selfClosing, 'the second popup must open as a tab');
    void selfClosing.view.webContents.executeJavaScript('window.close()').catch(() => undefined);
    for (let n = 0; n < 250 && !uncaught.length && panel.allTabs(group).includes(selfClosing); n++) {
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    process.off('uncaughtException', onUncaught);
    assert.deepEqual(uncaught.map(String), [], 'a page closing itself must not throw in the main process');
    assert.ok(!panel.allTabs(group).includes(selfClosing), 'a page that closed itself leaves no tab');
    assert.equal(panel.activeTab(group).id, source.id);
    panel.viewGroup(group);
    await checkPanelZoom(panel, window, source.view, invoke);
    const rect = { x: 10, y: 50, width: 700, height: 400 };
    await invoke(panel.BROWSER_PANEL_OPEN_CHANNEL, rect);
    const spare = panel.createTab(undefined, group);
    await invoke('browser-panel:tab-action', spare.id, 'moveLeft');
    assert.equal(panel.allTabs(group)[0], spare);
    assert.equal(panel.activeTab(group), source, 'reordering must not select another native page');
    await invoke('browser-panel:tab-action', source.id, 'closeOthers');
    assert.deepEqual(panel.allTabs(group).map(tab => tab.id), [source.id]);
    let boundsCalls = 0;
    const originalBounds = source.view.setBounds.bind(source.view);
    source.view.setBounds = next => { boundsCalls++; originalBounds(next); };
    await invoke(panel.BROWSER_PANEL_REPOSITION_CHANNEL, rect);
    assert.equal(boundsCalls, 0, 'identical rectangles cannot trigger another native layout');
    await invoke(panel.BROWSER_PANEL_REPOSITION_CHANNEL, { ...rect, width: 710 });
    assert.equal(boundsCalls, 2, 'changed bounds retain the Electron double-set workaround');
    await invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, true);
    await source.view.webContents.loadURL('data:text/html,<p>Navigation behind settings</p>');
    assert.ok(source.view.getBounds().x < 0, 'navigation must keep the native page behind the foreground overlay');
    await invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, false);
    assert.equal(source.view.getBounds().x, rect.x);
    const background = panel.createTab(undefined, group);
    await background.view.webContents.loadURL('data:text/html,<input id="field">');
    assert.ok(window.contentView.children.includes(background.view), 'independent pages need an attached native viewport');
    assert.ok(background.view.getBounds().x < 0);
    const cdp = cdpFor(background.view.webContents);
    await cdp.drive(group, undefined, true, { width: 710, height: 400 });
    await background.view.webContents.executeJavaScript('document.querySelector("input").focus()');
    await cdp.input('Input.insertText', { text: 'Background form input' });
    assert.equal(await background.view.webContents.executeJavaScript('document.querySelector("input").value'), 'Background form input');
    let metrics = 0;
    const send = background.view.webContents.debugger.sendCommand.bind(background.view.webContents.debugger);
    background.view.webContents.debugger.sendCommand = (method, ...args) => {
      if (method.startsWith('Emulation.')) metrics++;
      return send(method, ...args);
    };
    await Promise.all([cdp.fit(true, { width: 710, height: 400 }), cdp.fit(true, { width: 710, height: 400 })]);
    assert.equal(metrics, 0, 'unchanged viewport metrics must not be resent');
    assert.equal(panel.activeTab(group).id, source.id);
    let stream;
    const results = new Map();
    global.fetch = async (url, options) => {
      if (url.endsWith('/result')) {
        const reply = JSON.parse(options.body);
        if (reply.asking) return { ok: true };
        results.get(reply.id)(reply); results.delete(reply.id);
        return { ok: true };
      }
      return { ok: true, body: new ReadableStream({ start(controller) { stream = controller; } }) };
    };
    require('../dist/main/browserAgent').startBrowserAgent(1, 'native-test', () => window);
    await new Promise(resolve => setImmediate(resolve));
    let requestId = 0;
    const command = (action, args, thread = group, browser_viewport) => new Promise(resolve => {
      const id = `native-${++requestId}`;
      results.set(id, resolve);
      stream.enqueue(Buffer.from(`data: ${JSON.stringify({ id, thread_id: thread, action, args, browser_viewport })}\n\n`));
    });
    await require('./browser-office-form.cjs')(background, command);
    const fields = ['Company Code', 'Posting From', 'Posting To', 'Fiscal Year', 'Business Area', 'Document Type'];
    const values = ['1000', '2026-11-01', '2026-11-17', '2026', 'HQ', 'SA'];
    await background.view.webContents.loadURL('data:text/html,' + encodeURIComponent(
      fields.map((label, n) => `<label>${label}<input id="field${n}"></label>`).join('') +
      '<script>window.accepted={};window.inputTurns=[];window.turn=0;setInterval(()=>window.turn++,0);document.addEventListener("input",e=>{if(e.isTrusted){window.accepted[e.target.id]=e.target.value;window.inputTurns.push(window.turn)}})</script>'));
    let settles = 0;
    const idle = cdp.idle.bind(cdp);
    cdp.idle = async (...args) => { settles++; return idle(...args); };
    const filled = await command('fill_form', { tab_id: background.id, mode: 'type',
      fields: fields.map((label, n) => ({ ref: `textbox "${label}"`, text: values[n] })) });
    cdp.idle = idle;
    assert.equal(filled.ok, true, filled.error);
    assert.deepEqual(await background.view.webContents.executeJavaScript('Object.values(window.accepted)'), values,
      'one batch must update all six fields through the page input handlers');
    assert.equal(settles, fields.length, 'text fields must settle once, not twice per field');
    await background.view.webContents.executeJavaScript('window.accepted={};window.inputTurns=[]');
    settles = 0;
    cdp.idle = async (...args) => { settles++; return idle(...args); };
    const batch = await command('fill_form', { tab_id: background.id,
      fields: fields.map((label, n) => ({ ref: `textbox "${label}"`, text: values[n] })) });
    cdp.idle = idle;
    assert.equal(batch.ok, true, batch.error);
    assert.equal(batch.result.mode, 'batch');
    assert.equal(settles, 1, 'batch editing settles once for the entire form');
    assert.deepEqual(await background.view.webContents.executeJavaScript('Object.values(window.accepted)'), values,
      'batch editing repairs application state even when the DOM already displays the values');
    const turns = await background.view.webContents.executeJavaScript('window.inputTurns');
    assert.equal(turns.length, fields.length);
    assert.equal(new Set(turns).size, 1, 'all six trusted input events must happen in the same page turn');
    await background.view.webContents.loadURL('data:text/html,' + encodeURIComponent(
      '<label>Notes<textarea id="notes" aria-label="Notes">old</textarea></label><label>Amount<input id="amount" aria-label="Amount" type="number" value="12"></label>' +
      '<div contenteditable="true" role="textbox" aria-label="Message" id="message">old</div>' +
      '<label>Locked<input id="locked" readonly value="keep"></label>'));
    const editables = await command('fill_form', { tab_id: background.id, fields: [
      { ref: 'textbox "Notes"', text: '第一行\nsecond line' }, { ref: 'spinbutton "Amount"', text: '42' },
      { ref: 'textbox "Message"', text: 'new message' }] });
    assert.equal(editables.ok, true, editables.error);
    assert.deepEqual(await background.view.webContents.executeJavaScript('[notes.value,amount.value,message.textContent]'),
      ['第一行\nsecond line', '42', 'new message']);
    const refused = await command('fill_form', { tab_id: background.id, fields: [
      { ref: 'textbox "Notes"', text: 'must not change' }, { ref: 'textbox "Locked"', text: 'cannot' }] });
    assert.equal(refused.ok, false);
    assert.match(refused.error, /read-only/);
    assert.equal(await background.view.webContents.executeJavaScript('notes.value'), '第一行\nsecond line',
      'preflight must reject an unsupported target before editing any field');

    const cleared = await command('fill_form', { tab_id: background.id, fields: [
      { ref: 'textbox "Notes"', text: '' }, { ref: 'spinbutton "Amount"', text: '0' },
      { ref: 'textbox "Message"', text: '<b>plain text</b>' }] });
    assert.equal(cleared.ok, true, cleared.error);
    assert.deepEqual(await background.view.webContents.executeJavaScript('[notes.value,amount.value,message.textContent,!!message.querySelector("b")]'),
      ['', '0', '<b>plain text</b>', false], 'batch editing clears and inserts text without interpreting HTML');
    await background.view.webContents.loadURL('data:text/html,' + encodeURIComponent(
      '<label>First<input id="first" oninput="document.getElementById(\'second\').remove()"></label>' +
      '<label>Second<input id="second"></label>'));
    const replaced = await command('fill_form', { tab_id: background.id, fields: [
      { ref: 'textbox "First"', text: 'kept' }, { ref: 'textbox "Second"', text: 'later' }] });
    assert.equal(replaced.ok, false);
    assert.match(replaced.error, /Batch stopped after 1\/2/);
    assert.equal(await background.view.webContents.executeJavaScript('first.value'), 'kept');
    await background.view.webContents.loadURL('data:text/html,' + encodeURIComponent(
      '<label>Plant<select id="plant" aria-label="Plant"><option>Berlin</option><option value="HH">Hamburg</option></select></label>' +
      '<label><input type="checkbox" id="urgent">Urgent</label><label><input type="radio" name="m" id="air">Air</label>' +
      '<label>Due<input type="date" id="due"></label><label>Code<input id="code" oninput="this.value=this.value.toUpperCase()"></label>' +
      '<button onclick="setTimeout(()=>document.body.append(\'Posted\'),300)">Post</button>'));
    const kinds = await command('fill_form', { tab_id: background.id, timeout: 5, fields: [
      { ref: 'combobox "Plant"', text: 'hamburg' }, { ref: 'checkbox "Urgent"', text: 'checked' },
      { ref: 'radio "Air"', text: 'yes' }, { ref: 'textbox "Due"', text: '2026-12-01' }, { ref: 'textbox "Code"', text: 'ab1' }] });
    assert.equal(kinds.ok, true, kinds.error);
    assert.deepEqual(await background.view.webContents.executeJavaScript('[plant.value,urgent.checked,air.checked,due.value,code.value]'),
      ['HH', true, true, '2026-12-01', 'AB1'], 'every field kind fills in one call');
    assert.deepEqual(kinds.result.filled.filter(f => f.changed).map(f => f.value), ['AB1'], 'the read-back names what the page changed');
    const unclear = await command('fill_form', { tab_id: background.id, fields: [{ ref: 'checkbox "Urgent"', text: 'maybe' }] });
    assert.match(unclear.error, /checked" or "unchecked/);
    const ran = await command('steps', { tab_id: background.id, steps: [
      { fill: [{ ref: 'checkbox "Urgent"', text: 'unchecked' }] }, { click: 'button "Post"' }, { wait_for: 'Posted' }] });
    assert.equal(ran.ok, true, ran.error);
    assert.equal(await background.view.webContents.executeJavaScript('urgent.checked'), false);
    const stopped = await command('steps', { tab_id: background.id, timeout: 1, steps: [{ click: 'button "Post"' }, { click: 'button "Missing"' }] });
    assert.match(stopped.error, /Step 2 of 2 \(click\) failed: .* Done before it: click button "Post"/);
    const either = await command('wait_for', { tab_id: background.id, any_of: ['Rejected', 'Posted'], timeout: 2 });
    assert.equal(either.result.found_text, 'Posted');
    await invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, true);
    const duringOverlay = await command('evaluate', { tab_id: source.id, expression: 'document.title' });
    assert.equal(duringOverlay.ok, true, duringOverlay.error);
    assert.ok(source.view.getBounds().x < 0, 'automation must not unhide the native view over settings');
    await invoke(panel.BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, false);
    assert.equal(panel.activeTab(group).id, source.id);
    await invoke('browser-panel:take-over', background.id, true);
    const denied = await command('evaluate', { tab_id: background.id, expression: 'document.title' });
    assert.equal(denied.ok, false);
    assert.match(denied.error, /taken over/);
    await invoke('browser-panel:take-over', background.id, false);
    assert.equal((await command('evaluate', { tab_id: background.id, expression: 'document.title' })).ok, true);
    const dropped = join(process.env.COSCRIBE_NATIVE_DATA, 'invoice.pdf');
    require('node:fs').writeFileSync(dropped, 'pdf');
    await background.view.webContents.loadURL('data:text/html,' + encodeURIComponent(
      '<button id="item" draggable="true" ondragstart="event.dataTransfer.setData(\'text/plain\',\'row-7\')">Item</button>' +
      '<div role="button" aria-label="Zone" style="width:200px;height:60px" ondragover="event.preventDefault()" ondrop="event.preventDefault();window.dropped=event.dataTransfer.getData(\'text/plain\')">Zone</div>' +
      '<div role="button" aria-label="Files" style="width:200px;height:60px" ondragover="event.preventDefault()" ondrop="event.preventDefault();window.files=[...event.dataTransfer.files].map(f=>f.name)">Files</div>' +
      '<input type="range" aria-label="Level" id="level" min="0" max="100" value="0" style="width:200px">' +
      '<div role="note" aria-label="Note"><b>Bold</b> words</div>' +
      '<div contenteditable="true" role="textbox" aria-label="Editor" id="editor"></div><input aria-label="Plain" id="plain">'));
    const html5 = await command('drag', { tab_id: background.id, ref: 'button "Item"', target: 'button "Zone"' });
    assert.equal(html5.ok, true, html5.error);
    assert.equal(html5.result.how, 'html5');
    assert.equal(await background.view.webContents.executeJavaScript('window.dropped'), 'row-7', 'an HTML5 drag carries its data to the drop target');
    const slid = await command('drag', { tab_id: background.id, ref: 'slider "Level"', by_x: 80 });
    assert.equal(slid.ok, true, slid.error);
    assert.ok(Number(await background.view.webContents.executeJavaScript('level.value')) > 20, 'a mouse drag moves a slider');
    const filesDropped = await command('upload', { tab_id: background.id, ref: 'button "Files"', paths: [dropped], drop: true });
    assert.equal(filesDropped.ok, true, filesDropped.error);
    assert.deepEqual(await background.view.webContents.executeJavaScript('window.files'), ['invoice.pdf']);
    assert.equal((await command('paste', { tab_id: background.id, ref: 'textbox "Plain"' })).ok, false, 'nothing to paste before a copy');
    await background.view.webContents.executeJavaScript('getSelection().selectAllChildren(document.querySelector("[role=note]"))');
    const copied = await command('copy', { tab_id: background.id });
    assert.equal(copied.result.preview, 'Bold words');
    const rich = await command('paste', { tab_id: background.id, ref: 'textbox "Editor"' });
    assert.equal(rich.result.formatted, true, rich.error);
    assert.match(await background.view.webContents.executeJavaScript('editor.innerHTML'), /<b>Bold<\/b>/, 'a rich editor keeps the formatting');
    await command('paste', { tab_id: background.id, ref: 'textbox "Plain"' });
    assert.equal(await background.view.webContents.executeJavaScript('plain.value'), 'Bold words');
    assert.notEqual(require('electron').clipboard.readText(), 'Bold words', "the person's clipboard is left alone");
    await background.view.webContents.loadURL('data:text/html,' + encodeURIComponent(
      '<table><tr><td>Layout</td><td><table><thead><tr><th>Invoice No.</th><th colspan="2">Amount</th></tr></thead><tbody id="body"></tbody></table></td></tr></table>' +
      '<div id="pager"></div><div id="feed" style="height:80px;overflow:auto"><ul id="items"></ul></div>' +
      '<script>let page=0;function show(){page++;body.innerHTML=[1,2,3].map(n=>`<tr><td>INV-${page}${n}</td><td>${n}0</td><td>CNY</td></tr>`).join("");' +
      'pager.innerHTML=`<button ${page===3?"disabled":""} onclick="show()">Next</button>`}show();' +
      'let more=0;function grow(){for(let i=0;i<5;i++){const li=document.createElement("li");li.style.height="30px";li.textContent="Item "+(more++);items.append(li)}}grow();' +
      'feed.onscroll=()=>{if(more<15&&feed.scrollTop+feed.clientHeight>=feed.scrollHeight-5)grow()}</script>'));
    const nextRef = /button "Next" \[ref=(e\d+)\]/.exec((await command('snapshot', { tab_id: background.id })).result.text)[1];
    const paged = await command('save_table', { tab_id: background.id, table: 'Invoice No.', next_page: nextRef, max_pages: 10, timeout: 2 });
    assert.equal(paged.ok, true, paged.error);
    assert.deepEqual(paged.result.header, ['Invoice No.', 'Amount', 'Amount'], 'a header spanning two columns names both');
    assert.equal(paged.result.pages, 3, 'a Next button re-drawn on every page is found again');
    assert.deepEqual(paged.result.rows.map(r => r[0]), ['INV-11', 'INV-12', 'INV-13', 'INV-21', 'INV-22', 'INV-23', 'INV-31', 'INV-32', 'INV-33']);
    assert.deepEqual(paged.result.rows[0], ['INV-11', '10', 'CNY'], 'a cell spanning two columns fills both');
    assert.equal(paged.result.stopped, 'end');
    const scrolled = await command('save_table', { tab_id: background.id, table: 'Item 0', scroll: true, max_pages: 10, timeout: 1 });
    assert.equal(scrolled.ok, true, scrolled.error);
    assert.equal(scrolled.result.rows.length, 15, 'a list that loads more on scrolling is read to its end');
    const pdf = await command('save_pdf', { tab_id: background.id });
    assert.equal(Buffer.from(pdf.result.pdf, 'base64').subarray(0, 4).toString(), '%PDF');
    await background.view.webContents.loadURL('data:text/html,' + encodeURIComponent(
      '<meta charset="utf-8"><style>body{margin:0}</style><canvas id="chart" width="400" height="200" style="display:block"></canvas>' +
      '<dl><dt>Price</dt><dd>¥89</dd></dl><p><b>Status</b>: shipped</p>' +
      '<script>chart.onclick=e=>{window.hit=[e.offsetX,e.offsetY]}</script>'));
    const seen = await command('look', { tab_id: background.id });
    assert.equal(seen.ok, true, seen.error);
    assert.ok(seen.result.png.length > 100 && seen.result.width > 0);
    const clicked = await command('click_at', { tab_id: background.id, x: 120, y: 80 });
    assert.equal(clicked.ok, true, clicked.error);
    assert.deepEqual(await background.view.webContents.executeJavaScript('window.hit'), [120, 80], 'a click by position lands where the picture showed');
    assert.equal((await command('click_at', { tab_id: background.id, x: 5000, y: 5 })).ok, false, 'a point outside the page is refused');
    assert.equal((await command('read_text', { tab_id: background.id, near: 'Price', timeout: 1 })).result.text, 'Price\n¥89');
    assert.equal((await command('read_text', { tab_id: background.id, near: 'Status', timeout: 1 })).result.text, 'Status: shipped');
    assert.equal((await command('read_text', { tab_id: background.id, near: 'Missing', timeout: 1 })).ok, false);
    const login = require('node:http').createServer((req, res) => {
      res.setHeader('content-type', 'text/html');
      res.end(req.url === '/settings'
        ? '<title>Settings</title><h1>Change password</h1><input type="password" aria-label="New">'
        : '<title>Sign in</title><h1>Sign in</h1><input aria-label="User"><input type="password" aria-label="Password"><button>Sign in</button>');
    });
    await new Promise(resolve => login.listen(0, '127.0.0.1', resolve));
    const origin = `http://127.0.0.1:${login.address().port}`;
    await background.view.webContents.loadURL(`${origin}/login`);
    const signIn = await command('click', { tab_id: background.id, ref: 'button "Export"', timeout: 1, saved_workflow: true, allowed_sites: ['127.0.0.1'] });
    assert.equal(signIn.ok, false);
    assert.match(signIn.error, /^NEEDS_SIGN_IN:password:127\.0\.0\.1 /, 'a step that fails on a sign-in form asks for the person');
    await background.view.webContents.loadURL(`${origin}/settings`);
    const settings = await command('click', { tab_id: background.id, ref: 'button "Export"', timeout: 1, saved_workflow: true, allowed_sites: ['127.0.0.1'] });
    assert.doesNotMatch(settings.error, /NEEDS_SIGN_IN/, 'a password field on a settings page is no sign-in');
    login.close();
    // Layout width: a chat keeps the panel's, a run and a site switched to desktop get 1280.
    const pages = require('node:http').createServer((req, res) => {
      res.setHeader('content-type', 'text/html');
      res.end('<title>Wide</title><div style="overflow:clip;white-space:nowrap"><span style="display:inline-block;width:1050px"></span>' +
        '<button onclick="window.hit=1">Far</button></div>');
    });
    await new Promise(resolve => pages.listen(0, '127.0.0.1', resolve));
    const page = `http://127.0.0.1:${pages.address().port}/`;
    const chat = { tab_id: source.id, browser_sites: { '127.0.0.1': 'allow' } };
    const width = async (args = {}) => {
      const reply = await command('evaluate', { ...chat, expression: 'innerWidth', ...args });
      assert.equal(reply.ok, true, reply.error);
      return Number(reply.result.value);
    };
    assert.equal((await command('navigate', { ...chat, url: page })).ok, true);
    assert.equal(await width(), 710, 'a chat keeps the panel width');
    const far = await command('click', { ...chat, ref: 'button "Far"', timeout: 2 });
    assert.equal(far.ok, true, far.error);
    assert.equal(await source.view.webContents.executeJavaScript('window.hit'), 1, 'a button beyond the panel edge is still clicked');
    panel.releaseTabs(group);
    await new Promise(resolve => setTimeout(resolve, 100));
    assert.equal(await source.view.webContents.executeJavaScript('innerWidth'), 710, 'the end of a turn restores the panel width');
    assert.equal(await width({ saved_workflow: true, allowed_sites: ['127.0.0.1'] }), 1280, 'a saved workflow run gets the desktop layout');
    panel.releaseTabs(group);
    assert.equal((await command('navigate', { ...chat, url: page, desktop_layout: true })).ok, true);
    assert.equal(await width(), 1280, 'the AI can switch a site to the desktop layout');
    panel.releaseTabs(group);
    assert.equal(await width(), 1280, 'the switch is remembered for the site');
    await panel.switchDesktopLayout(page, false);
    assert.equal(await source.view.webContents.executeJavaScript('innerWidth'), 710, "the person's switch applies at once");
    await panel.switchDesktopLayout(page, true);
    assert.equal(await source.view.webContents.executeJavaScript('innerWidth'), 1280);
    assert.equal((await command('navigate', { ...chat, url: page, desktop_layout: false })).ok, true);
    assert.equal(await width(), 710);
    panel.releaseTabs(group);
    pages.close();
    panel.closeTab(background.id);
    const permissions = require('../dist/main/browserPermissions');
    permissions.registerBrowserPermissionHandlers(window);
    const prompts = [];
    let answer;
    const originalSend = window.webContents.send.bind(window.webContents);
    window.webContents.send = (channel, data) => {
      if (channel === permissions.BROWSER_PERMISSION_EVENT) {
        prompts.push(data);
        if (answer) void invoke('browser-panel:permission-answer', data.requestId, answer);
      }
      originalSend(channel, data);
    };
    const firstPermission = permissions.requestPermission('https://first.example', group, window);
    const secondPermission = permissions.requestPermission('https://second.example', group, window);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(prompts.length, 1, 'parallel operations cannot overwrite the foreground permission prompt');
    await invoke('browser-panel:permission-answer', prompts[0].requestId, 'once');
    await firstPermission;
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(prompts.length, 2);
    await invoke('browser-panel:permission-answer', prompts[1].requestId, 'once');
    await secondPermission;

    // Keep the chat and its page open across the change in Settings.
    const read = () => command('evaluate', { tab_id: source.id, expression: 'document.title' });
    answer = 'once';
    assert.equal((await read()).ok, true);
    assert.equal(prompts.length, 3);
    assert.equal(prompts.at(-1).host, '127.0.0.1');
    assert.equal((await read()).ok, true);
    assert.equal(prompts.length, 3);
    await invoke('browser-panel:revoke-chat-site-grant', group, '127.0.0.1');
    answer = 'deny';
    assert.match((await read()).error, /didn't allow/);
    assert.equal(prompts.length, 4);
    assert.equal((await command('evaluate', { ...chat, expression: 'document.title' })).ok, true);
    assert.equal(prompts.length, 4, 'an existing workspace allowance still applies');

    const grants = await invoke('browser-panel:chat-site-grants');
    assert.deepEqual(grants.map(g => g.host), ['first.example', 'second.example']);
    const showMessageBox = electron.dialog.showMessageBox;
    try {
      electron.dialog.showMessageBox = async () => ({ response: 0 });
      assert.equal(await invoke('browser-panel:clear-data'), true);
      assert.deepEqual(await invoke('browser-panel:chat-site-grants'), grants);
    } finally {
      electron.dialog.showMessageBox = showMessageBox;
    }
    window.webContents.send = originalSend;
    const release = (action = 'release_viewport') => {
      const control = { id: '', thread_id: group, action, args: { active: false } };
      stream.enqueue(Buffer.from('data: ' + JSON.stringify(control) + '\n\n'));
    };
    await require('./browser-viewport.cjs')({
      release,
      panel, invoke, command: (action, args, size) => command(action, args, group, size), window, source, group,
    });
    await require('./browser-site-levels.cjs')(window, permissions, command);
    panel.destroyBrowserPanel();
    await require('./interface-zoom.cjs')();
    clearTimeout(timeout);
    console.log('Native browser checks passed: popups, bounds, overlays, background input, form events, every field kind, page steps, waiting for one of several texts, drag and drop, file drop, the AI clipboard, tables across pages and scrolling, page PDF, sign-in handover, a picture and clicks by position, text by a label, layout width by context and site, takeover, permission queue and the sites a step may go to.');
    app.exit(0);
  }).catch(error => { console.error(error); app.exit(1); });
}
