"""Source context, narrative and object-level checks. Only standard library modules."""
import re, unicodedata
from sheets import number
from collections import Counter

def clean(s):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(s))).replace('−','-')

def source_context(key,rule,value,grid=None):
    """Prefer explicit labels. Reject ambiguous prose rather than pick an arbitrary number."""
    group,header,unit=(str(rule.get(k,'')) for k in ('group','header','unit'))
    if grid is not None:
        r,c=rule['cell']
        gcol=rule.get('group_col',1); hrow=rule.get('header_row',1)
        if min(gcol,hrow)<1:raise ValueError('one-based labels '+key)
        try:g,h=grid[r-1][gcol-1].strip(),grid[hrow-1][c-1].strip()
        except IndexError:raise ValueError('missing row or column label '+key)
        if group and clean(group)!=clean(g):raise ValueError(f'{key} group expected {group}, found {g}')
        if header and clean(header)!=clean(h):raise ValueError(f'{key} header expected {header}, found {h}')
        if unit and not has_unit(h,unit) and not has_unit(value,unit):
            raise ValueError(f'{key} cannot verify unit {unit} in cell or header')
        return dict(row=g,column=h)
    if not group and not unit:return {}
    excerpt=unicodedata.normalize('NFKC',rule['quote']).replace('−','-')
    numeric=r'(?<![\d.])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?'
    if group:
        label=unicodedata.normalize('NFKC',group)
        pattern=(r'(?<![a-zA-Z0-9_])' if label[0].isascii() and label[0].isalnum() else '')+re.escape(label)
        if label[-1].isascii() and label[-1].isalnum():pattern+=r'(?![a-zA-Z_])'
        hits=list(re.finditer(pattern,excerpt))
        if len(hits)!=1:raise ValueError(f'{key} require one group label {group} in quote')
        excerpt=excerpt[hits[0].end():].lstrip()
        match=re.search(numeric,excerpt)
        if not match or re.search(r'[。；;\n]',excerpt[:match.start()]) or clean(match[0])!=clean(value).rstrip('%'):
            raise ValueError(f'{key} group {group} does not lead to {value}')
    else:
        match=next((m for m in re.finditer(numeric,excerpt) if clean(m[0])==clean(value).rstrip('%')),None)
    # Keep the boundary between a unit and the next English word. Never turn "ms per"
    # into "msper", or accept a prefix such as "m" in "ms" or "m/s".
    if unit and (not match or not re.match(unit_pattern(unit),excerpt[match.end():].lstrip())):
        raise ValueError(f'{key} missing or wrong source unit {unit}')
    return dict(group=group,unit=unit)

def unit_pattern(unit):
    parts=unicodedata.normalize('NFKC',str(unit)).replace('−','-').split()
    return r'\s+'.join(map(re.escape,parts))+r'(?![A-Za-z0-9µμ/%²³]|(?:\s*[/·]\s*)[A-Za-zµμ]|\s*(?:\^|\*\*)|[-−]\d)'

def has_unit(text,unit):
    return bool(re.search(r'(?<![A-Za-zµμ])'+unit_pattern(unit),unicodedata.normalize('NFKC',str(text)).replace('−','-')))

def compatible(a,b):
    for field in ('unit','metric','condition'):
        if a.get(field) and b.get(field) and clean(a[field])!=clean(b[field]):
            raise ValueError('incompatible '+field+' for comparison')

def check_comparison(p,log):
    spec=p.get('comparison')
    if not spec:return
    lk,rk=spec['left'],spec['right']
    left,right=log[lk],log[rk]
    compatible(left,right)
    a,b=number(left['resolved']),number(right['resolved'])
    actual='>' if a>b else '<' if a<b else '='
    if spec['relation']!=actual:raise ValueError(f'comparison mismatch {lk} {actual} {rk}')
    if spec.get('difference'):
        diff=log[spec['difference']]
        if diff.get('op')!='-' or set(diff['args'])!={lk,rk} or number(diff['resolved'])!=abs(a-b):
            raise ValueError('difference must use the declared pair, larger minus smaller, without rounding')
    return [lk,rk]+([spec['difference']] if spec.get('difference') else [])

ALIASES={'秒':'s','秒钟':'s','毫秒':'ms','seconds':'s','second':'s','sec':'s','minutes':'min','minute':'min',
         '分钟':'min','小时':'h','hours':'h','摄氏度':'°C','华氏度':'°F','百分点':'pp','个百分点':'pp',
         '百分比':'%','percentage points':'pp','percentage point':'pp','克':'g','千克':'kg','米':'m','厘米':'cm'}
UNITS=set(ALIASES)|set(ALIASES.values())|set('s ms µs ns min h kg g mg µg μg m mm cm km nm µm mL L V mV kW W Hz kHz MPa Pa K °C °F % pp px dB m/s km/h m/s2 mg/L g/L mol/L μL'.split())

