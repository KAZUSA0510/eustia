"""Run isolated regression examples with python-pptx. No official data or results."""
from pathlib import Path
import os,sys,tempfile,shutil
from copy import deepcopy
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'scripts'))
from deck import build,load,inventory,package,parse,xml,NS
from verify import verify,structural,C
from edit import edit
from evidence import prepare,assess,bindings,exact_phrase

def refuse(label,fn,fragment):
    try:fn()
    except (ValueError,KeyError,ZeroDivisionError) as ex:
        assert fragment in str(ex),(label,str(ex))
        print('correctly blocked',label)
    else:raise AssertionError('unexpected pass '+label)

def tests():
    for f in ['plan.json','source.txt']:shutil.copy(ROOT/f,f)
    p=Presentation();p.save('template.pptx')
    plan=load('plan.json');prepare(deepcopy(plan),Path('ready.json'));ready=load('ready.json')
    assert ready['pages'][1]['items'][1]['table'][-1][-1]=='24'
    assert '6 s' in ready['pages'][1]['claim']
    for wide in (False,True):
        if wide:p.slide_width=Inches(40/3);p.save('template.pptx')
        deck=Path('wide.pptx' if wide else 'standard.pptx')
        report=build(ready,deck)
        obj=Presentation(str(deck))
        assert len(obj.slides)==2 and obj.slides[1].shapes[1].table.cell(2,1).text=='24'
        assert 'difference of 6 seconds' in obj.slides[1].notes_slide.notes_text_frame.text
        assert not any(r['flags'] for r in report['pages'])
    print('two ratios, table, title and notes verified')
    for fragment,source in [('12 MV','12 mV'),('12 m','12 ms'),('10 MHz','10 mHz'),('12.1','12.10')]:
        assert not exact_phrase(fragment,source),(fragment,source)
    assert exact_phrase('A 12 mV','A 12 mV.')
    print('case-sensitive unit, prefix and precision controls verified')
    data=package('standard.pptx')
    assert not structural(data)
    assert not any(row['flags'] for row in verify(data,ready)['pages'])
    n='ppt/notesSlides/notesSlide2.xml'
    changed=dict(data)
    changed[n]=data[n].replace(b'24 seconds',b'42 seconds')
    assert any('speaker notes' in v for v in verify(changed,ready)['pages'][1]['flags'])
    repeated=deepcopy(ready)
    repeated['pages'][1]['items'][1]['table'][2][1]='30'
    build(repeated,Path('repeat.pptx'))
    edit(dict(start='repeat.pptx',edits=[dict(page=2,id=3,cell=[3,2],old='30',new='24',reason='correct final cell')]),Path('repaired.pptx'))
    assert load('repaired.diff.json')['changed']==['ppt/slides/slide2.xml']
    assert inventory(package('repaired.pptx'))['slides'][1]['shapes'][1]['rows']==ready['pages'][1]['items'][1]['table']
    print('notes readback and targeted repeated values verified')
    f='ppt/slides/slide2.xml'
    root=parse(data[f]);cells=[v for v in root.findall('.//a:tbl//a:t',NS) if v.text in ('24','30')]
    assert len(cells)==2
    cells[0].text,cells[1].text=cells[1].text,cells[0].text
    data[f]=xml(root)
    flags=assess(ready,inventory(data)['slides'])['pages'][1]['flags']
    assert any('R2C2' in a for a in flags) and any('R3C2' in a for a in flags)
    root.find('.//a:graphicData',NS).set('uri',NS['a']+'/table')
    data[f]=xml(root)
    assert any('invalid table URI' in a for a in structural(data))
    print('table cell swap and invalid table type detected')
    corrupt=deepcopy(ready);corrupt['pages'][1]['items'][1]['table'][2][1]='42'
    assert assess(corrupt)['pages'][1]['unmatched']==['42']
    print('unsupported value 42 flagged')
    bad=deepcopy(plan);bad['bindings']['current']['value']='4'
    refuse('substring value',lambda:bindings(bad,{}),'unverified')
    bad['bindings']['current']['quote']='4'
    refuse('partial numeric quote',lambda:bindings(bad,{}),'unverified')
    bad=deepcopy(ready);bad['pages'][0]['items'][0]['idx']=333
    refuse('unknown placeholder',lambda:build(bad,Path('bad.pptx')),'unknown slot')
    bad=deepcopy(ready);bad['pages'][0]['items'][0]['box']=[95,10,10,10]
    refuse('out of canvas',lambda:build(bad,Path('bad.pptx')),'out of bounds')
    Path('runs.csv').write_text('Run,Time\nOld,30\nNew,24\n',encoding='utf8')
    csvplan=deepcopy(plan)
    for i,k in enumerate(['prior','current'],2):
        csvplan['bindings'][k]={'source':'runs.csv','cell':[i,2],'locator':f'row {i}'}
    assert bindings(csvplan,{})['saving']['resolved']=='6'
    print('CSV cell calculation verified')
    for old,new,reason in [('less','more','direction'),(' s less',' ms less','display unit')]:
        wrong=deepcopy(plan)
        title=wrong['pages'][1]['items'][0]
        title['text']=title['text'].replace(old,new)
        bindings(wrong,{})
        assert any(reason in f for f in assess(wrong)['pages'][1]['flags'])
    print('wrong title direction and unit detected')
    p=Presentation('wide.pptx')
    para=p.slides[0].shapes[0].text_frame.paragraphs[0]
    para.clear()
    para.add_run().text='A paired ti';r=para.add_run();r.font.bold=True;r.text='ming exercise'
    p.save('draft.pptx')
    edits=dict(start='draft.pptx',edits=[
        dict(page=1,old='paired timing',new='paired runtime',reason='specific title'),
        dict(page=2,old='Old',new='Prior',reason='terminology'),
        dict(page=2,part='notes',old='first run',new='prior run',reason='align notes')])
    edit(edits,Path('edited.pptx'))
    diff=load('edited.diff.json')
    assert len(diff['changed'])==3 and diff['operations'][0]['touched_runs']==2
    p=Presentation('edited.pptx')
    assert p.slides[0].shapes[0].text=='A paired runtime exercise'
    assert p.slides[1].shapes[1].table.cell(1,0).text=='Prior'
    assert 'prior run' in p.slides[1].notes_slide.notes_text_frame.text
    assert p.slides[0].shapes[0].text_frame.paragraphs[0].runs[1].font.bold
    bad=deepcopy(edits);bad['edits'][0]['old']='i'
    refuse('ambiguous edit',lambda:edit(bad,Path('bad.pptx')),'exact matches=')
    print('cross-run patch + table + notes verified')
    p=Presentation()
    slide=p.slides.add_slide(p.slide_layouts[6])
    data=CategoryChartData();data.categories=['Old','New'];data.add_series('Duration (s)',(30,24))
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,*map(Inches,(1,1,4,3)),data)
    p.save('chart.pptx')
    chartplan=deepcopy(ready)
    chartplan['pages'][1]['items'][1]={'role':'chart','idx':1,'native':{'file':'chart.pptx','page':1,'frame':1}}
    report=build(chartplan,Path('grafted.pptx'))
    c=Presentation('grafted.pptx').slides[1].shapes[1].chart
    assert tuple(c.series[0].values)==(30.0,24.0)
    assert c.part.chart_workbook.xlsx_part.blob==Presentation('chart.pptx').slides[0].shapes[0].chart.part.chart_workbook.xlsx_part.blob
    print('native chart cache and embedded workbook verified')
    chartplan['pages'][1]['items'][1]['series']=[[['Old',30],['New',24]]]
    data=package('grafted.pptx')
    report=verify(data,chartplan)
    assert not report['flags'] and not report['pages'][1]['flags']
    part=report['pages'][1]['charts'][0]['part']
    root=parse(data[part]);a,b=root.findall('.//'+C+'numCache/'+C+'pt/'+C+'v')
    a.text,b.text=b.text,a.text
    data[part]=xml(root)
    flags=verify(data,chartplan)['pages'][1]['flags']
    assert any('series 1 point' in s for s in flags)
    print('wrong chart category/value pairing detected')
    # Redraw and change ONLY the embedded sheet, leaving native plot caches intact.
    import zipfile,io
    redraw=deepcopy(ready)
    redraw['pages'][1]['items'][1]=dict(role='plot',idx=1,chart='column',axis='Time (s)',
        names=['Run duration'],series=[[['Old',30],['New',24]]])
    build(redraw,Path('redraw.pptx'))
    chartpkg=package('redraw.pptx')
    assert not verify(chartpkg,redraw)['pages'][1]['flags']
    embedded=next(k for k in chartpkg if k.endswith('.xlsx'))
    source=io.BytesIO(chartpkg[embedded]);changed=io.BytesIO()
    with zipfile.ZipFile(source) as a,zipfile.ZipFile(changed,'w') as b:
        for k in a.namelist():
            blob=a.read(k)
            if k=='xl/worksheets/sheet1.xml':blob=blob.replace(b'>24<',b'>42<')
            b.writestr(k,blob)
    chartpkg[embedded]=changed.getvalue()
    assert any('workbook' in v and '42' in v for v in verify(chartpkg,redraw)['pages'][1]['flags'])
    print('isolated workbook corruption detected')

if __name__=='__main__':
    cwd=Path.cwd()
    with tempfile.TemporaryDirectory() as folder:
        try:
            os.chdir(folder)
            tests()
        finally:os.chdir(cwd)
