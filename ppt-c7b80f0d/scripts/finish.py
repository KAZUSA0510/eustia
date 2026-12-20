"""Assemble per-slide observations into a compact index. Map only fields the case actually requests."""
import argparse, json, sys, shutil
from pathlib import Path
from deck import package, inventory, save, sha, notes_text
from contract import read, validate, check_folder, digest, fields

def collect(deck):
    deck=Path(deck).resolve()
    def load_part(k):
        f=deck.with_suffix('.'+k+'.json')
        return read(f) if f.exists() else {}
    run=load_part('run');ev=load_part('evidence');delta=load_part('changes')
    review=load_part('review');layout=load_part('layout');tests=load_part('evidence.check')
    verify=load_part('verify');info=inventory(package(deck));deck_hash=digest(deck)
    issues=[]
    for name,part in [('run',run),('changes',delta),('layout',layout),('review',review)]:
        h=part.get('pptx_sha256',part.get('deck_sha256'))
        if h and h!=deck_hash:issues.append('deck hash no longer matches '+name)
    for field,key in [('evidence','evidence_sha256'),('plan','plan_sha256')]:
        f=deck.with_suffix('.'+field+'.json')
        if run.get(key) and (not f.exists() or digest(f)!=run[key]):issues.append('stale or missing '+field)
    if not run or not ev or not delta or not verify:issues.append('missing build records')
    for k in ('audit_error','render_error'):
        if review.get(k):issues.append(k+' '+str(review[k]))
    if not review or not review.get('pdf_sha256'):issues.append('PDF export not verified')
    if run.get('status') in ('partial','failed'):issues.append('run incomplete')
    for p in (tests,review,verify):issues+=p.get('flags',[])
    issues+=delta.get('warnings',[])
    assets=[]
    def artifact(p,expected=None):
        f=Path(p)
        if not f.is_file() or not f.stat().st_size:
            issues.append('missing artifact '+f.name);return None
        if not f.resolve().is_relative_to(deck.parent):
            issues.append('outside output, copy and audit locally: '+f.name);return None
        h=digest(f)
        if expected and h!=expected:
            issues.append('stale artifact '+f.name)
            return None
        name=f.relative_to(deck.parent).as_posix()
        assets.append(dict(path=name,bytes=f.stat().st_size,sha256=h))
        return name
    artifact(deck)
    pdf=None
    if review.get('pdf_sha256'):
        # A moved set of outputs is valid if its local PDF has the recorded digest.
        candidate=Path(review['pdf_path'])
        pdf=artifact(deck.parent/candidate.name,review['pdf_sha256'])
    previews=[artifact(deck.parent/p['file'],p['sha256']) for p in review.get('preview_files',[])]
    if len(previews)!=len(info['slides']):issues.append('preview count')
    for k in ('plan','evidence','evidence.check','layout','diff','changes','verify','review','run'):
        f=deck.with_suffix('.'+k+'.json')
        if f.exists():artifact(f,run.get('reports',{}).get(f.name))
        elif f.name in run.get('reports',{}):issues.append('missing '+f.name)
    if len(ev.get('pages',[]))!=len(info['slides']):issues.append('expected and actual count differ')
    sources={}
    for key,h in run.get('inputs',{}).items():
        sources[key]=h
        if not Path(key).is_file() or digest(Path(key))!=h:issues.append('source changed or unavailable '+key)
    def by_page(record):return {p['page']:p for p in record.get('pages',[])}
    changes,checks,verifications,reviews,geometry=map(by_page,(delta,tests,verify,review,layout))
    rows=[]
    for i,slide in enumerate(info['slides'],1):
        p=ev['pages'][i-1] if i<=len(ev.get('pages',[])) else {}
        actual_layout=next((t for t in slide['links'].values() if '/slideLayouts/' in t),None)
        master=next((x['master'] for x in info['layouts'].values() if x['path']==actual_layout),None)
        flags=[]
        for parts in (checks,verifications,reviews):flags+=parts.get(i,{}).get('flags',[])
        confirmed=[x['estimate'] for x in reviews.get(i,{}).get('fit_observations',[])]
        flags+=[v for v in geometry.get(i,{}).get('flags',[]) if v not in confirmed]
        expected=checks.get(i,{})
        actual=reviews.get(i,{})
        change=changes.get(i,{})
        caption=next((it.get('text') for it in p.get('items',[]) if it.get('role') in ('cover','title')),None)
        title=next((v['text'] for v in slide['shapes'] if v.get('type') in ('title','ctrTitle')),None)
        if slide['hidden']:flags.append('hidden slide')
        if not p.get('notes') or not slide.get('notes'):flags.append('verify speaker notes')
        if i not in reviews:flags.append('no render audit')
        figures=[dict(object_id=x['id'],name=x['name'],media=x['media'],charts=x['chart_parts'],
                      table=bool(x['rows']),alt=x['alt']) for x in slide['shapes'] if x['media'] or x['chart_parts'] or x['rows']]
        rows.append(dict(page=i,role=p.get('role'),title=title or caption,claim=p.get('claim'),
                     seconds=p.get('seconds'),notes=p.get('notes'),uncertainty=p.get('uncertainty'),
                     claim_type=p.get('claim_type'),transition=p.get('transition'),story=expected.get('story'),
                     text=slide.get('text'),actual_notes=slide.get('notes'),attribution=p.get('attribution'),
                     source_pages=change.get('from_pages',[]),change=change.get('change'),
                     evidence=expected.get('evidence',p.get('evidence',[])),bound_values=expected.get('bindings',{}),
                     visuals=figures,layout=actual_layout,master=master,placement=p.get('placement'),layout_reason=p.get('layout_reason'),
                     slots=[dict(id=x['id'],idx=x.get('idx'),inherited=x.get('inherits_box'),pt=x.get('actual_pt'),
                                 pdf_match=x.get('pdf_region_match'),contrast=x.get('contrast'),fonts=x.get('pdf_fonts'),actual_sizes=x.get('pdf_pt'),
                                 outline_review=x.get('outline_review'),stroke_review=x.get('stroke_review')) for x in actual.get('objects',[])],
                     expected=dict(title=caption,layout=p.get('layout'),checks=p.get('expect',[])),
                     requirements=verifications.get(i,{}).get('requirements',[]),
                     observed=dict(object_count=len(slide['shapes']),notes_present=bool(slide['notes']),
                                   fonts=actual.get('export',{}).get('fonts'),preview=previews[i-1] if i<=len(previews) else None),
                     flags=list(dict.fromkeys(flags)),review=p.get('review')))
    status=run.get('status','partial')
    if not pdf or not previews or None in previews or len(previews)!=len(rows) or any(t in ' '.join(issues) for t in ('stale artifact','deck hash no longer','missing artifact')):status='partial'
    elif status=='automated_checks_passed' and (issues or any(r['flags'] for r in rows)):status='review'
    return dict(case_id=ev.get('case_id'),version=run.get('version'),deck=deck.name,pdf=pdf,
                previews=previews,artifacts=assets,inputs=sources,
                slide_count=len(rows),audience=ev.get('audience'),seconds=tests.get('seconds'),
                pages=rows,coverage=tests.get('coverage'),outline=tests.get('outline'),
                removed=[dict(original=r['original'],reason=r['reason']) for r in delta.get('removed',[])],
                source_index=delta.get('reverse_index',{}),source_visuals=delta.get('source_visuals',[]),
                revision={k:v for k,v in delta.get('revision',{}).items() if k!='pages'},
                renderer=review.get('renderer'),automatic_status=status,
                flags=list(dict.fromkeys(issues)),flagged_pages=[r['page'] for r in rows if r['flags']],
                human_review_required=True)

