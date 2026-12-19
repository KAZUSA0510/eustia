"""Synthetic wrong-PDF challenge. Never use its deliberately modified PDFs as deliverables."""
from pathlib import Path
import argparse, sys, os, tempfile, shutil
from copy import deepcopy
HERE=Path(__file__).resolve().parent
a=argparse.ArgumentParser(description=__doc__)
a.add_argument('directory',type=Path)
a.add_argument('--template',type=Path,help='create fixtures from the empty sample template (layout 1 and 4)')
a.add_argument('--render',action='store_true',help='use local LibreOffice for all six fixtures')
a.add_argument('--audit',action='store_true',help='compare independent PDF exports against one unmodified PPTX')
a.add_argument('--engine',type=Path,default=HERE.parent)
x=a.parse_args()
sys.path.insert(0,str(x.engine.resolve()/'scripts'))
from review import audit,inspect_pdf,render
from deck import load,save,build,sha
from evidence import bindings
names=['original','axis','moved','category','no-plot','swapped']
folder=x.directory.resolve()
if x.template:
    folder.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(x.template,folder/'template.pptx')
    for source in ('plan.json','source.txt'):shutil.copyfile(HERE/source,folder/source)
os.chdir(folder)
if x.template:
    plan=load('plan.json')
    it=plan['pages'][1]['items'][1]
    it.pop('table')
    it.update(role='chart',chart='column',names=['Run time (s)'],axis='Time (s)',pt=14,box=[5,24,45,57],
              series=[[['Old','{{prior}}'],['New','{{current}}']]])
    bindings(plan,{})
    for key in names:
        p=deepcopy(plan)
        item=p['pages'][1]['items'][1]
        if key=='swapped':item['series']=[[['Old',24],['New',30]]]
        if key=='category':item['series']=[[['New',30],['Old',24]]]
        if key=='axis':item['axis']='Time (ms)'
        if key=='no-plot':del p['pages'][1]['items'][1]
        if key=='moved':item['box']=[8,55,30,30]
        report=build(p,Path(key+'.pptx'))
        if key=='original':
            save('original.layout.json',report);save('original.evidence.json',p)
    print('Synthetic fixtures only. Render the six PPTX files without renaming.')
if x.render:
    for key in names:print(render(folder/(key+'.pptx')))
if x.audit:
    result={}
    for key in names:
        f=folder/(key+'.pdf')
        with tempfile.TemporaryDirectory() as td:
            pages=inspect_pdf(f,Path(td))
            report={}
            audit(folder/'original.pptx',load('original.evidence.json'),pages,report)
            flags=report['flags']+[z for row in report['pages'] for z in row['flags']]
            result[key]=dict(sha256=sha(f.read_bytes()),flags=flags,correct=bool(flags)==(key!='original'))
            print(key,flags)
    save('measurements.json',result)
    if not all(r['correct'] for r in result.values()):sys.exit(1)
