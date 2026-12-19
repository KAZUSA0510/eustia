"""Guarded patching of existing native PPTX text. Keep unedited XML bytes intact."""
from deck import *
from xml.parsers import expat
from xml.sax.saxutils import escape
import argparse

def spans(blob):
    parser=expat.ParserCreate(namespace_separator='|')
    spans=[]
    def start(k,attrs):
        if k==NS['a']+'|t':
            a=blob.index(b'>',parser.CurrentByteIndex)+1
            spans.append([a,a if blob[a-2:a]==b'/>' else None])
    def end(k):
        if k==NS['a']+'|t' and spans[-1][1] is None:spans[-1][1]=parser.CurrentByteIndex
    parser.StartElementHandler=start
    parser.EndElementHandler=end
    parser.Parse(blob,True)
    return spans

def replace(blob,op):
    """Replace one exact phrase within a single paragraph, even across runs."""
    before,after=op['old'],op['new']
    if not before or before==after or any(c in before+after for c in '\r\n'):
        raise ValueError('use a nonempty exact fragment, one paragraph, changed text')
    if not op.get('reason'):raise ValueError('supply a reason for this edit')
    page=parse(blob)
    indices={node:i for i,node in enumerate(page.iter(q('a:t')))}
    candidates=[]
    for shape in page.findall('p:cSld/p:spTree/*',NS):
        nv=shape.find('./*/p:cNvPr',NS)
        if nv is None or ('id' in op and str(op['id'])!=nv.get('id')):continue
        scope=shape
        if 'cell' in op:
            if 'id' not in op:raise ValueError('specify table id for cell selection')
            r,c=op['cell']
            if min(r,c)<1:raise ValueError('one-based cell')
            rows=shape.findall('.//a:tbl/a:tr',NS)
            if r>len(rows) or c>len(rows[r-1].findall('a:tc',NS)):raise ValueError('table address out of bounds')
            scope=rows[r-1].findall('a:tc',NS)[c-1]
            if any(k in scope.attrib for k in ('rowSpan','gridSpan','vMerge','hMerge')):raise ValueError('review merged cell')
        for para in scope.iter(q('a:p')):
            # Exclude generated fields and never span line breaks.
            chunks=[[]]
            for run in para:
                if run.tag==q('a:r') and run.find(q('a:t')) is not None:chunks[-1].append(run.find(q('a:t')))
                elif run.tag in (q('a:br'),q('a:fld')):chunks.append([])
            for nodes in chunks:
                s=''.join(n.text or '' for n in nodes)
                for m in re.finditer('(?='+re.escape(before)+')',s):
                    candidates.append((nodes,m.start(),nv.get('id')))
    if len(candidates)!=1:raise ValueError(f'exact matches={len(candidates)} on page {op["page"]}, specify unique old text and shape id')
    nodes,first,ident=candidates[0];last=first+len(before)
    pos=0;edits=[];loc=spans(blob)
    if len(loc)!=len(indices):raise ValueError('unsupported XML encoding')
    for node in nodes:
        s=node.text or '';end=pos+len(s)
        if pos<last and end>first and s:
            val=s[:max(first-pos,0)]+(after if pos<=first else '')+s[max(0,last-pos):]
            a,b=loc[indices[node]]
            edits.append((a,b,escape(val).encode('utf8')))
        pos=end
    for a,b,val in reversed(edits):blob=blob[:a]+val+blob[b:]
    parse(blob)
    return blob,dict(op,shape_id=ident,touched_runs=len(edits))


