import os, sys, tempfile, multiprocessing, traceback
from pathlib import Path
from coscribe.tools.exec import isolation as iso, _appcontainer as app

def run(i, barrier):
    root = Path(tempfile.mkdtemp())
    python = Path(sys.executable)
    runtime = sorted({Path(sys.prefix),Path(sys.base_prefix)})
    original = app._container_sid
    def together():
        barrier.wait(60)
        return original()
    app._container_sid = together
    for attempt in range(3):
        if attempt==2:
            app._container_sid = original
        try:
            result = iso.self_test(root, python, runtime, fresh=True)
            print("PROBE", i, attempt, result, flush=True)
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
