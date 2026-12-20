"""Reconstruct the slot and compare the saved object and its rendered region."""
from pathlib import Path
from deck import NS,q,parse,rect,text,sha,imgsize,load
from checks import clean
import re

def region(box,canvas):
    return [v*c/100 for v,c in zip(box,canvas*2)]

def near(a,b,eps=1):
    return len(a)==len(b) and all(abs(x-y)<=eps for x,y in zip(a,b))

def check_source(item,refs,blob,issues,record):
    digest=sha(blob)
    record['media_sha256']=digest
    image=Path(item['image'])
    if not image.is_file() or digest!=sha(image.read_bytes()):
        issues.append('changed image '+str(image))
    side=image.with_suffix(image.suffix+'.crop.json')
    if side.exists():
        clip=load(side)
        record['crop']=clip
        src=Path(clip['source'])
        if digest!=clip['sha256'] or not src.is_file() or sha(src.read_bytes())!=clip['source_sha256']:
            issues.append('crop or parent changed '+image.name)
        matches=[e for e in refs if e.get('source') and Path(e['source']).resolve()==src.resolve() and e.get('page')==clip['page']]
        if not matches:issues.append('cite original PDF page for '+image.name)
        elif not any(e.get('crop') and near(e['crop'],clip['clip'],.1) for e in matches):
            issues.append('check PDF crop coordinates '+image.name)
        if clip.get('clipped_words'):issues.append('check clipped labels '+image.name)
    elif item.get('source_sha256') and digest!=item['source_sha256']:
        issues.append('original figure digest '+image.name)
    if not item.get('alt'):issues.append('describe figure and panel '+image.name)

