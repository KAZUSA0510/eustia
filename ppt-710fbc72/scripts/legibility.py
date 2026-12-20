"""Measure the raster used for review, alongside the PDF text. Findings are advisory."""
from collections import Counter
from checks import clean

def luminance(rgb):
    def linear(v):
        t=v/255
        return t/12.92 if t<=.04045 else ((t+.055)/1.055)**2.4
    return sum(w*linear(k) for k,w in zip(rgb,(.2126,.7152,.0722)))

def rgb(number):
    return tuple((number>>n)&255 for n in (16,8,0))

def measure(span,pix,scale):
    """Estimate only locally uniform backgrounds. Do not guess behind photos or gradients."""
    s={k:span[k] for k in ('bbox','font','size','text','color','flags')}
    if pix.n!=3:return s
    left,top,right,bottom=[int(round(v*scale)) for v in span['bbox']]
    left=max(0,left);top=max(0,top);right=min(pix.width,right);bottom=min(pix.height,bottom)
    if right-left<4 or bottom-top<4:return s
    samples=Counter()
    for y in range(top,bottom,max(1,(bottom-top)//12)):
        for x in range(left,right,max(1,(right-left)//48)):
            samples[tuple(pix.pixel(x,y))]+=1
    bg,n=samples.most_common(1)[0]
    if n<sum(samples.values())*.55:return s
    opacity=span.get('alpha',255)/255
    fg=[c*opacity+(1-opacity)*b for c,b in zip(rgb(span['color']),bg)]
    a,b=sorted([luminance(fg),luminance(bg)])
    s.update(background='#%02X%02X%02X'%bg,ratio=round((b+.05)/(a+.05),2))
    return s

def inspect(row,preview,item,issues):
    if not preview or 'spans' not in preview or not row.get('actual_pt'):return
    x,y,w,h=row['actual_pt']
    label=row['role']+' #'+row['id']
    spans=[s for s in preview['spans'] if x-2<=(s['bbox'][0]+s['bbox'][2])/2<=x+w+2 and
           y-2<=(s['bbox'][1]+s['bbox'][3])/2<=y+h+2 and clean(s.get('text',''))]
    if not spans:return
    floor=item.get('min_pt',{'title':18,'cover':18,'body':14,'caption':11}.get(item['role'],10 if 'table' in item else 0))
    row['min_measured_pt']=round(min(s['size'] for s in spans),1)
    row['colors']=sorted({'#%06X'%s['color'] for s in spans if 'color' in s})
    if row['min_measured_pt']+.5<floor:issues.append(f'check reading size {label} < {floor} pt')
    contrast=[s for s in spans if 'ratio' in s]
    row['contrast']=dict(sampled=len(contrast),total=len(spans),minimum=min((s['ratio'] for s in contrast),default=None))
    # Folios can intentionally be faint. Record, but use a threshold only when requested.
    if item['role'] not in ('folio','footer') or 'min_contrast' in item:
        for s in contrast:
            limit=item.get('min_contrast',3 if s['size']>=17.9 or (s['flags']&16 and s['size']>=13.9) else 4.5)
            if s['ratio']<limit:
                issues.append(f"check contrast {label} {s['ratio']} on {s['background']}: {s['text'][:36]}")
                break
    if 'text' not in item:return
    if item.get('color','').startswith('#') and row['colors']:
        wanted=rgb(int(item['color'][1:],16))
        if not any(max(abs(c-v) for c,v in zip(wanted,rgb(s['color'])))<=5 for s in spans):
            issues.append('PDF color differs '+label)
    if 'bold' in item and all(bool(s['flags']&16)!=item['bold'] for s in spans):
        issues.append('check rendered font weight '+label)
    # Use glyph centers to associate spans, then check extents with font metric tolerance.
    crossed=[]
    for s in spans:
        l,t,r,b=s['bbox'];tol=max(2,s['size']*.21)
        if l<x-tol or r>x+w+tol or t<y-tol or b>y+h+tol:crossed.append(s['text'][:40])
    row['beyond_frame']=crossed
    if crossed:issues.append('PDF text crosses frame '+label+' '+crossed[0])

def reconcile(page,items,observations):
    """Preserve estimates but distinguish confirmed fits from unresolved predictions."""
    resolved=[]
    for i,(item,row) in enumerate(zip(items,observations)):
        if 'text' not in item or not row.get('pdf_region_match') or row.get('beyond_frame')!=[]:continue
        if len([z for z in items if z['role']==item['role']])!=1:continue
        sizes=row.get('pdf_pt',[])
        if not sizes or (item.get('pt') and any(abs(s-item['pt'])>1 for s in sizes)):continue
        prefix=item['role']+': check fit:'
        for flag in page['flags'][:]:
            if flag.startswith(prefix):
                page['flags'].remove(flag)
                resolved.append(dict(id=row['id'],estimate=flag,observed='text present in frame at measured size',pt=sizes))
    return resolved
