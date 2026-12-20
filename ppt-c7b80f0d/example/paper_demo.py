"""Create a fictional two-page source PDF and run a five-slide practice case. Never use as input to a real case."""
import argparse,sys,json,subprocess
from pathlib import Path
from demo import HERE,S,job
from pptx import Presentation
try:
    import pymupdf as pdf
except ImportError:
    import fitz as pdf

def document(path):
    ink=(.08,.2,.3);teal=(0,.42,.4);pale=(.91,.96,.96)
    d=pdf.open()
    def put(x,y,s,size=13,c=ink,bold=False,center=False):
        font='hebo' if bold else 'helv'
        if center:x-=pdf.get_text_length(s,fontname=font,fontsize=size)/2
        pg.insert_text((x,y),s,fontname=font,fontsize=size,color=c)
    for n in [1,2]:
        pg=d.new_page(width=530,height=600)
        put(44,38,'INSTRUMENTS     /     FICTIONAL PRACTICE STUDY',10,teal,True)
        put(470,38,str(n),10,teal,True)
        if n==1:
            put(44,96,'First-pass barcode reading under glare',22,ink,True)
            put(44,142,'Does a hood improve first-pass reading under glare?')
            put(44,176,'We tested the same 200 barcodes with both configurations.')
            put(44,198,'The lamp position was fixed. Test order was randomized.')
            put(44,220,'Only a correct first scan counted as a success.')
            put(44,242,'The rate is the success count divided by the batch size.')
            def node(x,y,s):
                pg.draw_rect((x-68,y-22,x+68,y+22),width=1.2,color=teal,fill=pale)
                put(x,y+6,s,17,ink,True,True)
            for x in (166,362):
                pg.draw_polyline([(264,330),(264,350),(x,350),(x,376)],color=teal,width=1.7)
                pg.draw_polyline([(x-5,369),(x,376),(x+5,369)],color=teal,width=1.7)
            node(264,307,'Same batch');node(166,400,'Bare');node(362,400,'With hood')
            put(44,472,'Figure 1. Paired design, shown schematically.',13,teal,True)
            put(44,496,'Each barcode was tested twice, once in each configuration.')
        else:
            put(44,96,'Results and scope',22,ink,True)
            put(44,150,'Table 1. First-pass results for the same batch.',13,teal,True)
            for i,row in enumerate([['Setup','Rate (%)','Correct'],['Bare','82','164'],['With hood','91','182']]):
                y=198+i*42
                pg.draw_line((44,y-25),(486,y-25),color=teal,width=1.3 if not i else .45)
                for x,s in zip((122,282,408),row):put(x,y,s,14,ink,i==0,True)
            pg.draw_line((44,300),(486,300),color=teal,width=1.3)
            put(44,365,'Only one scanner and one lamp position were tested.')
            put(44,387,'Paired transitions for individual barcodes were not retained.')
            put(44,409,'The difference may not generalize to other lamp positions.')
    d.save(path)
    d.close()

