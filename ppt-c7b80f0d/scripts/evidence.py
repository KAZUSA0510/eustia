"""Prepare a checked plan and compare rendered claims with their stated sources."""
from decimal import Decimal, ROUND_HALF_UP
from sheets import text_sheets, number
import csv, operator, argparse, re
from review import readpages,norm
from deck import *
from checks import source_context,compatible,check_comparison,bind_positions,positions,outline,actual_objects

def source_pages(src):
    ext=src.suffix.lower()
    if ext=='.pdf':return readpages(src)
    if ext in ('.pptx','.potx'):return [z['text'] for z in inventory(package(src))['slides']]
    if ext=='.docx':
        return ['\n'.join(''.join(t.text or '' for t in p.iter() if t.tag.endswith('}t')) for p in parse(package(src)['word/document.xml']).iter() if p.tag.endswith('}p'))]
    if ext=='.xlsx':return text_sheets(src)
    return [src.read_text(encoding='utf-8-sig')]

def reference(e,cache):
    src=Path(e['source'])
    if src not in cache:cache[src]=source_pages(src)
    n=e.get('page',1)
    if type(n) is not int or not 1<=n<=len(cache[src]):raise ValueError('page out of range '+str(n))
    if src.suffix.lower() in ('.pdf','.pptx','.potx','.xlsx') and 'page' not in e:raise ValueError('physical page or sheet number required')
    return cache[src][n-1]

# Match claimed tokens as individual numbers. Keep precision, sign and percentages.
def nums(text):
    s=unicodedata.normalize('NFKC',str(text)).replace('−','-').replace('–','~')
    s=re.sub(r'(?<=\d),(?=\d{3}\b)','',s)
    pat=r'(?<![\d.])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?:[ \t]*%)?'
    return {re.sub(r'\s+','',v) for v in re.findall(pat,s)}

def exact_phrase(fragment,body):
    # SI prefixes and gene symbols are case-sensitive. Do not match "12 m" in "12 ms".
    def tidy(s):
        s=unicodedata.normalize('NFKC',str(s)).replace('−','-')
        s=re.sub(r'\s+',' ',s).strip()
        return re.sub(r'(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])','',s)
    a,b=tidy(fragment),tidy(body)
    if not a or not nums(a)<=nums(b):return False
    part=re.escape(a)
    if a[0].isdigit():part=r'(?<![\d.−+-])'+part
    elif re.fullmatch(r'[A-Za-z]',a[0]):part=r'(?<![A-Za-z0-9_])'+part
    if a[-1].isdigit():part+=r'(?!\d|\.\d)'
    elif re.fullmatch(r'[A-Za-zµμ]',a[-1]):part+=r'(?![A-Za-z0-9µμ_/])'
    return bool(re.search(part,b))

