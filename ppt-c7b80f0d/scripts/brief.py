"""Make a short, human-readable rehearsal sheet from the observed deliverables."""
from pathlib import Path
from contract import digest,read
from deck import save
import re

def plain(s):
    return re.sub(r'\s+',' ',str(s)).strip()

def skeleton(data,path):
    if path.exists():raise ValueError('preserve previous review')
    bypath={a['path']:a['sha256'] for a in data['artifacts']}
    rows=[dict(page=r['page'],preview_sha256=bypath.get(r['observed']['preview']),
               observation='',evidence_check='',action='',remaining='') for r in data['pages']]
    save(path,dict(version=data['version'],deck_sha256=bypath.get(data['deck']),pages=rows))

def attach(data,review):
    form=read(review)
    bypath={a['path']:a['sha256'] for a in data['artifacts']}
    if not data['version'] or form.get('version')!=data['version'] or form.get('deck_sha256')!=bypath.get(data['deck']):
        raise ValueError('review describes another version')
    seen=set()
    for row in form['pages']:
        n=row['page']
        if type(n) is not int or not 1<=n<=len(data['pages']) or n in seen:raise ValueError('duplicate or invalid review page')
        seen.add(n);page=data['pages'][n-1];key=page['observed']['preview']
        if not key or not bypath.get(key) or bypath[key]!=row.get('preview_sha256'):
            raise ValueError('review does not match this preview, page '+str(n))
        page['review']=dict(row)
    data['review_pending']=[r['page'] for r in data['pages'] if r['page'] not in seen or
        not all(isinstance(r['review'].get(k),str) and r['review'][k].strip() for k in ('observation','evidence_check','action','remaining'))]
    data['review_record_sha256']=digest(review)

def write(deck,data):
    path=Path(deck).with_suffix('.brief.md')
    issue=' · '.join(plain(m) for m in data['flags'])
    rows=[f"# {data.get('case_id')} · {data.get('version')}",
          '',f"{data['slide_count']} 页，计划 {data['seconds']} 秒。听众为 {plain(data.get('audience'))}。",
          '',f"自动检查 `{data['automatic_status']}`。仍需人工核对原件、讲述顺序与预览。"]
    if issue:rows+=['',issue]
    if data.get('review_pending'):rows+=['','待补复核记录的页码为 '+str(data['review_pending'])]
    for source in (data.get('coverage') or {}).get('sources',[]):
        rows+=['',f"材料 {source['id']} · {Path(source['source']).name} · 引用页 {source.get('cited_pages')} · 未确认阅读 {source.get('unconfirmed','?')}"]
    cursor=0;short=[]
    hints={p['page']:p for p in (data.get('outline') or {}).get('sequence',[])}
    for page in data['pages']:
        n=page['page'];title=plain(page.get('title') or page['claim'])
        sec=page.get('seconds');start=cursor
        if type(sec) in (int,float):cursor+=sec
        plan=hints.get(n,{})
        reading=plan.get('estimated_speech_seconds')
        refs=[]
        for e in page['evidence']:
            address=Path(e.get('source','?')).name
            if e.get('page'):address+=' p.'+str(e['page'])
            if e.get('lines'):address+=' L'+'–'.join(map(str,e['lines']))
            refs.append(address+' '+plain(e.get('locator','?')))
        refs=list(dict.fromkeys(refs))
        values={key:str(v.get('resolved','?'))+' '+str(v.get('unit','')) for key,v in page['bound_values'].items()}
        picture=page['observed']['preview']
        rows+=['',f"## {n}　{title}",'',
               f"{start}–{cursor} 秒 · {page.get('role')} · 备注估读 {reading} 秒 · 版式 {Path(page['layout']).stem if page.get('layout') else '?'}",
               '']
        if title!=plain(page['claim']):rows+=['主张　'+plain(page['claim']),'']
        rows+=['讲述　'+plain(page.get('notes')),'','范围　'+plain(page.get('uncertainty')),'',
               '证据　'+' · '.join(refs),'']
        if values:rows+=['数值　'+' · '.join(f'{k}={v.strip()}' for k,v in values.items()),'']
        for conflict in (page.get('story') or {}).get('conflicts',[]):
            rows+=['原文冲突　'+plain(conflict['topic'])+' · '+plain(conflict.get('use'))+' · '+plain(conflict.get('reason')),'']
        if picture:rows+=['[检查实际导出页]('+picture.replace(' ','%20')+')','']
        manual=any(x.get('outline_review') or x.get('stroke_review') for x in page.get('slots',[]))
        advice=[x for x in (page.get('story') or {}).get('hints',[]) if x!='check spoken transition or closing']
        flags=list(dict.fromkeys(page.get('flags',[])+plan.get('hints',[])+advice))
        requirements=page.get('requirements') or []
        checked=[r for r in requirements if 'ok' in r]
        pending=[r for r in requirements if 'ok' not in r]
        if checked:
            rows+=['页级验收　'+str(sum(r['ok'] for r in checked))+'/'+str(len(checked))+' 项符合预先声明的条件。','']
        if pending:rows+=['手工检查　'+' · '.join(plain(r.get('manual')) for r in pending),'']
        if manual:flags.append('目视核对轮廓字或描边字的形状、字重与对比度')
        if flags:rows+=['待核　'+' · '.join(map(plain,flags)),'']
        form=page.get('review')
        if isinstance(form,dict):
            for field,label in [('observation','观察'),('evidence_check','原件对照'),('action','处置'),('remaining','待确认')]:
                if field in form:rows+=[label+'　'+plain(form[field]),'']
        elif form:rows+=['复核记录　'+plain(form),'']
        short.append(dict(page=n,title=title,role=page.get('role'),claim=page['claim'],seconds=sec,
                          notes=page.get('notes'),uncertainty=page.get('uncertainty'),sources=refs,
                          values=values,preview=picture,layout=page.get('layout'),flags=flags,
                          requirements=requirements,review=form))
    tmp=path.with_suffix('.md.tmp')
    tmp.write_text('\n'.join(rows).strip()+'\n',encoding='utf8')
    tmp.replace(path)
    data['brief']=path.name
    data['summary_pages']=short
    data['artifacts'].append(dict(path=path.name,sha256=digest(path),bytes=path.stat().st_size))
    return path
