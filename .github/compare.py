"""Check evidence in downloaded GitHub artifacts."""
import json,sys
from pathlib import Path

root=Path(sys.argv[1])
def load(p):
    return json.loads(p.read_text())
def get(module):
    return sorted(root.glob(f"*/{module}.json"))
hist=sys.argv[2]=='history'
source=next(root.glob('*/original.txt' if hist else '*/reference.txt'))
if hist:
    expected=dict(line.strip().rsplit(': ',1) for line in source.read_text().splitlines() if line.strip().startswith("coscribe.tools.exec.scripts.x_build_script_tools__mutmut_"))
    assert len(expected)==113
    assert sum(s=="killed" for s in expected.values())==89
else:
    expected=load(source)
    assert len(expected)==len(set(expected))==346
tests=load(source.parent/'selection.txt')
nodes=load(source.parent/'collection-stats.txt')
assert tests and nodes
print("Reference",len(tests),len(nodes),len(expected))
seen={}
for i in range(1,5):
    [p]=get("tools.exec.scripts."+str(i))
    r=load(p)
    print(i,len(r["results"]),r["killed"],r["survived"],r["timeout"],len(r["collected"]))
    assert tests==r['tests']==load(p.parent/'selection.txt')
    assert nodes==r['collected']==load(p.parent/'collection-stats.txt')
    assert sorted(expected)==r["ids"]
    assert not r["timed_out"]
    for k,v in r["results"]:
        assert k not in seen,k
        seen[k]=v
assert sorted(seen)==sorted(expected)
if hist:
    assert seen==expected,[(k,v,expected[k]) for k,v in seen.items() if v!=expected[k]]
print("Verified exact partition and collection",len(seen))