def bindings(plan,cache):
    """Link repeated values to a checked quote or table cell. No expression evaluation."""
    values={};log={};hashes={}
    for name,rule in plan.get('bindings',{}).items():
        grid=None;cell_context=None
        if not re.fullmatch(r'[A-Za-z_]\w*',name):raise ValueError('binding key '+name)
        if 'op' in rule:
            a,b=[number(values[k]) for k in rule['args']]
            op=rule['op']
            if not (a.is_finite() and b.is_finite()):raise ValueError('non-finite operand '+name)
            if op in ('+','-','pct_change'):
                x,y=[log[k] for k in rule['args']]
                compatible(x,y)
                unit='%' if op=='pct_change' else (x.get('unit') or y.get('unit'))
                if unit=='%' and op=='-':unit='pp'
                if unit and rule.get('unit',unit)!=unit:raise ValueError('derived unit mismatch '+name)
                if unit:rule=dict(rule,unit=unit)
            if (op=='/' and b==0) or (op=='pct_change' and a==0):raise ValueError('zero denominator '+name)
            if op=='pct_change':v=(b-a)*100/a
            else:v={'+':operator.add,'-':operator.sub,'*':operator.mul,'/':operator.truediv}[op](a,b)
            if 'places' in rule and (type(rule['places']) is not int or not 0<=rule['places']<=24):
                raise ValueError('places must be 0..24')
            if 'places' in rule:v=v.quantize(Decimal(1).scaleb(-rule['places']),rounding=ROUND_HALF_UP)
            val=format(v,'f')
        else:
            raw=reference(rule,cache)
            if not rule.get('locator'):raise ValueError('provide locator for '+name)
            if 'grid' in rule:
                from grid import lookup
                val,cell_context=lookup(rule,cache)
            elif 'cell' in rule:
                row,col=rule['cell']
                if min(row,col)<1:raise ValueError('one-based cell')
                import io
                sep=rule.get('delimiter','\t' if Path(rule['source']).suffix.lower() in ('.tsv','.xlsx') else ',')
                grid=list(csv.reader(io.StringIO(raw),delimiter=sep))
                if row>len(grid) or col>len(grid[row-1]):raise ValueError('cell out of range '+name)
                val=grid[row-1][col-1].strip()
                if not val:raise ValueError('empty cell '+name)
                if 'value' in rule and val!=str(rule['value']):raise ValueError('cell mismatch '+name)
            else:
                quote=rule['quote'];val=str(rule['value'])
                literal=val
                if rule.get('unit')=='%' and not val.endswith('%'):
                    literal=val+'%' if val+'%' in quote else val+' %'
                if not quote or not exact_phrase(quote,raw) or not exact_phrase(literal,quote):
                    raise ValueError('unverified literal '+name+' at '+rule['locator'])
        values[name]=val
        log[name]=dict(rule,resolved=val)
        if 'source' in rule:
            log[name]['context']=cell_context or source_context(name,rule,val,grid)
            path=Path(rule['source'])
            if path not in hashes:hashes[path]=sha(path.read_bytes())
            log[name]['sha256']=hashes[path]
    def expand(x):
        if isinstance(x,str):return re.sub(r'\{\{([A-Za-z_]\w*)\}\}',lambda m:values[m[1]],x)
        if isinstance(x,list):return [expand(v) for v in x]
        if isinstance(x,dict):return {k:expand(v) for k,v in x.items()}
        return x
    edit_sources={}
    if plan.get('edits'):
        for op in plan['edits']:
            edit_sources.setdefault(op['page'],[]).extend(re.findall(r'\{\{([A-Za-z_]\w*)\}\}',str(op.get('new',''))))
        plan['edits']=expand(plan['edits'])
    from story import discrepancies
    contradictions=discrepancies(plan,log)
    for page_no,p in enumerate(plan['pages'],1):
        if 'binding_targets' in p:
            raise ValueError('use the unexpanded input plan, not the evidence export')
        used={k:v for k,v in p.items() if k in ('items','claim','notes','uncertainty','attribution')}
        direct=list(dict.fromkeys(re.findall(r'\{\{([A-Za-z_]\w*)\}\}',json.dumps(used,ensure_ascii=False))))
        for key in edit_sources.get(page_no,[]):
            if key not in direct:direct.append(key)
        expanded=expand(p)
        targets=bind_positions(p,expanded)
        p.update(expanded)
        if targets:p['binding_targets']=targets
        for name in check_comparison(p,log) or []:
            if name not in direct:direct.append(name)
        for key in direct:
            for arg in log[key].get('args',[]):
                if arg not in direct:direct.append(arg)
        for record in contradictions:
            if page_no in record['pages'] or set(record['values']).intersection(direct):
                p.setdefault('source_conflicts',[]).append(record)
                for name in record['values']:
                    if name not in direct:direct.append(name)
        if direct:p['bound_values']={k:log[k] for k in direct}
        for key in direct:
            if 'source' in log[key] and not any(e.get('source')==log[key]['source'] and e.get('locator')==log[key]['locator'] and e.get('page')==log[key].get('page') and e.get('ref')==log[key].get('ref') and (e.get('ref') or e.get('quote')==log[key].get('quote')) for e in p.setdefault('evidence',[])):
                p['evidence'].append(log[key])
    return log

