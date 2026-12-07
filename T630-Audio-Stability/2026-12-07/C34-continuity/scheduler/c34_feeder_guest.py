"""A/B/A screening of feeder FIFO priority on actual RME PCM."""
import json,os,re,signal,sys,time,uuid
from pathlib import Path as P

from c33_guest import BOOT,PCM,irqs,need,prev,state
from c33_post_guest import status,guard


def states():
    out={}
    for i in (2,3):
        p=P("/sys/devices/system/cpu")/f"cpu{i}"/"cpuidle"
        candidates=[q for q in p.glob("state*") if(q/"name").read_text().strip()=="C2"]
        need(len(candidates)==1,"one supported ACPI C2 state per audio core")
        out[i]=candidates[0]
    return out


def vals(roots,key):
    return {i:int((p/key).read_text().strip()) for i,p in roots.items()}


def tails(raw, ids):
    seen={}
    groups={v:[] for v in ids.values()}
    for line in raw.decode(errors="replace").splitlines():
        p=prev.RX.search(line)
        if not p:continue
        point,op,body=p.groups()
        if op not in ("sched_switch","sched_wakeup"):continue
        what="next_pid" if op=="sched_switch" else "pid"
        m=re.search(r"(?:^| )"+what+r"=(\d+)",body)
        if not m or int(m[1]) not in ids:continue
        pid=int(m[1]);t0=point.split(".");t=int(t0[0])*1000000+int((t0[1]+"000000")[:6])
        if op=="sched_wakeup":
            seen[pid]=None if pid in seen else t
        else:
            at=seen.pop(pid,None)
            if at is not None and 0<=t-at<1000000:
                groups[ids[pid]].append(t-at)
    return {k:{"ge_25":sum(i>=25 for i in w),"ge_75":sum(i>=75 for i in w),
               "max_us":max(w,default=None),"pairs":len(w)} for k,w in groups.items()}


def run():
    roots=states();original=vals(roots,"disable")

    config=status();irq=config["irq"];boot=BOOT.read_text().strip()
    tasks,topology=prev.link()
    start=guard(config,"play")
    masks={k:prev.get_state(v) for k,v in tasks.items()}
    for k in ("FileCapture","processing","AlsaPlayback","feeder"):
        need(masks[k]["mask"]==[2,3],"known audio T2 role")
    feeder=tasks["feeder"]
    baseprio=masks["feeder"]["priority"]
    need(baseprio==10 and masks["feeder"]["policy"]==os.SCHED_FIFO,"confirmed current FIFO 10 on feeder")
    def adjust(prio):
        if not prev.exact_task(feeder):
            need(prio==baseprio,"feeder generation changed during test")
            return
        live=prev.get_state(feeder)
        need(live["mask"]==masks["feeder"]["mask"] and live["policy"]==os.SCHED_FIFO
             and live["priority"] in (baseprio,baseprio+1),"external scheduling change")
        if live["priority"]!=prio:
            os.sched_setscheduler(feeder[0],os.SCHED_FIFO,os.sched_param(prio))
        need(prev.get_state(feeder)["priority"]==prio,"actual feeder priority readback")
    ids={v[0]:k for k,v in tasks.items()}
    trpath=next(x for x in (P("/sys/kernel/tracing"),P("/sys/kernel/debug/tracing")) if(x/"instances").is_dir())
    tr=trpath/"instances"/("c34-feeder-"+uuid.uuid4().hex[:12]);tr.mkdir()
    def put(k,x):
        (tr/k).write_text(x+"\n")
    def check(expected):
        need(guard(config,"play")==start and BOOT.read_text().strip()==boot,"unchanged PCM generation and no XRUN")
        wanted=masks|{"feeder":masks["feeder"]|{"priority":expected}}
        need(vals(roots,"disable")==original and all(prev.get_state(v)==wanted[k] for k,v in tasks.items()),
             "same scheduling except tested priority")
        temp=prev.temp()
        need(temp and temp<=72000,"thermal headroom")
        return temp
    rows=[]
    try:
        put("tracing_on","0");put("events/enable","0")
        put("trace_clock","mono");put("buffer_size_kb","4096")
        for ev,fields in (("sched_wakeup",("pid",)),("sched_switch",("next_pid","prev_pid"))):
            p=f"events/sched/{ev}/"
            put(p+"filter"," || ".join(f"{key} == {pid}" for pid in ids for key in fields))
            put(p+"enable","1")
        for name in ("xrun","darc_xrun_transition","hw_ptr_error"):
            put("events/snd_pcm/"+name+"/enable","1")
        for name in ("A0","B1","A1","B2","A2"):
            expected=baseprio+1 if name.startswith("B") else baseprio
            try:
                adjust(expected);time.sleep(1.0)
                tm=check(expected)
                idle0=vals(roots,"usage");time0=vals(roots,"time");irq0=irqs()[irq]
                put("trace","");put("tracing_on","1")
                t=time.monotonic();time.sleep(10);dt=time.monotonic()-t
                put("tracing_on","0")
                idle1=vals(roots,"usage");time1=vals(roots,"time");irq1=irqs()[irq]
                endtemp=check(expected)
                need(prev.link()[0]==tasks,"same real writer and DSP identities")
                loss=sum(int(v) for f in (tr/"per_cpu").glob("cpu*/stats") for v in re.findall(
                    r"(?im)^(?:overrun|commit overrun|dropped events):\s*(\d+)",f.read_text()))
                raw=(tr/"trace").read_bytes()
                x=prev.analyze(raw,ids)
                need(loss==x["xruns"]==0 and set(x["p99_per_role"])==set(tasks),"complete trace and zero XRUN")
                iq=[n-o for o,n in zip(irq0,irq1)]
                need(iq[1]>0 and iq[:1]+iq[2:]==[0,0,0],"unchanged xHCI routing")
                c2usage={i:idle1[i]-idle0[i] for i in roots}

                r=x|{"arm":name,"feeder_fifo":expected,"p99_counts":tails(raw,ids),"max_temp_c":max(tm,endtemp)/1000,
                     "irq":iq,"seconds":round(dt,3),"trace_loss":loss,"c2_entries":c2usage,
                     "c2_residency_pct":{i:round((time1[i]-time0[i])/(dt*10_000),2) for i in roots}}
                rows.append(r);print("ARM "+json.dumps(r,sort_keys=True),flush=True)
            finally:
                put("tracing_on","0")
                adjust(baseprio)
        need(prev.get_state(feeder)["priority"]==baseprio,"exact feeder priority rollback")
        print("C34_SUMMARY "+json.dumps({"rows":rows,"fifo_restored":True,"module":config["module"],
              "irq":irq,"profile_pid":config["pid"]},sort_keys=True),flush=True)
    finally:
        try:
            put("tracing_on","0");put("events/enable","0");tr.rmdir()
        finally:
            adjust(baseprio)


if __name__=="__main__":
    def interrupt(*args):
        raise InterruptedError("cancelled test, restore feeder priority")
    for s in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
        signal.signal(s,interrupt)
    run()
