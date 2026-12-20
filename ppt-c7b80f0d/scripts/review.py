"""Render, re-open and compare delivered files. Flags are review requests, never scores."""
from deck import *
import argparse,subprocess as sp,shutil,platform,time,tempfile
from collections import defaultdict
try:
    import pymupdf as pdf
except ImportError:
    try: import fitz as pdf
    except ImportError: pdf=None

def norm(s): return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(s))).casefold()
def reader_id():
    if pdf:return 'PyMuPDF '+str(getattr(pdf,'VersionBind',getattr(pdf,'__version__','')))
    if shutil.which('pdftotext'):
        try:
            v=sp.run(['pdftotext','-v'],capture_output=True,encoding='utf8',errors='replace',timeout=5)
            return (v.stderr or v.stdout).splitlines()[0]
        except Exception:return 'Poppler pdftotext'
    try:
        import pdfplumber
        return 'pdfplumber '+str(pdfplumber.__version__)
    except ImportError:return 'no PDF text tool'
def cmd(args,timeout=25):
    return sp.run([str(x) for x in args],stdout=sp.PIPE,stderr=sp.PIPE,encoding='utf8',errors='replace',timeout=timeout,check=True).stdout.strip()
def render(ppt):
    office=shutil.which('libreoffice') or shutil.which('soffice')
    if not office: raise RuntimeError('Office renderer unavailable. Supply independently exported PDF via --pdf.')
    folder=Path(tempfile.mkdtemp(prefix='paper-talk-')).resolve()
    record={}
    try:
        record['log']=cmd([office,'-env:UserInstallation='+(folder/'profile').as_uri(),'--headless','--convert-to','pdf:impress_pdf_Export','--outdir',folder,ppt.resolve()],150)
        temp=folder/(ppt.stem+'.pdf')
        if not temp.is_file() or not temp.stat().st_size: raise RuntimeError('PDF export missing: '+record['log'])
        shutil.copyfile(temp,ppt.with_suffix('.pdf'))
        try:record['engine']=cmd([office,'--version'])
        except Exception as e:record.update(engine=office,version_error=repr(e))
    finally:
        for attempt in range(4):
            try:shutil.rmtree(folder);break
            except FileNotFoundError:break
            except OSError as e:
                if attempt==3:record['profile_cleanup_error']=repr(e)
                else:time.sleep(.15*2**attempt)
    return record
def readpages(path):
    if pdf:
        with pdf.open(path) as d:
            if d.needs_pass:raise ValueError('encrypted PDF, request an authorized readable copy')
            return [p.get_text() for p in d]
    if not shutil.which('pdftotext'):
        try:
            import pdfplumber
        except ImportError as e:raise RuntimeError('need PyMuPDF, pdftotext or pdfplumber to read PDF') from e
        with pdfplumber.open(path) as d:return [p.extract_text(x_tolerance=1) or '' for p in d.pages]
    raw=sp.run(['pdftotext','-layout',str(path),'-'],stdout=sp.PIPE,stderr=sp.PIPE,check=True,timeout=90)
    pages=raw.stdout.decode('utf8',errors='replace').split('\f')
    if pages and not pages[-1].strip():pages.pop()
    return pages
def extract(path,dest):
    dest.mkdir(exist_ok=True,parents=True)
    for i,body in enumerate(readpages(path),1):
        (dest/f'p{i:03}.txt').write_text(body,encoding='utf8')
        print(i,len(body),body[:60].replace('\n',' '),'OCR?' if len(body.strip())<70 else '')