def expand(obj,idx,row=None):
    if isinstance(obj,list):return [expand(v,idx,row) for v in obj]
    if isinstance(obj,dict):
        if set(obj)=={'$pages'} and row is None:
            return [expand(obj['$pages'],idx,r) for r in idx['pages']]
        return {k:expand(v,idx,row) for k,v in obj.items()}
    if isinstance(obj,str) and obj.startswith('@'):
        if obj.startswith('@@'):return obj[1:]
        if obj.startswith('@page.'):
            if row is None or obj[6:] not in row:raise ValueError('unknown page selector '+obj)
            return row[obj[6:]]
        if obj[1:] in idx:return idx[obj[1:]]
        if obj[1:].isidentifier():raise ValueError('unknown selector '+obj+' (use @@ for literal @)')
    return obj

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('case',type=Path);a.add_argument('deck',type=Path)
    a.add_argument('mapping',type=Path,nargs='?',help='case-specific JSON fields with optional @pages etc.')
    opts=a.add_mutually_exclusive_group()
    opts.add_argument('--worksheet',type=Path,help='create a blank per-page review file in the work directory')
    opts.add_argument('--review',type=Path,help='attach observations recorded for these exact previews')
    a.add_argument('--replace-draft',action='store_true',help='replace an earlier result after validation, saving a backup under cwd')
    x=a.parse_args();case=read(x.case);data=collect(x.deck)
    dest=x.deck.with_suffix('.index.json')
    if dest.exists() and not x.review and read(dest).get('review_record_sha256'):
        a.error('A page review is attached. Include --review with the matching worksheet to keep it.')
    from brief import write,skeleton,attach
    if x.worksheet:skeleton(data,x.worksheet)
    if x.review:attach(data,x.review)
    write(x.deck,data)
    save(dest,data)
    print('Index:',dest,'status',data['automatic_status'],'issues',data['flags'],'review pages',data['flagged_pages'])
    print('Fields in case:',fields(case.get('output_contract'))[0])
    if not x.mapping:return
    result=expand(read(x.mapping),data)
    if not isinstance(result,dict):a.error('mapping should be an object')
    if 'case_id' in case:result.setdefault('case_id',case['case_id'])
    errors=validate(case,result)
    if str(result.get('status','')).lower() in ('ok','complete','completed','success','done','完成','成功') and (
            data['automatic_status']=='partial' or any(('stale' in msg or 'hash no longer' in msg or 'source changed' in msg or 'missing ' in msg) for msg in data['flags'])):
        errors.append('incomplete preview or stale inputs: recheck this version or declare a partial result')
    if data.get('case_id') is not None and (type(data['case_id'])!=type(case.get('case_id')) or data['case_id']!=case.get('case_id')):
        errors.append('plan belongs to a different case')
    dest=x.deck.parent/'result.json'
    if dest.exists() and not x.replace_draft:a.error('retain original result or use --replace-draft')
    check_folder(dest.parent,result,errors)
    if errors:raise SystemExit('Fix reported errors before writing: '+str(errors))
    if dest.exists():
        backup=Path.cwd()/('prior-result-'+digest(dest)[:12]+'.json')
        if not backup.exists():shutil.copyfile(dest,backup)
        print('Previous result backed up at',backup)
    save(dest,result)
    print('Saved',dest,'Read the whole contract and review all limitations before handoff.')
if __name__=='__main__':main()
