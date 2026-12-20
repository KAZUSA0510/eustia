"""Locate simple PDF table cells by geometry. Reject ambiguity before using a number."""
import math, re, argparse
from pathlib import Path
from paper import geometry
from checks import clean, has_unit
from sheets import number

def mid(w,axis=0):return (w[axis]+w[axis+2])/2
def within(words,box):
    a,b,c,d=box
    return [w for w in words if a<=mid(w)<=c and b<=mid(w,1)<=d]

def lines(words):
    rows=[]
    for word in sorted(words,key=lambda w:mid(w,1)):
        if rows and abs(mid(word,1)-mid(rows[-1][0],1))<=max(1.5,min(4,(word[3]-word[1])*.31)):
            rows[-1].append(word)
        else:rows.append([word])
    return [sorted(row,key=mid) for row in rows]

def region(path,p,box,cache):
    key=('grid',path.resolve(),p)
    if key not in cache:cache[key]=geometry(path,p)
    dims,words,engine=cache[key]
    a,b,c,d=box
    if not (0<=a<c<=dims[0]+.1 and 0<=b<d<=dims[1]+.1):raise ValueError('grid outside PDF page')
    return lines(within(words,box)),engine

def fragments(row,label):
    wanted=clean(label)
    if not wanted:return
    for i in range(len(row)):
        s=''
        for j in range(i,len(row)):
            s+=clean(row[j][4])
            if not wanted.startswith(s):break
            if s==wanted:
                yield i,j+1
                break

def bounds(words):
    return [min(w[0] for w in words),min(w[1] for w in words),
            max(w[2] for w in words),max(w[3] for w in words)]

def lookup(rule,cache):
    """Use one data row with a unique leading label and a single centered numeric field."""
    path=Path(rule['source'])
    if path.suffix.lower()!='.pdf':raise ValueError('grid is for a PDF table; use cell for CSV/XLSX')
    rows,engine=region(path,rule['page'],rule['grid'],cache)
    group,header=rule['group'],rule['header']
    hits=[(i,b) for i,row in enumerate(rows) for a,b in fragments(row,group) if a==0]
    if len(hits)!=1:raise ValueError(f'expected one grid row for {group}, found {len(hits)}. Narrow the region and check text.')
    i,end=hits[0];row=rows[i]
    headers=[(j,bounds(h[a:b])) for j,h in enumerate(rows[:i]) for a,b in fragments(h,header)]
    if len(headers)!=1:raise ValueError(f'expected one header {header} above {group}, found {len(headers)}')
    j,h=headers[0];cx=mid(h)
    if cx<row[end-1][2]:raise ValueError('row label overlaps target column '+str(header))
    unit=rule.get('unit','')
    unit_origin=None
    if unit:
        inline=' '.join(w[4] for w in rows[j] if h[0]-1<=mid(w)<=h[2]+1)
        if has_unit(inline,unit):
            unit_origin='column'
        elif any(has_unit(' '.join(w[4] for w in line),unit) for line in rows[:j]):
            unit_origin='shared heading; confirm scope manually'
        else:
            raise ValueError('unit absent from target header or shared heading: '+unit+'. Include the unit in the exact column label.')
    candidates=[w for w in row[end:] if h[0]-2<=mid(w)<=h[2]+2 or w[0]-.5<=cx<=w[2]+.5]
    if len(candidates)!=1:raise ValueError(f'ambiguous or empty cell {group} / {header}. Inspect the PDF visually.')
    w=candidates[0]
    if end<len(row) and row[end] is not w and row[end][0]-row[end-1][2]<5 and re.search(r'[a-zA-Z\u3400-\u9fff]',row[end][4]):
        raise ValueError('ambiguous leading row label; include the complete group name')
    if any(t is not w and max(w[0]-t[2],t[0]-w[2])<2.1 and
           re.search(r'[\d±%×<>+−–\-/]',t[4]) for t in row[end:]):
        raise ValueError('adjacent sign, exponent or uncertainty: transcribe and check manually')
    a,b,c,d=rule['grid']
    if any(z[0]<a-1 or z[1]<b-1 or z[2]>c+1 or z[3]>d+1 for z in [w,h,*row[:end]]):
        raise ValueError('clipped PDF label or number')
    raw=w[4].strip()
    if raw.endswith(('%','％')) and unit=='%':raw=raw[:-1]
    number(raw)
    val=clean(raw)
    if 'value' in rule and clean(rule['value'])!=val:
        raise ValueError(f'wrong PDF value for {group} / {header}: found {val}, plan {rule["value"]}')
    def rounded(z):return [round(x,2) for x in z[:4]]
    context=dict(row=group,column=header,unit=unit,unit_origin=unit_origin,engine=engine,row_box=rounded(bounds(row[:end])),
                 column_box=rounded(h),value_box=rounded(w),raw=w[4],region=rule['grid'],
                 check='physical alignment only; verify units, panel, footnotes and precision on the original')
    return val,context

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('pdf',type=Path);a.add_argument('page',type=int);a.add_argument('box',type=float,nargs=4)
    v=a.parse_args()
    for row in region(v.pdf,v.page,v.box,{})[0]:
        print('y=%.1f'%mid(row[0],1),' '.join('%s@%.1f'%(w[4],mid(w)) for w in row))
