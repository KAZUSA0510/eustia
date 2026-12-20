"""Search physical pages, inspect a page or crop an original figure. Coordinates in PDF points."""
import argparse, math, re, shutil, subprocess, sys, tempfile, unicodedata
from pathlib import Path
from deck import save, load, sha, imgsize, parse
from review import pdf, cmd
from contract import digest

def select(spec,n):
    found=set()
    if not spec:return list(range(1,n+1))
    for part in str(spec).split(','):
        a,_,b=part.strip().partition('-')
        a,b=int(a),int(b or a)
        if not 1<=a<=b<=n:raise ValueError('physical pages must be in 1..'+str(n))
        found.update(range(a,b+1))
    return sorted(found)

def scan_pages(index,pattern,source=None,pages=None,context=1,limit=30):
    """Print exact line addresses used by the evidence reader. Search is never proof."""
    idx=load(index)
    regex=re.compile(pattern,re.I)
    total=0
    for row in idx['files']:
        if 'pages' not in row:continue
        if source and source not in (row['index'],Path(row['file']).name,row['file']):continue
        ids=select(pages,len(row['pages']))
        folder=index.parent/row['index']
        for item in row['pages']:
            if item['page'] not in ids:continue
            lines=(folder/item['file']).read_text(encoding='utf8').splitlines()
            printed=0
            for n,s in enumerate(lines,1):
                if not regex.search(s):continue
                total+=1
                if total>limit:continue
                start=max(1,n-context,printed+1);end=min(n+context,len(lines))
                for j in range(start,end+1):
                    mark='*' if regex.search(lines[j-1]) else ' '
                    print('%s p%d L%d%s %s'%(row['index'],item['page'],j,mark,lines[j-1][:380]))
                printed=end
    print(total,'matching lines;',max(0,total-limit),'not displayed. Check surrounding sections and original pages.')

def read_range(index,source,pages):
    """Show full indexed lines in page order. Do not count an extraction as a completed reading."""
    items=[r for r in load(index)['files'] if source in (r['index'],Path(r['file']).name,r['file'])]
    if len(items)!=1:raise ValueError('specify one source by its index, e.g. 002')
    row=items[0]
    if not row.get('pages'):raise ValueError('no indexed page text, inspect original: '+str(row.get('read_error',row['file'])))
    if digest(row['file'])!=row['sha256']:raise ValueError('source changed since indexing')
    for n in select(pages,len(row['pages'])):
        pg=row['pages'][n-1];path=index.parent/row['index']/pg['file']
        if digest(path)!=pg['text_digest']:raise ValueError('indexed page changed, index a fresh copy')
        lines=path.read_text(encoding='utf8').splitlines()
        print(f"=== {source} p{n} / {len(row['pages'])} · {len(lines)} lines",pg.get('review',''))
        for i,text in enumerate(lines,1):print(f'L{i} {text}')
        print(f'=== end of p{n}')

def geometry(path,page):
    if page<1:raise ValueError('physical pages start at 1')
    if pdf:
        with pdf.open(path) as doc:
            if doc.needs_pass:raise ValueError('encrypted PDF, obtain an authorized readable copy')
            p=doc[page-1];dim=[p.rect.width,p.rect.height]
            words=[]
            for w in p.get_text('words'):
                r=pdf.Rect(w[:4])*p.rotation_matrix
                words.append([*map(float,r),w[4]])
            return dim,words,'PyMuPDF'
    if shutil.which('pdftotext'):
        raw=cmd(['pdftotext','-f',page,'-l',page,'-cropbox','-bbox',path,'-'],60)
        body=parse(raw).find('.//{*}page')
        if body is None:raise ValueError('missing page')
        return ([float(body.get(k)) for k in ('width','height')],
                [[float(w.get(k)) for k in ('xMin','yMin','xMax','yMax')]+[w.text or ''] for w in body.findall('.//{*}word')],'Poppler')
    import pdfplumber
    with pdfplumber.open(path) as doc:
        p=doc.pages[page-1]
        return [p.width,p.height],[[w['x0'],w['top'],w['x1'],w['bottom'],w['text']] for w in p.extract_words(x_tolerance=1)],'pdfplumber'

def paint(path,page,dpi,clip,out):
    a,b,c,d=clip
    scale=dpi/72
    if pdf:
        with pdf.open(path) as doc:
            p=doc[page-1]
            p.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=pdf.Rect(*clip),alpha=False).save(str(out))
    elif shutil.which('pdftoppm'):
        x=int(a*scale);y=int(b*scale)
        cmd(['pdftoppm','-f',page,'-l',page,'-cropbox','-singlefile','-r',dpi,'-x',x,'-y',y,
             '-W',math.ceil(c*scale)-x,'-H',math.ceil(d*scale)-y,'-png',path,out.with_suffix('')],90)
    else:
        import pdfplumber
        with pdfplumber.open(path) as doc:
            doc.pages[page-1].crop(tuple(clip)).to_image(resolution=dpi).save(str(out),format='PNG',quantize=False)