def crop(path,page,coords,out):
    if not pdf: raise RuntimeError('use pdftoppm -singlefile -f N -l N -r 216 -x X -y Y -W W -H H -png instead')
    with pdf.open(path) as d:
        p=d[page-1]; box=pdf.Rect(*coords)
        if page<1 or box.is_empty or not p.rect.contains(box): raise ValueError(str(p.rect))
        words=p.get_text("words")
        cut=[w[4] for w in words if box.intersects(pdf.Rect(w[:4])) and not box.contains(pdf.Rect(w[:4]))]
        if cut: print("WARNING: clipped words",cut[:30])
        for t in ("left","right","above","below"):
            if t=="left": strip=pdf.Rect(box.x0-22,box.y0,box.x0,box.y1)
            if t=="right": strip=pdf.Rect(box.x1,box.y0,box.x1+22,box.y1)
            if t=="above": strip=pdf.Rect(box.x0,box.y0-12,box.x1,box.y0)
            if t=="below": strip=pdf.Rect(box.x0,box.y1,box.x1,box.y1+12)
            near=[w[4] for w in words if strip.intersects(pdf.Rect(w[:4]))]
            if near:print("Review outside",t,near[:25])
        p.get_pixmap(clip=box,matrix=pdf.Matrix(3,3),alpha=False).save(str(out))
        record=dict(source=str(path.resolve()),source_sha256=sha(path.read_bytes()),page=page,clip=coords,sha256=sha(out.read_bytes()),clipped_words=cut)
        save(out.with_suffix(out.suffix+'.crop.json'),record)
        print(record)
def inspect_pdf(f,folder):
    if not pdf:
        if any(not shutil.which(k) for k in ('pdftotext','pdftoppm','pdfinfo')):
            import pdfplumber
            out=[]
            with pdfplumber.open(f) as doc:
                for i,p in enumerate(doc.pages,1):
                    p.to_image(width=1440).save(str(folder/f'page-{i:03}.png'),format='PNG',quantize=False)
                    # Mixed Latin and CJK fonts can have different metrics on one baseline.
                    spans=p.extract_words(line_dir_rotated='ltr',char_dir_rotated='btt',use_text_flow=True,x_tolerance=1,return_chars=True)
                    for word in spans:
                        first=word['chars'][0]; matrix=first.get('matrix');sz=first.get('size',0)
                        if matrix and first.get('upright') and sz and not p.rotation and re.search(r'[\u3400-\u9fff]',word['text']):
                            baseline=p.height-matrix[5]
                            if word['bottom']-baseline>.65*sz:
                                word.update(top=baseline-.88*sz,bottom=baseline+.12*sz)
                    words=[[t['x0'],t['top'],t['x1'],t['bottom'],t['text']] for t in spans]
                    out.append(dict(text=p.extract_text(x_tolerance=1) or '',words=words,size_pt=[p.width,p.height],
                                    fonts=sorted(set(str(t.get('fontname','')) for t in p.chars)),
                                    reader='pdfplumber',visual_check='manual'))
            return out
        pages=readpages(f)
        n=int(re.search(r'Pages:\s+(\d+)',cmd(['pdfinfo',f])).group(1))
        cmd(['pdftoppm','-scale-to','1440','-png',f,folder/'page'],160)
        rows=[dict(text=pages[i] if i<len(pages) else '',fonts='see pdffonts',visual_check='manual') for i in range(n)]
        try:
            boxes=parse(cmd(['pdftotext','-bbox',f,'-'],90))
            for r,page in zip(rows,boxes.findall('.//{*}page')):
                r['size_pt']=[float(page.get(k)) for k in ('width','height')]
                r['words']=[[float(w.get(k)) for k in ('xMin','yMin','xMax','yMax')]+[w.text or ''] for w in page.findall('.//{*}word')]
        except Exception as e:
            for r in rows:r['coordinate_error']=str(e)
        return rows
    out=[]
    with pdf.open(f) as doc:
        for i,p in enumerate(doc,1):
            scale=1440/p.rect.width
            pic=p.get_pixmap(matrix=pdf.Matrix(scale,scale),alpha=False)
            pic.save(str(folder/f'page-{i:03}.png'))
            data=p.get_text('dict',flags=0)
            spans=[s for b in data['blocks'] for line in b.get('lines',[]) for s in line['spans'] if s['text'].strip()]
            # LibreOffice may draw CJK glyphs as paths and add an invisible search layer.
            # WPS may use real fill-and-stroke instead of a bold font face.
            try:
                strokes={(r['font'],round(r['chars'][0][2][0]),round(r['chars'][0][2][1])) for r in p.get_texttrace() if r['type']==1 and r['chars']}
            except (RuntimeError,IndexError,AttributeError,TypeError):strokes=set()
            for span in spans:
                if (span['font'],*map(round,span['origin'])) in strokes:span['stroke']=True
            rec=dict(text=p.get_text(),fonts=sorted(set(s['font'] for s in spans)),size_pt=list(p.rect)[2:],
                     min_pt=round(min((s['size'] for s in spans),default=0),1),
                     images=[list(img['bbox']) for img in p.get_image_info()],
                     edges=[s['text'][:60] for s in spans if s.get('alpha',255)>0 and not (p.rect+(-2,-2,2,2)).contains(pdf.Rect(s['bbox']))])
            from legibility import measure
            rec['spans']=[measure(s,pic,scale) for s in spans]
            rec['words']=[w[:5] for w in p.get_text('words')]
            out.append(rec)
    return out

