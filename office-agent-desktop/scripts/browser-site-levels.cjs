// Where a step's page may go (decision 0104), on real pages of a local server: every *.test name
// resolves to it, and `sent` is what it was asked for. Run by browser-native.cjs.
const assert = require('node:assert/strict');

module.exports = async (window, permissions, command) => {
  const sent = [];
  // Where each page of the server leads, by its path; url() below adds them.
  const leads = new Map();
  const server = require('node:http').createServer((req, res) => {
    const host = req.headers.host.split(':')[0];
    if (req.url !== '/favicon.ico') sent.push(`${req.method} ${host}${req.url}`);
    const { kind, to, rest } = leads.get(req.url) ?? {};
    if (kind === 'to') { res.writeHead(303, { location: to }); return res.end(); }
    res.setHeader('content-type', 'text/html');
    const script = `<button onclick="fetch('/saved', { method: 'POST' }).then(() => { location.href = '${to}' })">Go on</button>`;
    res.end(`<title>${host}</title><p>words of ${host}</p>${{
      link: `<a href="${to}">Go on</a>`,
      tab: `<a href="${to}" target="_blank">Go on</a>`,
      form: `<form method="post" action="/to/${rest}"><button>Go on</button></form>`,
      // A form that a frame of the page takes, and one inside a frame.
      target: `<form method="post" action="/saved" target="inner" onsubmit="this.sent = true"><button>Go on</button></form>
        <iframe name="inner" onload="if (document.forms[0].sent) location.href = '${to}'"></iframe>`,
      frame: `<iframe src="/inside/${rest}"></iframe>`,
      inside: `<form method="post" action="/left/${rest}"><button>Go on</button></form>`,
      left: `<script>top.location.href = '${to}'</script>`,
      script,
      later: `<script>setTimeout(() => { location.href = '${to}' }, 1500)</script>`,
    }[kind] ?? ''}`);
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  const address = path => `http://${path.replace('/', `:${server.address().port}/`)}`;
  const url = path => {
    const [, kind, ...parts] = path.split('/');
    const rest = parts.join('/');
    if (rest) for (const each of [kind, 'to', 'inside', 'left']) leads.set(`/${each}/${rest}`, { kind: each, to: address(rest), rest });
    return address(path);
  };

  const prompts = [];
  let answer = 'deny';
  let thinks = 0;
  const send = window.webContents.send.bind(window.webContents);
  window.webContents.send = (channel, data) => {
    if (channel === permissions.BROWSER_PERMISSION_EVENT) {
      prompts.push(data.host);
      const reply = `require('electron').ipcRenderer.invoke('browser-panel:permission-answer', ${data.requestId}, '${answer}')`;
      setTimeout(() => void window.webContents.executeJavaScript(reply), thinks);
    }
    send(channel, data);
  };

  const levels = { 'good.test': 'allow', 'off.test': 'off', 'ask.good.test': 'ask' };
  const step = async (thread, action, args) => {
    sent.length = 0;
    prompts.length = 0;
    const reply = await command(action, { browser_sites: levels, timeout: 5, ...args }, thread);
    return { ...reply, text: JSON.stringify(reply.result ?? reply.error) };
  };
  const open = (thread, path, args) => step(thread, 'navigate', { url: url(path), ...args });
  const goOn = (thread, kind, args) => step(thread, 'click', { ref: `${kind} "Go on"`, ...args });
  const reached = host => sent.some(line => line.includes(` ${host}/`));
  const workflow = { saved_workflow: true, allowed_sites: ['good.test'] };

  try {
    // A redirect.
    let reply = await open('redirect', 'good.test/to/off.test/a');
    assert.match(reply.text, /off\.test isn't used in the browser/);
    assert.equal(reached('off.test'), false, 'a site kept out of the browser is not asked for');
    reply = await open('redirect', 'good.test/to/new.test/a');
    assert.deepEqual([reply.ok, prompts, reached('new.test')], [false, ['new.test'], false]);
    reply = await open('redirect', 'good.test/to/bad.test/a', { network_sites: ['good.test'] });
    assert.match(reply.text, /outside the domains/);
    assert.equal(reached('bad.test'), false);
    reply = await open('redirect', 'good.test/to/sub.good.test/a');
    assert.deepEqual([reply.ok, prompts, reached('sub.good.test')], [true, [], true]);
    reply = await open('redirect', 'good.test/to/ask.good.test/a');
    assert.deepEqual([reply.ok, prompts, reached('ask.good.test')], [false, ['ask.good.test'], false]);

    // The request waits for the answer, however long that takes, and goes on with a yes.
    answer = 'once';
    thinks = 9000;
    await open('yes', 'good.test/link/new.test/b');
    reply = await goOn('yes', 'link');
    assert.deepEqual([reply.ok, prompts, reached('new.test')], [true, ['new.test'], true], reply.text);
    thinks = 4000;
    await open('wait', 'good.test/later/new.test/b');
    reply = await step('wait', 'wait_for', { text: 'words of new.test', timeout: 3 });
    assert.deepEqual([reply.ok, prompts], [true, ['new.test']], reply.text);
    thinks = 0;
    reply = await step('yes', 'snapshot', {});
    assert.match(reply.text, /words of new\.test/);
    assert.deepEqual(prompts, [], 'one yes is enough for the chat');
    // Always allow is saved in the workspace; this step still has the levels it was sent with.
    answer = 'workspace';
    reply = await open('always', 'other.test/to/more.test/c');
    assert.deepEqual([reply.ok, prompts], [true, ['other.test', 'more.test']], reply.text);
    answer = 'deny';

    // A clicked link, in the page and in a new tab, and a script.
    for (const [kind, what] of [['link', 'link'], ['tab', 'link'], ['script', 'button']]) {
      await open(kind, `good.test/${kind}/off.test/d`);
      reply = await goOn(kind, what);
      assert.match(reply.text, /off\.test isn't used in the browser/, kind);
      assert.equal(reached('off.test'), false, kind);
    }
    reply = await step('link', 'snapshot', {});
    assert.match(reply.text, /words of good\.test/, 'the page stays where it was');

    // Several actions in one step.
    await open('batch', 'good.test/link/off.test/e');
    reply = await step('batch', 'steps', { steps: [{ click: 'link "Go on"' }, { wait_for: 'words of off.test' }] });
    assert.match(reply.text, /off\.test isn't used in the browser/);
    assert.doesNotMatch(reply.text, /wait_for/);
    assert.equal(reached('off.test'), false);

    // A saved workflow asks for a site its steps don't name, unless the step would be done twice.
    reply = await open('flow', 'good.test/to/new.test/f', workflow);
    assert.equal(reply.error, 'NEEDS_SITE_PERMISSION:new.test');
    assert.deepEqual([prompts, reached('new.test')], [[], false]);
    await open('flow', 'good.test/link/new.test/f', workflow);
    assert.equal((await goOn('flow', 'link', workflow)).error, 'NEEDS_SITE_PERMISSION:new.test');
    for (const kind of ['form', 'script', 'target', 'frame']) {
      await open('flow', `good.test/${kind}/new.test/f`, workflow);
      reply = await goOn('flow', 'button', workflow);
      assert.equal(reply.error, 'STOPPED_AT_SITE:new.test', kind);
      assert.deepEqual([sent.filter(line => line.startsWith('POST')).length, reached('new.test')], [1, false], kind);
      await open('flow', `good.test/${kind}/off.test/f`, workflow);
      assert.match((await goOn('flow', 'button', workflow)).error, /^STOPPED_AT_SITE:off\.test off\.test isn't used/, kind);
    }
  } finally {
    window.webContents.send = send;
    server.closeAllConnections();
    server.close();
  }
};
