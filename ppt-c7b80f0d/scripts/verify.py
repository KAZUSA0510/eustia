"""Focused OPC and presentation checks. Not a complete Office schema validator."""
from deck import CT,NS,P,package,parse,q,rp,relations,target,inventory,load,save,sha,notes_text,text
from checks import clean,actual_objects
from sheets import number
from urllib.parse import unquote
from decimal import Decimal,InvalidOperation
from pathlib import Path
from collections import Counter
import posixpath as pp, argparse, sys

C='{http://schemas.openxmlformats.org/drawingml/2006/chart}'
def structural(d):
    issues=[]
    manifest=parse(d[CT])
    types={unquote(e.get('PartName','')).lstrip('/'):e.get('ContentType') for e in manifest if 'PartName' in e.attrib}
    defaults={e.get('Extension','').lower() for e in manifest if 'Extension' in e.attrib}
    for name,blob in d.items():
        if name==CT:continue
        if name not in types and name.rsplit('.',1)[-1].lower() not in defaults:issues.append('unknown content type '+name)
        if not name.endswith(('.xml','.rels')):continue
        try:node=parse(blob)
        except Exception as e:
            issues.append('malformed '+name+' '+str(e));continue
        if name.endswith('.rels'):
            f=pp.join(pp.dirname(pp.dirname(name)),pp.basename(name)[:-5])
            ids=set()
            for rel in node:
                rid=rel.get('Id')
                if not rid or rid in ids:issues.append('relationship id '+name+' '+str(rid))
                ids.add(rid)
                if rel.get('TargetMode')=='External':continue
                t=target(f,rel.get('Target','').split('#')[0])
                if t not in d and unquote(t) not in d:issues.append('missing part '+name+' -> '+t)
            continue
        if not name.startswith('ppt/'):continue
        ids={r.get('Id') for r in parse(d[rp(name)])} if rp(name) in d else set()
        for el in node.iter():
            for key,val in el.attrib.items():
                if key.startswith('{'+NS['r']+'}') and val and val not in ids:issues.append('unresolved '+name+' '+val)
        if name==P:
            slide_ids=[x.get('id') for x in node.findall('p:sldIdLst/p:sldId',NS)]
            if len(slide_ids)!=len(set(slide_ids)):issues.append('duplicate slide ID')
        if name.startswith('ppt/slides/'):
            ids=Counter(x.get('id') for x in node.iter(q('p:cNvPr')))
            issues.extend(f'duplicate object {name} id={k}' for k,n in ids.items() if n>1)
            for data in node.iter(q('a:graphicData')):
                if data.find(q('a:tbl')) is not None and data.get('uri')!='http://schemas.openxmlformats.org/drawingml/2006/table':
                    issues.append('invalid table URI '+name)
            links=list(relations(d,name).values())
            if len([k for k in links if '/slideLayouts/' in k])!=1:issues.append('layout count '+name)
            for notes in (l for l in links if '/notesSlides/' in l):
                if name not in relations(d,notes).values():issues.append('incorrect notes backlink '+name)
    return sorted(set(issues))

def chart_data(d,f):
    xml=parse(d[f])
    def points(ser,key):
        sub=ser.find(C+key)
        if sub is None:return {}
        return {n.get('idx'):n.findtext(C+'v','') for n in sub.iter(C+'pt')}
    series=[]
    for ser in xml.iter(C+'ser'):
        x=points(ser,'cat') or points(ser,'xVal')
        y=points(ser,'val') or points(ser,'yVal')
        label=next((el.text for el in ser.findall('.//'+C+'tx//'+C+'v')),'')
        series.append(dict(name=label,labels=x,values=y,indices=sorted(set(x)|set(y),key=int)))
    books=[sha(d[t]) for t in relations(d,f).values() if '/embeddings/' in t and t in d]
    return dict(series=series,workbooks=books)