def unit_mismatch(header,rule):
    unit=rule.get('unit','')
    if not unit or has_unit(header,unit):return False
    parts=re.findall(r'[(（\[]([^()（）\[\]]+)[)）\]]',str(header))
    return any(p in UNITS and ALIASES.get(p,p)!=ALIASES.get(unit,unit) for p in parts)

def display_issues(p):
    """Flag a small vocabulary of direct comparisons. Never infer broad causal meaning."""
    issues=[];refs=p.get('bound_values',{});spec=p.get('comparison',{})
    for entry in p.get('binding_targets',[]):
        raw=unicodedata.normalize('NFKC',entry.get('pattern',''))
        for match in re.finditer(r'\{\{(\w+)\}\}',raw):
            k=match[1];rule=refs.get(k,{});unit=clean(rule.get('unit',''))
            tail=raw[match.end():].lstrip()
            if unit:
                known=sorted(UNITS|{unit},key=lambda s:(-len(s),s))
                got=next((u for u in known if tail.startswith(u) and not re.match(r'[A-Za-z/]',tail[len(u):])),None)
                # A single, documented temperature notation may be reviewed separately;
                # other units or numerical conversions need independent values.
                degree_note=(unit in ('C','F') and got=='°'+unit and rule.get('display_unit')==got
                             and str(rule.get('unit_note','')).strip())
                if got and ALIASES.get(got,got)!=ALIASES.get(unit,unit) and not degree_note:
                    issues.append(f"{entry['field']} {k} display unit {got}, expected {unit}")
                elif tail.startswith(unit) and re.match(r'(?:\^|\*\*|\d|[-−]\d)',tail[len(unit):]):
                    issues.append(f"{entry['field']} {k} check displayed exponent for {unit}")
            # In a direct statement bind a group next to its own number, even if both
            # numbers are otherwise valid somewhere on this page.
            if rule.get('group') and entry['field'] in ('text','claim','notes','uncertainty'):
                fragment=raw[:match.start()].rstrip()
                expected=rule.get('display_group',rule['group'])
                for other in refs.values():
                    name=other.get('display_group',other.get('group',''))
                    if not name or name==expected or (rule.get('metric') and rule.get('metric')!=other.get('metric')):continue
                    edge=r'(?<![A-Za-z0-9_])' if name[0].isascii() else ''
                    if re.search(edge+re.escape(name)+r'\s*(?:为|是|约为|为约|[:：=]|was|is|had|scored|at)?\s*$',fragment):
                        if not re.search(r'比|较|versus|than|\bvs\.?\s',fragment[-40:],re.I):
                            issues.append(f"{entry['field']} {k} follows group {name}, expected {expected}")
                            break
            if k!=spec.get('difference') or entry['field'] not in ('claim','text','notes','uncertainty'):continue
            left,right=[refs[name] for name in (spec['left'],spec['right'])]
            prefix=re.split(r'[。;；!?！？\n]',raw[:match.start()])[-1].casefold()
            labels=[r.get('display_group',r.get('group','')).casefold() for r in (left,right)]
            groups=[]
            for i,label in enumerate(labels):
                if not label:continue
                pattern=re.escape(label)
                if label.isascii():pattern=r'(?<![a-z0-9])'+pattern+r'(?![a-z0-9])'
                m=re.search(pattern,prefix)
                if m:groups.append((m.start(),i))
            if not groups:continue
            if len(groups)>1 and not re.search(r'比|\bthan\b',prefix):continue
            indicators=re.findall(r'高出|低了|高了|低出|高于|低于|多出|少了|少用|多用|增加|减少|降低|上升|下降|[高低多少](?=\s*$)|\b(?:higher|lower|more|less|greater|fewer)\b',
                                  prefix+' '+tail[:20].casefold() if prefix.isascii() else prefix)
            if len(indicators)!=1:continue
            positive=indicators[0] in ('高出','高了','高于','多出','多用','增加','上升','高','多','higher','more','greater')
            subject=min(groups)[1]
            higher=spec['relation']==('>' if subject==0 else '<')
            if spec['relation']=='=' or positive!=higher:issues.append(f"{entry['field']} review direction for {labels[subject]}: {indicators[0]}")
    return issues

def bind_positions(raw,expanded):
    """Preserve original literal context as well as the binding names."""
    records=[]
    def add(src,dst,field,**where):
        keys=re.findall(r'\{\{([A-Za-z_]\w*)\}\}',str(src))
        if keys:records.append(dict(field=field,keys=keys,expected=str(dst),pattern=str(src),**where))
    for k in ('claim','notes','uncertainty'):
        if k in raw:add(raw[k],expanded[k],k)
    for i,(src,dst) in enumerate(zip(raw.get('items',[]),expanded.get('items',[]))):
        if 'text' in src:add(src['text'],dst['text'],'text',item=i)
        for j,pairs in enumerate(src.get('series',[])):
            for n,(label,value) in enumerate(pairs):
                x,y=dst['series'][j][n]
                add(value,y,'point',item=i,series=j,point=n,label=x)
        for r,row in enumerate(src.get('table',[])):
            for c,cell in enumerate(row):
                add(cell,dst['table'][r][c],'cell',item=i,row=r,col=c,
                    label=dst['table'][r][0],header=dst['table'][0][c])
    return records

