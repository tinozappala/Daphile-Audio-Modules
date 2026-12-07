"""Post-deployment measurements without any policy writes."""
import json,re,sys,time,uuid
from pathlib import Path as P

from c33_guest import BOOT,PCM,irqs,need,prev,state
RUN=P("/run/daphile-audio-scheduler-c33/status.json")
CANDIDATE="225b1cebbde9997b034ef5bd9f66339c31d70cf247f783d1912c37ae12946aa2"


def status():
    s=json.loads(RUN.read_bytes())
    irq=s["irq"]
    need(s["state"]=="active" and s["module"]==CANDIDATE and
         state(irq)==("1","1") and s["effective"]=="1" and irq in irqs(),"applied xHCI service and effective IRQ")
    return s


def cpu_snap():
    snap={}
    for l in P("/proc/stat").read_text().splitlines():
        p=l.split()
        if p[0] in ("cpu","cpu0","cpu1","cpu2","cpu3"):
            snap[p[0]]=list(map(int,p[1:9]))
    need(len(snap)==5,"visible CPU topology")
    return snap


def deltas(a,b):
    rates={}
    for k in a:
        d=[v-u for u,v in zip(a[k],b[k])]
        need(sum(d)>0 and min(d)>=0,"monotonic CPU counters")
        rates[k]=round(100*(sum(d)-d[3]-d[4])/sum(d),3)
    return rates


def guard(reference, phase):
    cfg=status()
    need(cfg["pid"]==reference["pid"] and cfg["irq"]==reference["irq"],"same active profile")
    info=(PCM/"hw_params").read_text().strip() if PCM.name!="hw_params" else PCM.read_text().strip()
    if phase=="stop":
        need(info=="closed","powered idle PCM necessarily closed")
    else:
        need("rate: 44100 " in info,"physical RME in 44.1 kHz PCM")
        p=prev.params(PCM)
        return tuple(p.get(k) for k in ("owner_pid","trigger_time","xrun_counter"))


def load(phase,s,tasks):
    out=[]
    fence=guard(s,phase)
    if phase=="play":
        for key in ("FileCapture","processing","AlsaPlayback"):
            need(prev.get_state(tasks[key])["mask"]==[2,3],"T2 steady-state "+key)
    identity=prev.identity(P("/proc")/str(s["pid"]))
    watchers={"scheduler":identity}|tasks
    for _ in range(3):
        need(guard(s,phase)==fence,"same physical state at load-window start")
        t0=time.monotonic();a=cpu_snap();ii=irqs()[s["irq"]];work={k:prev.tick(v) for k,v in watchers.items()}
        time.sleep(6)
        b=cpu_snap();jj=irqs()[s["irq"]];after={k:prev.tick(v) for k,v in watchers.items()}
        dt=time.monotonic()-t0
        need(guard(s,phase)==fence,"same physical state at load-window end")
        irq=[y-x for x,y in zip(ii,jj)]
        if phase=="play":
            need(irq[1]>0 and irq[:1]+irq[2:]==[0,0,0],"active physical IRQ on CPU1 only")
        else:
            need(irq==[0,0,0,0],"no idle xHCI IRQ")
        hz=__import__("os").sysconf("SC_CLK_TCK")
        out.append({"seconds":round(dt,3),"cpu_busy_pct":deltas(a,b),
                    "irq_by_cpu":irq,"one_core_task_cpu_pct":{k:round((after[k]-v)*100/(hz*dt),3) for k,v in work.items()}})
    return out


def latency(s,tasks):
    fence=guard(s,"play")
    boot=BOOT.read_text().strip()
    lookup={who[0]:name for name,who in tasks.items()}
    tbase=next(d for d in (P("/sys/kernel/tracing"),P("/sys/kernel/debug/tracing")) if (d/"instances").is_dir())
    tr=tbase/"instances"/("c33-post-"+uuid.uuid4().hex[:12])
    tr.mkdir()
    def put(k,x):
        (tr/k).write_text(x+"\n")
    results=[]
    try:
        put("tracing_on","0");put("events/enable","0")
        put("trace_clock","mono");put("buffer_size_kb","4096")
        for name,fields in (("sched_wakeup",("pid",)),("sched_switch",("next_pid","prev_pid"))):
            p=f"events/sched/{name}/"
            put(p+"filter"," || ".join(f"{key} == {pid}" for pid in lookup for key in fields))
            put(p+"enable","1")
        for name in ("xrun","darc_xrun_transition","hw_ptr_error"):
            put("events/snd_pcm/"+name+"/enable","1")
        for _ in range(3):
            need(guard(s,"play")==fence and BOOT.read_text().strip()==boot,"unchanged live PCM")
            put("trace","")
            put("tracing_on","1")
            start=time.monotonic()
            time.sleep(8)
            put("tracing_on","0")
            dt=time.monotonic()-start
            need(guard(s,"play")==fence and prev.link()[0]==tasks,"same live roles and XRUN counter")
            lost=sum(int(v) for f in (tr/"per_cpu").glob("cpu*/stats") for v in re.findall(
                r"(?im)^(?:overrun|commit overrun|dropped events):\s*(\d+)",f.read_text()))
            r=prev.analyze((tr/"trace").read_bytes(),lookup)
            need(lost==r["xruns"]==0 and set(r["p99_per_role"])==set(tasks),"complete trace and no XRUN")
            results.append(r|{"trace_loss":lost,"seconds":round(dt,3)})
    finally:
        put("tracing_on","0");put("events/enable","0");tr.rmdir()
    return results


if __name__=="__main__":
    phase=sys.argv[1]
    s=status()
    need(phase in ("stop","play"),"observed phase")
    tasks=prev.link()[0] if phase=="play" else {}
    row={"phase":phase,"service_pid":s["pid"],"irq":s["irq"],"cpu_load":load(phase,s,tasks)}
    if phase=="play":
        row["role_states"]={k:prev.get_state(v) for k,v in tasks.items()}
        row["latency"]=latency(s,tasks)
    print(json.dumps(row,sort_keys=True),flush=True)
