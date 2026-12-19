"""One-PR replay observer. Run against a pinned checkout on an Actions runner."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path.cwd()/'scripts'))
import mutation as m

job=os.environ['MODULE']
base=os.environ['BASE_SHA']
out=Path("mutation-results").resolve()
out.mkdir(exist_ok=True)
module='tools/exec/scripts.py'
prepare=m._prepare_module
def observe(work, name, tests):
    prepare(work,name,tests)
    if name == module:
        (out/"selection.txt").write_text(json.dumps(tests))
        (work/"mutants").mkdir(exist_ok=True)
        (work/"mutants"/"conftest.py").write_text("""
from pathlib import Path
import json, os
def pytest_collection_finish(session):
    phase = os.environ.get('MUTANT_UNDER_TEST')
    if phase in ('stats', ''):
        path = Path(%r) / ('collection-' + (phase or 'clean') + '.txt')
        path.write_text(json.dumps(sorted(i.nodeid for i in session.items)))
""" % str(out))
m._prepare_module=observe
if job == 'reference':
    # Generate with the historical module and its actual wildcard filters.
    mod,prefixes,tests=next(x for x in m._changed_modules(base) if x[0]==module)
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        observe(work,mod,tests)
        subprocess.run([sys.executable,'-c',"""
import json,sys,os
from pathlib import Path
import mutmut.__main__ as u
u.set_mutant_under_test('mutant_generation')
u.copy_src_dir()
u.copy_also_copy_files()
u.setup_source_paths()
u.store_lines_covered_by_tests()
u.create_mutants(2)
ids,_=u.collect_source_file_mutation_data(mutant_names=sys.argv[2:])
Path(sys.argv[1]).write_text(json.dumps(sorted(k for _,k,_ in ids)))
u.set_mutant_under_test('stats')
from mutmut.runners.harness import PytestRunner
runner=PytestRunner()
result=runner.list_all_tests()
print('Reference',len(ids),len(result.ids))
""",str(out/'reference.txt'),*('coscribe.tools.exec.scripts.'+p+'*' for p in prefixes)],cwd=work,check=True)
elif job=='control':
    run=m._mutmut
    def record(work,*args,**kwargs):
        r=run(work,*args,**kwargs)
        if args[0]=='results':
            (out/'original.txt').write_text(r.stdout)
        return r
    m._mutmut=record
    sys.exit(m.changed(base,out,module))
else:
    sys.exit(m.changed(base,out,job))
