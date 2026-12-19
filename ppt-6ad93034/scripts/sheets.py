"""Read stored worksheet values at their physical addresses. No calculation or downloads."""
from io import BytesIO, StringIO
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree import ElementTree as ET
import re, csv, posixpath, unicodedata
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

S = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'

def number(value):
    s = unicodedata.normalize("NFKC",str(value)).replace("−","-").strip()
    if not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?',s):
        raise ValueError("expected a finite plain number, check unit/percent/sign: "+s[:80])
    v = Decimal(s)
    if not v.is_finite() or abs(v.adjusted())>308:
        raise ValueError("number outside supported precision")
    return v

def column(n):
    if not 1<=n<=16384: raise ValueError("invalid column")
    s=''
    while n:
        n,k=divmod(n-1,26)
        s=chr(k+65)+s
    return s

def address(ref):
    m=re.fullmatch(r'\$?([A-Za-z]{1,3})\$?([1-9]\d{0,6})',ref)
    if not m:raise ValueError("invalid A1 address "+ref)
    col=0
    for c in m[1].upper():col=col*26+ord(c)-64
    if col>16384 or int(m[2])>1048576:raise ValueError('address outside worksheet')
    return int(m[2]),col

def worksheets(src):
    """Resolve shared strings, inline strings and cached values. Gaps stay gaps."""
    def content(n):return ''.join(t.text or '' for t in n.iter(S+'t'))
    with ZipFile(BytesIO(src) if isinstance(src,bytes) else src) as z:
        def tree(path):return ET.fromstring(z.read(path))
        rels={e.get('Id'):posixpath.normpath(posixpath.join('xl', e.get('Target'))).lstrip('/')
              for e in tree("xl/_rels/workbook.xml.rels") if e.get('TargetMode')!='External'}
        ss=[content(n) for n in tree('xl/sharedStrings.xml')] if 'xl/sharedStrings.xml' in z.namelist() else []
        result={}
        for e in tree('xl/workbook.xml').iter(S+'sheet'):
            name=e.get('name')
            part=rels[e.get('{'+R+'}id')]
            data={}; last_row=0
            for row in tree(part).iter(S+'row'):
                r=int(row.get('r',last_row+1));last_row=r; col=0
                for c in row.findall(S+'c'):
                    ref=c.get('r');rr,col=address(ref) if ref else (r,col+1)
                    typ=c.get('t','n');v=c.findtext(S+'v','')
                    if typ=='s':v=ss[int(v)]
                    elif typ=='inlineStr':v=content(c)
                    elif typ=='b':v={'1':'TRUE','0':'FALSE'}.get(v,v)
                    elif typ=='e':v=''
                    if v!='':data[rr,col]=v
            result[name]=data
        return result

def text_sheets(src):
    out=[]
    for name,data in worksheets(src).items():
        stream=StringIO()
        w=csv.writer(stream,delimiter='\t',lineterminator='\n')
        rows={};last=0
        for (r,c),v in data.items():
            rows.setdefault(r,{})[c]=v;last=max(last,r)
        if sum(max(row) for row in rows.values())>3000000:
            raise ValueError("very sparse sheet, inspect specified addresses directly with worksheets()")
        for r in range(1,last+1):
            row=rows.get(r,{})
            w.writerow([row.get(c,'') for c in range(1,max(row,default=0)+1)])
        out.append(stream.getvalue())
    return out

def rectangle(book,formula):
    sheet,span=formula.rsplit('!',1)
    sheet=sheet.strip()
    if sheet.startswith("'") and sheet.endswith("'"):sheet=sheet[1:-1].replace("''","'")
    sheet=re.sub(r'^\[0\]','',sheet)
    data=book[sheet]
    ends=span.split(':')
    top,left=address(ends[0]);bot,right=address(ends[-1])
    if len(ends)>2 or top>bot or left>right or (top!=bot and left!=right) or max(bot-top,right-left)>50000:
        raise ValueError("requires one bounded row or column")
    return [data.get((i,j),'') for i in range(top,bot+1) for j in range(left,right+1)]

def workbook(header,rows,source):
    """Single-sheet snapshot for native Office charts. Source note outside chart ranges."""
    raw=BytesIO()
    def links(items):
        return '<Relationships xmlns="'+PKG+'">'+''.join(
            f'<Relationship Id="rId{i}" Type="{R}/{k}" Target="{t}"/>' for i,(k,t) in enumerate(items,1))+'</Relationships>'
    def cell(i,j,val,numeric=False):
        pos=column(j)+str(i)
        if numeric:return f'<c r="{pos}"><v>{number(val)}</v></c>'
        return f'<c r="{pos}" t="inlineStr"><is><t xml:space="preserve">{escape(str(val))}</t></is></c>'
    content=[]
    for i,row in enumerate([header]+rows,1):
        cells=''.join(cell(i,j,v,i>1 and j>1) for j,v in enumerate(row,1))
        content.append(f'<row r="{i}">{cells}</row>')
    i=len(rows)+3
    content.append(f'<row r="{i}">'+cell(i,1,'Source: '+source)+'</row>')
    sheet='<worksheet xmlns="'+S[1:-1]+'"><cols><col min="1" max="'+str(len(header))+'" width="23" customWidth="1"/></cols><sheetData>'+''.join(content)+'</sheetData></worksheet>'
    wb=f'<workbook xmlns="{S[1:-1]}" xmlns:r="{R}"><sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>'
    ct=('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
    with ZipFile(raw,'w',ZIP_DEFLATED) as z:
        for name,data in [
            ('[Content_Types].xml',ct),('_rels/.rels',links([('officeDocument','xl/workbook.xml')])),
            ('xl/workbook.xml',wb),('xl/_rels/workbook.xml.rels',links([('worksheet','worksheets/sheet1.xml')])),
            ('xl/worksheets/sheet1.xml',sheet)]:
            z.writestr(name,data.encode('utf8'))
    return raw.getvalue()