def picture(source,page,out,clip=None,dpi=144,ocr=None):
    source=Path(source).resolve();out=Path(out)
    if out.suffix!='.png':raise ValueError('supply output.png')
    if type(page) is not int or page<1:raise ValueError('physical page starts at 1')
    if not 36<=dpi<=600:raise ValueError('use 36..600 dpi')
    side=out.with_suffix('.png.crop.json' if clip else '.png.page.json')
    if out.exists() or side.exists():raise FileExistsError('preserve previous preview, choose new path '+str(out))
    dims,words,engine=geometry(source,page);w,h=dims
    region=list(clip or [0,0,w,h]);a,b,c,d=region
    if not (0<=a<c<=w+.01 and 0<=b<d<=h+.01):raise ValueError('clip x0 y0 x1 y1 in points within '+str(dims))
    if (c-a)*(d-b)*(dpi/72)**2>50000000:raise ValueError('reduce region or DPI')
    cut=[];near=[];inside=[]
    for l,t,r,z,word in words:
        if l>=a-.3 and t>=b-.3 and r<=c+.3 and z<=d+.3:inside.append(word)
        elif r>a+.3 and l<c-.3 and z>b+.3 and t<d-.3:cut.append(word)
        elif r>a-14 and l<c+14 and z>b-14 and t<d+14:near.append(word)
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        f=Path(td)/'capture.png';paint(source,page,dpi,region,f)
        _,width,height=imgsize(f.read_bytes())
        if abs(width-(c-a)*dpi/72)>3 or abs(height-(d-b)*dpi/72)>3:raise ValueError('unexpected crop size, inspect page rotation or CropBox')
        f.replace(out)
    record=dict(source=str(source),source_sha256=digest(source),page=page,clip=region,size_pt=dims,
                sha256=digest(out),size_px=[width,height],dpi=dpi,engine=engine,clipped_words=cut,
                nearby_words=near[:60],words_in_region=len(inside))
    if not clip:
        rec=out.with_suffix('.words.tsv')
        rec.write_text('x0\ty0\tx1\ty1\tword\n'+''.join('\t'.join([*(str(round(v,2)) for v in s[:4]),s[4]])+'\n' for s in words),encoding='utf8')
        record['coordinates']=rec.name
    save(side,record)
    print(out,'size pt',dims,'region',region,'px',width,height,'clipped',cut[:16],'nearby',near[:20])
    if ocr:
        if not shutil.which('tesseract'):raise RuntimeError('tesseract unavailable. Inspect the saved image directly.')
        data=cmd(['tesseract',out,'stdout','-l',ocr],75)
        txt=out.with_suffix('.ocr.txt');txt.write_text(data,encoding='utf8')
        record['unverified_ocr']={'path':txt.name,'sha256':digest(txt),'language':ocr};save(side,record)
        print('OCR candidates only. Verify signs, subscripts, units and groups on the image.')
    return record

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest='action',required=True)
    find=sub.add_parser('find')
    find.add_argument('index',type=Path);find.add_argument('pattern')
    find.add_argument('--source');find.add_argument('--pages')
    find.add_argument('-C',type=int,default=1);find.add_argument('--limit',type=int,default=30)
    read=sub.add_parser('read',help='print complete page ranges with physical line numbers')
    read.add_argument('index',type=Path);read.add_argument('source');read.add_argument('pages')
    view=sub.add_parser('view')
    view.add_argument('pdf',type=Path);view.add_argument('pages')
    view.add_argument('folder',type=Path);view.add_argument('--dpi',type=int,default=110)
    view.add_argument('--ocr',help='e.g. eng or chi_sim+eng if installed')
    crop=sub.add_parser('crop')
    crop.add_argument('pdf',type=Path);crop.add_argument('page',type=int)
    crop.add_argument('clip',nargs=4,type=float);crop.add_argument('png',type=Path)
    crop.add_argument('--dpi',type=int,default=240)
    args=ap.parse_args()
    if args.action=='find':
        scan_pages(args.index,args.pattern,args.source,args.pages,args.C,args.limit)
    elif args.action=='read':read_range(args.index,args.source,args.pages)
    elif args.action=='crop':picture(args.pdf,args.page,args.png,args.clip,args.dpi)
    else:
        if pdf:
            with pdf.open(args.pdf) as doc:n=len(doc)
        elif shutil.which('pdfinfo'):n=int(re.search(r'Pages:\s+(\d+)',cmd(['pdfinfo',args.pdf])).group(1))
        else:
            import pdfplumber
            with pdfplumber.open(args.pdf) as doc:n=len(doc.pages)
        for p in select(args.pages,n):
            picture(args.pdf,p,args.folder/f'p{p:03}.png',dpi=args.dpi,ocr=args.ocr)
if __name__=='__main__':main()