def sync_notes(d,info,part,page,plan):
    cue=notes_text(plan,page)
    if not page['notes'].strip():raise ValueError('empty notes update')
    touched=set()
    def set_part(f,node):
        b=xml(node)
        if b!=d.get(f):d[f]=b;touched.add(f)
    nf=next((f for f in relations(d,part).values() if '/notesSlides/' in f),None)
    before=''
    if nf:
        n=parse(d[nf]);tr=n.find('p:cSld/p:spTree',NS)
        if part not in relations(d,nf).values():raise ValueError('wrong notes owner')
    else:
        pres=parse(d[P]);rel=parse(d[rp(P)]);ct=parse(d[CT])
        def content(f,kind):
            typ='application/vnd.openxmlformats-officedocument.presentationml.'+kind+'+xml'
            add(ct,'ct:Override',PartName='/'+f,ContentType=typ)
        existing=set(d)
        master=notes_master(d,pres,rel,info,content)
        if set(d)!=existing:
            touched.update(set(d)-existing)
            set_part(P,pres);set_part(rp(P),rel)
        j=1
        while f'ppt/notesSlides/notesSlide{j}.xml' in d:j+=1
        nf=f'ppt/notesSlides/notesSlide{j}.xml'
        sr=parse(d[rp(part)])
        link(sr,part,nf,'notesSlide');set_part(rp(part),sr)
        nr=root('rel:Relationships')
        link(nr,nf,master,'notesMaster');link(nr,nf,part,'slide')
        set_part(rp(nf),nr)
        content(nf,'notesSlide');set_part(CT,ct)
        n,tr=tree('notes')
        shape(tr,2,'Slide Image',dict(type='sldImg'),None,None,{})
    bodies=[sp for sp in tr.findall('p:sp',NS)
            if sp.find('./p:nvSpPr/p:nvPr/p:ph[@type="body"]',NS) is not None]
    if len(bodies)>1:raise ValueError("multiple notes bodies; select by id and use a fragment edit")
    if not bodies:
        fid=max([int(v.get("id")) for v in tr.iter(q('p:cNvPr'))]+[1])+1
        shape(tr,fid,'Speaker Notes',dict(type='body',idx='1'),None,cue,{})
    else:
        sp=bodies[0];body=sp.find(q('p:txBody'))
        if body is None:body=add(sp,'p:txBody')
        before=text(body)
        if before==cue.strip():return nf,set(),before
        new=root('p:txBody');write_text(new,cue,{})
        for el in list(body):
            if el.tag==q('a:p'):body.remove(el)
        if body.find(q('a:bodyPr')) is None:body.insert(0,new.find(q('a:bodyPr')))
        body.extend(new.findall(q('a:p')))
    set_part(nf,n)
    return nf,touched,before

