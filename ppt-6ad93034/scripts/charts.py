"""Build editable category charts from complete, cited data and cross-check workbook ranges."""
from xml.etree import ElementTree as ET
from pathlib import Path
from sheets import workbook, column, number, worksheets, rectangle
from deck import q, NS, root, add, nonvisual, transform, link, sha, rp, xml, relations, parse, color
from checks import clean
import re

URI='http://schemas.openxmlformats.org/drawingml/2006/chart'
C='{'+URI+'}'
ET.register_namespace('c',URI)

def node(parent,tag,**opts):
    return ET.SubElement(parent,C+tag,{k:str(v) for k,v in opts.items()})

def label(parent,tag,formula,values,numeric=False,fmt='General'):
    kind='num' if numeric else 'str'
    ref=node(node(parent,tag),kind+'Ref');node(ref,'f').text=formula
    cache=node(ref,kind+'Cache')
    if numeric:node(cache,'formatCode').text=fmt
    node(cache,'ptCount',val=len(values))
    for index,value in enumerate(values):
        node(node(cache,'pt',idx=index),'v').text=str(value)

def axis_title(axis,caption):
    title=node(axis,'title')
    rich=node(node(title,'tx'),'rich')
    add(rich,'a:bodyPr');add(rich,'a:lstStyle')
    run=add(add(rich,'a:p'),'a:r')
    add(run,'a:rPr',sz=1400);add(run,'a:t').text=caption
    node(title,'overlay',val=0)