def check_pdf_cells(tree,preview,issues):
    """Measure cell contents in the real PDF using the actual slide grid in points."""
    from checks import clean
    tables=[]
    for frame in tree.findall('p:cSld/p:spTree/p:graphicFrame',NS):
        table=frame.find('.//a:tbl',NS)
        if table is None:continue
        oid=frame.find('p:nvGraphicFramePr/p:cNvPr',NS).get('id')
        boxes=rect(frame)
        if not boxes or 'words' not in preview or any(k.get('gridSpan') or k.get('rowSpan') for k in table.iter(q('a:tc'))):
            issues.append('manually verify merged or unmeasured table '+oid);continue
        x0,y,w,h=[v/12700 for v in boxes]
        grid=[int(col.get('w'))/12700 for col in table.findall('a:tblGrid/a:gridCol',NS)]
        for ri,row in enumerate(table.findall('a:tr',NS),1):
            height=int(row.get('h'))/12700
            x=x0
            cells=row.findall('a:tc',NS)
            if len(cells)!=len(grid):issues.append('malformed table '+oid)
            for ci,(cell,width) in enumerate(zip(cells,grid),1):
                want=text(cell)
                got=' '.join(word for l,t,r,b,word in preview['words'] if x<=(l+r)/2<x+width and y<=(t+b)/2<y+height)
                same=clean(want)==clean(got)
                tables.append(dict(id=oid,row=ri,col=ci,expected=want,observed=got,match=same))
                if not same:issues.append(f'PDF table {oid} R{ri}C{ci} expected {want!r}, extracted {got!r}')
                x+=width
            y+=height
    return tables