def evidence_numbers(s,details,issues):
    """Treat explicit references as addresses. Never use their digits to support a finding."""
    sources={Path(d['source']).name.casefold():set() for d in details if d.get('source')}
    allowed=set()
    for e in details:
        if not e.get('source') or 'sha256' not in e:continue
        if e.get('page'):sources[Path(e['source']).name.casefold()].add(e['page'])
        for match in FIGREF.finditer(str(e.get('locator',''))+' '+str(e.get('quote','') if e.get('quote_found') else '')):
            allowed.add(ref_id(match))
    def check_page(m):
        pages=sources.get(m[1].casefold(),set()) if m[1] else set().union(*sources.values())
        if int(m[2] or m[3]) not in pages:issues.append('check cited page '+m[0])
        return ' '
    def check_figure(m):
        if ref_id(m) not in allowed:issues.append('check figure/table locator '+m[0])
        return ' '
    s=re.sub(r'(?i)(?:([^\s,，。;；、/()（）]+?\.(?:pdf|pptx|potx))\s*)?(?:第\s*([0-9]+)\s*页|\bp(?:age)?\.\s*(\d+)\b)',check_page,s)
    return nums(FIGREF.sub(check_figure,s))

FIGREF=re.compile(r'(?i)(图|表|\bfig(?:ure)?\.?|\btab(?:le)?\.?)\s*([sS]?[0-9]+(?:[a-z]|\s*[（(][a-z][）)])?)(?![\d.]?\d|\.\d|[a-z])')
def ref_id(m):
    return ('table' if m[1].lower().startswith(('表','tab')) else 'figure',re.sub(r'[^a-z0-9]','',m[2].lower()))

def spoken_text(page,issues):
    value=str(page.get('notes',''))
    m=re.match(r'^\s*(?:【(\d+(?:\.\d+)?)\s*(?:秒|s)】|\[(\d+(?:\.\d+)?)\s*(?:秒|s)\])\s*',value)
    if not m:return value
    if float(m[1] or m[2])!=page.get('seconds'):
        issues.append('notes duration differs from planned seconds')
        return value
    return value[m.end():]

def assess(plan,slides=None,cache=None):
    from story import trace_page,study
    if cache is None:cache={}
    records=[];flags=[];total=0;hashes={}
    if not plan.get('pages'):flags.append('empty page plan')
    if plan.get('expected_count',len(plan['pages']))!=len(plan['pages']):flags.append('planned slide count')
    if slides is not None and len(slides)!=len(plan['pages']):flags.append('actual slide count')
    for i,p in enumerate(plan['pages'],1):
        issues=positions(p);supported=set();details=[]
        for k in ['role','claim','notes','evidence','uncertainty']:
            if not p.get(k) or not str(p[k]).strip():issues.append('missing '+k)
        seconds=p.get('seconds')
        if type(seconds) not in (float,int) or not math.isfinite(seconds) or seconds<=0:
            issues.append('require positive seconds')
        else:total+=seconds
        for e in p.get('evidence',[]):
            entry=dict(e);details.append(entry)
            if not e.get('locator'):issues.append('missing locator')
            try:
                path=Path(e['source'])
                if path.suffix.lower() in ('.jpg','.jpeg','.png','.tif','.tiff','.svg') and not e.get('quote'):
                    raw=''
                else:raw=reference(e,cache)
                if path not in hashes:hashes[path]=sha(path.read_bytes())
                if entry.get('sha256',hashes[path])!=hashes[path]:issues.append('source digest changed '+path.name)
                entry['sha256']=hashes[path]
                # A plan's own locator cannot independently authenticate the figure it names.
                requested={ref_id(m) for m in FIGREF.finditer(str(e.get('locator','')))}
                if requested and path.suffix.lower() in ('.pdf','.txt','.md','.docx','.pptx','.potx'):
                    found={ref_id(m) for m in FIGREF.finditer(raw)}
                    entry['identifier_check']={'requested':sorted(requested),'seen_on_page':sorted(found)}
                    for kind,key in sorted(requested-found):
                        issues.append(f'check {kind} {key} on source page (label not found): {path.name}')
                if e.get('quote'):
                    entry['quote_found']=exact_phrase(e['quote'],raw)
                    if not entry['quote_found']:issues.append('quote mismatch '+str(e.get('locator')))
                    else:supported.update(nums(FIGREF.sub(' ',e['quote'])))
                elif 'cell' not in e:
                    entry['manual_check']='inspect cited region, units and panel'
            except Exception as ex:issues.append('source '+str(ex))
        for key,ref in p.get('bound_values',{}).items():
            if 'source' in ref and hashes.get(Path(ref['source']))!=ref.get('sha256'):
                issues.append('source changed after binding '+key)
            else:
                supported.update(nums(ref['resolved']))
                if ref.get('context',{}).get('value_box'):
                    supported.update(nums(ref['context']['row']))
                    supported.update(nums(ref['context']['column']))
                if ref.get('unit')=='%':supported.update(nums(str(ref['resolved']).rstrip('%')+'%'))
        if slides is not None and i<=len(slides):
            issues.extend(actual_objects(p,slides[i-1]))
            s=slides[i-1];visible='\n'.join(x['text'] for x in s['shapes'] if x.get('type') not in ('sldNum','dt','ftr'))
        else:
            visible='\n'.join(str(x.get('text',''))+'\n'+'\n'.join(str(v) for row in x.get('table',[]) for v in row) for x in p.get('items',[]) if x.get('role') not in ('folio','footer'))
        chart_text='\n'.join(str(value) for item in p.get('items',[]) for series in item.get('series',[]) for pair in series for value in pair)
        for item in p.get('items',[]):
            if item.get('role')=='footer':evidence_numbers(item.get('text',''),details,issues)
        seen=evidence_numbers('\n'.join([visible,chart_text,spoken_text(p,issues)]+[str(p.get(k,'')) for k in ('claim','uncertainty')]),details,issues)
        unmatched=sorted(seen-supported)
        if unmatched:issues.append('trace or explain numbers '+', '.join(unmatched))
        story=trace_page(p,details,issues)
        records.append(dict(page=i,role=p.get('role'),claim=p.get('claim'),seconds=p.get('seconds'),evidence=details,
                       bindings=p.get('bound_values',{}),numeric_tokens=sorted(seen),unmatched=unmatched,story=story,flags=list(dict.fromkeys(issues))))
    if total>plan.get('seconds',total):flags.append('overtime')
    coverage=study(plan,records,cache)
    flags.extend(coverage['flags'])
    return dict(flags=flags,pages=records,seconds=total,coverage=coverage,outline=outline(plan),requires_human_judgment='Check meaning, figure labels, units, sign, population, conditions, precision and uncertainty.')

