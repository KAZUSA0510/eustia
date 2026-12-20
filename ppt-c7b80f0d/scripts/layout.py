"""Resolve logical roles against real layout slots without silently making up boxes."""
from deck import inventory,package,checks,Path,imgsize,load,save
from itertools import chain
from math import isfinite
import argparse

def valid(b):
    return (isinstance(b,list) and len(b)==4 and all(type(u) in (float,int) and isfinite(u) for u in b)
            and min(b)>=0 and min(b[2:])>0 and max(b[i]+b[i+2] for i in (0,1))<=100.005)

def hits(a,b,size):
    return all((min(a[k]+a[k+2],b[k]+b[k+2])-max(a[k],b[k]))*size[k]/100>12700 for k in (0,1))

def types(item):
    role=item['role']
    if 'image' in item:return ['pic','obj']
    if 'table' in item:return ['tbl','obj']
    if 'native' in item or 'chart' in item:return ['tbl','obj'] if role in ('data','table') else ['chart','obj']
    return {'cover':['ctrTitle','title'],'title':['title','ctrTitle'],'subtitle':['subTitle','body','obj'],
            'footer':['ftr'],'folio':['sldNum'],'caption':['body','obj']}.get(role,['obj','body'])

def obstacles(info,layout,page):
    """Treat small unambiguous template decorations as occupied. Background art needs inspection."""
    blocks=list(page.get('reserve',[]))
    if any(not valid(b) for b in blocks):raise ValueError('invalid reserve box')
    for s in chain(layout['slots'],info['masters'][layout['master']]['shapes'] if layout['show_master'] else []):
        if 'idx' in s or not valid(s['box']):continue
        w,h=s['box'][2:]
        if w*h<=1500 and (s['kind']=='pic' or s.get('text')):blocks.append(s['box'])
    return blocks

def solve(info,layout,items,blocked):
    size=info['size_emu']
    slots=[s for s in layout['slots'] if 'idx' in s]
    if len({s['idx'] for s in slots})<len(slots):return
    choices=[]
    for it in items:
        accepted=types(it); opts=[]
        if it.get('idx') is None and 'box' in it:
            slots_for_item=[{'box':it['box'],'idx':None,'type':None}]
        else:slots_for_item=slots
        for s in slots_for_item:
            if s['idx'] is not None and (s['type'] not in accepted or s['ph'].get('orient')=='vert'):continue
            if 'idx' in it and it['idx']!=s['idx']:continue
            b=it.get('box',s['box'])
            if not valid(b) or any(hits(b,z,size) for z in blocked):continue
            emu=[round(v*t/100) for v,t in zip(b,size*2)]
            check=dict(it)
            if 'pt' not in check and 'text' in it and it['role'] not in ('folio','footer'):
                style='titleStyle' if it['role'] in ('cover','title') else 'bodyStyle'
                check['pt']=info['masters'][layout['master']]['styles'].get(style,{}).get('pt') or 22
            risk=checks(check,emu)
            penalty=100*bool(risk)+(accepted.index(s['type'])*2 if s['type'] else 0)
            if 'image' in it:
                _,w,h=imgsize(Path(it['image']).read_bytes())
                factor=min(emu[2]/w,emu[3]/h)
                penalty+=round((1-(w*h*factor**2)/(emu[2]*emu[3]))*6,3)
            if it['role'] in ('title','cover') and b[2]<55:penalty+=4
            if it['role']=='body' and b[3]<14:penalty+=5
            opts.append((penalty,dict(role=it['role'],idx=s['idx'],type=s['type'],box=b,hints=risk)))
        if not opts:return
        choices.append(sorted(opts,key=lambda x:(x[0],x[1]['box'][0],x[1]['box'][1])))
    # Prefer consistent left-to-right placement when equally good. Limit search for very dense layouts.
    order=sorted(range(len(items)),key=lambda i:len(choices[i]))
    best=None; steps=0; placed={}
    def visit(depth,score):
        nonlocal best,steps
        steps+=1
        if steps>4000 or best and score>best[0]:return
        if depth==len(order):
            result=[placed[i] for i in range(len(items))]
            content=[s for s in result if s['type'] in ('obj','body','pic','chart','tbl')]
            for a,b in zip(content,content[1:]):
                if abs(a['box'][1]-b['box'][1])<4 and a['box'][0]>b['box'][0]:score+=1
            if not best or best[0]>score:best=(score,result)
            return
        i=order[depth]
        for cost,row in choices[i]:
            if any((row['idx'] is not None and row['idx']==o['idx']) or hits(row['box'],o['box'],size)
                   for o in placed.values()):continue
            placed[i]=row
            visit(depth+1,score+cost)
            del placed[i]
    visit(0,0)
    if best:
        unused=sum(s['type'] not in ('dt','sldNum','ftr') and s['idx'] not in {o['idx'] for o in best[1]} for s in slots)
        return best[0]+unused*3,best[1]

