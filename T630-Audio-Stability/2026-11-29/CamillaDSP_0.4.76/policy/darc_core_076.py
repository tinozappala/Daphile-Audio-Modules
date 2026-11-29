"""Current native policy contract evaluator. Read-only, no process control or auto-repair."""
import argparse,collections,hashlib,json,re
from pathlib import Path
CONTRACT=Path(__file__).with_name('DARC_POLICY_CONSOLIDATED_076.json')
RESET=1<<30
IDS={'usb_irq_rt','squeezelite_output','squeezelite_nice','camilla_launch','camilla_native_promotion','loopback_capture','pcm_gate','lms','housekeeping','cpu_governor','affinity'}
def validate_contract(c):
    if c['schema']!=2 or c['mode']!='NATIVE_OWNERS_READONLY_CONTRACT' or c['online']!=[0,1,2,3]:
        raise ValueError('unsupported contract')
    rules={x['id']:x for x in c['rules']}
    if len(rules)!=len(c['rules']) or set(rules)!=IDS or any(not x['owner'] for x in rules.values()):
        raise ValueError('missing or duplicate authority')
    if not all(re.fullmatch('[a-f0-9]{64}',v) for v in c['sources'].values()):
        raise ValueError('invalid source digest')
    return rules
def evaluate(contract,observation,irq_observation=None):
    rules=validate_contract(contract);o=observation
    rows=o.get('threads',[]);procs=o.get('processes',[])
    checks=[];unknown=[]
    def check(label,ok,owner=None,details=None):
        checks.append(dict(check=label,match=bool(ok),owner=owner,details=details))
    def t(role):return [x for x in rows if x['role']==role]
    def p(role):return [x for x in procs if x['role']==role]
    def value(rule):return rules[rule]['value']
    def prio(x,s,priority):return x['scheduler']==s and x['priority']==priority
    def owner(rule):return rules[rule]['owner']
    def ids(role):return {x['pid'] for x in p(role)}
    def one_child(role,parent):
        q=p(role);return len(q)==1 and q[0].get('parent') in ids(parent)
    check('hardware_kernel_release',o.get('hardware')==contract['hardware'] and o.get('kernel')==contract['kernel'] and (o.get('release') or {}).get('version')==contract['release'] and (o.get('release') or {}).get('release')==contract['release_sha256'])
    check('online_topology',o.get('online')=='0-3' and not o.get('isolated'))
    for filename,pin in contract['sources'].items():
        candidates=[(k,v) for k,v in o.get('policies',{}).items() if (k=='/opt/spac/bin/spacd' if filename=='spacd' else k.rsplit('/',1)[-1]==filename)]
        check('exact_source:'+filename,len(candidates)==1 and candidates[0][1].get('exists') and candidates[0][1].get('sha256')==pin)
    sq=t('squeezelite');v=value('squeezelite_output')
    fifo=[x for x in sq if prio(x,v['scheduler'],v['priority'])]
    check('native_squeezelite_fifo',len(fifo)==1 and all(prio(x,0,0) or x in fifo for x in sq) and len(p('squeezelite'))==1 and p('squeezelite')[0].get('priority_option')==v['priority_option'] and p('squeezelite')[0].get('exe_sha256')==contract['sources']['squeezelite'],owner('squeezelite_output'),{'fifo_threads':len(fifo)})
    check('squeezelite_nice_and_parent',bool(sq) and all(x.get('nice')==value('squeezelite_nice')['nice'] for x in sq) and one_child('squeezelite','spacd'),owner('squeezelite_nice'))
    cam=t('camilladsp');v=value('camilla_launch');prom=value('camilla_native_promotion')
    native_names=set(prom['threads']);inherited=[x for x in cam if x['comm'] not in native_names]
    check('camilla_inherited_fifo',bool(inherited) and any(x['comm']=='FileCapture' for x in inherited) and all(prio(x,v['scheduler'],v['priority']) for x in inherited) and one_child('camilladsp','Camilla worker'),owner('camilla_launch'))
    for name in sorted(native_names):
        selected=[x for x in cam if x['comm']==name]
        check('camilla_native:'+name,len(selected)>=1 and all(prio(x,prom['scheduler'],prom['priority']) for x in selected),owner('camilla_native_promotion'))
    for role,rule in [('arecord','loopback_capture'),('PCM gate','pcm_gate')]:
        v=value(rule);rr=t(role)
        check(role+'_owned_fifo',len(rr)==1 and prio(rr[0],v['scheduler'],v['priority']) and one_child(role,'Camilla worker'),owner(rule))
    v=value('lms');rr=t('LMS')
    check('LMS_openrc',bool(rr) and all(prio(x,v['scheduler'],v['priority']) and x.get('nice')==v['nice'] for x in rr),owner('lms'))
    v=value('housekeeping')
    for role in v['roles']:
        rr=t(role);check('housekeeping:'+role,bool(rr) and all(prio(x,v['scheduler'],v['priority']) and x.get('nice')==v['nice'] for x in rr),owner('housekeeping'))
    check('broker_children',one_child('Camilla worker','broker') and one_child('RME worker','broker'))
    check('application_affinity',bool(rows) and all(x['affinity']==contract['online'] for x in rows if x['role']!='xHCI IRQ'),owner('affinity'))
    irq=t('xHCI IRQ');v=value('usb_irq_rt')
    check('xhci_thread_priority',len(irq)==1 and prio(irq[0],v['scheduler'],v['priority']) and bool(irq[0]['affinity']) and set(irq[0]['affinity'])<=set(contract['online']),owner('usb_irq_rt'))
    if irq_observation is None:
        unknown.append('DAC-specific IRQ controller identity not provided')
    else:
        ii=irq_observation['identity'];ss=irq_observation['sample']
        check('native_DAC_IRQ_identity',ii['boot_id']==o['boot_id'] and ii['native_irqinfo']=='selected' and len(ss)==1 and ss[0]['vector']==ii['vector'] and len(irq)==1 and irq[0]['pid']==ii['thread']['pid'] and ss[0]['policy']==v['scheduler'] and ss[0]['priority']==v['priority'] and ss[0]['irq_cpus']==contract['online'] and ss[0]['thread_cpus']==ss[0]['effective_irq_cpus']==irq[0]['affinity'],owner('usb_irq_rt'))
    gov=o.get('governors',{});check('governor',len(gov)==4 and all(x==value('cpu_governor')['governor'] for x in gov.values()),owner('cpu_governor'))
    check('legacy_guard_not_active',not t('DARC/affinity guard') and not p('DARC/affinity guard') and not o.get('local_hooks') and all(not any('affinity-guard' in item or 'darc-guard' in item for item in names) for names in o.get('runlevels',{}).values()))
    check('native_services_active',set(o.get('services',{}))=={'mediaserver','spacd','daphile-audio-host'} and all(x==0 for x in o['services'].values()))
    audio=o.get('audio',{});s=audio.get('status',{})
    check('audio_healthy',audio.get('mode')=='play' and audio.get('engine_state')=='Running' and s.get('mode')=='pcm-active' and s.get('recovery_required') is False and audio.get('clip')==0 and str(audio.get('scan'))=='0')
    unknown.extend(['exclusive kernel syscall writer proof unavailable; current kernel lacks sched syscall tracepoints','scanner/decoder policy outside active PCM observation; no new writer assigned','governor/default affinity primary configuration observed, exact write origin not traced'])
    return {'status':'NATIVE_POLICY_READBACK_MATCH' if all(x['match'] for x in checks) else 'POLICY_DRIFT_REVIEW_REQUIRED','writes':0,'checks':checks,'limitations':unknown,'boot_id':o.get('boot_id'),'release':o.get('release')}
