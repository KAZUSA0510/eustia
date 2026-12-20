"""Run in a new version directory. Persist partial, auditable outputs between stages."""
from pathlib import Path
from deck import load,save,build,inventory,package,sha
from edit import edit
from evidence import prepare
from review import run as review
from verify import verify
import argparse,sys,time,datetime,platform,shutil,json
from contract import read as checked_read

def input_files(plan):
    files={plan.get(k) for k in ('start','template','previous')}
    files.update(plan.get('sources',{}).values())
    for ref in plan.get('refs',{}).values():
        if isinstance(ref,dict):files.add(ref.get('source'))
    for p in plan.get('pages',[]):
        for e in p.get('evidence',[]):
            if isinstance(e,dict):files.add(e.get('source'))
        for item in p.get('items',[]) or ([p['visual']] if p.get('visual') else []):
            files.add(item.get('image'));files.add(item.get('native',{}).get('file'))
            if item.get('image'):files.add(item['image']+'.crop.json')
    for b in plan.get('bindings',{}).values():files.add(b.get('source'))
    for op in plan.get('edits',[]):files.add(op.get('image'))
    return {k:digest(k) for k in sorted(f for f in files if f) if Path(k).is_file()}

def digest(path):return sha(Path(path).read_bytes())
def revision(previous,out):
    """Compare adjacent deliveries by ordinal. The original adaptation mapping stays separate."""
    from verify import chart_data
    def snapshots(f):
        data=package(f);rows=[]
        for slide in inventory(data)['slides']:
            charts=[]
            for item in slide['shapes']:
                for part in item.pop('chart_parts',[]):
                    if part in data:charts.append(chart_data(data,part)['series'])
                item.pop('media',None)
            targets=slide['links'].values()
            rows.append(dict(shapes=slide['shapes'],notes=slide['notes'],hidden=slide['hidden'],
                             layout=next((x for x in targets if '/slideLayouts/' in x),None),charts=charts))
        return rows
    a,b=snapshots(previous),snapshots(out)
    changes=[]
    for j in range(max(len(a),len(b))):
        before=a[j] if j<len(a) else {}
        after=b[j] if j<len(b) else {}
        keys=sorted(k for k in set(before)|set(after) if before.get(k)!=after.get(k))
        changes.append(dict(page=j+1,changed=keys,
                            before={k:before.get(k) for k in keys},after={k:after.get(k) for k in keys}))
    return dict(previous=str(previous),previous_sha256=digest(previous),pages=changes,
                changed_pages=[x['page'] for x in changes if x['changed']],
                scope='Position-based object and notes comparison. Review formatting, reorder and rendered differences separately.')

