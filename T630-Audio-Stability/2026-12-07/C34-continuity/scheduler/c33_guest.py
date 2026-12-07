"""Reversible IRQ and scheduler comparison on the current physical RME route."""
import json
import os
import re
import signal
import sys
import time
import types
import uuid
from pathlib import Path as P

prev = types.ModuleType("c17_measurement_primitives")
legacy = P(__file__).with_name("c17_native_guest.py").read_text(encoding="utf-8-sig").rstrip()
if not legacy.endswith("\nnative_main()"):
    raise RuntimeError("C17 source shape differs from the established native probe")
exec(compile(legacy.removesuffix("\nnative_main()"), "c17_measurement_primitives", "exec"), prev.__dict__)

BASE = {"irq": None, "audio": [2, 3], "services": None}
PROFILES = {
    "irq2": {"irq": 2, "audio": [2, 3], "services": None},
    "irq0": {"irq": 0, "audio": [2, 3], "services": None},
    "legacy": {"irq": 2, "audio": [3], "services": [0, 1]},
    "t2_hk": {"irq": 1, "audio": [2, 3], "services": [0, 1]},
    "fixed1": {"irq": 1, "audio": [2, 3], "services": None},
    "feed2": {"irq": 1, "audio": [2, 3], "services": None, "feeder": [2]},
    "feed3": {"irq": 1, "audio": [2, 3], "services": None, "feeder": [3]},
}
BOOT = P("/proc/sys/kernel/random/boot_id")
PCM = P("/proc/asound/DAC57850059/pcm0p/sub0")
CONTROLLER = P("/sys/bus/pci/devices/0000:00:10.0")


def need(ok, what):
    if not ok:
        raise RuntimeError(what)


def rd(p):
    return P(p).read_text().strip()


def irqs():
    msi = {x.name for x in (CONTROLLER / "msi_irqs").iterdir()}
    found = {}
    for line in rd("/proc/interrupts").splitlines():
        ident, sep, body = line.partition(":")
        if sep and ident.strip() in msi and "PCI-MSIX-0000:00:10.0" in body and body.split()[-1] == "xhci_hcd":
            found[ident.strip()] = list(map(int, body.split()[:4]))
    need(len(found) == 1, "one active xHCI interrupt on the protected controller")
    return found


def state(irq):
    d = P("/proc/irq") / irq
    return rd(d / "smp_affinity_list"), rd(d / "effective_affinity_list")


def setirq(irq, request, effective):
    need(irq in irqs(), "xHCI IRQ identity")
    file = P("/proc/irq") / irq / "smp_affinity_list"
    file.write_text(request + "\n")
    for _ in range(75):
        if state(irq) == (request, effective):
            return
        time.sleep(.025)
    raise RuntimeError("IRQ delivery CPU disagreed with request")


def restore_irq(irq, original):
    req, eff = original
    if state(irq)[1] != eff:
        setirq(irq, eff, eff)
    if state(irq) != original:
        setirq(irq, req, eff)
    need(state(irq) == original, "requested and effective IRQ rollback")


def actor_tasks(name, program):
    entries = prev.find(name)
    need(len(entries) == 1, "one verified service " + name)
    proc = entries[0]
    need(program in os.readlink(proc / "exe").split("/")[-1], "service executable")
    return [prev.identity(x) for x in (proc / "task").iterdir()]


