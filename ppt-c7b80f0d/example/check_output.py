"""Illustration only. Check a generated example in memory and introduce isolated mistakes."""
from pathlib import Path
import argparse,sys
from copy import deepcopy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from deck import package,load,inventory,parse,xml,q,NS,save
from verify import verify
a=argparse.ArgumentParser(description=__doc__)
a.add_argument('deck',type=Path,help='out/talk.pptx from demo.py')
a.add_argument('--json',type=Path)
args=a.parse_args()
base=package(args.deck);plan=load(args.deck.with_suffix('.evidence.json'))
if plan.get('case_id')!='illustration-hood':a.error('use only the included demo')
slide=inventory(base)['slides'][2]
sp=slide['path'];np=next(k for k in slide['links'].values() if '/notesSlides/' in k)
def change(obj,part,old,new):
    count=obj[part].count(old.encode())
    if count!=1:raise ValueError('expected a single example token: '+old)
    obj[part]=obj[part].replace(old.encode(),new.encode())
def swap(obj):
    change(obj,sp,'82%','TEMP');change(obj,sp,'91%','82%');change(obj,sp,'TEMP','91%')
def drop(obj):
    el=parse(obj[sp]);parent=el.find('p:cSld/p:spTree',NS)
    parent.remove(parent.find('p:graphicFrame',NS));obj[sp]=xml(el)
def ref(plan):
    p=plan['pages'][2];p['evidence']=[x for x in p['evidence'] if x.get('ref')!='bound']
tests=[
    ('intact',lambda d,p:None,''),
    ('table number',lambda d,p:change(d,sp,'82%','81%'),'visible 82%'),
    ('percentage versus points',lambda d,p:change(d,sp,'9 个百分点','9% 增幅'),'exclude 9% 增幅'),
    ('spoken count',lambda d,p:change(d,np,'164 张','146 张'),'spoken 164 张'),
    ('wrong on-slide label',lambda d,p:change(d,sp,'表 1','表 2'),'visible 表 1'),
    ('removed object',lambda d,p:drop(d),'expected table count'),
    ('dropped evidence link',lambda d,p:ref(p),'refs bound'),
    ('same numbers in wrong rows',lambda d,p:swap(d),'R2C2')]
records=[]
for name,apply,need in tests:
    d=base.copy();p=deepcopy(plan);apply(d,p)
    result=verify(d,p)
    if result['flags']:raise ValueError(result['flags'])
    row=result['pages'][2]
    ok=(not row['flags'] and len(row['requirements'])==11 and all(x.get('ok') for x in row['requirements'])) if not need else any(need in s for s in row['flags'])
    records.append(dict(test=name,ok=ok,issues=row['flags'],requirements=row['requirements']))
    print(name, 'OK' if ok else 'REVIEW',row['flags'][:2])
if args.json:
    if args.json.exists():a.error('use a fresh diagnostic path')
    save(args.json,records)
if not all(t['ok'] for t in records):sys.exit(1)
