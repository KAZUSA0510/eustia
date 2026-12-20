"""Inventory case files or validate an actual result. Unknown prose stays visible."""
import argparse, sys, json, hashlib, platform, shutil, importlib.util, re, math
from pathlib import Path
from zipfile import ZipFile
from deck import save

def digest(p):
    with Path(p).open('rb') as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()

def reject(s):raise ValueError('invalid JSON number '+s)
def unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:raise ValueError("duplicate JSON key "+k)
        result[k]=v
    return result
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'),parse_constant=reject,object_pairs_hook=unique)

def field_map(value):
    if isinstance(value,dict):return value
    if not isinstance(value,list):return {}
    out={}
    for item in value:
        if isinstance(item,str):key=item
        elif isinstance(item,dict):key=item.get('name') or item.get('field') or item.get('key')
        else:continue
        if isinstance(key,str) and re.fullmatch(r'[\w.-]+',key):
            out[key]=item if isinstance(item,dict) else {}
    return out

def fields(spec):
    """Return explicit required keys and per-key specs, without flattening child objects."""
    if isinstance(spec,list):props=field_map(spec)
    elif isinstance(spec,dict):
        props={}
        for k in ('properties','fields','keys','required_fields','required_keys'):
            if isinstance(spec.get(k),(list,dict)):
                props=field_map(spec[k]);break
        for k in ('required','required_fields','required_keys'):
            if isinstance(spec.get(k),(list,dict)):
                mandatory=field_map(spec[k])
                return list(mandatory),{**mandatory,**props}
        if 'properties' in spec:return [],props
        if not props:
            if spec.get('type') in ('object','string','integer','boolean','number','null','array') or any(k in spec for k in ('$schema','enum','oneOf','anyOf','$ref','allOf','items')):
                return [],{}
            props={k:v for k,v in spec.items() if k not in ('description','instructions','format','notes_on_format','example','optional_fields')}
    else:return [],{}
    return [k for k,v in props.items() if not isinstance(v,dict) or v.get('required') is not False],props

def required(spec):return fields(spec)[0]

def inventory_case(path):
    case=read(path);spec=case.get('output_contract');keys,props=fields(spec)
    return dict(case_id=case.get('case_id'),output_contract=spec,candidate_fields=keys,
                other_fields=[k for k in props if k not in keys],python=platform.python_version(),
                tools={k:shutil.which(k) for k in 'libreoffice soffice pdftotext pdfinfo pdftoppm pdffonts tesseract fc-match'.split()},
                modules={k:bool(importlib.util.find_spec(k)) for k in ('pymupdf','fitz','pdfplumber','openpyxl','jsonschema')},
                files=[dict(file=str(f),bytes=f.stat().st_size,sha256=digest(f)) for f in sorted(path.parent.rglob('*')) if f.is_file() and not f.is_symlink()])

def check(obj,spec,key,errors):
    kinds={'array':list,'object':dict,'integer':int,'number':(int,float),'boolean':bool,'string':str,'null':type(None)}
    if isinstance(spec,str) and spec in kinds:spec={'type':spec}
    if not isinstance(spec,(dict,list)):return
    meta=spec if isinstance(spec,dict) else {}
    typ=meta.get('type')
    allowed=[t for t in (typ if isinstance(typ,list) else [typ]) if isinstance(t,str) and t in kinds]
    if allowed and not any(isinstance(obj,kinds[t]) and not (type(obj) is bool and t in ('integer','number')) for t in allowed):
        errors.append(key+' expected '+str(typ));return
    if isinstance(meta.get('enum'),list) and obj not in meta['enum']:errors.append(key+' outside enum')
    if 'const' in meta and obj!=meta['const']:errors.append(key+' differs from const')
    if isinstance(obj,dict):
        req,props=fields(spec)
        for k in req:
            if k not in obj:errors.append(key+' missing '+k)
        for k,v in obj.items():
            if k in props:check(v,props[k],key+'.'+k,errors)
            elif meta.get('additionalProperties') is False:errors.append(key+' unexpected '+k)
    if isinstance(obj,list):
        if len(obj)<meta.get('minItems',0) or len(obj)>meta.get('maxItems',len(obj)):errors.append(key+' array length')
        for i,v in enumerate(obj):check(v,meta.get('items'),f'{key}[{i}]',errors)
    if isinstance(obj,str):
        if len(obj)<meta.get('minLength',0) or len(obj)>meta.get('maxLength',len(obj)):errors.append(key+' string length')
    if type(obj) in (float,int):
        if not math.isfinite(obj) or obj<meta.get('minimum',obj) or obj>meta.get('maximum',obj):errors.append(key+' numeric bounds')

def validate(case,result):
    errors=[]
    if not isinstance(result,dict):return ['result must be an object']
    if 'case_id' not in case or 'case_id' not in result or type(result['case_id'])!=type(case['case_id']) or result['case_id']!=case['case_id']:
        errors.append('check exact case_id and type')
    spec=case.get('output_contract')
    check(result,spec,'result',errors)
    if isinstance(spec,dict) and 'properties' in spec and '"$ref"' not in json.dumps(spec):
        try:
            import jsonschema
            schema=jsonschema.validators.validator_for(spec)
            schema.check_schema(spec)
            for issue in schema(spec).iter_errors(result):errors.append('schema: '+str(issue.message)[:350])
        except ImportError:pass
        except Exception as ex:print('Review schema manually:',str(ex)[:250])
    return errors

