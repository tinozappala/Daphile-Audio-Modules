"""Fail-closed experiment policy and lifecycle for an owned scheduler profile.

Production admission is computed independently of encoding a profile. No
caller in this module searches arbitrary tasks by name or writes host sysfs.
"""
import contextlib
from dataclasses import asdict, dataclass
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import tempfile

T2_ROLES=("feeder","FileCapture","processing","AlsaPlayback")
LAB_ROLES=(*T2_ROLES,"lms","logger")
FACTORS=("t2_affinity","lms_segregation","logger_segregation","priority","governor","idle")
MIN_METRICS=("wake_run_p99_ns","cpu_chain_per_frame_ns","irq_per_frame","energy_per_frame_uj","thermal_steady_mc")
MAX_METRICS=("throughput_bps",)
RESET_ON_FORK=0x40000000


def must(ok,label):
    if not ok: raise RuntimeError(label)


def digest(o):
    return hashlib.sha256(json.dumps(o,separators=(",",":"),sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Identity:
    boot: str
    tid: int
    tgid: int
    birth: int
    role: str


@dataclass(frozen=True)
class State:
    affinity: tuple
    policy_raw: int
    priority: int
    nice: int


def validate_profile(p):
    must(set(p)=={"schema","id","target","factors"} and p["schema"]=="t630-audio-profile-r1" and
         p["target"]=="HP t630 .0895" and isinstance(p["id"],str) and 1<=len(p["id"])<=100,"profile identity")
    f=p["factors"]
    must(isinstance(f,dict) and set(f)<=set(FACTORS),"bounded factor catalog")
    if "t2_affinity" in f:
        must(f["t2_affinity"]=={k:[2,3] for k in T2_ROLES},"exact T2 scope")
    if "lms_segregation" in f:
        must(f["lms_segregation"]=={"lms":[0,1]},"single LMS factor candidate")
    if "logger_segregation" in f:
        must(f["logger_segregation"]=={"logger":[0,1]},"single logger factor candidate")
    if "priority" in f:
        must(isinstance(f["priority"],dict) and f["priority"] and set(f["priority"])<=set(LAB_ROLES),"owned roles only")
        for rule in f["priority"].values():
            must(isinstance(rule,dict) and set(rule)=={"policy","priority","reset_on_fork"} and
                 rule["policy"] in ("OTHER","FIFO") and type(rule["priority"]) is int and
                 type(rule["reset_on_fork"]) is bool and
                 (rule["priority"]==0 if rule["policy"]=="OTHER" else 1<=rule["priority"]<=99),"valid kernel policy")
    if "governor" in f:
        g=f["governor"]
        must(isinstance(g,dict) and g and all(k in ("policy0","policy1","policy2","policy3") and
             v in ("userspace","ondemand","performance","schedutil","conservative","powersave")
             for k,v in g.items()),"explicit frequency policy names")
    if "idle" in f:
        g=f["idle"]
        must(isinstance(g,dict) and g and all(k in ("cpu0","cpu1","cpu2","cpu3") and
             v=={"state":"C2","disable":True} for k,v in g.items()),"one reversible idle factor")
    return f


def experimental_t2():
    return {"schema":"t630-audio-profile-r1","id":"Native0895-T2-candidate","target":"HP t630 .0895",
            "factors":{"t2_affinity":{r:[2,3] for r in T2_ROLES}}}


def atomic(path,body):
    blob=(json.dumps(body,sort_keys=True,indent=2)+"\n").encode()
    fd,tmp=tempfile.mkstemp(prefix=".c16-",dir=path.parent)
    tmp=Path(tmp)
    try:
        with os.fdopen(fd,"wb") as w:
            w.write(blob);w.flush();os.fsync(w.fileno())
        tmp.replace(path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
        must(path.read_bytes()==blob,"journal readback")
    finally:tmp.unlink(missing_ok=True)


@contextlib.contextmanager
def locked(path):
    with path.open("a") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def mutation_plan(profile,provider):
    """Resolve all readbacks before any write, only to the owner's identities."""
    f=validate_profile(profile)
    out=[]
    by={}
    for k in ("t2_affinity","lms_segregation","logger_segregation","priority"):
        for role,d in f.get(k,{}).items():
            id_=provider.find(role)
            must(id_.role==role,"role and owner identity")
            if role not in by:
                before=provider.get_thread(id_)
                by[role]=[id_,before,asdict(before)]
            current=by[role][2]
            if k=="priority":
                current["policy_raw"]=(os.SCHED_FIFO if d["policy"]=="FIFO" else os.SCHED_OTHER) | (
                    RESET_ON_FORK if d["reset_on_fork"] else 0)
                current["priority"]=d["priority"]
            else:
                must(set(d)<=provider.available_cpus(),"effective CPU availability")
                current["affinity"]=tuple(d)
    for role,(who,old,fields) in by.items():
        new=State(**fields)
        if old!=new:out.append(("thread",who,old,new))
    for k in ("governor","idle"):
        for key,new in f.get(k,{}).items():
            where=(k,key)
            old=provider.get_setting(where)
            provider.validate_setting(where,new)
            if old!=new:out.append(("setting",where,old,new))
    return out


def transact(profile,provider,journal,body):
    """Write all preimages first, verify the phase, and restore on every exit.

    The provider must implement identity-safe lookup/write. A terminated or
    reused generation is reported and never targeted by rollback.
    """
    plan=mutation_plan(profile,provider)
    serial=[]
    for kind,key,old,new in plan:
        serial.append({"kind":kind,"key":asdict(key) if kind=="thread" else key,
                       "old":asdict(old) if kind=="thread" else old,"new":asdict(new) if kind=="thread" else new})
    row={"profile":digest(profile),"plan":serial,"phase":"PREIMAGES_SAVED","applied":0,"restoration":[]}
    atomic(journal,row)
    applied=[]
    ok=False
    def get(kind,key):
        return provider.get_thread(key) if kind=="thread" else provider.get_setting(key)
    def set_(kind,key,what):
        return provider.set_thread(key,what) if kind=="thread" else provider.set_setting(key,what)
    try:
        for kind,key,old,new in plan:
            must(get(kind,key)==old,"precondition changed before application")
            applied.append((kind,key,old,new))
            set_(kind,key,new)
            must(get(kind,key)==new,"effective readback must match planned value")
            row["applied"]+=1
            row["phase"]="APPLYING";atomic(journal,row)
        row["phase"]="EFFECTIVE";atomic(journal,row)
        result=body()
        for kind,key,old,new in plan:
            must(get(kind,key)==new,"profile changed during the measured window")
        ok=True
        return result
    finally:
        errors=[]
        for kind,key,old,new in reversed(applied):
            try:
                seen=get(kind,key)
                must(seen in (old,new) or provider.is_own_partial(kind,key,old,new,seen),
                     "external policy change or mismatch, not safe to overwrite")
                if seen!=old:set_(kind,key,old)
                must(get(kind,key)==old,"rollback readback mismatch")
                row["restoration"].append("VERIFIED")
            except Exception as e:
                errors.append(type(e).__name__+": "+str(e)[:150])
                row["restoration"].append("UNCONFIRMED")
        row["phase"]="RESTORED" if not errors else "ROLLBACK_UNCONFIRMED"
        row["measurement_ok"]=ok
        row["errors"]=errors
        atomic(journal,row)
        must(not errors,"persistent closure prohibited: "+str(errors))


def score(series,metric,min_gain=1.0,expected_series=3):
    """Conservative >=1% effect against both controls, including uncertainty."""
    must(metric in (*MIN_METRICS,*MAX_METRICS) and min_gain>=1.0 and expected_series>=1,"known metric and threshold")
    gains=[]; fail=[]
    for i,rec in enumerate(series):
        a,b,z=rec["arms"]
        good=([a["arm"],b["arm"],z["arm"]]==["A0","B","A1"] and
              len({x["comparison_contract"] for x in (a,b,z)})==1 and
              rec.get("single_factor_readback_verified") is True
              and rec.get("effective_treatment_differs_from_controls") is True
              and all(x["window_exact"] and x["trace_loss"]==0 and x["xruns"]==0 and x["payload_identity"]
                      and x["rollback_verified"] and x["same_output_and_rate"] for x in (a,b,z)))
        if not good:
            fail.append({"series":i,"reason":"ineffective or unverified treatment, exposure, trace, XRUN, payload or rollback"})
            continue
        pairs=[(x[metric]["value"],x[metric]["uncertainty"]) for x in (a,b,z)]
        if not all(math.isfinite(v) and math.isfinite(u) and v>u>=0 for v,u in pairs):
            fail.append({"series":i,"reason":"missing or unbounded counter"});continue
        (v0,u0),(v1,u1),(v2,u2)=pairs
        if metric in MIN_METRICS:
            lower=min(v0-u0,v2-u2)
            gains.append(100*(1-(v1+u1)/lower))
        else:
            upper=max(v0+u0,v2+u2)
            gains.append(100*((v1-u1)/upper-1))
    return {"metric":metric,"threshold_pct":min_gain,"paired_conservative_pct":gains,
            "median_conservative_pct":statistics.median(gains) if gains else None,
            "failures":fail,"qualified":len(gains)>=expected_series and not fail and min(gains)>=min_gain}
