"""Resolve reusable paper references, check original excerpts and track claim scope."""
import re, hashlib
from pathlib import Path
from collections import defaultdict
from copy import deepcopy
from contract import digest
from checks import clean
from paper import select
from deck import load

def resolve(plan,cache):
    """Accept short per-claim reference names. Resolve before any substitutions."""
    from evidence import reference,exact_phrase
    materials=plan.get('sources',{})
    refs={}
    seen_hash={}
    for file,expected in plan.get('source_hashes',{}).items():
        path=Path(file)
        if not path.is_file() or digest(path)!=expected:raise ValueError('changed or unavailable pinned material '+file)
        seen_hash[path]=expected
    def expand(entry):
        d=deepcopy(entry);file=materials.get(d.get('source'),d.get('source'))
        if not file:raise ValueError('supply source file or sources alias '+str(entry))
        d['source']=file
        path=Path(file)
        if path not in seen_hash:seen_hash[path]=digest(path)
        if d.get('sha256',seen_hash[path])!=seen_hash[path]:raise ValueError('stale source '+file)
        d['sha256']=seen_hash[path]
        if d.get('lines') is not None:
            whole=reference(d,cache)
            raw=whole.splitlines()
            text_id=hashlib.sha256(whole.encode('utf8')).hexdigest()
            if d.get('text_sha256',text_id)!=text_id:
                if d.get('quote') and exact_phrase(d['quote'],whole):
                    d['previous_lines']=d.pop('lines')
                    d['relocation']='exact excerpt on same physical page; recheck current line breaks'
                    d['text_sha256']=text_id
                    return d
                raise ValueError(f"reader text changed at {d['locator']}; re-index and confirm the quotation on the original page")
            lo,hi=d['lines']
            if type(lo) is not int or type(hi) is not int or not 1<=lo<=hi<=len(raw):
                raise ValueError('invalid line address on '+file+' p.'+str(d.get('page',1)))
            block='\n'.join(raw[lo-1:hi]).strip()
            if not block or len(block)>1800:raise ValueError('select a short, nonempty line range')
            if d.get('quote') and not exact_phrase(d['quote'],block):
                raise ValueError('quotation absent from specified lines '+str(d.get('locator')))
            d.setdefault('quote',block)
            d['text_sha256']=text_id
        if not d.get('locator'):raise ValueError('identify section, figure, table or paragraph for '+file)
        return d
    for key,entry in plan.get('refs',{}).items():
        if not isinstance(entry,dict):raise ValueError('reference entry must be an object '+key)
        refs[key]=dict(expand(entry),ref=key)
    if refs:plan['refs']=refs
    def materialize(item):
        if isinstance(item,str):
            if item not in refs:raise ValueError('unknown evidence reference '+item)
            return deepcopy(refs[item])
        if not isinstance(item,dict):raise ValueError('expected evidence reference name or object')
        if 'ref' in item:
            base=materialize(item['ref'])
            forbid={'source','locator','page','lines','quote','sha256','kind','crop','grid','text_sha256'}
            for k in forbid.intersection(item):
                if k in base and item[k]!=base[k]:raise ValueError('conflicting '+k+' for '+item['ref'])
            result={**base,**item}
            return expand(result)
        if item.get('source'):return expand(item)
        return item
    for key,rule in plan.get('bindings',{}).items():
        if 'op' not in rule:plan['bindings'][key]=materialize(rule)
    for n,pg in enumerate(plan.get('pages',[]),1):
        if 'items' not in pg and not plan.get('edits'):
            if not pg.get('title',pg.get('claim')):raise ValueError('p%d needs a title or claim'%n)
            items=[dict(role='cover' if pg.get('cover') else 'title',text=pg.get('title') or pg['claim'])]
            if pg.get('visual'):items.append(pg['visual'])
            if pg.get('body'):
                body=pg['body']
                items.append(dict(role='subtitle' if pg.get('cover') else 'body',text='\n'.join(body) if isinstance(body,list) else body))
            if pg.get('credit'):items.append(dict(role='footer',text=pg['credit']))
            if pg.get('folio',plan.get('folio',False)) and not pg.get('cover'):items.append(dict(role='folio'))
            pg['items']=items
        if not plan.get('edits'):pg.setdefault('layout','auto')
        data=pg.get('evidence',[])
        if isinstance(data,str):data=[data]
        pg['evidence']=[materialize(x) for x in data]
        for item in pg.get('items',[]):
            names=item.get('refs',[])
            if 'ref' in item:names=[item['ref']]+names
            for name in names:
                if not any(d.get('ref')==name for d in pg['evidence']):pg['evidence'].append(materialize(name))
        if pg.get('transition') and not str(pg['notes']).endswith(pg['transition']):
            pg['notes']=pg['notes'].rstrip()+'\n'+pg['transition']
        if pg.get('cue_time',plan.get('cue_time',False)) and not re.match(r'^\s*[\[【]',pg['notes']):
            pg['notes']='['+str(pg['seconds'])+' s] '+pg['notes']

