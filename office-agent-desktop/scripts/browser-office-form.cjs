const assert = require('node:assert/strict');
const { createServer } = require('node:http');

const form = `<!doctype html><meta charset="utf-8">
<p>Keep ordinary adjacent text.</p>
<label>Project <input type="text"></label>
<label>Details <textarea></textarea></label>
<div contenteditable="true" role="textbox" aria-label="Summary"><b>existing summary</b></div>
<div contenteditable="true" aria-label="Comments"><b>existing comment</b></div>`;

module.exports = async function checkOfficeForm(tab, command) {
  const wc = tab.view.webContents;
  const server = createServer((req, res) => {
    res.setHeader('content-type', 'text/html');
    res.end(form);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    await wc.loadURL(`http://127.0.0.1:${server.address().port}/office-form.html`);
    const args = { tab_id: tab.id, browser_sites: { '127.0.0.1': 'allow' } };
    // Electron marks a driven tab with its own overlay. Compare only the page's markup.
    const state = () => wc.executeJavaScript(`(() => {
      const copy = document.body.cloneNode(true);
      copy.querySelector('#__coscribe_agent_overlay__')?.remove();
      return {
        html: copy.innerHTML,
        focus: document.activeElement.outerHTML,
        values: [...document.querySelectorAll('input, textarea, [contenteditable]')].map(
          el => el.isContentEditable ? el.innerText : el.value)
      };
    })()`);
    const read = async expected => {
      const before = await state();
      assert.deepEqual(before.values, expected, 'check the rendered fields independently of ReadPage');
      const reply = await command('snapshot', args);
      assert.equal(reply.ok, true, reply.error);
      assert.deepEqual(await state(), before, 'reading must preserve markup, values and focus');
      assert.match(reply.result.text, /Keep ordinary adjacent text\./);
      return reply.result.text;
    };
    const original = ['', '', 'existing summary', 'existing comment'];
    const values = ['Alpha plan', 'first line\nsecond line', 'Quarterly office note', 'Written office comment'];
    await wc.executeJavaScript('document.querySelector("input").focus()');
    const initial = await read(original);
    const labels = ['Project', 'Details', 'Summary', 'Comments'];
    const refs = labels.map(label => {
      const match = initial.match(new RegExp(`textbox "${label}" \\[ref=(e\\d+)\\]`));
      assert.ok(match, initial);
      return match[1];
    });
    const batch = await command('fill_form', { ...args, fields: refs.map((ref, i) => ({ ref, text: values[i] })) });
    assert.equal(batch.ok, true, batch.error);
    assert.deepEqual(batch.result.filled.map(field => field.value), values);
    await wc.executeJavaScript('document.querySelector("[contenteditable]").focus()');
    const filled = await read(values);
    const lines = text => text.split('\n').filter(line => line.startsWith('- textbox '));
    const expected = texts => labels.map((label, i) =>
      `- textbox "${label}" [ref=${refs[i]}]` + (texts[i] ? ` value="${texts[i].replaceAll('\n', ' ')}"` : ''));
    assert.deepEqual([lines(initial), lines(filled)], [expected(original), expected(values)]);

    await wc.executeJavaScript(`document.body.innerHTML =
      '<div contenteditable="true" aria-label="Long"><span hidden>hidden</span>' + 'x'.repeat(90) + '</div>' +
      '<div contenteditable="true" aria-label="Private" style="-webkit-text-security:disc">masked</div>' +
      '<div contenteditable="true" aria-label="Code" autocomplete="one-time-code">sensitive</div>' +
      '<div contenteditable="true" aria-hidden="true">excluded</div>'`);
    const bounded = await command('snapshot', args);
    assert.equal(bounded.ok, true, bounded.error);
    assert.ok(bounded.result.text.includes(`value="${'x'.repeat(79)}…"`), bounded.result.text);
    assert.doesNotMatch(bounded.result.text, /hidden|excluded|masked|sensitive/);
  } finally {
    server.close();
  }
};
