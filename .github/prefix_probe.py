"""One dispatch only. Never trust the result as a commit status."""
import hashlib
import importlib.metadata
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

BASE = "b66bc143e0756dba57a92dee6e0f2fdafd473958"
HEADS = [(2026, "1f16f8cbc23cdd98676f925b2e0b9292b739c45a"),
         (2033, "f5d828faca916ea9fbe1e6be732f27ae85b43da6")]
TREES = ["9feb24afdd60d09ec8f95bf5f806af740ff789be",
         "7807a9a713fe119adb7ee09086d94ee91a7ef1be",
         "a3f200bd1c80fd012ddad8befcb87012079d5967"]
REF = "refs/heads/ci/shadow-prefix2-b66bc143"
OUT = Path(os.environ["RUNNER_TEMP"]) / "receipts"
ENV = os.environ

def require(ok, why):
    if not ok:
        raise ValueError(why)

def run(*args):
    return subprocess.check_output(args, text=True).strip()

def git(*args):
    return run("git", *args)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def save(name, value):
    with (OUT / name).open("x") as f:
        json.dump(value, f, sort_keys=True)

def live_refs():
    names = ["refs/heads/main"] + [f"refs/pull/{p}/head" for p,_ in HEADS]
    observed = {ref:oid for oid,ref in (l.split() for l in git("ls-remote","--refs","origin",*names).splitlines())}
    return [observed.get(ref) for ref in names]

def prepare():
    count, arm = int(ENV["SHADOW_INDEX"]), ENV["SHADOW_ARM"]
    require(count == 2 and arm in ("reference", "shadow"), "matrix")
    require(ENV["GITHUB_REF"] == REF and ENV["GITHUB_EVENT_NAME"] == "workflow_dispatch"
            and ENV["GITHUB_RUN_ATTEMPT"] == "1" and ENV["GITHUB_REPOSITORY"] == "OICWS/Coscribe", "dispatch")
    require(git("rev-parse","HEAD") == ENV["GITHUB_SHA"] and git("show","-s","--format=%P","HEAD") == BASE, "driver")
    require(git("diff","--name-only",BASE,"HEAD").splitlines() ==
            [".github/prefix_probe.py",".github/workflows/test-selection-audit.yml"], "driver scope")
    # The coordinator checks live refs before dispatch. Movement afterwards is historical data.
    start = live_refs()
    for oid in (BASE, *(h for _,h in HEADS)):
        if subprocess.run(["git","cat-file","-e",oid+"^{commit}"],capture_output=True).returncode:
            git("fetch","--quiet","--no-tags","origin",oid)
            require(git("rev-parse","FETCH_HEAD") == oid, "fetched another object")
        require(git("rev-parse","--verify",oid+"^{commit}") == oid, "missing pinned commit")
    git("switch","-q","--detach",BASE)
    for k in ("AUTHOR","COMMITTER"):
        ENV.update({f"GIT_{k}_NAME":"Shadow", f"GIT_{k}_EMAIL":"shadow@example.invalid",
                    f"GIT_{k}_DATE":"2026-12-26T11:40:25Z"})
    heads = HEADS[:count]
    if arm == "shadow":
        build = runpy.run_path("office-agent/scripts/merge_candidate.py")["candidate"]
        git("switch","-q","--detach",build(BASE," ".join(f"{n}:{h}" for n,h in heads)))
    else:
        for n,h in heads:
            git("merge","--squash",h)
            git("commit","-qm",f"Independent reference #{n}")
    chain = git("log","--first-parent","--reverse","--format=%H %P %T",BASE+"..HEAD").splitlines()
    parent = BASE
    require(len(chain) == count and git("rev-parse",BASE+"^{tree}") == TREES[0], "length/base")
    for i, line in enumerate(chain,1):
        commit, prev, tree = line.split()
        require((prev,tree)==(parent,TREES[i]), "parent/tree")
        parent = commit
    require(not git("status","--porcelain"),"dirty")
    OUT.mkdir()
    save("identity.json",dict(start=start,base=BASE,heads=heads,chain=chain,trees=TREES[:count+1],
        driver=ENV["GITHUB_SHA"],arm=arm,run=ENV["GITHUB_RUN_ID"],attempt=ENV["GITHUB_RUN_ATTEMPT"],
        job=ENV["GITHUB_JOB"],image=[ENV[k] for k in ("ImageOS","ImageVersion","RUNNER_ARCH")],
        locks={p:digest(Path(p).read_bytes()) for p in ("office-agent/uv.lock",
        "office-agent/frontend/package-lock.json","office-agent-desktop/package-lock.json",
        "office-agent/scripts/openxml_check/packages.lock.json","office-agent/pyproject.toml")}))
    print("Verified",arm,count,chain)

