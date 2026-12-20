"""Summarize where starting-deck figures, native tables and charts went."""
from pathlib import Path

def visuals(plan,before,after,rows,warnings):
    if not before:return []
    ledger=[]; known=set()
    exceptions=plan.get('visual_changes',{})
    for old_num,slide in enumerate(before,1):
        mapped=[r['page'] for r in rows if old_num in r['from_pages']]
        count=0
        for obj in slide['shapes']:
            if obj['kind']=='graphicFrame':count+=1
            if obj.get('chart_parts'):kind='chart'
            elif obj.get('rows'):kind='table'
            elif obj.get('media'):kind='image'
            else:continue
            key=f"{old_num}/{obj['id']}";known.add(key)
            hits=[]
            for n in mapped:
                page=plan['pages'][n-1]
                for new in after[n-1]['shapes']:
                    why=None
                    if kind=='table' and obj['rows']==new['rows']:why='identical cells'
                    if kind=='image' and obj['media_sha256'] and None not in obj['media_sha256'] and obj['media_sha256']==new['media_sha256']:
                        if obj.get('crop')!=new.get('crop'):why='same media, check new crop'
                        else:why='same media'
                    if kind=='chart' and new.get('chart_parts'):
                        if plan.get('edits') and new['id']==obj['id']:why='same object in edited deck'
                        for j,it in enumerate(page.get('items',[]),2):
                            take=it.get('native')
                            if (take and obj['kind']=='graphicFrame' and str(j)==new['id'] and
                                Path(take['file']).resolve()==Path(plan['start']).resolve() and
                                (take['page'],take['frame'])==(old_num,count)):
                                why='native transfer, check verify.json'
                    if why:hits.append(dict(page=n,id=new['id'],basis=why))
            reason=exceptions.get(key)
            if not mapped:reason=reason or plan.get('removed',{}).get(str(old_num))
            pending=not hits or any('new crop' in h['basis'] for h in hits)
            if pending and not str(reason or '').strip():
                warnings.append(f'check source {kind} {key}: no exact transfer, explain in visual_changes')
            ledger.append(dict(original=key,name=obj['name'],kind=kind,planned_pages=mapped,
                               matches=hits,reason=reason,manual_review=pending))
    for key in sorted(set(exceptions)-known):warnings.append('unknown source visual '+key)
    return ledger