def subdivide(info,layout,items,blocks,spec):
    """Optional two-item fallback within one real content placeholder, preserving its ID."""
    import copy
    if not spec:return
    if isinstance(spec,str):spec={'axis':spec}
    axis={'columns':0,'rows':1}.get(spec.get('axis'))
    ratio=spec.get('share',.5);gap=spec.get('gap',2.5)
    if axis is None or not .15<=ratio<=.85 or not 0<gap<=12:raise ValueError('split uses columns or rows, share .15..85% (fraction), gap 0..12 (percentage points)')
    pair=[n for n,v in enumerate(items) if 'box' not in v and v['role'] not in ('title','cover','footer','folio','subtitle')]
    if len(pair)!=2:return
    first,last=pair
    if 'idx' in items[last]:return
    choices=[]
    for slot in layout['slots']:
        if slot.get('type') not in ('obj','body') or 'idx' not in slot or not valid(slot['box']):continue
        if layout.get('kind','') in ('title','secHead'):continue
        if 'idx' in items[first] and items[first]['idx']!=slot['idx']:continue
        if slot['type'] not in types(items[first]):continue
        a=slot['box'][:];b=slot['box'][:];span=a[axis+2]-gap
        if span<26:continue
        a[axis+2]=round(span*ratio,3)
        b[axis]=round(a[axis]+a[axis+2]+gap,3)
        b[axis+2]=round(span-a[axis+2],3)
        trial=copy.deepcopy(items)
        trial[first].update(idx=slot['idx'],box=a)
        trial[last]['box']=b
        solution=solve(info,layout,trial,blocks)
        if solution:
            penalty,assigned=solution
            choices.append((penalty+25,assigned,dict(parent_idx=slot['idx'],original=slot['box'],
                    axis=spec['axis'],share=ratio,gap=gap,items=pair)))
    return min(choices,key=lambda v:v[0]) if choices else None

def assign(plan):
    if plan.get('edits'):return
    from sample import resolve
    resolve(plan)
    info=None
    for n,page in enumerate(plan['pages'],1):
        key=str(page.get('layout','auto'))
        requested=key=='auto' or page.get('fit')
        if not requested:continue
        if info is None:info=inventory(package(plan['template']))
        items=[{**plan.get('styles',{}).get(it['role'],{}),**it} for it in page['items']]
        allow=page.get('layouts',plan.get('layouts',[]))
        candidates=[]
        for k,layout in info['layouts'].items():
            if key!='auto' and key!=k or allow and k not in map(str,allow):continue
            if key=='auto' and (layout.get('kind') or '').startswith('vert'):continue
            blocks=obstacles(info,layout,dict(reserve=plan.get('reserve',[])+page.get('reserve',[])))
            answer=solve(info,layout,items,blocks)
            split=None
            if not answer:
                option=subdivide(info,layout,items,blocks,page.get('split',plan.get('split')))
                if not option:continue
                cost,rows,split=option
            else:cost,rows=answer
            candidates.append(dict(key=k,layout=layout['path'],master=layout['master'],name=layout.get('name'),
                                   penalty=cost,items=rows,reserved=blocks,split=split))
        if not candidates:
            raise ValueError(f"page {n}: no compatible free slots for {[x['role'] for x in items]}. Inspect template, specify a box for excess content or set layout and idx manually.")
        candidates.sort(key=lambda x:x['penalty'])
        best=candidates[0];page['layout']=best['key']
        page['placement']=dict(best,alternatives=[(x['key'],x['penalty']) for x in candidates[1:4]])
        if best['split']:
            page.setdefault('layout_reason','Two content items share the bounds of template slot '+str(best['split']['parent_idx'])+'. Inspect both objects after export.')
        for j,(raw,row) in enumerate(zip(page['items'],best['items'])):
            if best['split'] and j in best['split']['items']:raw['box']=row['box']
            if row['idx'] is not None:raw['idx']=row['idx']
        print('page',n,best['name'],best['key'],[(r['role'],r['idx'],r['hints']) for r in best['items']])
    return plan

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('plan');p.add_argument('out',type=Path)
    args=p.parse_args()
    if args.out.exists():p.error('use a fresh output for inspection')
    from evidence import bindings
    raw=load(args.plan)
    from story import resolve
    cache={};resolve(raw,cache);bindings(raw,cache)
    assign(raw)
    save(args.out,[dict(page=i,layout=pg.get('layout'),placement=pg.get('placement')) for i,pg in enumerate(raw['pages'],1)])