def discrepancies(plan,log):
    """Review explicitly comparable observations. Do not settle which version is correct."""
    from sheets import number
    declared=[];by_condition=defaultdict(list)
    for name,v in log.items():
        if not v.get('source'):continue
        key=tuple(v.get(k) for k in ('metric','condition','group','unit'))
        if all(key):by_condition[key+(v.get('header',''),)].append(name)
    for entry in plan.get('conflicts',[]):
        names=entry['keys']
        if len(set(names))<2 or any(k not in log or not log[k].get('source') for k in names):
            raise ValueError('conflicts must cite at least two direct observations')
        choice=entry.get('use','unresolved')
        if choice not in names and choice!='unresolved':raise ValueError('unknown conflict choice')
        pages=entry.get('pages',[])
        if not all(type(n) is int and 1<=n<=len(plan['pages']) for n in pages):raise ValueError('conflict page out of range')
        declared.append(dict(topic=entry['topic'],values={k:log[k]['resolved'] for k in names},
                             use=choice,reason=entry.get('reason'),pages=pages))
    for (metric,condition,group,unit,column),names in by_condition.items():
        if len(names)<2 or any(set(names)<=set(item['values']) for item in declared):continue
        try:distinct={number(log[n]['resolved']) for n in names}
        except ValueError:continue
        if len(distinct)>1:
            declared.append(dict(topic=f'{metric} / {condition} / {group} {column} ({unit})',
                            values={k:log[k]['resolved'] for k in names},use='unresolved',reason='',pages=[]))
    return declared

def trace_page(page,details,issues):
    """Flag explicit conflicts, keep weaker observations for a human reader."""
    from evidence import FIGREF,ref_id,nums,evidence_numbers
    hints=[];kind=page.get('claim_type','')
    for conflict in page.get('source_conflicts',[]):
        label=conflict['topic']
        if not conflict.get('reason'):issues.append('review conflicting sources and selection: '+label)
        disclosure=str(page.get('uncertainty',''))+'\n'+str(page.get('notes',''))
        vals=set().union(*(nums(v) for v in conflict['values'].values()))
        with_units=nums(disclosure)
        if not {v.rstrip('%') for v in vals}<={v.rstrip('%') for v in with_units}:
            issues.append('explain alternative values in notes or uncertainty: '+label)
        selection=conflict.get('use')
        for t in page.get('binding_targets',[]):
            if t['field'] not in ('claim','point','cell'):continue
            dependencies=list(t['keys'])
            for key in dependencies:
                for arg in page.get('bound_values',{}).get(key,{}).get('args',[]):
                    if arg not in dependencies:dependencies.append(arg)
            for name in set(dependencies).intersection(conflict['values']):
                if selection=='unresolved' or conflict['values'][name]!=conflict['values'][selection]:
                    issues.append('verify disputed assertion '+label+' in '+t['field'])
    available={e['ref']:e for e in details if e.get('ref')}
    links=[]
    if kind in ('measurement','result','empirical','causal'):
        kinds={e.get('kind') for e in details}
        if kinds and kinds<=set(['schematic','theory','method','prior','hypothesis','interpretation','review']):
            issues.append('primary result needs measurement evidence; check attribution')
    if kind=='causal' and not page.get('causal_basis'):issues.append('causal claim needs identification argument')
    if kind=='prior' and not page.get('attribution'):hints.append('credit the cited work and separate it from current findings')
    if not kind:hints.append('check whether statement is data, interpretation, assumption or earlier work')
    for key,data in page.get('bound_values',{}).items():
        if data.get('display_unit') and data.get('unit_note'):
            hints.append(f"unit notation {key}: {data.get('unit')} to {data['display_unit']}. Confirm manually: {data['unit_note']}")
        if (data.get('context') or {}).get('unit_origin','') and data['context']['unit_origin'].startswith('shared'):
            hints.append('check shared header unit against this column: '+str(data.get('header'))+' ('+str(data.get('unit'))+')')
    if not page.get('transition'):hints.append('check spoken transition or closing')
    notes=re.sub(r'^\s*[\[【][^\]】]*[\]】]\s*','',str(page.get('notes','')))
    visible=[str(it.get('text','')) for it in page.get('items',[]) if it.get('text')]
    if clean(notes) and (clean(notes) in clean(''.join(visible)) or clean(notes)==clean(page.get('claim',''))):
        issues.append('notes only repeat visible text')
    for itemno,it in enumerate(page.get('items',[]),1):
        names=([it['ref']] if it.get('ref') else [])+it.get('refs',[])
        sources=[available[r] for r in names if r in available]
        keys=[key for b in page.get('binding_targets',[]) if b.get('item')==itemno-1 for key in b['keys']]
        if names and len(sources)!=len(names):issues.append('missing object citation '+str(itemno))
        if sources:
            allowed={ref_id(m) for src in sources for m in FIGREF.finditer(src.get('locator',''))}
            displayed={ref_id(m) for m in FIGREF.finditer(str(it.get('alt',''))+' '+str(it.get('text','')))}
            for k,v in sorted(displayed-allowed):issues.append(f'object {itemno} {k} {v} not in assigned locator')
            if 'text' in it and it['role'] not in ('footer','folio') and all(e.get('quote_found') for e in sources):
                valid=set().union(*(nums(FIGREF.sub(' ',e['quote'])) for e in sources))
                for k in keys:
                    val=page.get('bound_values',{}).get(k,{})
                    valid.update(nums(val.get('resolved','')))
                    if val.get('unit')=='%':valid.update(nums(str(val['resolved'])+'%'))
                unknown=evidence_numbers(it['text'],sources,issues)-valid
                if unknown:issues.append('object '+str(itemno)+' number outside assigned evidence '+', '.join(sorted(unknown)))
            for key in keys:
                v=page.get('bound_values',{}).get(key,{})
                if v.get('ref') and v['ref'] not in names:issues.append(f'object {itemno} {key} belongs to different source')
            if it.get('image'):
                side=Path(str(it['image'])+'.crop.json')
                if side.is_file():
                    meta=load(side)
                    match=any(Path(e['source']).resolve()==Path(meta['source']).resolve() and
                              e.get('page')==meta.get('page') and e.get('crop')==meta.get('clip') for e in sources)
                    if not match:issues.append('image not tied to selected paper region '+str(itemno))
                elif not any(e.get('sha256')==digest(it['image']) for e in sources):
                    hints.append('inspect figure transformation and original source for object '+str(itemno))
        if it.get('role') not in ('footer','folio'):
            links.append(dict(item=itemno,role=it.get('role'),refs=names,bindings=sorted(set(keys)),
                              coverage='object' if names or keys else 'page'))
        if any(k in it for k in ('image','table','chart','native')) and not names and not keys:
            hints.append('confirm page-level reference for visual '+str(itemno))
    for e in details:
        if not e.get('quote') and not e.get('cell'):hints.append('manual evidence check '+str(e.get('locator')))
        if e.get('kind')=='schematic':hints.append('label as a schematic, not measured data')
    return dict(claim_type=kind,object_map=links,conflicts=page.get('source_conflicts',[]),hints=list(dict.fromkeys(hints)))

