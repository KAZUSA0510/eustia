"""Focused OPC and presentation checks. Not a complete Office schema validator."""
from deck import CT,NS,P,package,parse,q,rp,relations,target,inventory,load,save,sha,notes_text,text
from checks import clean,actual_objects
from charts import linked_values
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
        problems,points=linked_values(d,f)
        issues.extend(f+' '+v for v in problems)
        detail['workbook_values_checked']=points
        actual.append(dict(part=f,**detail))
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
                    table=frame.find('.//a:tbl',NS)
                    if table is not None:
                        expected=[[text(cell) for cell in r.findall('a:tc',NS)] for r in table.findall('a:tr',NS)]
                        shape=next((z for z in s['shapes'] if z['id']==str(j)),{})
                        if shape.get('rows')!=expected:issues.append('native table content changed '+str(j))
                    for obj in frame.iter(C+'chart'):
                        rec=chart_data(src,old['links'][obj.get(q('r:id'))])
                        if not any(z['series']==rec['series'] and z['workbooks']==rec['workbooks'] for z in chart):
                            issues.append('chart cache or embedded workbook differs from source')
                except Exception as ex:issues.append('native source unavailable '+str(ex))
        report['pages'].append(dict(page=i,flags=issues,charts=chart))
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
