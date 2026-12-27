const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { mkdtempSync, rmSync, writeFileSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { test } = require('node:test');
const { runComputerUse } = require('./computer-use.cjs');
const { verifyBrowser, labResources } = require('./computer-use/labs.cjs');
const { targetImageSize, imagePoint } = require('./computer-use/image.cjs');

function setup(t) {
  const stateDir = mkdtempSync(join(tmpdir(), 'coscribe-lab-'));
  t.after(() => rmSync(stateDir, { recursive: true, force: true }));
  const configure = raw => writeFileSync(join(stateDir, 'plugin-switches.json'), raw);
  const events = [];
  return { stateDir, configure, events, onStatus: state => events.push(state) };
}

function evidence(name, png) {
  if (process.env.COSCRIBE_LAB_EVIDENCE) {
    writeFileSync(join(process.env.COSCRIBE_LAB_EVIDENCE, name + '.png'), png);
  }
}

test('Computer Use is off by default, including malformed or unrelated switches', async t => {
  const options = setup(t);
  for (const raw of [null, '{', '{}', '{"browser":true}', '{"computer-use":"true"}', '{"computer-use":false}']) {
    if (raw) options.configure(raw);
    const result = await runComputerUse({ ...options, authorize: () => assert.fail('unexpected approval') });
    assert.deepEqual(result, { status: 'disabled' });
  }
  assert.deepEqual(options.events, Array(6).fill('disabled'));
});

test('each run asks again, denial and cancellation never start a browser', async t => {
  const options = setup(t);
  options.configure('{"computer-use":true}');
  const controller = new AbortController();
  for (const decision of [false, undefined, 'yes']) {
    const result = await runComputerUse({ ...options, authorize: () => decision });
    assert.equal(result.status, 'denied');
  }
  const result = await runComputerUse({ ...options, signal: controller.signal, authorize: () => {
    setImmediate(() => controller.abort());
    return new Promise(() => {});
  } });
  assert.equal(result.status, 'stopped');
  assert.deepEqual(options.events, ['requesting', 'denied', 'requesting', 'denied', 'requesting', 'denied', 'requesting', 'stopped']);
});

test('the CLI rejects piped consent and has no URL or command option', t => {
  const options = setup(t);
  options.configure('{"computer-use":true}');
  const run = (...args) => spawnSync(process.execPath, [
    join(__dirname, 'computer-use.cjs'), '--state-dir', options.stateDir, ...args,
  ], { input: 'YES\n', encoding: 'utf8', timeout: 3000 });
  assert.match(run().stdout, /denied/);
  for (const arg of ['--url', '--command', '--enabled']) {
    const result = run(arg, 'invalid');
    assert.equal(result.status, 1);
    assert.doesNotMatch(result.stdout, /starting/);
  }
});

test('each lab can read only its own fixed resources', () => {
  for (const name of ['../', 'https://example.com', 'file:///test', 'kanban/..', '__proto__']) {
    assert.throws(() => labResources(name), /Unknown synthetic lab/);
  }
  const { resources } = labResources('paint');
  assert.ok(resources.has('https://paint.invalid/index.html'));
  for (const url of ['file:///test', 'https://paint.invalid/other.js', 'https://booking.invalid/index.html']) {
    assert.equal(resources.has(url), false);
  }
});

test('pixel targets outside the image or from a stale screen cannot be acted on', () => {
  const view = { width: 1920, height: 1200, scrollY: 0, document: 1 };
  const observation = { width: 960, height: 600, view };
  assert.deepEqual(imagePoint(observation, view, 128, 64), { x: 256, y: 128 });
  for (const change of [{ width: 1680 }, { document: 2 }, { scrollY: 18 }]) {
    assert.throws(() => imagePoint(observation, { ...view, ...change }, 128, 64), /stale/);
  }
  for (const x of [-1, 960, NaN]) assert.throws(() => imagePoint(observation, view, x, 64), /outside/);
});

test('Quickstarts image budget preserves small images, caps tiles and transposes portrait', () => {
  assert.deepEqual(targetImageSize(800, 600), [800, 600]);
  assert.deepEqual(targetImageSize(8000, 1000), [1568, 196]);
  assert.deepEqual(targetImageSize(2000, 2000), [1092, 1092]);
  assert.deepEqual(targetImageSize(1200, 1920), targetImageSize(1920, 1200).reverse());
  assert.throws(() => targetImageSize(0, 1000));
});

test('Browser executes an HTML5 drag and batch form edits, verifies board and local confirmation', async () => {
  const result = await verifyBrowser(evidence);
  assert.deepEqual(result.boardObservation, targetImageSize(1920, 1200));
  assert.deepEqual(result.board, {
    backlog: ['launch_brief'], in_progress: ['analytics_spec', 'workspace_docs'],
    done: ['replay_audit', 'bug_triage', 'tooltips'],
  });
  assert.deepEqual(result.confirmation, {
    hotelId: 'luma_harbor', hotelName: 'Luma Harbor Hotel', guestName: 'Ada Lovelace',
    guestEmail: 'ada.lovelace@example.com', checkIn: '2027-04-18', checkOut: '2027-04-21',
    specialRequest: 'Late arrival after 9pm',
  });
  console.log(JSON.stringify(result));
});

test('stopping after a real stroke and revoking access both prevent saving', async t => {
  for (const status of ['stopped', 'revoked']) {
    const options = setup(t);
    const controller = new AbortController();
    options.configure('{"computer-use":true}');
    const result = await runComputerUse({ ...options, authorize: () => true, signal: controller.signal,
      onStatus(state) {
        options.onStatus(state);
        if (state === 'drawn') {
          if (status === 'stopped') controller.abort();
          else options.configure('{"computer-use":false}');
        }
      } });
    assert.equal(result.status, status);
    assert.deepEqual(options.events, ['requesting', 'starting', 'observing', 'drawing', 'drawn', status]);
    console.log(options.events.join(' -> '));
  }
});

test('a fresh isolated run starts empty and verifies a non-empty saved canvas after reload', async t => {
  const options = setup(t);
  options.configure('{"computer-use":true}');
  const result = await runComputerUse({ ...options, authorize: () => true, evidence });
  assert.equal(result.status, 'completed');
  assert.ok(result.paintedPixels > 0);
  assert.ok(result.width < 1920 && result.height < 1200);
  assert.deepEqual(options.events, ['requesting', 'starting', 'observing', 'drawing', 'drawn', 'saving', 'verifying', 'completed']);
  console.log(options.events.join(' -> '), JSON.stringify(result));
});
