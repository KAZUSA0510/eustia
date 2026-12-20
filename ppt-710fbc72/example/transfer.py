"""Local paired test using the unmodified example plan, source, and a real default.pptx.
Generate synthetic decks once. Export each to same-name PDF. Audit the same files with either engine.
"""
from pathlib import Path
import argparse, sys, tempfile

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('action',choices=['build','compare'])
parser.add_argument('work',type=Path)
parser.add_argument('--engine',type=Path,default=Path(__file__).resolve().parents[1])
parser.add_argument('--out',type=Path)
args=parser.parse_args()
sys.path.insert(0,str(args.engine.resolve()/'scripts'))
from deck import load,save,build,sha
from evidence import prepare,assess,bindings
from review import inspect_pdf,audit
names=['base','pale','white','tiny','compact','timing','overflow','dark']
def variant(case):
    p=load('plan.json')
    page=p['pages'][1]
    title,table,body,_=page['items']
    if case=='white':title['color']='#FFFFFF'
    if case=='pale':title['color']='#ECECEC'
    if case=='dark':title['color']='#123354'
    if case=='tiny':title['pt']=10;table['pt']=8
    if case=='compact':title['box']=[5,6,90,6]
    if case=='timing':page['notes']='【45 秒】'+page['notes']
    if case=='overflow':
        body.update(box=[53,34,42,8],text=body['text']+'\nNo estimate of variation.\nCollect more pairs.')
    return p

if args.action=='build':
    args.work.mkdir(parents=True,exist_ok=False)
    for case in names:
        f=args.work/(case+'.pptx');ev=f.with_suffix('.evidence.json')
        prepare(variant(case),ev)
        report=build(load(ev),f)
        save(f.with_suffix('.layout.json'),report)
    print('Export to adjacent PDFs before comparison:',args.work)
    sys.exit(0)

tests=[]
def record(key,expected,flags,**meta):
    tests.append(dict(name=key,fault=expected,alert=bool(flags),flags=flags,**meta))
    print(key,'review' if flags else 'clear',flags[:2])
for case in names:
    f=args.work/(case+'.pptx')
    pdf=f.with_suffix('.pdf')
    report={}
    with tempfile.TemporaryDirectory() as tmp:
        doc=inspect_pdf(pdf,Path(tmp))
    audit(f,load(f.with_suffix('.evidence.json')),doc,report)
    flags=report['flags']+[s for p in report['pages'] for s in p['flags']]
    record(case,case in ('pale','white','tiny','overflow'),flags,
           pptx=sha(f.read_bytes()),pdf=sha(pdf.read_bytes()))
for case in ['phantom table','wrong timing','valid timing','value in speech','missing panel','correct table']:
    p=variant('timing' if case=='valid timing' else 'base')
    page=p['pages'][1]
    if case=='phantom table':
        page['evidence'].append(dict(source='source.txt',locator='Table 99'))
        page['notes']+=' See Table 99.'
    if case=='wrong timing':page['notes']='【30 秒】'+page['notes']
    if case=='value in speech':page['notes']='【45 秒】'+page['notes']+' The reading is 87 seconds.'
    if case=='missing panel':
        page['evidence'].append(dict(source='source.txt',locator='Figure S1(b)'))
        page['notes']+=' See Figure S1(b).'
    bindings(p,{})
    r=assess(p)
    record(case,case not in ('valid timing','correct table'),r['flags']+[f for p in r['pages'] for f in p['flags']])
result=dict(tests=tests,faults=sum(t['fault'] for t in tests),
            detected=sum(t['fault'] and t['alert'] for t in tests),
            controls=sum(not t['fault'] for t in tests),
            false_alarms=sum(not t['fault'] and t['alert'] for t in tests))
print({k:v for k,v in result.items() if k!='tests'})
if args.out:save(args.out,result)
if any(t['fault']!=t['alert'] for t in tests):sys.exit(1)

