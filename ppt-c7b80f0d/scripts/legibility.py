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
    if span.get('stroke'):s['stroke']=True
    if span.get('alpha',255)==0:
        s['search_layer']=True
        # With converted outlines the invisible text box does not describe the drawn ink.
        l,t,r,b=s['bbox'];cy=(b+t)/2;half=min((b-t)/2,s['size']*.56)
        s['bbox']=[l,cy-half,r,cy+half]
    if pix.n!=3:return s
    left,top,right,bottom=[int(round(v*scale)) for v in s['bbox']]
    left=max(0,left);top=max(0,top);right=min(pix.width,right);bottom=min(pix.height,bottom)
    if right-left<4 or bottom-top<4:return s
    samples=Counter()
    for y in range(top,bottom,max(1,(bottom-top)//12)):
        for x in range(left,right,max(1,(right-left)//48)):
            samples[tuple(pix.pixel(x,y))]+=1
    bg,n=samples.most_common(1)[0]
    if n<sum(samples.values())*.55:return s
    light=luminance(bg)
    contrast=Counter()
    for col,count in samples.items():
        a,b=sorted((light,luminance(col)))
        contrast[round((b+.05)/(a+.05),2)]+=count
    s['ink_fraction']=round(sum(v for r,v in contrast.items() if r>=1.35)/sum(contrast.values()),4)
    s['ink_peak']=max(contrast)
    if s.get('search_layer'):return s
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
    visible=[s for s in spans if not s.get('search_layer')]
    missing=[s['text'][:35] for s in visible if s.get('ink_peak',10)<1.12 and any(c.isalnum() for c in s['text'])]
    if missing:issues.append(f'no visible ink under PDF text {label}: {missing[0]}')
    row['ink_review']=missing
    indirect=[s for s in spans if s.get('search_layer')]
    if indirect:
        row['outline_review']=dict(count=len(indirect),reason='transparent search text: visually check real glyph identity, weight, extent and contrast',
                min_ink_fraction=min((s['ink_fraction'] for s in indirect if 'ink_fraction' in s),default=None))
        if any(s.get('ink_fraction',1)<.003 or s.get('ink_peak',10)<1.5 for s in indirect):
            issues.append('verify visible ink under transparent text '+label)
    row['colors']=sorted({'#%06X'%s['color'] for s in visible if 'color' in s})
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
        if not any(max(abs(c-v) for c,v in zip(wanted,rgb(s['color'])))<=5 for s in visible):
            issues.append('PDF color differs '+label)
    if any(s.get('stroke') for s in visible):row['stroke_review']='check simulated bold using the preview'
    if 'bold' in item and visible and all(bool(s['flags']&16 or s.get('stroke'))!=item['bold'] for s in visible):
        issues.append('check rendered font weight '+label)
    # Use glyph centers to associate spans, then check extents with font metric tolerance.
    crossed=[]
    for s in visible:
        l,t,r,b=s['bbox'];tol=max(2,s['size']*.21)
        if l<x-tol or r>x+w+tol or t<y-tol or b>y+h+tol:crossed.append(s['text'][:40])
    row['beyond_frame']=crossed if crossed or not indirect else None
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

def image_region(path,preview,size,frame):
    """Compare a placed research figure with the corresponding *rendered* raster.

    Two scales retain both large color deviations and localized changes. Keep the
    result advisory. A matching thumbnail cannot certify an axis label.
    """
    try:
        from PIL import Image,ImageStat,ImageChops
    except ImportError:return dict(manual='Pillow unavailable. Compare the two images visually.')
    with Image.open(path) as asset,Image.open(preview) as page:
        x,y,w,h=frame
        sx,sy=page.width/size[0],page.height/size[1]
        rect=[round(sx*x),round(sy*y),round(sx*(x+w)),round(sy*(y+h))]
        if rect[2]-rect[0]<12 or rect[3]-rect[1]<12:return dict(manual='region too small')
        actual=page.crop(tuple(rect)).convert('RGB')
        original=asset.convert('RGBA')
        stats=[]
        for n in (20,64):
            filt=getattr(Image,'Resampling',Image).BOX
            a=original.resize((n,n),filt)
            b=actual.resize((n,n),filt)
            mask=a.getchannel('A').point(lambda v:255 if v>=250 else 0)
            if mask.histogram()[255]<n*n/5:return dict(manual='large transparent area')
            diff=ImageChops.difference(a.convert('RGB'),b)
            d=ImageStat.Stat(diff,mask)
            src=ImageStat.Stat(a.convert('RGB'),mask);dst=ImageStat.Stat(b,mask)
            stats.append(dict(scale=n,mean_delta=round(sum(d.mean)/3,2),rms=round(max(d.rms),2),
                              source_sd=round(max(src.stddev),2),render_sd=round(max(dst.stddev),2)))
        coarse,fine=stats
        lost=fine['source_sd']>=4 and fine['render_sd']<fine['source_sd']*.40
        mismatch=(coarse['mean_delta']>12 or coarse['rms']>23 or
                  (fine['rms']>26 and fine['rms']>.60*fine['source_sd']) or lost)
        return dict(pixels=rect,scales=stats,inspect=bool(mismatch),scope='RGB thumbnail and variance, opaque region only')

def word_ink(preview,size,words):
    """Coverage aid for PDF readers with no color-span data."""
    try:from PIL import Image
    except ImportError:return None
    missing=[]
    with Image.open(preview) as page:
        mono=page.convert('L')
        sx,sy=mono.width/size[0],mono.height/size[1]
        for a,b,c,d,s in words:
            if not any(t.isalnum() for t in s):continue
            box=(round(a*sx),round(b*sy),round(c*sx),round(d*sy))
            if min(box[2]-box[0],box[3]-box[1])<4:continue
            low,high=mono.crop(box).getextrema()
            if high-low<7:missing.append(s[:30])
    return missing
