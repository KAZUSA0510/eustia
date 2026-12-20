"""Run the illustrative rehearsal in a fresh work directory. No external downloads."""
from pathlib import Path
import json, subprocess, sys, shutil
from argparse import ArgumentParser
HERE=Path(__file__).resolve().parent
S=HERE.parent/'scripts'
def job(*args,cwd):
    cmd=[sys.executable,'-B',str(S/args[0]),*map(str,args[1:])]
    subprocess.run(cmd,check=True,cwd=cwd)

def make_demo(dest):
    dest.mkdir(parents=True,exist_ok=False)
    from pptx import Presentation
    doc=Presentation()
    doc.save(dest/'template.pptx')
    for name in ('paper.txt','plan.json'):
        shutil.copyfile(HERE/name,dest/name)
    case={'case_id':'illustration-hood','output_contract':{'required_fields':['case_id','status','deck','pdf','pages','limitations']}}
    mapping={'status':'partial','deck':'@deck','pdf':'@pdf','pages':{'$pages':{'number':'@page.page','claim':'@page.claim',
             'sources':'@page.evidence','notes':'@page.notes','uncertainty':'@page.uncertainty','observed':'@page.observed'}},
             'limitations':['示例。待人工核对原文与全部导出页。']}
    for file,obj in [('case.json',case),('mapping.json',mapping)]:
        (dest/file).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('dest',type=Path)
    ap.add_argument('--build-only',action='store_true')
    x=ap.parse_args();folder=x.dest.resolve()
    make_demo(folder)
    run=[sys.executable,'-B',str(S/'run.py'),'plan.json','out/talk.pptx']
    code=subprocess.run(run+(['--build-only'] if x.build_only else []),cwd=folder).returncode
    if x.build_only or code:
        print('Keep editable draft. After external export run in',folder,':',*run,'--pdf out/talk.pdf')
        sys.exit(code)
    job('finish.py','case.json','out/talk.pptx','mapping.json',cwd=folder)
    job('contract.py','case.json','out/result.json','talk.pptx','talk.pdf',cwd=folder)
