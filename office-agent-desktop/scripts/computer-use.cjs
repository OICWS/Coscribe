// Only this developer entry point can request a local rehearsal. It is not bundled with Coscribe.
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { createInterface } = require('node:readline/promises');
const { parseArgs } = require('node:util');
const { drawAndSave } = require('./computer-use/labs.cjs');

function enabled(stateDir) {
  try {
    return JSON.parse(readFileSync(join(stateDir, 'plugin-switches.json'), 'utf8'))?.['computer-use'] === true;
  } catch {
    return false;
  }
}

async function runComputerUse({ stateDir, authorize, signal = new AbortController().signal,
  onStatus = () => {}, evidence }) {
  const finish = (status, data) => {
    onStatus(status);
    return { status, ...data };
  };
  if (!enabled(stateDir)) return finish('disabled');
  function check() {
    signal.throwIfAborted();
    if (!enabled(stateDir)) throw new Error('Computer Use was switched off.');
  }
  function step(name) {
    check();
    onStatus(name);
    check();
  }
  try {
    step('requesting');
    let cancel;
    const stopped = new Promise(resolve => {
      cancel = () => resolve(false);
      signal.addEventListener('abort', cancel, { once: true });
    });
    let allowed;
    try {
      allowed = await Promise.race([authorize?.(signal), stopped]);
    } finally {
      signal.removeEventListener('abort', cancel);
    }
    check();
    if (allowed !== true) return finish('denied');
    step('starting');
    const data = await drawAndSave({ signal, step, check, evidence });
    check();
    return finish('completed', data);
  } catch (error) {
    if (signal.aborted) return finish('stopped');
    if (!enabled(stateDir)) return finish('revoked');
    onStatus('failed');
    throw error;
  }
}

async function main() {
  const { values } = parseArgs({ options: { 'state-dir': { type: 'string' } } });
  if (!values['state-dir']) throw new Error('Usage: node scripts/computer-use.cjs --state-dir <settings directory>');
  const controller = new AbortController();
  const stop = () => controller.abort();
  process.on('SIGINT', stop);
  process.on('SIGTERM', stop);
  try {
    const result = await runComputerUse({
      stateDir: values['state-dir'],
      signal: controller.signal,
      onStatus: status => console.log('Computer Use · Offline paint lab · ' + status),
      async authorize(signal) {
        if (!process.stdin.isTTY) return false;
        const prompt = createInterface({ input: process.stdin, output: process.stdout });
        prompt.on('SIGINT', stop);
        try {
          const answer = await prompt.question(
            'Draw and save a temporary draft in one isolated test page? No desktop access. Ctrl+C stops the run. Type YES for this run only. ',
            { signal });
          return answer === 'YES';
        } finally {
          prompt.close();
        }
      },
    });
    if (result.status === 'completed') console.log(JSON.stringify(result));
    else process.exitCode = result.status === 'stopped' ? 130 : 1;
  } finally {
    process.off('SIGINT', stop);
    process.off('SIGTERM', stop);
  }
}

if (require.main === module) main().catch(error => { console.error(error.message); process.exitCode = 1; });
module.exports = { runComputerUse };