def check_pdf_charts(tree,preview,plan_page,issues):
    """For native category charts, check words inside the frame, not global matches."""
    from checks import clean
    from sheets import number
    from charts import C
    frames=[s for s in tree.findall('p:cSld/p:spTree/p:graphicFrame',NS) if s.find('.//'+C+'chart') is not None]
    specs=[v for v in plan_page.get('items',[]) if 'series' in v or 'chart' in v]
    results=[]
    for j,frame in enumerate(frames):
        ident=frame.find('p:nvGraphicFramePr/p:cNvPr',NS).get('id')
        rec=dict(id=ident,measured=[],manual=[]);results.append(rec)
        prefix=f'PDF chart {ident} '
        if not rect(frame) or not preview.get('words'):
            issues.append(prefix+'cannot measure labels');continue
        x,y,w,h=[v/12700 for v in rect(frame)]
        inside=[(clean(t),(l+r)/2,(b+a)/2) for l,a,r,b,t in preview['words']
                if x-2<=(l+r)/2<=x+w+2 and y-2<=(a+b)/2<=y+h+2]
        rec['words']=inside
        if not inside:issues.append(prefix+'empty frame or rasterized text');continue
        if j>=len(specs):
            rec['manual'].append('no matching declared series');continue
        item=specs[j];kind=item.get('chart')
        if not item.get('series') or not kind:
            rec['manual'].append('inspect original axis, categories and data labels');continue
        alltext=''.join(t[0] for t in inside)
        for key in ('axis','category'):
            if item.get(key) and clean(item[key]) not in alltext:issues.append(prefix+'check '+key+' '+item[key])
        if len(item['series'])>1 or item.get('legend'):
            for name in item.get('names',[]):
                if clean(name) not in alltext:issues.append(prefix+'legend '+str(name))
        # Follow aligned label centers. Do not treat tick labels elsewhere as observations.
        pairs=item['series'][0];coord=2 if kind=='bar' else 1;direction=-1 if coord==2 else 1
        marks=[]
        for name,val in pairs:
            key=clean(name)
            if key not in alltext:issues.append(prefix+'missing category '+key)
            hits=[t for t in inside if t[0]==key]
            if len(hits)!=1:
                rec['manual'].append('inspect split or ambiguous category '+key);marks.append(None)
            else:marks.append(hits[0][coord])
        if any(v is None for v in marks):continue
        if any(direction*(b-a)<=0 for a,b in zip(marks,marks[1:])):
            issues.append(prefix+'category order');continue
        if not item.get('labels',len(item['series'])*len(pairs)<=8 and kind!='line'):
            rec['manual'].append('no labels: visually compare marks and axis');continue
        if len(item['series'])!=1:
            rec['manual'].append('compare grouped labels and series colors');continue
        for k,((label,value),mark) in enumerate(zip(pairs,marks)):
            delta=min([abs(mark-z) for n,z in enumerate(marks) if n!=k] or [h if coord==2 else w])
            candidates=[]
            for t in inside:
                if abs(mark-t[coord])>max(4,delta*.23) or t[0]==clean(label):continue
                try:num=number(t[0].replace(',',''))
                except ValueError:continue
                candidates.append(str(num))
            target=number(value)
            fmt=item.get('format','General')
            if fmt!='General':
                from decimal import Decimal,ROUND_HALF_UP
                target=target.quantize(Decimal(1).scaleb(-len(fmt.partition('.')[2])),rounding=ROUND_HALF_UP)
            match=any(number(c)==target for c in candidates)
            rec['measured'].append(dict(category=label,expected=str(target),nearby=candidates,match=match))
            if not match:issues.append(prefix+f'{label}: inspect value {target}, nearby {candidates}')
    return results

