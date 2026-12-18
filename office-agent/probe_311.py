import os, sys, tempfile, multiprocessing, traceback, time, subprocess
from pathlib import Path
from coscribe.tools.exec import isolation as iso, _appcontainer as app
def run(i, barrier):
    root = Path(tempfile.mkdtemp())
    python = Path(sys.executable)
    runtime = sorted({Path(sys.prefix),Path(sys.base_prefix)})
    if i % 2:
        env = root/'script-env'
        subprocess.run([sys.executable,'-m','venv','--without-pip',str(env)],check=True)
        python = iso.venv_python(env)
        runtime = iso.venv_runtime(env)
    orig = iso.capabilities_for
    def grants(spec):
        result = orig(spec)
        print('ACL',i,result[1], time.time(),flush=True)
        return result
    iso.capabilities_for=grants
    start = app.start
    def launch(*args):
        print('BEGIN',i,time.time(),flush=True)
        p = start(*args)
        print('STARTED',i,time.time(),flush=True)
        return p
    app.start = launch
    for attempt in range(3):
        try:
            barrier.wait(90)
            result=iso.self_test(root, python, runtime, fresh=True)
            print('PROBE', i, attempt, result, flush=True)
        except Exception:
            traceback.print_exc()
            raise
if __name__ == "__main__":
    ctx = multiprocessing.get_context("spawn")
    barrier=ctx.Barrier(4)
    procs=[ctx.Process(target=run,args=(i,barrier)) for i in range(4)]
    for p in procs: p.start()
    for p in procs: p.join()
    assert all(p.exitcode==0 for p in procs)