def page_diff(plan,out,version):
    current=inventory(package(out))['slides']
    base=plan.get('start')
    old=inventory(package(base))['slides'] if base else []
    mapped=set(); rows=[]; reverse={};warnings=[]
    def page_data(s):
        return {k:s[k] for k in ['path','text','notes','shapes','hidden']}
    for i,(p,s) in enumerate(zip(plan['pages'],current),1):
        ids=p.get('from_pages',[i] if plan.get('edits') else [])
        if not isinstance(ids,list) or any(type(n) is not int or n<1 or n>len(old) for n in ids):raise ValueError('invalid from_pages for slide '+str(i))
        mapped.update(ids)
        prior=[page_data(old[n-1]) for n in ids]
        for e in p.get('evidence',[]):
            loc=str(e.get('source'))+' | '+str(e.get('page',''))+' | '+str(e.get('locator'))
            reverse.setdefault(loc,[]).append(i)
        reason=p.get('change','')
        if not reason and plan.get('edits'):reason=[e['reason'] for e in plan['edits'] if e['page']==i]
        if base and not reason and (len(ids)!=1 or prior[0]!=page_data(s)):warnings.append('explain change on slide '+str(i))
        rows.append(dict(page=i,role=p.get('role'),from_pages=ids,change=reason,expected_claim=p.get('claim'),
                         before=prior,after=page_data(s),evidence=p.get('evidence',[]),uncertainty=p.get('uncertainty')))
    removed=[]
    for n in range(1,len(old)+1):
        if n not in mapped:
            reason=plan.get('removed',{}).get(str(n))
            if not reason:warnings.append('unmapped original slide '+str(n))
            removed.append(dict(original=n,reason=reason,before=page_data(old[n-1])))
    if len(plan['pages'])!=len(current):warnings.append('page count differs from plan')
    from lineage import visuals
    ledger=visuals(plan,old,current,rows,warnings)
    return dict(source_visuals=ledger,version=version,case_id=plan.get('case_id'),start=base,start_sha256=digest(base) if base else None,
                deck_sha256=digest(out),pages=rows,reverse_index=reverse,removed=removed,warnings=warnings)

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('plan',type=Path);cli.add_argument('deck',type=Path)
    cli.add_argument('--build-only',action='store_true',help='stop before rendering')
    cli.add_argument('--strict',action='store_true',help='stop before build on evidence warnings and return 3 for pending reviews')
    cli.add_argument('--pdf',type=Path,help='audit an already built deck against this independently exported PDF')
    cli.add_argument('--pdf-engine',help='record the observed external Office engine and version with --pdf')
    args=cli.parse_args()
    if args.pdf and args.build_only:cli.error('choose --pdf OR --build-only')
    if args.pdf_engine and not args.pdf:cli.error('--pdf-engine requires --pdf')
    out=args.deck.resolve()
    if out.suffix.lower()!='.pptx':cli.error('choose an output .pptx')
    out.parent.mkdir(parents=True,exist_ok=True)
    ev=out.with_suffix('.evidence.json')
    path=out.with_suffix('.run.json')
    if args.pdf:
        if not out.is_file() or not path.exists():cli.error('first run with --build-only')
        index=out.with_suffix('.index.json')
        if index.exists() and checked_read(index).get('review_record_sha256'):
            cli.error('preserve the reviewed export and its signed-off page records; use a new version directory')
        log=load(path)
        if any(log[k]!=digest(v) for k,v in [('pptx_sha256',out),('plan_sha256',args.plan),('evidence_sha256',ev)]):
            cli.error('files have changed since build, create a fresh version')
        if log.get('scripts')!={p.name:digest(p) for p in sorted(Path(__file__).parent.glob('*.py'))}:
            cli.error('scripts changed since build, create a fresh version')
        if input_files(load(ev))!=log.get('inputs'):cli.error('source files changed, create a fresh version')
        if any(not (out.parent/k).exists() or digest(out.parent/k)!=v for k,v in log.get('reports',{}).items() if not k.endswith('.review.json')):
            cli.error('a build report changed, use a fresh version')
    else:
        if any(out.with_suffix(s).exists() for s in ('.pptx','.pdf','.tmp','.plan.json','.diff.json','.run.json','.layout.json','.evidence.json','.review.json','.verify.json','.changes.json','.index.json','.evidence.check.json','.brief.md')) or (out.parent/(out.stem+'-preview')).exists():
            cli.error('preserve existing outputs, use a new directory/version')
        log=dict(version=out.stem,started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 python=platform.python_version(),plan_sha256=digest(args.plan),
                 scripts={p.name:digest(p) for p in sorted(Path(__file__).parent.glob('*.py'))},stages=[])
    start=time.monotonic()
    def stage(name,**msg):
        log['stages'].append(dict(stage=name,seconds=round(time.monotonic()-start,3),**msg))
        save(path,log)
    try:
        log['status']='partial'
        stage('begin',args=sys.argv)
        if not args.pdf:
            from review import reader_id
            log['pdf_text_reader']=reader_id()
            raw=checked_read(args.plan)
            if not raw.get('pages'):raise ValueError('supply the page plan including notes and evidence')
            shutil.copyfile(args.plan,out.with_suffix('.plan.json'))
            log['inputs']=input_files(raw)
            prepare(raw,ev)
            plan=load(ev)
            check=load(ev.with_suffix('.check.json'))
            stage('evidence',flags=check['flags'],flagged_pages=[p['page'] for p in check['pages'] if p['flags']])
            for row in check['outline']['sequence']:
                print(row['page'],row['seconds'],'s',row['title'] or row['claim'],row['hints'])
            if args.strict and (check['flags'] or any(p['flags'] for p in check['pages'])):
                print('Stopped before build. Inspect flags in',ev.with_suffix('.check.json'))
                raise SystemExit(3)
            log['evidence_sha256']=digest(ev)
            log['inputs']=input_files(plan)
            version_id=sha(json.dumps([log['plan_sha256'],log['inputs'],log['scripts']],sort_keys=True).encode('utf8'))[:12]
            log['version']=str(raw.get('version') or out.stem)+'-'+version_id
            if plan.get('edits'):
                edit(plan,out)
            else:
                layout=build(plan,out);save(out.with_suffix('.layout.json'),layout)
                for row in layout['pages']:
                    if row['hints']:print('layout hints',row['page'],row['hints'])
            log['pptx_sha256']=digest(out)
            stage('saved editable deck')
            data=package(out)
            integrity=verify(data,plan)
            from evidence import assess
            if not integrity['flags']:
                measured=assess(plan,inventory(data)['slides'])
                for row,test in zip(integrity['pages'],measured['pages']):
                    row['flags']=list(dict.fromkeys(row['flags']+test['flags']))
            save(out.with_suffix('.verify.json'),integrity)
            alerts=integrity['flags']+[f"p{r['page']} {v}" for r in integrity['pages'] for v in r['flags']]
            if alerts:print('verify:',alerts)
            stage('read back',flags=alerts)
            delta=page_diff(plan,out,log['version'])
            if plan.get('previous'):
                delta['revision']=revision(plan['previous'],out)
                delta['revision']['reason']=plan.get('revision_reason','')
            save(out.with_suffix('.changes.json'),delta)
            log['mapping_warnings']=delta['warnings']
            log['reports']={out.with_suffix(k).name:digest(out.with_suffix(k)) for k in ('.evidence.check.json','.verify.json','.layout.json','.diff.json','.changes.json') if out.with_suffix(k).exists()}
            stage('changes',warnings=delta['warnings'])
            if delta['warnings']:print('mapping:',delta['warnings'])
            if args.strict and (alerts or delta['warnings']):raise SystemExit(3)
        if args.build_only:
            stage('awaiting export');return
        try:review(argparse.Namespace(deck=out,pdf=args.pdf,plan=ev,pdf_engine=args.pdf_engine))
        finally:
            report_path=out.with_suffix('.review.json')
            if report_path.exists():
                report=load(report_path)
                if report.get('pptx_sha256')==log.get('pptx_sha256'):
                    log['reports'][report_path.name]=digest(report_path)
                    log['status']=report['status']
                    if log['status']=='automated_checks_passed' and log.get('mapping_warnings'):log['status']='review'
                    log['pdf_sha256']=report.get('pdf_sha256')
                    stage('render audit',report=report_path.name,flags=report.get('flags'),
                          flagged_pages=[p['page'] for p in report.get('pages',[]) if p['flags']])
        if args.strict and log['status']!='automated_checks_passed':raise SystemExit(3)
    except SystemExit as ex:
        log['status']='review' if ex.code==3 else 'partial'
        stage('stopped',reason=repr(ex));raise
    except BaseException as ex:
        log['status']='partial';stage('stopped',reason=repr(ex));raise
    finally:
        if out.is_file() and ev.is_file():
            try:
                from finish import collect
                summary=collect(out)
                from brief import write
                print('Read',write(out,summary))
                save(out.with_suffix('.index.json'),summary)
                if summary['flags'] or summary['flagged_pages']:
                    print('Index checks:',summary['flags'],'pages',summary['flagged_pages'])
            except Exception as err:
                stage('index failed',reason=repr(err));print('Index unavailable:',repr(err))
if __name__=='__main__':main()