def plan():
    p=json.loads((HERE/'plan.json').read_text(encoding='utf8'))
    p.update(case_id='fictional-pdf-hood',template='../input/template.pptx',expected_count=5,seconds=125,
             sources={'main':'../input/study.pdf'},reading={'main':{'pages':'1-2','scope':'虚构教程全文与表图'}})
    def src(page,locator,quote,kind,**extras):
        return dict(source='main',page=page,locator=locator,quote=quote,kind=kind,**extras)
    table=[45,167,484,305]
    p['refs']={
        'q':src(1,'Question','Does a hood improve first-pass reading under glare?','question'),
        'design':src(1,'Design and definition','We tested the same 200 barcodes with both configurations. The lamp position was fixed. Test order was randomized. Only a correct first scan counted as a success. The rate is the success count divided by the batch size.','method'),
        'diagram':src(1,'Figure 1, design','Figure 1. Paired design, shown schematically.','schematic',crop=[75,267,451,442],required=True),
        'bare':src(2,'Table 1, Bare','Bare 82 164','measurement',grid=table),
        'hood':src(2,'Table 1, With hood','With hood 91 182','measurement',grid=table),
        'bound':src(2,'Scope','Only one scanner and one lamp position were tested. Paired transitions for individual barcodes were not retained. The difference may not generalize to other lamp positions.','limitation',required=True)}
    for key,row,shown in [('off','Bare','裸机'),('on','With hood','加罩')]:
        b=p['bindings'][key];b.pop('value')
        b.update(group=row,header='Rate (%)',display_group=shown)
    result=p['pages'][2]
    result['visual']=dict(role='chart',chart='column',axis='首次识读率 (%)',names=['首次识读率 (%)'],
                         series=[[['裸机','{{off}}'],['加罩','{{on}}']]],format='0',pt=15,refs=['bare','hood'])
    result.pop('layout_reason')
    result['body']=['裸机 {{off}}%，加罩 {{on}}%','两组分母相同','未保存逐张配对变化']
    result['notes']=result['notes'].replace('从表的上行读到下行','从左向右读两根柱子')
    result['expect']['objects']={'chart':1}
    result['credit']='虚构研究 · 第 2 页表 1 数据重绘'
    p['pages'][1].update(claim='首次扫描就读对才算成功',
                         body=['分母固定为同一批 200 张条码','重试才读对的条码按首次失败计','固定灯位，随机安排测试次序'],
                         credit='虚构研究 · 第 1 页方法与终点')
    p['pages'][3]['credit']='虚构研究 · 第 2 页表 1 及讨论'
    p['pages'][0]['transition']='两种配置用的是哪些条码？'
    p['pages'].insert(1,dict(role='schematic',claim_type='method',seconds=25,
        claim='每张条码都测试两种配置',body=['图 1 是测试设计示意图','裸机和加罩用同一批样本','分支不代表测试顺序'],
        visual=dict(role='figure',image='design.png',alt='图 1，同一批条码的两种测试配置示意图',ref='diagram'),
        credit='虚构研究 · 第 1 页图 1 原图裁切',evidence=['diagram','design'],
        notes='看图顶端，条码来自同一批。沿两条分支向下看，每张条码都经历两种配置，读头是否加罩是比较条件。',
        transition='接下来确认分母，以及成功如何定义。',uncertainty='示意图只表达配对设计，没有表示效应大小。',
        expect={'objects':{'image':1},'refs':['diagram'],'visible':['图 1']}))
    return p

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('dest',type=Path);ap.add_argument('--build-only',action='store_true')
    args=ap.parse_args()
    root=args.dest.resolve();root.mkdir(parents=True,exist_ok=False)
    src=root/'input';work=root/'work';out=root/'out'
    for folder in (src,work,out):folder.mkdir()
    document(src/'study.pdf');Presentation().save(src/'template.pptx')
    p=plan();case=src/'case.json'
    def write(path,obj):path.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf8')
    write(case,dict(case_id=p['case_id'],output_contract=dict(required_fields=['deck','pdf','pages','status','limitations','record'])))
    write(work/'plan.json',p)
    write(work/'mapping.json',dict(deck='@deck',pdf='@pdf',pages='@summary_pages',status='partial',
          limitations=['仅作演示，仍需对照原文、预览与讲稿。'],record={'version':'@version','renderer':'@renderer','reading':'@coverage'}))
    job('intake.py',case,'scan','--draft',out/'result.json',cwd=work)
    job('paper.py','crop',src/'study.pdf',1,*p['refs']['diagram']['crop'],'design.png',cwd=work)
    job('evidence.py','plan.json','stage.json','--content-only','--pin','locked.json',cwd=work)
    deck=out/'talk.pptx'
    cmd=[sys.executable,'-B',str(S/'run.py'),'locked.json',str(deck)]
    code=subprocess.run(cmd+(['--build-only'] if args.build_only else []),cwd=work).returncode
    if code or args.build_only:sys.exit(code)
    job('finish.py',case,deck,'mapping.json','--worksheet','review.json','--replace-draft',cwd=work)
    job('contract.py',case,out/'result.json','talk.pptx','talk.pdf',cwd=work)
if __name__=='__main__':main()