def create(item,d,ct,sr,slide,tr,i,name,ph,box,evidence):
    """item.chart is column, bar or line. Series are parallel arrays of [category, value]."""
    kind=item['chart']
    if kind not in ('bar','column','line'):raise ValueError('use bar, column or line, with categorical axis')
    series=item['series']; names=item['names']
    if not series or not series[0] or len(names)!=len(series) or any(not str(n).strip() for n in names):
        raise ValueError('provide one non-empty name per chart series')
    if not item.get('axis'):raise ValueError('supply chart axis measure with unit')
    categories=[str(pair[0]) for pair in series[0]]
    if any(not x.strip() for x in categories) or len(set(map(clean,categories)))!=len(categories):
        raise ValueError('distinct chart categories required')
    values=[]
    for pairs in series:
        if [str(x) for x,y in pairs]!=categories:raise ValueError('category order or missing points, use a table if incomplete')
        vals=[number(y) for x,y in pairs]
        if any(len(v.as_tuple().digits)>15 for v in vals):raise ValueError('over 15 significant digits, keep quoted text')
        values.append(vals)
    source=' / '.join(dict.fromkeys(Path(e['source']).name+(' p.'+str(e['page']) if e.get('page') else '')+
                              ' '+str(e['locator']) for e in evidence if e.get('source') and e.get('locator')))
    if not source:raise ValueError("source locator required before redraw")
    rows=[[cat]+[v[j] for v in values] for j,cat in enumerate(categories)]
    embed=workbook([item.get('category','Category')]+names,rows,source)
    key=sha(embed)[:16]+'_'+str(len(d))+'_'+str(i)
    part='ppt/charts/plot'+key+'.xml';book='ppt/embeddings/data'+key+'.xlsx'
    if part in d or book in d:raise ValueError('new chart part conflicts with template')
    add(ct,'ct:Override',PartName='/'+book,ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    add(ct,'ct:Override',PartName='/'+part,ContentType='application/vnd.openxmlformats-officedocument.drawingml.chart+xml')
    rels=root('rel:Relationships')
    wb_id=link(rels,part,book,'package')
    frame=add(tr,'p:graphicFrame')
    nonvisual(frame,'GraphicFrame',i,name,ph)
    transform(frame,box,True)
    graphic=add(add(frame,'a:graphic'),'a:graphicData',uri=URI)
    node(graphic,'chart',**{q('r:id'):link(sr,slide,part,'chart')})
    space=ET.Element(C+'chartSpace')
    node(space,'roundedCorners',val=0)
    chart=node(space,'chart');node(chart,'autoTitleDeleted',val=1)
    area=node(chart,'plotArea');node(area,'layout')
    graph=node(area,'lineChart' if kind=='line' else 'barChart')
    if kind!='line':node(graph,'barDir',val='bar' if kind=='bar' else 'col')
    node(graph,'grouping',val='standard' if kind=='line' else 'clustered')
    node(graph,'varyColors',val=0)
    fmt=item.get('format','General')
    if fmt!='General' and not re.fullmatch(r'0(?:\.[0#]{1,12})?',fmt):
        raise ValueError('use General or fixed decimals. Supply units on axis, avoid implicit rescaling.')
    for j,(series_name,vals) in enumerate(zip(names,values)):
        col=column(j+2)
        ser=node(graph,'ser')
        node(ser,'idx',val=j);node(ser,'order',val=j)
        label(ser,'tx',f'Data!$' + col + '$1',[series_name])
        fill='accent'+str(1+j%6)
        props=node(ser,'spPr')
        if kind=='line':
            ln=add(props,'a:ln',w=31750);color(ln,fill)
            mk=node(ser,'marker');node(mk,'symbol',val=['circle','square','diamond','triangle','x','plus'][j%6])
            node(mk,'size',val=7)
        else:color(props,fill)
        end=len(rows)+1
        label(ser,'cat',f'Data!$A$2:$A${end}',categories)
        label(ser,'val',f'Data!${col}$2:${col}${end}',vals,True,fmt)
        if kind=='line':node(ser,'smooth',val=0)
    show_labels=item.get('labels',len(rows)*len(names)<=8 and kind!='line')
    if show_labels:
        lab=node(graph,'dLbls')
        node(lab,'numFmt',formatCode=fmt,sourceLinked=0)
        for attr in ('showLegendKey','showVal','showCatName','showSerName','showPercent','showBubbleSize'):
            node(lab,attr,val=int(attr=='showVal'))
    if kind!='line':node(graph,'gapWidth',val=85)
    else:node(graph,'smooth',val=0)
    node(graph,'axId',val=410);node(graph,'axId',val=420)
    for tag,idx,other,pos in [('catAx',410,420,'l' if kind=='bar' else 'b'),
                              ('valAx',420,410,'b' if kind=='bar' else 'l')]:
        axis=node(area,tag);node(axis,'axId',val=idx)
        scaling=node(axis,'scaling');node(scaling,'orientation',val='minMax')
        if tag=='valAx' and kind!='line':
            if min(min(x) for x in values)>=0:node(scaling,'min',val=0)
            elif max(max(x) for x in values)<=0:node(scaling,'max',val=0)
        node(axis,'delete',val=0);node(axis,'axPos',val=pos)
        if tag=='valAx':
            if item.get('gridlines',not show_labels):node(axis,'majorGridlines')
            axis_title(axis,item['axis'])
            node(axis,'numFmt',formatCode=fmt,sourceLinked=0)
        elif item.get("category"):axis_title(axis,item['category'])
        node(axis,'majorTickMark',val='none');node(axis,'minorTickMark',val='none')
        node(axis,'tickLblPos',val='low')
        node(axis,'crossAx',val=other);node(axis,'crosses',val='autoZero')
        if tag=='valAx':node(axis,'crossBetween',val='midCat' if kind=='line' else 'between')
        else:node(axis,'auto',val=0);node(axis,'lblAlgn',val='ctr');node(axis,'lblOffset',val=100)
    if len(names)>1 or item.get('legend'):
        leg=node(chart,'legend');node(leg,'legendPos',val='t');node(leg,'overlay',val=0)
    node(chart,'plotVisOnly',val=1);node(chart,'dispBlanksAs',val='gap')
    pr=node(space,'spPr');add(pr,'a:noFill');add(add(pr,'a:ln'),'a:noFill')
    tx=node(space,'txPr');add(tx,'a:bodyPr');add(tx,'a:lstStyle')
    rppr=add(add(add(tx,'a:p'),'a:pPr'),'a:defRPr',sz=round(item.get('pt',14)*100))
    for font in ('latin','ea'):
        if item.get(font):add(rppr,'a:'+font,typeface=item[font])
    ex=node(space,'externalData',**{q('r:id'):wb_id});node(ex,'autoUpdate',val=0)
    d[part]=xml(space);d[rp(part)]=xml(rels);d[book]=embed
    return dict(mode='data_chart',chart=part,workbook=book,sha256=sha(embed),source=source)

def linked_values(d,f):
    """Resolve embedded workbook references rather than trusting the chart caches."""
    doc=parse(d[f]);flags=[];checked=0
    paths=relations(d,f)
    ext=doc.find(C+'externalData')
    if ext is None:return ['no embedded workbook'],0
    path=paths.get(ext.get(q('r:id')))
    if not path or not path.lower().endswith('.xlsx') or path not in d:return ['inspect external or missing workbook'],0
    try:book=worksheets(d[path])
    except Exception as err:return ['cannot read workbook: '+str(err)],0
    for idx,ser in enumerate(doc.iter(C+'ser'),1):
        for part in ('tx','cat','val','xVal','yVal'):
            el=ser.find(C+part)
            if el is None:continue
            ref=el.find(C+'numRef');numeric=ref is not None
            if not numeric:ref=el.find(C+'strRef')
            if ref is None:
                if part!='tx':flags.append(f'series {idx} {part} no standard reference')
                continue
            formula=ref.findtext(C+'f','')
            try:
                exp=rectangle(book,formula)
                cached={int(z.get('idx')):z.findtext(C+'v','') for z in ref.iter(C+'pt')}
                if set(cached)!=set(range(len(exp))):
                    flags.append(f'series {idx} {part} gaps or range length')
                for k,v in enumerate(exp):
                    got=cached.get(k,'')
                    if not v or (number(v)!=number(got) if numeric else clean(v)!=clean(got)):
                        flags.append(f'series {idx} {part}[{k+1}] workbook {v!r} vs cache {got!r}')
                    else:checked+=1
            except Exception as ex:flags.append(f'series {idx} {part} check {formula}: {ex}')
    return flags,checked