def q(value):
    rows = sorted(value)
    return rows[min(len(rows)-1, (99*len(rows)+99)//100 - 1)] if rows else None


def procdata(tid):
    out = prev.params(PCM)
    return {k: out.get(k) for k in ("owner_pid", "trigger_time", "xrun_counter")}, out


def runs(cases, seconds):
    need(rd("/version") == "fw2612050895" and os.geteuid() == 0, "authorized .0895 root")
    need(rd(PCM / "hw_params").find("rate: 44100 ") >= 0, "44.1 kHz PCM")
    targets, topology = prev.link()
    baseline = {k: prev.get_state(v) for k, v in targets.items()}
    for k in ("FileCapture", "processing", "AlsaPlayback"):
        need(baseline[k]["mask"] == BASE["audio"], "T2 settled " + k)
    need(prev.temp() is not None, "available thermal sensor")
    boot = rd(BOOT)
    irq = next(iter(irqs()))
    irq0 = state(irq)
    need(irq0 == ("0-3", "1"), "observed IRQ baseline must match the session plan")
    pcm0, _ = procdata(targets["AlsaPlayback"])
    services = sum([actor_tasks(a, b) for a,b in (("slimserver.pl","perl"),("syslogd","busybox"),("klogd","busybox"))], [])
    audio = list(targets.values())
    transport = actor_tasks("squeezelite", "squeezelite")
    by_identity = {v: prev.get_state(v) for v in audio + transport + services}
    need(len(by_identity) <= 35, "bounded known actor scope")
    tbase = next(d for d in (P("/sys/kernel/tracing"), P("/sys/kernel/debug/tracing")) if (d/"instances").is_dir())
    tr = tbase / "instances" / ("hdo-c33-"+uuid.uuid4().hex[:12])
    tr.mkdir()
    roles = {a[0]: k for k,a in targets.items()}

    def put(path, text):
        (tr/path).write_text(text+"\n")

    def snapshot(wanted, irqwant):
        need(rd(BOOT)==boot and procdata(targets["AlsaPlayback"])[0] == pcm0, "PCM generation or XRUN changed")
        need(state(irq) == irqwant, "IRQ changed outside trial")
        need(all(prev.get_state(k) == v for k,v in wanted.items()), "role affinity, priority or generation changed")
        temp=prev.temp()
        need(temp and temp < 74000,"CPU thermal headroom")
        return temp

    restored = False
    rows = []
    try:
        put("tracing_on","0")
        put("events/enable","0")
        put("trace_clock","mono")
        put("buffer_size_kb","4096")
        for name, fields in (("sched_wakeup", ("pid",)), ("sched_switch", ("next_pid", "prev_pid"))):
            p=f"events/sched/{name}/"
            put(p+"filter", " || ".join(f"{key} == {pid}" for pid in roles for key in fields))
            put(p+"enable","1")
        for name in ("xrun","darc_xrun_transition","hw_ptr_error"):
            put("events/snd_pcm/"+name+"/enable","1")

        for idx,name in enumerate(["A",*sum(([k,"A"] for k in cases),[])]):
            profile = BASE if name=="A" else PROFILES[name]
            changes = {}
            requested = irq0
            moved = []
            try:
                need(state(irq)==irq0, "fresh IRQ baseline before arm")
                if profile["irq"] is not None:
                    requested = (str(profile["irq"]),)*2
                    setirq(irq,*requested)
                if name=="legacy":
                    changes |= {k: profile["audio"] for k in audio+transport}
                if "feeder" in profile:
                    changes[targets["feeder"]]=profile["feeder"]
                if profile["services"] is not None:
                    changes |= {k: profile["services"] for k in services}
                for k,mask in changes.items():
                    info=by_identity[k]
                    if info["mask"]!=mask:
                        need(prev.get_state(k)==info,"owned task has its observed starting policy")
                        moved.append(k)
                        os.sched_setaffinity(k[0],mask)
                wanted={k: v | {"mask": changes.get(k,v["mask"])} for k,v in by_identity.items()}
                time.sleep(1.0)
                tm=[snapshot(wanted,requested)]
                ib=irqs()[irq]
                put("trace","")
                put("tracing_on","1")
                start=time.monotonic()
                for step in (1,2,3,4):
                    time.sleep(max(0,start+seconds*step/4-time.monotonic()))
                    tm.append(snapshot(wanted,requested))
                put("tracing_on","0")
                dt=time.monotonic()-start
                ie=irqs()[irq]
                loss=sum(int(v) for f in (tr/"per_cpu").glob("cpu*/stats") for v in re.findall(
                    r"(?im)^(?:overrun|commit overrun|dropped events):\s*(\d+)",rd(f)))
                raw=(tr/"trace").read_bytes()
                need(0<len(raw)<20*1024**2,"bounded trace")
                result=prev.analyze(raw,roles)
                need(loss==result["xruns"]==0 and set(result["p99_per_role"])==set(targets),"no loss/XRUN and all roles covered")
                rows.append(result|{"arm":name,"index":idx,"irq_readback":list(requested),
                    "irq_by_cpu":[y-x for x,y in zip(ib,ie)],"seconds":round(dt,3),
                    "max_temp_c":max(tm)/1000,"trace_loss":loss})
                print(json.dumps({"arm_completed":rows[-1]},sort_keys=True),flush=True)
            finally:
                try:
                    put("tracing_on","0")
                    for k in reversed(moved):
                        if prev.exact_task(k):
                            live=prev.get_state(k)
                            need(live["mask"] in (changes[k],by_identity[k]["mask"]),"foreign affinity change")
                            if live["mask"]!=by_identity[k]["mask"]:
                                os.sched_setaffinity(k[0],by_identity[k]["mask"])
                finally:
                    restore_irq(irq,irq0)
                need(all(prev.get_state(k)==v for k,v in by_identity.items()),"all native role policies restored")
        restored=True
    finally:
        put("tracing_on","0")
        put("events/enable","0")
        tr.rmdir()
    return {"profiles":cases,"baseline_irq":irq0,"irq":irq,"rows":rows,"restored":restored}


if __name__=="__main__":
    def interrupt(*args):
        raise InterruptedError("physical trial interrupted")
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
        signal.signal(sig,interrupt)
    selections=sys.argv[1:] or ["irq2","irq0","legacy","t2_hk","fixed1"]
    need(len(selections)<=6 and all(k in PROFILES for k in selections),"bounded admitted comparisons")
    result=runs(selections, 10.0)
    print("C33_SUMMARY "+json.dumps(result,sort_keys=True),flush=True)
