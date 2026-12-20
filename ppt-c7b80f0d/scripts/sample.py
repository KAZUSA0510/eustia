"""Preserve selected, non-text template art and geometry from a real example slide."""
from deck import parse, NS, q, text, relations, link, rect, sha, xml, package, inventory

def src(data,part,ident):
    hits=[s for s in parse(data[part]).findall('p:cSld/p:spTree/*',NS)
          if s.find('./*/p:cNvPr',NS) is not None and s.find('./*/p:cNvPr',NS).get('id')==str(ident)]
    if len(hits)!=1:raise ValueError('ambiguous sample shape '+str(ident))
    return hits[0]

def resolve(plan):
    """Expand one page of a template by explicit id. Never import sample claims."""
    if plan.get('edits') or not any('sample' in p for p in plan['pages']):return
    data=package(plan['template']);info=inventory(data)
    for n,pg in enumerate(plan['pages'],1):
        if 'sample' not in pg:continue
        use=pg['sample'];no=use['page']
        if type(no)!=int or not 1<=no<=len(info['slides']):raise ValueError('sample.page is one-based')
        slide=info['slides'][no-1]
        key=next(k for k,v in info['layouts'].items() if v['path'] in slide['links'].values())
        if str(pg.get('layout','auto')) not in ('auto',key):raise ValueError(f'page {n}: sample uses layout {key}')
        pg['layout']=key
        items={s['id']:s for s in slide['shapes']}
        def find(ident):
            found=items.get(str(ident))
            if not found:raise ValueError(f'page {n}: unknown template object {ident}')
            return found
        for it in pg['items']:
            if 'sample_id' not in it:continue
            obj=find(it['sample_id'])
            if 'idx' in obj:it.setdefault('idx',obj['idx'])
            if obj.get('box'):it.setdefault('box',obj['box'])
            if 'idx' not in it and 'box' not in it:raise ValueError('sample object has no geometry')
        kept=[]
        for ident in use.get('keep',[]):
            obj=find(ident)
            if str(ident) in kept or obj['kind'] not in ('sp','pic') or obj.get('text') or 'idx' in obj or not obj.get('box'):
                raise ValueError(f'page {n}: keep only unique static shapes or pictures without placeholders or text, id {ident}')
            kept.append(str(ident))
        pg['sample_info']=dict(path=slide['path'],keep=kept,
                              boxes=[items[k]['box'] for k in kept],background=bool(use.get('background')))
        for b in pg['sample_info']['boxes']:
            if b[2]*b[3]<1500:pg.setdefault('reserve',[]).append(b)

def copy_parts(raw,pg,slide,tr,sr,part,rec):
    spec=pg.get('sample_info')
    if not spec:return
    old=spec['path'];refs=relations(raw,old);log=[]
    def relink(node):
        hashes=[]
        for el in node.iter():
            if el.tag.endswith(('}hlinkClick','}hlinkHover','}fld','}oleObj','}extLst')):
                if el.tag.endswith('}extLst') and not any(k.startswith('{'+NS['r']+'}') for child in el.iter() for k in child.attrib):continue
                raise ValueError('only static sample art is supported')
            for k,rid in list(el.attrib.items()):
                if not k.startswith('{'+NS['r']+'}'):continue
                dest=refs.get(rid,'')
                if k!=q('r:embed') or not dest.startswith('ppt/media/') or dest not in raw:
                    raise ValueError('non-image reference in sample element')
                el.set(k,link(sr,part,dest,'image'));hashes.append(sha(raw[dest]))
        return hashes
    if spec['background']:
        bg=parse(raw[old]).find('p:cSld/p:bg',NS)
        if bg is not None:
            rec['background_media']=relink(bg)
            slide.find(q('p:cSld')).insert(0,bg)
    # Preserve relative Z order from the template and place content over the decoration.
    wanted=set(spec['keep'])
    for node in parse(raw[old]).findall('p:cSld/p:spTree/*',NS):
        nv=node.find('./*/p:cNvPr',NS)
        if nv is None or nv.get('id') not in wanted:continue
        if node.tag not in (q('p:sp'),q('p:pic')) or text(node) or node.find('.//p:ph',NS) is not None:
            raise ValueError('not static sample art')
        source=nv.get('id');ident=len(pg['items'])+2+len(log)
        nv.set('id',str(ident))
        media=relink(node)
        tr.append(node)
        log.append(dict(sample=source,id=ident,emu=rect(node),media=media))
    if len(log)!=len(wanted):raise ValueError('missing sample decorations')
    rec['kept']=log

def compare(original,delivered,slide,page,preview,issues):
    spec=page.get('sample_info')
    if not spec:return
    a,b=spec['path'],slide['path']
    def signature(data,part,shape):
        if shape is None:return None
        nv=shape.find('./*/p:cNvPr',NS)
        if nv is not None:nv.set('id','0')
        for el in shape.iter():
            for k,rid in list(el.attrib.items()):
                if k.startswith('{'+NS['r']+'}'):
                    el.set(k,sha(data.get(relations(data,part).get(rid),b'')))
        return xml(shape)
    olds=parse(original[a]).findall('p:cSld/p:spTree/*',NS)
    wanted=[s for s in olds if s.find('./*/p:cNvPr',NS) is not None
            and s.find('./*/p:cNvPr',NS).get('id') in spec['keep']]
    for j,old in enumerate(wanted,len(page['items'])+2):
        try:new=src(delivered,b,j)
        except ValueError:issues.append('missing sample art '+str(j));continue
        if signature(original,a,old)!=signature(delivered,b,new):issues.append('sample art changed '+str(j))
        if old.tag==q('p:pic') and preview and 'images' in preview and rect(new):
            x,y,w,h=[v/12700 for v in rect(new)]
            if not any(max(abs(l-r) for l,r in zip(box,[x,y,x+w,y+h]))<=4 for box in preview['images']):
                issues.append('check exported logo or crop '+str(j))
    if spec['background']:
        path='p:cSld/p:bg'
        if signature(original,a,parse(original[a]).find(path,NS))!=signature(delivered,b,parse(delivered[b]).find(path,NS)):
            issues.append('sample background changed')