def verify_paths(base,obj,errors,key='result'):
    if isinstance(obj,dict):
        for k,v in obj.items():
            if k not in ('source','input','template','start','source_path','source_file'):
                verify_paths(base,v,errors,key+'.'+k)
    elif isinstance(obj,list):
        for i,v in enumerate(obj):verify_paths(base,v,errors,f'{key}[{i}]')
    elif isinstance(obj,str) and len(obj)<500 and '\n' not in obj:
        s=obj.strip()
        if '://' in s or s.startswith(('/input/','/skills/','/app/work/')):return
        if not (re.search(r'\.(pptx|pdf|png|jpg|jpeg|xlsx|docx|json|csv|md|txt|tsv)$',s,re.I)
                and (s.startswith('/app/output/') or re.search(r'(?:file|path|deck|pptx|pdf|preview|artifact|deliverable|slide_file|文件|路径|预览)',key,re.I))):return
        f=Path(s)
        if s.startswith('/app/output/'):f=Path(s[len('/app/output/'):])
        if not f.is_absolute():f=base/f
        try:
            if not f.resolve().is_relative_to(base.resolve()):errors.append(key+' outside output '+s)
            elif not f.is_file() or not f.stat().st_size:errors.append(key+' missing file '+s)
        except (OSError,ValueError):errors.append(key+' invalid path '+s)

def check_folder(base,result,errors):
    verify_paths(base,result,errors)
    found=[]
    for f in sorted(base.rglob('*')):
        if f.is_symlink():errors.append('symlink '+str(f));continue
        if not f.is_file():continue
        if f.stat().st_size==0:errors.append('empty '+str(f))
        if f.suffix.lower()=='.pptx':
            try:
                with ZipFile(f) as z:
                    if z.testzip() or 'ppt/presentation.xml' not in z.namelist():errors.append('broken '+str(f))
            except Exception as ex:errors.append('PPTX '+str(ex))
        if f.suffix.lower()=='.pdf':
            with f.open('rb') as stream:
                if not stream.read(1024).lstrip().startswith(b'%PDF-'):errors.append('not a PDF '+str(f))
        if f.suffix.lower()=='.png':
            with f.open('rb') as stream:
                if stream.read(8)!=b'\x89PNG\r\n\x1a\n':errors.append('not a PNG '+str(f))
        if f.name.endswith('.index.json') and f.with_name(f.name[:-11]+'.pptx').exists():
            index=read(f)
            if isinstance(index,dict) and 'automatic_status' in index:
                for entry in index.get('artifacts',[]):
                    path=f.parent/entry['path']
                    if not path.resolve().is_relative_to(base.resolve()) or not path.is_file() or digest(path)!=entry.get('sha256'):
                        errors.append('index artifact missing or changed '+entry['path'])
                if index.get('automatic_status')!='automated_checks_passed':
                    print(f.name,'review outstanding:',index.get('automatic_status'),index.get('flags'),index.get('flagged_pages'))
        if f.suffix.lower() in ('.pptx','.pdf'):
            found.append(f.suffix.lower())
            print(f.relative_to(base),f.stat().st_size,digest(f))
    if '.pptx' not in found:errors.append('no editable deck')
    if '.pdf' not in found and not any(base.rglob('*.png')):errors.append('no real PDF/PNG preview')

def delivery(folder,files,errors):
    folder=folder.resolve()
    for entry in files:
        f=(folder/entry).resolve()
        if not f.is_relative_to(folder) or not f.is_file():
            errors.append('missing deliverable under output '+entry);continue
        if f.suffix.lower()!='.pptx':continue
        review=f.with_suffix('.review.json')
        if not review.exists():
            print('No adjacent review. Check final hashes manually.',entry);continue
        record=read(review)
        if record.get('pptx_sha256')!=digest(f):errors.append('deck changed since review '+entry)
        pdf=f.with_suffix('.pdf')
        if pdf.exists() and record.get('pdf_sha256')!=digest(pdf):errors.append('PDF changed since review '+entry)
        for img in record.get('preview_files',[]):
            preview=(f.parent/img['file']).resolve()
            if not preview.is_relative_to(folder) or not preview.exists() or digest(preview)!=img['sha256']:
                errors.append('missing or changed preview '+img['file'])
        print('review status',record.get('status'),'check outstanding issues')

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('case',type=Path,nargs='?',default=Path('/input/case.json'))
    a.add_argument('result',type=Path,nargs='?')
    a.add_argument('deliverables',nargs='*')
    a.add_argument('--draft',type=Path,help='seed a partial checkpoint in a NEW file')
    args=a.parse_args()
    case=read(args.case)
    keys,props=fields(case.get('output_contract'))
    if args.draft:
        if args.draft.exists():a.error('retain existing draft')
        draft={k:None for k in keys}
        draft['case_id']=case.get('case_id')
        if 'status' in draft:draft['status']='partial'
        args.draft.parent.mkdir(exist_ok=True,parents=True);save(args.draft,draft)
        print('Provisional fields only. Resolve nulls and verify status vocabulary.',args.draft)
    if args.result is None:
        if not args.draft:print(json.dumps(inventory_case(args.case),indent=2,ensure_ascii=False))
        return
    result=read(args.result)
    errors=validate(case,result)
    if not keys:print('Read full contract, no explicit mandatory keys recognized.')
    if isinstance(result,dict):
        print('Candidate required keys:',keys,'Unresolved nulls:',[k for k in keys if result.get(k) is None])
    delivery(args.result.parent,args.deliverables,errors)
    check_folder(args.result.parent,result,errors)
    print('Errors:',errors,'Review prose, field semantics, allowed uncertainty and scientific content separately.')
    if errors:sys.exit(1)
if __name__=='__main__':main()
