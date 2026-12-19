"""Inventory inputs and check result keys, types and actual deliverables without guessing answers."""
import sys,json,hashlib,platform,shutil,importlib.util
from pathlib import Path
from zipfile import ZipFile

def digest(p):
    with p.open('rb') as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()
def required(spec):
    if isinstance(spec,dict):
        for k in ['required','required_fields','fields','required_keys','keys']:
            if k in spec and isinstance(spec[k],(dict,list)):return required(spec[k])
        if 'properties' in spec:return list(spec['properties'])
        return list(spec)
    if isinstance(spec,list):return [s if isinstance(s,str) else (s.get('name') or s.get('key') or s.get('field')) for s in spec if isinstance(s,(str,dict))]
    return []
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def check(obj,spec,key,errors):
    if isinstance(spec,list) and isinstance(obj,dict):
        for entry in spec:
            if isinstance(entry,str) and entry.isidentifier() and entry not in obj:errors.append(key+' missing '+entry)
            if not isinstance(entry,dict):continue
            name=entry.get('name') or entry.get('field') or entry.get('key')
            if not name:continue
            if name not in obj and entry.get('required',True):errors.append(key+' missing '+name)
            elif name in obj:check(obj[name],entry,key+'.'+name,errors)
        return
    if not isinstance(spec,dict):return
    types={'array':list,'object':dict,'integer':int,'number':(int,float),'boolean':bool,'string':str,'null':type(None)}
    t=spec.get('type')
    if isinstance(t,str) and t in types and (not isinstance(obj,types[t]) or (t in ('integer','number') and type(obj) is bool)):
        errors.append(key+' expected '+t);return
    if 'enum' in spec and obj not in spec['enum']:errors.append(key+' outside enum')
    if isinstance(obj,dict):
        for k in required(spec) if any(k in spec for k in ('required','required_fields','required_keys')) else []:
            if k and k not in obj:errors.append(key+' missing '+k)
        if isinstance(spec.get('fields'),list):check(obj,spec['fields'],key,errors)
        typed=spec.get('properties',spec.get('fields',{}))
        if isinstance(typed,dict):
            for k,v in obj.items():check(v,typed.get(k),key+'.'+k,errors)
    if isinstance(obj,list):
        if len(obj)<spec.get('minItems',0) or len(obj)>spec.get('maxItems',len(obj)):errors.append(key+' array length')
        for i,v in enumerate(obj):check(v,spec.get('items'),f'{key}[{i}]',errors)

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
    path=Path(sys.argv[1] if len(sys.argv)>1 else '/input/case.json')
    case=read(path);spec=case.get('output_contract');fields=required(spec)
    if len(sys.argv)<3:
        data=dict(case_id=case.get('case_id'),output_contract=spec,candidate_fields=fields,
                  python=platform.python_version(),tools={k:shutil.which(k) for k in 'libreoffice soffice pdftotext pdfinfo pdftoppm pdffonts tesseract fc-match'.split()},
                  modules={k:bool(importlib.util.find_spec(k)) for k in ('pymupdf','fitz','pptx','openpyxl','jsonschema')},
                  files=[dict(file=str(f),bytes=f.stat().st_size,sha256=digest(f)) for f in sorted(path.parent.rglob('*')) if f.is_file() and not f.is_symlink()])
        print(json.dumps(data,indent=2,ensure_ascii=False));return
    file=Path(sys.argv[2]);result=read(file);errors=[]
    if not isinstance(result,dict):raise SystemExit('result should be an object')
    if 'case_id' not in case or 'case_id' not in result or type(result['case_id'])!=type(case['case_id']) or result['case_id']!=case['case_id']:errors.append('check exact case_id')
    if not fields:print('Cannot infer keys. Read raw contract manually.')
    missing=[s for s in fields if s and s not in result]
    print('Candidate fields absent, inspect wrappers and optional fields:',missing)
    check(result,spec,'result',errors)
    if isinstance(spec,dict) and 'properties' in spec and '"$ref"' not in json.dumps(spec):
        try:
            import jsonschema
            jsonschema.validate(result,spec)
        except ImportError:print('Basic schema checking only')
        except Exception as e:errors.append('schema: '+str(e)[:500])
    delivery(file.parent,sys.argv[3:],errors)
    for f in sorted(file.parent.rglob('*')):
        if not f.is_file():continue
        if f.stat().st_size==0:errors.append('empty '+str(f))
        if f.suffix.lower()=='.pptx':
            try:
                with ZipFile(f) as z:
                    if z.testzip() or 'ppt/presentation.xml' not in z.namelist():errors.append('broken '+str(f))
            except Exception as e:errors.append('broken '+str(f)+' '+str(e))
        if f.suffix.lower()=='.pdf':
            with f.open('rb') as stream:
                if b'%PDF-' not in stream.read(1024):errors.append('missing PDF signature '+str(f))
        if f.suffix.lower() in ('.pptx','.pdf'):
            print(f.relative_to(file.parent),f.stat().st_size,digest(f))
    print('Errors:',errors,'Verify field semantics, actual artifact paths and previews separately.')
    if errors:sys.exit(1)
if __name__=='__main__':main()