def compare(contract,before,after,irq_observation):
    a=evaluate(contract,before);b=evaluate(contract,after,irq_observation)
    persistence={k:before.get(k)==after.get(k) for k in ('kernel','release','policies','runlevels','governors')}
    persistence['same_boot']=before.get('boot_id')==after.get('boot_id')
    persistence['user_queue_profile_rme']=all(before['audio'][k]==after['audio'][k] for k in ('queue_sha256','profile_sha256','rme_sha256'))
    persistence['audio_children_recreated']=all({x['pid'] for x in before['processes'] if x['role']==role}.isdisjoint({x['pid'] for x in after['processes'] if x['role']==role}) for role in ('squeezelite','camilladsp','PCM gate','arecord'))
    return {'status':'CURRENT_NATIVE_POLICY_CONSOLIDATION_VERIFIED' if a['status']==b['status']=='NATIVE_POLICY_READBACK_MATCH' and all(persistence.values()) else 'POLICY_REVIEW_REQUIRED','before':a,'after':b,'persistence':persistence,'writes':0,'scope':'static owner evidence + before/after actual PCM process recreation; not exhaustive syscall trace or new persistent daemon'}
def main():
    parser=argparse.ArgumentParser();parser.add_argument('before',type=Path);parser.add_argument('after',type=Path);parser.add_argument('irq',type=Path);parser.add_argument('--out',type=Path,required=True);a=parser.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    r=compare(load(CONTRACT),load(a.before),load(a.after),load(a.irq))
    with a.out.open('x',encoding='utf-8') as f:json.dump(r,f,indent=2)
    print(json.dumps({'status':r['status'],'before_checks':len(r['before']['checks']),'after_checks':len(r['after']['checks']),'failures':[x for stage in ('before','after') for x in r[stage]['checks'] if not x['match']],'persistence':r['persistence'],'limitations':r['after']['limitations']}))
    return 0 if r['status']=='CURRENT_NATIVE_POLICY_CONSOLIDATION_VERIFIED' else 1
if __name__=='__main__':raise SystemExit(main())