def prepare(plan,out,*,content_only=False,pin=None):
    from story import resolve
    if pin and Path(pin).exists():raise ValueError('preserve previous pinned plan')
    src=deepcopy(plan) if pin else None
    cache={};resolve(plan,cache)
    if pin:
        # Preserve the unexpanded variables, plus source digests and the actual quotations.
        for key,item in plan.get('refs',{}).items():
            if item.get('lines'):src['refs'][key]=item
        for key,item in src.get('bindings',{}).items():
            if item.get('lines') and not item.get('ref'):src['bindings'][key]=plan['bindings'][key]
        for p,new in zip(src['pages'],plan['pages']):
            if isinstance(p.get('evidence'),list):
                for j,e in enumerate(p['evidence']):
                    if isinstance(e,dict) and e.get('lines') and not e.get('ref'):p['evidence'][j]=new['evidence'][j]
    bindings(plan,cache)
    if pin:
        from contract import digest
        files=set(plan.get('sources',{}).values())
        for obj in [*plan.get('refs',{}).values(),*plan.get('bindings',{}).values(),
                    *(e for page in plan['pages'] for e in page.get('evidence',[]))]:
            if obj.get('source'):files.add(obj['source'])
        src['source_hashes']={f:digest(f) for f in sorted(files)}
        save(pin,src)
    from layout import assign
    report=assess(plan,cache=cache)
    save(out.with_suffix('.check.json'),report)
    print('total seconds',report['seconds'],'flags',report['flags'],[(r['page'],r['flags']) for r in report['pages'] if r['flags']])
    if not content_only:assign(plan)
    save(out,plan)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('input',type=Path);ap.add_argument('output',type=Path)
    ap.add_argument('--content-only',action='store_true',help='assess evidence before template layout')
    ap.add_argument('--pin',type=Path,help='save an unexpanded plan with file hashes and verified line text')
    a=ap.parse_args()
    if a.input.resolve()==a.output.resolve():raise ValueError('retain the unexpanded plan')
    from contract import read
    if a.pin and a.pin.resolve() in (a.input.resolve(),a.output.resolve(),a.output.with_suffix('.check.json').resolve()):ap.error('choose a different pinned filename')
    prepare(read(a.input),a.output,content_only=a.content_only,pin=a.pin)
