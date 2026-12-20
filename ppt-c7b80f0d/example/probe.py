"""Local mechanism tests on invented snippets. Does not simulate the official agent or evaluator."""
import argparse, json, tempfile, sys
from pathlib import Path
from copy import deepcopy
a=argparse.ArgumentParser(description=__doc__)
a.add_argument('--engine',type=Path,default=Path(__file__).resolve().parents[1],help='compatible Skill root')
a.add_argument('--json',type=Path)
x=a.parse_args()
sys.path.insert(0,str(x.engine.resolve()/'scripts'))
from story import resolve
from evidence import bindings,assess
from checks import source_context
from deck import save

log=[]
def trial(name,expected,call):
    try:issues=call()
    except ValueError as exc:issues=[str(exc)]
    if not isinstance(issues,list):raise TypeError('Expected list of diagnostics')
    log.append(dict(test=name,invalid=expected,flagged=bool(issues),correct=bool(issues)==expected,issues=issues))
def unit_case(quote,unit,invalid):
    def run():
        source_context('point',dict(quote=quote,unit=unit),'40')
        return []
    trial(quote+' as '+unit,invalid,run)
for v in ('40 px','40 px was observed.','40 px.','40 px on average','40 px，横向距离'):
    unit_case(v,'px',False)
unit_case('40 held-out scenes per condition','held-out scenes',False)
unit_case('40 m/s was the speed','m/s',False)
for v in ('40 px²','40 px³','40 px^2','40 px**2','40 px/ms','40 pX','40 px2'):
    unit_case(v,'px',True)
unit_case('40 m/s','m',True)
unit_case('40 ms','m',True)

