"""One read-only pass over supplied inputs. The index is a navigation aid, not evidence by itself."""
from pathlib import Path
import re, json, argparse, time
from contract import inventory_case
from deck import save, package, inventory, imgsize
from evidence import source_pages
from verify import chart_data

def brief(f,folder):
    d=package(f)
    info=inventory(d)
    compact=dict(size_emu=info['size_emu'],layouts={},slides=[])
    for key,layout in info['layouts'].items():
        slots=['%s:%s'%(s['idx'],s['type']) for s in layout['slots'] if 'idx' in s]
        compact['layouts'][key]=[layout['name'],slots]
    for i,s in enumerate(info['slides'],1):
        frames=0
        for shape in s['shapes']:
            if shape['kind']=='graphicFrame':
                frames+=1
                shape['frame']=frames
            for part in shape['chart_parts']:
                if part in d:shape.setdefault('chart_data',[]).append(chart_data(d,part))
        compact['slides'].append(dict(page=i,hidden=s['hidden'],first_line=s['text'].split('\n')[0][:120],
            notes=bool(s['notes'] and s['notes'][0].strip()),objects=len(s['shapes']),frames=frames))
    save(folder/'deck.json',info)
    return compact

def inspect(row,dest):
    f=Path(row['file']);suffix=f.suffix.lower()
    if suffix in ('.pptx','.potx'):
        row['deck']=brief(f,dest);print('  layouts',row['deck']['layouts'],'slides',len(row['deck']['slides']))
        return
    if suffix in ('.png','.jpeg','.jpg'):
        row['image']=imgsize(f.read_bytes())
        return
    if suffix not in ('.pdf','.xlsx','.docx','.md','.txt','.csv','.tsv','.json','.yaml','.yml','.tex'):
        row['review']='inspect original format with its own reader';return
    pages=source_pages(f);row['pages']=[]
    for j,body in enumerate(pages,1):
        name='p%03d.txt'%j
        (dest/name).write_text(body,encoding='utf8')
        marks=[]
        for line in body.splitlines():
            if re.match(r'^\s*(?:fig(?:ure)?\.?|table|appendix|supplement|图|表|附录|式)\s*[SA-Z]?\d',line,re.I):
                marks.append(line.strip()[:120])
        item=dict(page=j,file=name,chars=len(body),lead=re.sub(r'\s+',' ',body)[:100],possible_captions=marks[:14])
        if suffix=='.pdf' and len(body.strip())<70:item['review']='check raster/scan and OCR'
        row['pages'].append(item)
    print('  pages',len(pages),'check image/OCR',[p['page'] for p in row['pages'] if 'review' in p][:40])

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('case',type=Path)
    a.add_argument('dest',type=Path)
    x=a.parse_args()
    if x.dest.resolve().is_relative_to(x.case.resolve().parent):a.error('choose work directory outside input')
    x.dest.mkdir(parents=True,exist_ok=False)
    data=inventory_case(x.case.resolve())
    print('case',data['case_id'],'candidate fields',data['candidate_fields'],'tools',data['tools'])
    out=x.dest/'index.json';save(out,data)
    for i,row in enumerate(data['files'],1):
        dest=x.dest/('%03d'%i);dest.mkdir();row['index']=dest.name
        print(dest.name,row['file'],row['bytes'])
        try:inspect(row,dest)
        except Exception as e:
            row['read_error']=str(e);print('  check file manually:',str(e)[:250])
        save(out,data)
    print('Inspect original files and all required pages. Per-file inventory:',out)
if __name__=='__main__':main()