def inspect_page(data,slide,plan,n,info,issues,preview=None):
    page=plan['pages'][n-1]
    obj=parse(data[slide['path']])
    link=next((v for v in slide['links'].values() if '/slideLayouts/' in v),None)
    layout=next((v for v in info['layouts'].values() if v['path']==link),None)
    if layout is None:
        issues.append('undeclared layout')
        return []
    slots={s['idx']:s for s in layout['slots'] if 'idx' in s}
    shapes={}
    for s in obj.findall('p:cSld/p:spTree/*',NS):
        nv=s.find('./*/p:cNvPr',NS)
        if nv is not None:shapes[nv.get('id')]=s
    canvas=[v/12700 for v in info['size_emu']]
    out=[]
    editing=bool(plan.get('edits'))
    if not editing:
        if len(shapes)!=len(page.get('items',[]))+len(page.get('sample_info',{}).get('keep',[])):issues.append('object count differs from plan')
        if plan.get('notes_sources',True):
            for ref in page.get('evidence',[]):
                cite=Path(ref['source']).name+(' p.'+str(ref['page']) if ref.get('page') else '')+' '+str(ref.get('locator',''))
                if not slide['notes'] or clean(cite) not in clean(slide['notes'][0]):issues.append('missing citation in notes '+cite)
        if page.get('uncertainty') and (not slide['notes'] or clean(page['uncertainty']) not in clean(slide['notes'][0])):
            issues.append('missing scope in notes')
    for k,raw in enumerate(page.get('items',[])):
        role=raw['role']
        item={**plan.get('styles',{}).get(role,{}),**raw}
        oid=str(item.get('id',k+2)) if editing else str(k+2)
        s=shapes.get(oid)
        if s is None:
            issues.append('missing object '+oid)
            continue
        label=role+' #'+oid
        ph=s.find('./*/p:nvPr/p:ph',NS)
        idx=int(ph.get('idx','0')) if ph is not None else None
        slot=slots.get(idx)
        if (not editing or 'idx' in item) and idx!=item.get('idx'):issues.append('changed placeholder '+label)
        if ph is not None and (slot is None or slot['type']!=ph.get('type','obj')):
            issues.append('placeholder type '+label)
        original=slot.get('box') if slot else None
        wanted=item.get('box',original)
        coords=rect(s)
        inherited=coords is None and original is not None
        actual=[v/12700 for v in coords] if coords else region(original,canvas) if original else None
        row=dict(id=oid,role=role,idx=idx,inherits_box=inherited,slot_pct=original,actual_pt=actual)
        out.append(row)
        if not actual:
            issues.append('unknown geometry '+label)
            continue
        x,y,w,h=actual
        if min(x,y)<-1 or min(w,h)<=0 or x+w>canvas[0]+1 or y+h>canvas[1]+1:issues.append('out of bounds '+label)
        if not editing and 'text' in item and original and 'box' not in item and not inherited:
            issues.append('unexpected geometry override '+label)
        if wanted and (not editing or 'box' in item):
            box=region(wanted,canvas)
            if item.get('image'):
                blip=s.find('.//a:blip',NS)
                path=slide['links'].get(blip.get(q('r:embed'))) if blip is not None else None
                if path not in data:issues.append('missing embedded image '+label)
                else:
                    blob=data[path]
                    check_source(item,page.get('evidence',[]),blob,issues,row)
                    _,iw,ih=imgsize(blob)
                    factor=min(box[2]/iw,box[3]/ih)
                    box=[box[0]+(box[2]-iw*factor)/2,box[1]+(box[3]-ih*factor)/2,iw*factor,ih*factor]
                    if s.find('.//a:srcRect',NS) is not None:issues.append('unexpected image crop '+label)
            if not near(box,actual):issues.append('geometry differs '+label)
        if role=='folio':
            field=s.find('.//a:fld',NS)
            if field is None or field.get('type')!='slidenum' or text(s)!=str(n):issues.append('wrong page field '+label)
        if not ('text' in item or role=='folio'):continue
        sizes=set()
        for r in s.findall('.//a:rPr',NS):
            if r.get('sz'):sizes.add(int(r.get('sz'))/100)
            if 'bold' in item and r.get('b')!=str(int(item['bold'])):issues.append('changed bold '+label)
            if item.get('pt') and r.get('sz')!=str(round(item['pt']*100)):issues.append('changed font size '+label)
            for key in ('latin','ea'):
                tag=r.find(q('a:'+key))
                if item.get(key) and (tag is None or tag.get('typeface')!=item[key]):issues.append('changed '+key+' font '+label)
            if 'color' in item:
                fill=r.find('a:solidFill/*',NS)
                if fill is None or fill.get('val')!=item['color'].lstrip('#'):issues.append('changed text color '+label)
        row['explicit_pt']=sorted(sizes)
        if not editing and not item.get('pt') and sizes:issues.append('unexpected font override '+label)
        if not preview or 'words' not in preview:continue
        def inside(coords):
            l,t,r,b=coords[:4]
            return x-2<=(l+r)/2<=x+w+2 and y-2<=(t+b)/2<=y+h+2
        rendered=' '.join(word[4] for word in preview['words'] if inside(word))
        want=str(n) if role=='folio' else str(item['text'])
        row['pdf_region_match']=clean(want) in clean(rendered)
        if not row['pdf_region_match']:issues.append('verify text in PDF region '+label)
        spans=[z for z in preview.get('spans',[]) if inside(z['bbox'])]
        if spans:
            row['pdf_fonts']=sorted({z['font'] for z in spans})
            row['pdf_pt']=sorted({round(z['size'],1) for z in spans})
            if item.get('pt') and all(abs(v-item['pt'])>1.0 for v in row['pdf_pt']):
                issues.append('rendered point size '+label)
            if item.get('min_pt') and min(row['pdf_pt'])+.5<item['min_pt']:issues.append('below reading size '+label)
            for key,pattern in [('latin','[A-Za-z]'),('ea','[\u3400-\u9fff]')]:
                if not item.get(key) or not re.search(pattern,want) or item[key].startswith('+'):continue
                tidy=lambda v:re.sub(r'[\s_-]','',v).casefold()
                if not any(tidy(item[key]) in tidy(f) for f in row['pdf_fonts']):issues.append('confirm font alias or fallback '+label)
    return out