with tempfile.TemporaryDirectory() as td:
    path=Path(td)/'sample.txt'
    data=['Table 1. Delay per trial.','Green 30 ms','Blue 24 ms','Figure 2. Apparatus schematic.',
          'In the abstract Green 36 ms','Earlier work: 95 ms','Not enough trials to generalize.']
    path.write_text('\n'.join(data),encoding='utf8')
    refs={k:dict(source='p',locator=loc,lines=[n,n],kind=kind)
          for k,n,loc,kind in [('g',2,'Table 1, Green','measurement'),('b',3,'Table 1, Blue','measurement'),
                              ('s',4,'Figure 2','schematic'),('a',5,'Abstract','measurement'),('p',6,'Prior work','prior')]}
    base=dict(sources={'p':str(path)},refs=refs,seconds=30,expected_count=1,bindings={
              'G':dict(ref='g',value='30',unit='ms',group='Green',metric='latency',condition='bench'),
              'B':dict(ref='b',value='24',unit='ms',group='Blue',metric='latency',condition='bench'),
              'D':dict(op='-',args=['G','B'])},
        pages=[dict(claim_type='result',role='result',claim='Shorter delay under Blue',seconds=30,
                   comparison=dict(left='G',right='B',relation='>',difference='D'),
                   evidence=['g','b'],notes='Read both groups under the same conditions.',uncertainty='One bench only.',
                   items=[dict(role='title',text='Blue took {{D}} ms less'),
                          dict(role='body',text='Green {{G}} ms\nBlue {{B}} ms'),
                          dict(role='footer',text='Table 1')])])
    def case(name,invalid,edit):
        def run():
            v=deepcopy(base);p=v['pages'][0]
            edit(v,p)
            cache={};resolve(v,cache);bindings(v,cache)
            r=assess(v,cache=cache)
            return r['flags']+r['pages'][0]['flags']
        trial(name,invalid,run)
    def conflict(v,p):
        v['bindings']['A']=dict(v['bindings']['G'],value='36',ref='a')
        p.update(notes='The abstract reports {{A}} ms. Table 1 reports {{G}} ms for Green.')
    def resolved(v,p):
        conflict(v,p)
        v['conflicts']=[dict(topic='Green delay',keys=['A','G'],use='G',reason='Show table value and disclose abstract discrepancy.',pages=[1])]
    case('normal comparison',False,lambda v,p:None)
    case('specific quote',False,lambda v,p:p['items'][1].update(text='Green 30 ms',ref='g'))
    case('localized column',False,lambda v,p:p['items'].append(dict(role='data',table=[['Setting','Time (ms)'],['Green','{{G}}']])))
    case('direct categories',False,lambda v,p:p['items'].append(dict(role='chart',axis='Time (ms)',series=[[['Green','{{G}}'],['Blue','{{B}}']]])))
    case('transparent conflict',False,resolved)
    case('page duration',True,lambda v,p:p.update(seconds=31))
    case('missing role',True,lambda v,p:v.update(required_roles=['method']))
    case('missing qualifier',True,lambda v,p:p.update(uncertainty=''))
    case('notes merely repeat slide',True,lambda v,p:p.update(notes=p['claim']))
    case('absent required source',True,lambda v,p:v['refs']['p'].update(required=True))
    case('quote absent from lines',True,lambda v,p:v['refs']['b'].update(quote='Green 30 ms'))
    case('wrong label',True,lambda v,p:v['bindings']['B'].update(group='Green'))
    case('reversed difference',True,lambda v,p:v['bindings']['D'].update(args=['B','G']))
    case('mismatched condition',True,lambda v,p:v['bindings']['B'].update(condition='field'))
    case('wrong unit on slide',True,lambda v,p:p['items'][1].update(text='Blue {{B}} s'))
    case('wrong citation in footer',True,lambda v,p:p['items'][2].update(text='Table 5'))
    case('wrong page in footer',True,lambda v,p:p['items'][2].update(text='p.8'))
    case('group swap in prose',True,lambda v,p:p['items'][1].update(text='Green {{B}} ms\nBlue {{G}} ms'))
    case('group swap in notes',True,lambda v,p:p.update(notes='Green was {{B}} ms.'))
    case('number from another object',True,lambda v,p:p['items'][1].update(text='Green 24 ms',ref='g'))
    case('wrong chart unit',True,lambda v,p:p['items'].append(dict(role='chart',axis='Delay (s)',series=[[['Green','{{G}}'],['Blue','{{B}}']]])))
    case('wrong table unit',True,lambda v,p:p['items'].append(dict(role='data',table=[['Group','Delay (s)'],['Green','{{G}}']])))
    case('chart categories reversed',True,lambda v,p:p['items'].append(dict(role='chart',axis='Delay (ms)',series=[[['Blue','{{G}}'],['Green','{{B}}']]])))
    case('missing diagram label',True,lambda v,p:p['items'][1].update(text='Figure 17'))
    case('two conflicting results',True,conflict)
    case('conflict without explanation',True,lambda v,p:(resolved(v,p),v['conflicts'][0].update(reason='')))
    case('hidden conflict',True,lambda v,p:(resolved(v,p),p.update(notes='We compare settings.')))
    case('unsupported causal claim',True,lambda v,p:p.update(claim_type='causal'))
    case('unread pages',True,lambda v,p:v.update(full_reading=True))
    def wrong_scope(v,p):
        v['bindings']={};p.pop('comparison')
        p.update(evidence=['s','p'],claim='Our observed delay',items=[dict(role='body',text='95 ms')])
    case('schematic and prior presented as new data',True,wrong_scope)

stats=dict(errors=sum(t['invalid'] for t in log),detected=sum(t['invalid'] and t['flagged'] for t in log),
           controls=sum(not t['invalid'] for t in log),false_alarms=sum(not t['invalid'] and t['flagged'] for t in log))
print(stats)
for t in log:
    if not t['correct']:print('review',t['test'],t['issues'])
if x.json:save(x.json,dict(summary=stats,cases=log,scope='Local diagnostics, not scientific correctness or a platform score.'))
if not all(t['correct'] for t in log):sys.exit(1)