def audit(ppt,plan,doc,report):
    from evidence import assess,source_pages,exact_phrase
    package_data=package(ppt); info=inventory(package_data); template=Path(plan.get('template') or plan['start']); orig=package(template)
    report.update(pptx_sha256=sha(ppt.read_bytes()),template_sha256=sha(template.read_bytes()),
                  pages=[],source_files={},flags=[],masters=info['masters'],n=len(info['slides']))
    flags=report['flags']
    from verify import verify
    structural=verify(package_data,plan,info)
    report['package']=structural
    flags.extend(structural['flags'])
    for f,b in orig.items():
        if f.startswith(('ppt/slideMasters/','ppt/slideLayouts/','ppt/theme/')) and package_data.get(f)!=b: flags.append('changed template part '+f)
    if info['size_emu']!=inventory(orig)['size_emu']: flags.append('canvas size changed')
    if len(plan['pages'])!=report['n'] or plan.get('expected_count',report['n'])!=report['n']: flags.append('page count')
    total=sum(p.get('seconds',0) for p in plan['pages']);report['talk_seconds']=total
    if 'seconds' in plan and (not total or total>plan['seconds']): flags.append('timing')
    if doc is not None and len(doc)!=report['n']: flags.append('export page count')
    checks=defaultdict(set); cache={}
    numeric=assess(plan,info['slides'],cache)
    report['evidence_check']=numeric
    flags.extend(numeric['flags'])
    match={}
    layoutfile=ppt.with_suffix('.layout.json')
    layouts=load(layoutfile) if layoutfile.exists() else {}
    if layouts and layouts['pptx_sha256']!=report['pptx_sha256']: flags.append('stale layout report');layouts={}
    if shutil.which('fc-match'):
        for style in list(plan.get('styles',{}).values())+[s for p in plan['pages'] for s in p.get('items',[])]:
            for k in ('latin','ea'):
                if style.get(k) and style[k] not in match and not style[k].startswith('+'):
                    try:match[style[k]]=cmd(['fc-match','-f','%{family}',style[k]])
                    except Exception as err:flags.append('font discovery unavailable: '+str(err))
        report['font_matches']=match
        for name,actual in match.items():
            if norm(name) not in norm(actual): flags.append('font fallback '+name+' => '+actual)
    for i,(s,p) in enumerate(zip(info['slides'],plan['pages']),1):
        issues=list(numeric['pages'][i-1]['flags']);rel=s['links'];layout=next((f for f in rel.values() if '/slideLayouts/' in f),None)
        if i<=len(structural['pages']):issues.extend(structural['pages'][i-1]['flags'])
        if s.get('hidden'):issues.append('hidden slide')
        rec=dict(page=i,layout=layout,flags=issues,claim=p.get('claim'),evidence=[],uncertainty=p.get('uncertainty'))
        report['pages'].append(rec)
        expected=info['layouts'].get(str(p.get('layout'))) if 'layout' in p else next((v for v in info['layouts'].values() if v['path']==layout),None)
        if not layout or not expected or expected['path']!=layout: issues.append('layout mismatch')
        else:
            rec['master']=expected['master']
            if rec['master'] not in relations(package_data,layout).values():issues.append('master mismatch')
        if layouts: issues.extend(layouts['pages'][i-1]['flags'])
        if not s['notes'] or not p.get('notes') or norm(p['notes']) not in norm(s['notes'][0]): issues.append('speaker notes')
        if not p.get('claim') or not p.get('evidence'): issues.append('missing claim or evidence')
        for e in p.get('evidence',[]):
            record=dict(e);rec['evidence'].append(record)
            src=Path(e['source'])
            if not src.is_file(): issues.append('missing source '+str(src)); continue
            if str(src) not in report['source_files']: report['source_files'][str(src)]=sha(src.read_bytes())
            if not e.get('locator'): issues.append('no locator')
            if not e.get('quote'):record['quote_check']='manual (figure/data)';continue
            try:
                if src not in cache:
                    cache[src]=source_pages(src)
                number=int(e.get('page',1))
                if number<1: raise ValueError('page is 1-based')
                hit=exact_phrase(e['quote'],cache[src][number-1]);record['quote_check']=hit
                if not hit: issues.append('verify quote '+e['locator'])
            except Exception as ex:
                record['quote_check']='unknown';issues.append('source read '+str(ex))
        preview=doc[i-1] if doc is not None and i<=len(doc) else None
        if p.get('sample_info'):
            from sample import compare
            compare(orig,package_data,s,p,preview,issues)
        from alignment import inspect_page
        observed=p
        check_plan=plan
        if plan.get('edits'):
            observed=dict(p,items=list(p.get('items',[])))
            tracked={str(it['id']) for it in observed['items'] if it.get('id') is not None}
            for v in s['shapes']:
                if v['kind']!='sp' or not v['text'] or v['id'] in tracked:continue
                role={'ctrTitle':'cover','title':'title','subTitle':'subtitle','ftr':'footer',
                      'dt':'date','sldNum':'page_number'}.get(v.get('type'),'body')
                observed['items'].append(dict(id=v['id'],role=role,text=v['text'],observed_only=True))
            check_plan=dict(plan,pages=list(plan['pages']))
            check_plan['pages'][i-1]=observed
        rec['objects']=inspect_page(package_data,s,check_plan,i,info,issues,preview)
        if preview:
            from legibility import inspect,reconcile,image_region,word_ink
            prepared=[{**plan.get('styles',{}).get(o['role'],{}),**o} for o in observed.get('items',[])]
            for row in rec['objects']:
                pos=next((j for j,k in enumerate(prepared,2) if str(k.get('id',j))==row['id']),None)
                if pos is not None:inspect(row,preview,prepared[pos-2],issues)
            if i<=len(report.get('preview_files',[])) and 'size_pt' in preview:
                raster=ppt.parent/report['preview_files'][i-1]['file']
                try:
                    if 'spans' not in preview and preview.get('words'):
                        missing=word_ink(raster,preview['size_pt'],preview['words'])
                        if missing:issues.append('check missing raster text '+str(missing[:6]))
                    for item,row in zip(prepared,rec['objects']):
                        if 'image' not in item or not row.get('actual_pt'):continue
                        score=image_region(item['image'],raster,preview['size_pt'],row['actual_pt'])
                        row['raster_check']=score
                        if score.get('inspect'):issues.append('check changed, hidden or cropped rendered figure '+row['id'])
                except (OSError,ValueError,IndexError) as ex:issues.append('manual raster check: '+str(ex)[:200])
            if not plan.get('edits'):rec['fit_observations']=reconcile(rec,prepared,rec['objects'])
            rec['export']={k:v for k,v in preview.items() if k not in ('text','words','spans')}
            tree=parse(package_data[s['path']])
            rec['export']['cells']=check_pdf_cells(tree,preview,issues)
            rec['export']['charts']=check_pdf_charts(tree,preview,p,issues)
            if preview.get('edges'): issues.append('text outside PDF')
            if '\ufffd' in preview['text']: issues.append('replacement glyph')
            if 'size_pt' in preview and any(abs(b/12700-a)>1.5 for a,b in zip(preview['size_pt'],info['size_emu'])): issues.append('PDF size')
        media=[sha(package_data[t]) for t in rel.values() if '/media/' in t]
        if not p.get('items') and preview:
            for fragment in s['text'].splitlines():
                if norm(fragment) not in norm(preview['text']):issues.append('PDF text '+fragment[:50])
        for k,raw in enumerate(p.get('items',[])):
            item={**plan.get('styles',{}).get(raw['role'],{}),**raw}
            role=item['role']
            if item.get('idx') is not None and not any(sh.get('idx')==item['idx'] for sh in s['shapes']):issues.append('lost slot '+role)
            if 'image' in item:
                if not Path(item['image']).is_file() or sha(Path(item['image']).read_bytes()) not in media:issues.append('media mismatch '+role)
                if preview and 'images' in preview and layouts:
                    box=layouts['pages'][i-1]['items'][k]['emu']
                    x,y,w,h=[v/12700 for v in box]
                    if not any(max(abs(a-b) for a,b in zip(r,[x,y,x+w,y+h]))<4 for r in preview['images']): issues.append('verify exported image '+role)
            values=[str(c) for row in item.get('table',[]) for c in row]+[item.get('text','')]
            for val in values:
                if norm(val) not in norm(s['text']): issues.append('PPT text '+val[:50])
                # Poppler interleaves neighbouring columns in plain text. Use the verified object region.
                if preview and norm(val) not in norm(preview['text']):
                    oid=str(item.get('id',k+2))
                    hit=any(o['id']==oid and o.get('pdf_region_match') for o in rec['objects'])
                    cell=any(t['id']==oid and t['match'] and norm(t['expected'])==norm(val)
                             for t in rec['export']['cells'])
                    if not (hit or cell):issues.append('PDF text '+val[:50])
            if role in ('title','folio','footer','subtitle') and layouts:
                a=layouts['pages'][i-1]['items'][k];checks[str(layout)+' '+role].add(str((a['box'],a['pt'],item.get('color'),item.get('ea'),item.get('latin'))))
    for key,v in checks.items():
        if len(v)>1:flags.append('style/position drift '+key)
    report['styles_by_layout']={k:sorted(v) for k,v in checks.items()}
    report['status']='partial' if doc is None else 'review' if flags or any(r['flags'] for r in report['pages']) else 'automated_checks_passed'

