"""Run the same focused mutations on a real example deck. Reads source files from cwd."""
import argparse, sys, tempfile
from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile, ZIP_DEFLATED
ap=argparse.ArgumentParser()
ap.add_argument('deck',type=Path,help='unmodified talk.pptx built from example/plan.json')
ap.add_argument('--engine',type=Path,default=Path(__file__).resolve().parents[1])
ap.add_argument('--out',type=Path,required=True)
args=ap.parse_args()
sys.path.insert(0,str(args.engine.resolve()/'scripts'))
from deck import package, parse, xml, NS, q, load, save, sha, rp, inventory
from review import audit, inspect_pdf
deck=args.deck.resolve()
original=package(deck)
plan=load(deck.with_suffix('.evidence.json'))
source=inventory(original)['slides'][1]
slide=source['path']
notes=next(t for t in source['links'].values() if '/notesSlides/' in t)
def change(data,case):
    doc=parse(data[slide])
    tree=doc.find('p:cSld/p:spTree',NS)
    title,table,body,folio=list(tree)[2:]
    cells=table.findall('.//a:tc//a:t',NS)
    assert [c.text for c in cells]==['Table 1','Time (s)','Old','30','New','24']
    if case=='values':
        cells[3].text,cells[5].text=cells[5].text,cells[3].text
    elif case=='labels':
        cells[2].text,cells[4].text=cells[4].text,cells[2].text
    elif case=='table type':table.find('.//a:graphicData',NS).set('uri',NS['a']+'/table')
    elif case=='table geometry':table.find('p:xfrm/a:off',NS).set('x','8300000')
    elif case=='manual override':
        props=title.find('p:spPr',NS)
        props.append(deepcopy(body.find('p:spPr/a:xfrm',NS)))
    elif case=='title font':title.find('.//a:rPr',NS).set('sz','800')
    elif case=='body font':body.find('.//a:rPr',NS).set('sz','600')
    elif case=='folio':folio.find('.//a:fld/a:t',NS).text='9'
    elif case=='static folio':folio.find('.//a:fld',NS).set('type','datetime1')
    elif case=='hidden':doc.set('show','0')
    elif case=='lost slot':body.find('.//p:ph',NS).set('idx','9')
    elif case=='wrong slot type':body.find('.//p:ph',NS).set('type','title')
    elif case=='notes link':
        rel=parse(data[rp(notes)])
        next(r for r in rel if r.get('Type').endswith('/slide')).set('Target','../slides/slide1.xml')
        data[rp(notes)]=xml(rel)
    elif case=='missing citation':
        n=parse(data[notes])
        next(t for t in n.iter(q('a:t')) if 'source.txt Table 1' in (t.text or '')).text='wrong source'
        data[notes]=xml(n)
    elif case=='clean reserialized':pass
    elif case=='clean':return
    else:raise ValueError(case)
    data[slide]=xml(doc)
cases=['clean','clean reserialized','values','labels','table type','table geometry','manual override','title font','body font','folio','static folio','hidden','lost slot','wrong slot type','notes link','missing citation']
results=[]
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/'trial.pptx'
    pdf=deck.with_suffix('.pdf')
    pages=inspect_pdf(pdf,Path(tmp))
    for case in cases:
        d=original.copy()
        change(d,case)
        with ZipFile(path,'w',ZIP_DEFLATED) as z:
            for k,v in d.items():z.writestr(k,v)
        report={}
        audit(path,deepcopy(plan),pages,report)
        flags=report['flags']+[f for p in report['pages'] for f in p['flags']]
        results.append(dict(test=case,fault=not case.startswith('clean'),flagged=bool(flags),flags=flags))
summary=dict(pptx=sha(deck.read_bytes()),pdf=sha(pdf.read_bytes()),tests=results,
             faults=sum(r['fault'] for r in results),detected=sum(r['fault'] and r['flagged'] for r in results),
             controls=sum(not r['fault'] for r in results),false_alarms=sum(not r['fault'] and r['flagged'] for r in results))
save(args.out,summary)
for row in results:print(row['test'],row['flags'][:3])
print({k:v for k,v in summary.items() if k!='tests'})
sys.exit(int(any(r['fault']!=r['flagged'] for r in results)))