def swap_image(d,part,op):
    """Re-link only one picture. Shared originals in the package stay intact."""
    node=parse(d[part])
    pics=[s for s in node.findall('p:cSld/p:spTree/p:pic',NS)
          if s.find('p:nvPicPr/p:cNvPr',NS).get('id')==str(op.get('id'))]
    if len(pics)!=1:raise ValueError("select one top-level picture by id")
    pic=pics[0];blip=pic.find('p:blipFill/a:blip',NS)
    if blip is None or len(blip) or blip.get(q('r:link')):raise ValueError('linked, special effects or vector alternate image')
    old=relations(d,part)[blip.get(q('r:embed'))]
    if sha(d[old])!=op.get('old_sha256'):raise ValueError("wrong original picture hash")
    data=Path(op['image']).read_bytes()
    if data==d[old]:raise ValueError("unchanged picture")
    ext,w,h=imgsize(data);box=rect(pic)
    if not box or not min(box[2:]):raise ValueError("need explicit picture frame")
    if pic.find('p:blipFill/a:srcRect',NS) is not None:
        crop=pic.find('p:blipFill/a:srcRect',NS)
        if any(int(v) for v in crop.attrib.values()):raise ValueError('intentional crop: inspect and adapt separately')
    new='ppt/media/replace_'+sha(data)[:24]+'.'+ext
    rel=parse(d[rp(part)]);touched={part,rp(part)}
    if new not in d:d[new]=data;touched.add(new)
    blip.set(q('r:embed'),link(rel,part,new,'image'))
    pic.find('p:nvPicPr/p:cNvPr',NS).set('descr',op['alt'])
    x,y,W,H=box
    mag=min(W/w,H/h);ww,hh=round(w*mag),round(h*mag)
    xf=pic.find('p:spPr/a:xfrm',NS)
    xf.find(q('a:off')).attrib.update(x=str(x+(W-ww)//2),y=str(y+(H-hh)//2))
    xf.find(q('a:ext')).attrib.update(cx=str(ww),cy=str(hh))
    d[part]=xml(node);d[rp(part)]=xml(rel)
    ct=parse(d[CT])
    if not any(e.get('Extension')==ext for e in ct):
        add(ct,'ct:Default',Extension=ext,ContentType='image/'+ext)
        d[CT]=xml(ct);touched.add(CT)
    return touched,dict(op,new_sha256=sha(data),xml=part,old_part=old,new_part=new,mode="contain")

def edit(plan,out):
    start=Path(plan['start']);d=package(start);info=inventory(d)
    if out.resolve()==start.resolve():raise ValueError('keep the original file')
    if plan.get('start_sha256',sha(start.read_bytes()))!=sha(start.read_bytes()):raise ValueError('wrong base version')
    if not plan.get('edits'):raise ValueError('empty edits')
    if any(f.startswith('_xmlsignatures/') or f.lower().endswith('vbaproject.bin') for f in d):
        raise ValueError('obtain an unsigned macro-free copy')
    original={f:sha(b) for f,b in d.items()}; log=[]; touched=set()
    for op in plan['edits']:
        n=op['page']
        if not 1<=n<=len(info['slides']):raise ValueError('unknown page')
        s=info['slides'][n-1]; part=s['path']
        if not str(op.get('reason','')).strip():raise ValueError('explain edit')
        if op.get('part','slide')=='notes':
            if op.get('sync'):
                if 'old' in op or 'new' in op:raise ValueError('use either sync or a fragment change')
                nf,parts,before=sync_notes(d,info,part,plan['pages'][n-1],plan)
                touched.update(parts)
                log.append(dict(op,xml=nf,notes_before=before,notes_after=text(parse(d[nf]))))
                continue
            part=next((t for t in relations(d,part).values() if '/notesSlides/' in t),None)
            if not part:raise ValueError('no existing notes page')
        elif op.get('part','slide')!='slide':raise ValueError('part must be slide or notes')
        if 'image' in op:
            if op.get('part','slide')!='slide':raise ValueError('only slide pictures supported')
            parts,entry=swap_image(d,part,op);touched.update(parts);log.append(entry);continue
        d[part],entry=replace(d[part],op);touched.add(part);log.append(dict(entry,xml=part))
    out.parent.mkdir(parents=True,exist_ok=True)
    temp=out.with_suffix('.tmp')
    with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as z:
        for f,b in d.items():z.writestr(f,b)
    final=package(temp)
    assert set(original)<=set(final)
    changed={f for f,b in final.items() if sha(b)!=original.get(f)}
    assert changed==touched and changed,'some edits cancelled each other or an unrelated part changed'
    after=inventory(final);assert len(info['slides'])==len(after['slides'])
    temp.replace(out)
    report=dict(start=str(start),start_sha256=sha(start.read_bytes()),pptx_sha256=sha(out.read_bytes()),
                operations=log,changed=sorted(changed),unchanged_parts=len(d)-len(changed),
                pages=[dict(page=i,before=a['text'],after=b['text'],notes_before=a['notes'],notes_after=b['notes'],
                            edits=[op for op in log if op['page']==i]) for i,(a,b) in enumerate(zip(info['slides'],after['slides']),1)])
    save(out.with_suffix('.diff.json'),report)
    print('changed',report['changed'],'unchanged parts',report['unchanged_parts'])

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('changes');a.add_argument('output',type=Path)
    x=a.parse_args();edit(load(x.changes),x.output)