def sdk_evidence():
    # Read-only observations. The installed 10.0 SDK and the CLI-selected SDK may differ.
    versions = {}
    selected = run("dotnet","--version")
    for line in run("dotnet","--list-sdks").splitlines():
        version, folder = line.split(" [", 1)
        if version.startswith("10.0.") or version == selected:
            versions[version] = digest((Path(folder.removesuffix("]")) / version / "MSBuild.dll").read_bytes())
    target = Path(ENV["COSCRIBE_OPENXML_CHECK"]).with_suffix(".runtimeconfig.json")
    return {"msbuild":versions,"tfm":json.loads(target.read_bytes())["runtimeOptions"]["tfm"]}

def provenance():
    import shutil
    dll = Path(ENV["COSCRIBE_OPENXML_CHECK"])
    obj = Path("scripts/openxml_check/obj/Release/net10.0")
    out = OUT / "build"
    out.mkdir()
    files = [dll, dll.with_suffix(".pdb"), dll.with_suffix(".runtimeconfig.json"),
             obj / "openxml_check.AssemblyInfo.cs", obj / "openxml_check.sourcelink.json"]
    for f in files:
        shutil.copyfile(f, out / f.name)
    save("build.json", dict(commit=git("rev-parse","HEAD"), selected=run("dotnet","--version"),
         installed=run("dotnet","--list-sdks").splitlines(), dotnet=sdk_evidence(),
         hashes={f.name:digest(f.read_bytes()) for f in files}))

def pytest_configure(config):
    if hasattr(config,"workerinput") or not getattr(config.option,"numprocesses",0):
        return
    ENV.pop("PYTEST_PLUGINS",None)
    config.pluginmanager.register(Recorder())

class Recorder:
    def __init__(self):
        self.collections, self.events = {}, {}
        self.timings = (OUT / "phases.jsonl").open("x", buffering=1)

    def pytest_xdist_node_collection_finished(self,node,ids):
        require(node.gateway.id not in self.collections, "duplicate worker")
        self.collections[node.gateway.id] = list(ids)

    def pytest_runtest_logreport(self,report):
        print(json.dumps([report.nodeid,report.rerun,report.when,report.duration,
              report.start,report.stop,getattr(report,"worker_id",None),report.outcome]), file=self.timings)
        reason = getattr(report,"wasxfail",None)
        if report.skipped and reason is None:
            reason = str(report.longrepr[2])
        self.events.setdefault(report.nodeid,[]).append([
            report.rerun,report.when,report.outcome,bool(hasattr(report,"wasxfail")),
            digest(str(reason).encode()) if reason is not None else None])

    def pytest_sessionfinish(self,session,exitstatus):
        self.timings.close()
        if exitstatus:
            return
        require(ENV["COSCRIBE_COVERAGE"] == "1" and ENV["COSCRIBE_TESTS"] == "", "scope")
        require(len(self.collections)==4, "workers")
        ids = next(iter(self.collections.values()))
        require(ids and len(ids)==len(set(ids)) and set(ids)==set(self.events)
                and all(a==ids for a in self.collections.values()),"collection")
        for path in ("test_ratchet.py","test_openxml_schema.py","test_slide_sources.py","test_storage_places.py"):
            group = [v for k,v in self.events.items() if k.startswith("tests/"+path+"::")]
            require(group and all([e[2] for e in v]==["passed"]*3 for v in group),path)
        def assets(path,pattern):
            files = {str(p):digest(p.read_bytes()) for p in Path(path).glob(pattern) if p.is_file()}
            require(files, path)
            return digest(json.dumps(files,sort_keys=True).encode())
        save("pytest.json",dict(collections=self.collections,events=self.events,python=sys.version,
            tools={t:run(t,"--version") for t in ("node","npm","uv","dotnet","git")},
            packages=digest(str(sorted((p.name,p.version) for p in importlib.metadata.distributions())).encode()),
            dotnet=sdk_evidence(),static=assets("src/coscribe/web/static","**/*"),sdk=digest(Path(ENV["COSCRIBE_OPENXML_CHECK"]).read_bytes()),
            inputs=assets("evals/runs/.fidelity-cache","*/inputs/input.*")))

if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        provenance()
    elif sys.argv[1:] == ["finish"]:
        save("refs-end.json",live_refs())
    else:
        prepare()
