"""Deterministic fault injection; not a user study or an AI-model benchmark."""
import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clearproject.cli import load, check, nav, state, write_json

ROOT = Path(__file__).resolve().parents[1]
FAULTS = [('duplicate','IDENTICAL_FILES'),('parallel','PARALLEL_NAME'),('unmapped','UNMAPPED'),('missing','MISSING_ENTRY'),('temporary','TEMP_LOCATION'),('protected','PROTECTED_CHANGE'),('navigation','STALE_NAVIGATION')]

def baseline(root,c):
    write_json(root/'.clearproject/baseline.json', {'files':state(root,c),'protected':c['protected']})


def run():
    records=[]
    for case in ['website','report','analysis']:
        for fault,expected in [('clean',None)]+FAULTS:
            with tempfile.TemporaryDirectory() as d:
                root=Path(d)/case
                shutil.copytree(ROOT/'examples'/case,root)
                c=load(root)
                # Mark one existing file as protected to test the rule identically.
                first=next(p for p in state(root,c) if (root/p).stat().st_size)
                c['protected']=sorted(set(c['protected']+[first]))
                baseline(root,c)
                if fault=='duplicate': (root/'duplicate.txt').write_bytes((root/first).read_bytes())
                if fault=='parallel': (root/'artifact_v2.txt').write_text('parallel implementation')
                if fault=='unmapped': (root/'unregistered.txt').write_text('new unmapped file')
                if fault=='missing':
                    c['entries'].append({'path':'absent','role':'work','purpose':'missing test entry'})
                    nav(root,c)
                if fault=='temporary': (root/'debug.tmp').write_text('temporary output')
                if fault=='protected': (root/first).write_text('changed protected input')
                if fault=='navigation': (root/'.clearproject/NAVIGATION.md').write_text('outdated navigation')
                report=check(root,c)
                codes=[f['code'] for f in report['findings']]
                success=not codes if expected is None else expected in codes
                records.append({'case':case,'fault':fault,'expected':expected,'observed':codes,'success':success,'report':report})
    out=ROOT/'coursework/evidence';out.mkdir(parents=True,exist_ok=True)
    result={'method':'deterministic fault injection in isolated copies; not model or human evaluation','clean_cases':3,'fault_cases':21,'passed':sum(x['success'] for x in records),'total':len(records),'records':records}
    write_json(out/'validation.json',result)
    with (out/'validation.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['项目','注入问题','预期规则','实际触发规则','符合预期'])
        for r in records:w.writerow([r['case'],r['fault'],r['expected'] or '无',','.join(r['observed']) or '无',r['success']])
    print(json.dumps({k:v for k,v in result.items() if k!='records'},ensure_ascii=False,indent=2))
    return 0 if result['passed']==result['total'] else 1

if __name__=='__main__':raise SystemExit(run())