def workbook_check(d,part,issues):
    """Compare simple contiguous chart references with cells, without recalculating formulas."""
    from io import BytesIO
    import re
    doc=parse(d[part])
    external=doc.find(C+'externalData')
    if external is None:
        issues.append('confirm editable chart data, no embedded workbook '+part)
        return []
    file=relations(d,part).get(external.get(q('r:id')))
    cells=[]; sheets={}
    X='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    def col(x):
        n=0
        for ch in x:n=26*n+ord(ch)-64
        return n
    def addr(x,y):
        k=''
        while x:x,c=divmod(x-1,26);k=chr(65+c)+k
        return k+str(y)
    try:
        if not file or not file.lower().endswith('.xlsx'):raise ValueError('unsupported externalData')
        book=package(BytesIO(d[file]))
        strings=[''.join(t.text or '' for t in v.iter(X+'t')) for v in parse(book['xl/sharedStrings.xml'])] if 'xl/sharedStrings.xml' in book else []
        rel=relations(book,'xl/workbook.xml')
        for sheet in parse(book['xl/workbook.xml']).iter(X+'sheet'):
            name=sheet.get('name')
            lookup=sheets[name]={}
            for c in parse(book[rel[sheet.get(q('r:id'))]]).iter(X+'c'):
                value=c.findtext(X+'v','')
                if c.get('t')=='s':value=strings[int(value)]
                if c.get('t')=='inlineStr':value=''.join(t.text or '' for t in c.iter(X+'t'))
                lookup[c.get('r')]=(value,c.find(X+'f') is not None)
        for ser in doc.iter(C+'ser'):
            for ref in ser.iter():
                if ref.tag not in (C+'numRef',C+'strRef'):continue
                formula=ref.findtext(C+'f','')
                title,_,span=formula.rpartition('!')
                name=title.strip("'").replace("''","'")
                match=re.fullmatch(r'([A-Z]+)([0-9]+)(?::([A-Z]+)([0-9]+))?',span.replace('$',''))
                if not match or name not in sheets:
                    issues.append('manual workbook reference '+formula);continue
                a,b,c,e=match.groups()
                x,y,x2,y2=col(a),int(b),col(c or a),int(e or b)
                if x>x2 or y>y2 or (x!=x2 and y!=y2) or x2-x+y2-y>10000:
                    issues.append('manual range '+formula);continue
                values={int(p.get('idx')):p.findtext(C+'v','') for p in ref.iter(C+'pt')}
                count=1+x2-x+y2-y
                if any(k>=count or k<0 for k in values):issues.append('cache length '+formula)
                for k in range(count):
                    key=addr(x+k*(x2!=x),y+k*(y2!=y))
                    val,is_formula=sheets[name].get(key,('',False))
                    cached=values.get(k,'')
                    same=val==cached
                    if not same and ref.tag==C+'numRef':
                        try:same=Decimal(val)==Decimal(cached)
                        except InvalidOperation:pass
                    cells.append(dict(sheet=name,cell=key,workbook=val,cache=cached,match=same,formula=is_formula))
                    if not same:issues.append('workbook mismatch '+name+'!'+key)
                    if is_formula:issues.append('verify formula and recalculate '+name+'!'+key)
        if not cells:issues.append('no checked workbook cells '+part)
    except Exception as e:issues.append('check workbook manually '+str(e))
    return cells


def charts(d,s,p,issues):
    charts=[]
    for item in p.get('items',[]):
        if 'series' in item:charts.extend(item['series'])
    actual=[]
    tree=parse(d[s['path']])
    for chart in tree.iter(C+'chart'):
        f=s['links'].get(chart.get(q('r:id')))
        if f not in d:
            issues.append('missing chart target');continue
        detail=chart_data(d,f)
        actual.append(dict(part=f,worksheet_cells=workbook_check(d,f,issues),**detail))
        for j,ser in enumerate(detail['series'],1):
            if not ser['values']:issues.append(f'{f} series {j} no cached values')
            if ser['labels'] and set(ser['labels'])!=set(ser['values']):issues.append(f'{f} series {j} inspect missing data')
    series=[z for rec in actual for z in rec['series']]
    names=[name for item in p.get('items',[]) for name in item.get('names',[])]
    if names and [clean(s['name']) for s in series]!=[clean(n) for n in names]:
        issues.append('chart series name mismatch')
    if charts and len(charts)!=len(series):issues.append('expected chart series count')
    for j,(exp,a) in enumerate(zip(charts,series),1):
        if len(exp)!=len(a['indices']):issues.append(f'series {j} length')
        for i,(k,pair) in enumerate(zip(a['indices'],exp),1):
            x,y=pair
            try:match=number(y)==number(a['values'].get(k,''))
            except (InvalidOperation,ValueError):match=False
            if clean(x)!=clean(a['labels'].get(k,'')) or not match:issues.append(f'series {j} point {i} expected {x} = {y}')
    if actual and not charts:issues.append('review chart labels and values against sources (no series declared)')
    return actual

