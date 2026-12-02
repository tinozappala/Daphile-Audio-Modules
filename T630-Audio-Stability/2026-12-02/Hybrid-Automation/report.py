"""Read-only local half-hourly report; no model, dispatch or network."""
from pathlib import Path
import argparse, datetime as dt, json
from controller import atomic, locked, read_json, safe
def get(path):
    return read_json(path) if path.exists() else {}
def build(current, state, previous, watchdog, consolidation, pending, at):
    jobs={}
    for k,j in state.get('jobs',{}).items():
        jobs[k]={x:j[x] for x in ('status','integration_state','started_at','finished_at','usage','model','reasoning_effort') if x in j}
    old=previous.get('jobs',{})
    changed=[{'id':k,**j} for k,j in jobs.items() if old.get(k)!=j]
    gap=current.get('a07_transition_gap',{})
    bot=current.get('bot_resource_model',{})
    p=pending.get('public',{})
    starts=[]
    for s in state.get('ai_starts',[]):
        try:
            if dt.datetime.fromisoformat(s['at'])>=at-dt.timedelta(hours=24):starts.append(s)
        except (ValueError,TypeError,KeyError):pass
    return {'at_utc':at.isoformat(),'revision':current.get('revision'),'checkpoint_updated_utc':current.get('updated_utc'),
            'checkpoint_changed':current.get('revision')!=previous.get('revision'),'previous_revision':previous.get('revision'),
            'active_job':state.get('active_job'),'last_dispatch_decision':state.get('last_dispatch_decision'),'last_scheduler_check_at':state.get('last_scheduler_check_at'),
            'jobs':jobs,'changed_jobs':changed,'codex_starts_last_24h':len(starts),
            'watchdog':{k:watchdog.get(k) for k in ('at','status','reasons')},
            'consolidation':{k:consolidation.get(k) for k in ('at','status','exit_code','error')},
            'publication_pending':{'github':p.get('github_needed'),'drive_sources':p.get('drive_needed'),'drive_continuity':(pending.get('private_continuity') or {}).get('drive_needed')},
            'findings_at_last_checkpoint':{'A07':{'status':gap.get('status'),'next':gap.get('next'),'analyzer':gap.get('analyzer',{}).get('status')},
              'CTN05':{'status':bot.get('state'),'next':bot.get('next')},
              'matteo':current.get('matteo_offline_queue'),'maintenance':current.get('scheduler_maintenance'),'next_action':current.get('next_action')},
            'limits':'Local checkpoint and receipts only; no fresh remote observation, no physical qualification or weekly quota percentage inferred.',
            'model_invoked':False}
def main(root):
    root=safe(root)
    with locked(root/'report.lock') as own:
        if not own: return {'status':'REPORT_BUSY'}
        cfg=read_json(root/'config.json')
        current=read_json(cfg['current_path'])
        state=read_json(root/'STATE.json')
        out=root/'reports';out.mkdir(exist_ok=True)
        latest=out/'LATEST.json'
        at=dt.datetime.now(dt.timezone.utc)
        slot=at.replace(minute=30*(at.minute//30),second=0,microsecond=0)
        dest=out/('REPORT_'+slot.strftime('%Y%m%dT%H%MZ')+'.json')
        if dest.exists():
            result=read_json(dest)
        else:
            result=build(current,state,get(latest),get(root/'WATCHDOG_STATUS.json'),get(root/'CONSOLIDATION_STATUS.json'),get(root/'PUBLISH_PENDING.json'),at)
            atomic(dest,result)
        atomic(latest,result)
        return {'status':'REPORT_SAVED','slot_utc':slot.isoformat(),'revision':result['revision'],'active_job':result['active_job'],'path':str(dest),'model_invoked':False}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);a=p.parse_args()
    print(json.dumps(main(Path(a.root)),ensure_ascii=True))