def run(args):
    ppt=Path(args.deck).resolve()
    folder=ppt.parent/(ppt.stem+'-preview');folder.mkdir(exist_ok=True)
    report={'status':'partial','python':platform.python_version(),'pdf_text_reader':reader_id(),'requires_visual_and_scientific_review':True}
    path=ppt.with_suffix('.review.json'); doc=None;start=time.monotonic()
    try:
        if not args.pdf: report['renderer']=render(ppt)
        else:
            report['renderer']={'provided_pdf':str(args.pdf)}
            if getattr(args,'pdf_engine',None):report['renderer']['reported_engine']=args.pdf_engine
        f=Path(args.pdf) if args.pdf else ppt.with_suffix('.pdf')
        report['pdf_path']=str(f)
        if pdf:
            with pdf.open(f) as opened:
                report['renderer']['pdf_metadata']={k:v for k,v in (opened.metadata or {}).items()
                                                   if k in ('producer','creator') and v}
        report['preview_files']=[]
        report['pdf_sha256']=sha(f.read_bytes())
        with tempfile.TemporaryDirectory(dir=folder.parent) as td:
            doc=inspect_pdf(f,Path(td))
            images=sorted(Path(td).glob('page-*.png'),key=lambda v:int(v.stem.split('-')[-1]))
            if not images or len(images)!=len(doc):raise ValueError('incomplete PNG export')
            for i,pic in enumerate(images,1):
                dst=folder/f'page-{i:03}.png'
                pic.replace(dst)
                report['preview_files'].append({'file':str(dst.relative_to(ppt.parent)),'sha256':sha(dst.read_bytes())})
        if f.stat().st_mtime+1<ppt.stat().st_mtime:report['stale_pdf_possible']=True
        if shutil.which('pdffonts'):
            try:report['pdffonts']=cmd(['pdffonts',f])
            except Exception as err:report['font_error']=str(err)
    except Exception as e: report['render_error']=repr(e);doc=None
    try: audit(ppt,load(args.plan or ppt.with_suffix('.evidence.json')),doc,report)
    except Exception as e:report['audit_error']=repr(e);raise
    finally:
        extras=sorted({p.name for p in folder.glob('page-*.png')}-{Path(e['file']).name for e in report.get('preview_files',[])})
        if extras:
            report.setdefault('flags',[]).append('untracked previews '+str(extras))
            report['status']='partial' if doc is None else 'review'
        if report.get('stale_pdf_possible'):
            report.setdefault('flags',[]).append('PDF older than deck')
            report['status']='partial' if doc is None else 'review'
        report['review_seconds']=round(time.monotonic()-start,3); save(path,report)
        print(path,report['status'],report.get('render_error',''),report.get('flags'),[(p['page'],p['flags']) for p in report.get('pages',[]) if p['flags']])
    if report['status']=='partial':sys.exit(2)
if __name__=='__main__':
    if sys.argv[1]=='extract':extract(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=='crop':crop(Path(sys.argv[2]),int(sys.argv[3]),list(map(float,sys.argv[4:8])),Path(sys.argv[8]))
    else:
        a=argparse.ArgumentParser();a.add_argument('deck');a.add_argument('--pdf');a.add_argument('--pdf-engine');a.add_argument('--plan');run(a.parse_args())