def positions(p):
    issues=display_issues(p)
    for x in p.get('binding_targets',[]):
        k=x['field'];keys=x['keys'];where=','.join(keys)+' '+k
        try:
            if k=='cell':
                t=p['items'][x['item']]['table'];r=x['row'];c=x['col']
                where+=f' R{r+1}C{c+1}'
                value=t[r][c]
                for name in keys:
                    ref=p['bound_values'][name]
                    label=ref.get('display_group',ref.get('group',x['label']))
                    head=ref.get('display_header',ref.get('header',x['header']))
                    if c and clean(t[r][0])!=clean(label):issues.append(f'{where} expected row {label}, got {t[r][0]}')
                    if r and clean(t[0][c])!=clean(head):issues.append(f'{where} expected header {head}, got {t[0][c]}')
                    if r and unit_mismatch(t[0][c],ref):issues.append(f'{where} check table header unit against {ref["unit"]}')
            elif k=='point':
                item=p['items'][x['item']]
                label,value=item['series'][x['series']][x['point']]
                for name in keys:
                    ref=p['bound_values'][name]
                    expected=ref.get('display_group',ref.get('group',x['label']))
                    if clean(label)!=clean(expected):
                        issues.append(f'{where} expected category {expected}, got {label}')
                    if unit_mismatch(item.get('axis',''),ref):issues.append(f'{where} check chart axis unit against {ref["unit"]}')
            elif k=='text':value=p['items'][x['item']]['text']
            else:value=p[k]
            if clean(value)!=clean(x['expected']):issues.append('changed bound '+where)
        except (KeyError,IndexError,TypeError):issues.append('missing bound '+where)
    return issues

def outline(plan):
    """Reading-time estimates are advisory. No scientific verdict from text patterns."""
    rows=[];titles=Counter()
    for i,p in enumerate(plan['pages'],1):
        title=next((s.get('text') for s in p.get('items',[]) if s['role'] in ('title','cover')),None)
        if title:titles[clean(title)]+=1
        notes=p.get('notes','')
        seconds=round(len(re.findall(r'[\u3400-\u9fff]',notes))*60/260+len(re.findall(r'[a-zA-Z0-9]+(?:[-.][a-zA-Z0-9]+)*',notes))*60/135,1)
        hints=[];budget=p.get('seconds') if type(p.get('seconds')) in (float,int) else 0
        if not p.get('role'):hints.append('assign slide role')
        if title and clean(title).lower() in {'methods','results','discussion','conclusion','研究结果','结果','实验结果','方法','结论','讨论'}:hints.append('replace topic heading with supported takeaway if allowed')
        if seconds>budget*1.2 and budget:hints.append('rehearse or shorten notes')
        if p.get('claim_type')=='causal' and not p.get('causal_basis'):hints.append('supply identification argument or weaken causal claim')
        if not p.get('uncertainty'):hints.append('check scope and uncertainty')
        rows.append(dict(page=i,role=p.get('role'),title=title,claim=p.get('claim'),claim_type=p.get('claim_type'),
                         seconds=budget,estimated_speech_seconds=seconds,uncertainty=p.get('uncertainty'),hints=hints))
    for row in rows:
        if row['title'] and titles[clean(row['title'])]>1:row['hints'].append('check repeated title')
    return dict(audience=plan.get('audience'),sequence=rows)

def actual_objects(page,slide):
    """Compare table positions and text in the correct object, not anywhere on the slide."""
    issues=[]
    for i,item in enumerate(page.get('items',[])):
        if 'table' not in item and 'text' not in item:continue
        if 'id' in item:matches=[s for s in slide['shapes'] if s['id']==str(item['id'])]
        elif 'idx' in item:matches=[s for s in slide['shapes'] if s.get('idx')==item['idx']]
        else:matches=[s for s in slide['shapes'] if s['id']==str(i+2) and s['name']==item['role']]
        if len(matches)!=1:
            issues.append('check object identity '+item['role']);continue
        shape=matches[0]
        if 'text' in item and clean(shape['text'])!=clean(item['text']):issues.append('object text mismatch '+shape['id'])
        if 'table' not in item:continue
        got=shape.get('rows',[]);expected=item['table']
        if [len(r) for r in got]!=[len(r) for r in expected]:
            issues.append('table size mismatch '+shape['id']);continue
        for r,row in enumerate(expected):
            for c,val in enumerate(row):
                if clean(val)!=clean(got[r][c]):issues.append(f"table {shape['id']} R{r+1}C{c+1} expected {val}, got {got[r][c]}")
    return issues