def study(plan,records,cache):
    """Coverage is reported, not inferred from the existence of extracted text."""
    from evidence import source_pages
    by_ref=defaultdict(list);by_src=defaultdict(set);issues=[];files=[]
    for r in records:
        for e in r['evidence']:
            if e.get('ref'):by_ref[e['ref']].append(r['page'])
            if e.get('source'):by_src[e['source']].add(e.get('page',1))
    for key,src in plan.get('sources',{}).items():
        raw=plan.get('reading',{}).get(key,{})
        if isinstance(raw,str):raw={'pages':raw}
        row=dict(id=key,source=src,cited_pages=sorted(by_src[src]),reading_record=raw)
        try:
            path=Path(src)
            if path not in cache:
                cache[path]=[''] if path.suffix.lower() in ('.png','.jpg','.jpeg','.tif','.tiff','.svg') else source_pages(path)
            n=len(cache[path]);row.update(pages=n,sha256=digest(path))
            seen=select(raw['pages'],n) if raw.get('pages') else []
            row['unconfirmed']=sorted(set(range(1,n+1))-set(seen))
            if row['unconfirmed'] and plan.get('full_reading'):issues.append('unconfirmed reading '+key+' '+str(row['unconfirmed'][:40]))
            if seen and not by_src[src].issubset(set(seen)):issues.append('cited outside reading record '+key)
        except Exception as exc:row['error']=str(exc);issues.append('source coverage '+key+' '+str(exc))
        files.append(row)
    for key,ref in plan.get('refs',{}).items():
        if key not in by_ref and ref.get('required'):issues.append('required evidence absent '+key)
    roles={p.get('role') for p in plan['pages']}
    for name in plan.get('required_roles',[]):
        if name not in roles:issues.append('missing planned role '+name)
    return dict(sources=files,refs={k:sorted(set(v)) for k,v in by_ref.items()},
                unused=sorted(set(plan.get('refs',{}))-set(by_ref)),flags=issues,
                scope='Reading ranges are supplied by the presenter. Text matches do not establish support or priority.')