def expectations(page,slide,issues):
    """Check declared, pre-build acceptance examples on the reopened slide."""
    from evidence import exact_phrase
    e=page.get('expect')
    if not e:return []
    if not isinstance(e,dict):return [dict(manual=e)]
    shows=[s.get('text','') for s in slide['shapes'] if s.get('text')]
    spoken=[s.get('text','') for group in slide.get('notes_shapes',[]) for s in group if s.get('type')=='body']
    # Separate spoken guidance from appended source labels and qualifications.
    lines=len(str(page.get('notes','')).splitlines())
    speech=['\n'.join(v.splitlines()[:lines]) for v in spoken]
    refs=[v.get('ref') for v in page.get('evidence',[]) if v.get('ref')]
    counts={'table':sum(bool(s.get('rows')) for s in slide['shapes']),
            'image':sum(s['kind']=='pic' for s in slide['shapes']),
            'chart':sum(len(s.get('chart_parts',[])) for s in slide['shapes']),
            'title':sum(s.get('type') in ('title','ctrTitle') for s in slide['shapes'])}
    details=[]
    for kind,targets in e.items():
        if kind=='objects' and isinstance(targets,dict):
            for k,expected in targets.items():
                found=counts.get(k)
                ok=found is not None and found==expected
                details.append(dict(test=k,expected=expected,observed=found,ok=ok))
                if not ok:issues.append(f'expected {k} count {expected}, observed {found}')
            continue
        if kind not in ('visible','spoken','exclude','refs'):
            details.append(dict(manual={kind:targets}));continue
        for target in targets if isinstance(targets,list) else [targets]:
            haystack=shows if kind=='visible' else speech if kind=='spoken' else shows+speech
            hits=[i for i,v in enumerate(haystack,1) if exact_phrase(str(target),v)]
            ok=bool(hits)
            if kind=='refs':ok=target in refs
            if kind=='exclude':ok=not hits
            details.append(dict(test=kind,expected=target,observed=refs if kind=='refs' else hits,ok=ok))
            if not ok:issues.append(f'review page requirement {kind} {target}')
    return details

def verify(data,plan,info=None):
    report={'flags':structural(data),'pages':[]}
    if report['flags']:return report
    info=info or inventory(data)
    if len(info['slides'])!=len(plan['pages']) or len(info['slides'])!=plan.get('expected_count',len(plan['pages'])):
        report['flags'].append('actual page count differs from plan')
    sources={}
    for i,(p,s) in enumerate(zip(plan['pages'],info['slides']),1):
        issues=[];chart=charts(data,s,p,issues)
        if 'layout' in p:
            layout=info['layouts'].get(str(p['layout']))
            if not layout or layout['path'] not in s['links'].values():issues.append('layout differs from plan')
        notes=[obj['text'] for group in s['notes_shapes'] for obj in group if obj.get('type')=='body']
        if len(notes)!=1 or not p.get('notes'):issues.append('missing or ambiguous speaker notes')
        elif not plan.get('edits') or any(e.get('sync') and e['page']==i for e in plan.get('edits',[])):
            if clean(notes[0])!=clean(notes_text(plan,p)):issues.append('speaker notes, sources or qualification differ')
        elif clean(p['notes']) not in clean(notes[0]):issues.append('edited notes differ')
        issues+=actual_objects(p,s)
        for j,item in enumerate(p.get('items',[]),2):
            if 'image' not in item:continue
            pic=next((z for z in s['shapes'] if z['id']==str(item.get('id',j))),None)
            f=Path(item['image'])
            if not pic or not f.is_file() or sha(f.read_bytes()) not in pic['media_sha256']:
                issues.append('picture missing or changed '+item['role'])
        if not plan.get('edits'):
            for j,item in enumerate(p.get('items',[]),2):
                take=item.get('native')
                if not take:continue
                path=take['file']
                try:
                    if path not in sources:
                        src=package(path);sources[path]=(src,inventory(src)['slides'])
                    src,slides=sources[path];old=slides[take['page']-1]
                    frame=parse(src[old['path']]).findall('p:cSld/p:spTree/p:graphicFrame',NS)[take['frame']-1]
                    dest=next(z for z in parse(data[s['path']]).findall('p:cSld/p:spTree/*',NS)
                              if z.find('./*/p:cNvPr',NS) is not None and z.find('./*/p:cNvPr',NS).get('id')==str(j))
                    if frame.find('.//a:tbl',NS) is not None:
                        def rows(node):
                            from deck import text
                            return [[text(tc) for tc in r.findall('a:tc',NS)] for r in node.findall('.//a:tbl/a:tr',NS)]
                        if rows(frame)!=rows(dest):issues.append('native table differs from source at '+str(j))
                    for obj in frame.iter(C+'chart'):
                        rec=chart_data(src,old['links'][obj.get(q('r:id'))])
                        targets=[s['links'].get(z.get(q('r:id'))) for z in dest.iter(C+'chart')]
                        if not any(z['part'] in targets and z['series']==rec['series'] and z['workbooks']==rec['workbooks'] for z in chart):
                            issues.append('chart cache or embedded workbook differs from source')
                except Exception as ex:issues.append('native source unavailable '+str(ex))
        observed=expectations(p,s,issues)
        report['pages'].append(dict(page=i,flags=issues,charts=chart,requirements=observed))
    return report

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('pptx',type=Path)
    a.add_argument('--plan',type=Path)
    a.add_argument('--out',type=Path)
    args=a.parse_args();d=package(args.pptx)
    r=verify(d,load(args.plan)) if args.plan else dict(flags=structural(d),pages=[])
    if args.out:save(args.out,r)
    all_flags=r['flags']+[f"page {p['page']} {v}" for p in r['pages'] for v in p['flags']]
    print('package and chart flags',all_flags)
    sys.exit(int(bool(all_flags)))
