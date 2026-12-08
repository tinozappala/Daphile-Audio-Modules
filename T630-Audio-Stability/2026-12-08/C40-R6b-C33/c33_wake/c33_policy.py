#!/usr/bin/python3
"""Narrow t630 policy: fixed RME xHCI route and optional proved housekeeping."""
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path as P

PIN="e15ec10e766e4851cf86d357788a97e9f2845d54c2031639a8b0148dbc17157a"
T2={"schema":1,"profile":"t630-t2-trial","rates":[44100,48000,96000,192000],"cpus":[2,3],"experimental":True}
ROOT=P("/mnt/hdd/system/daphile-audio-scheduler-c33")
RUN=P("/run/daphile-audio-scheduler-c33")
PCM=P("/proc/asound/DAC57850059/pcm0p/sub0/hw_params")
RELEASE=P("/mnt/hdd/system/daphile-audio-host/modules/DaphileCamillaDSP/current.json")
PROC=P("/proc")
CTRL=P("/sys/bus/pci/devices/0000:00:10.0")
ACTORS={"slimserver.pl":"perl","syslogd":"busybox","klogd":"busybox"}
running=True


def need(what, message):
    if not what:
        raise RuntimeError(message)


def rd(p):
    return P(p).read_text().strip()


def status(data):
    part=RUN/"status.pending"
    part.write_text(json.dumps(data,sort_keys=True)+"\n")
    part.replace(RUN/"status.json")


def authorized():
    need(os.geteuid()==0 and rd("/version")=="fw2612050895" and
         rd("/sys/class/dmi/id/product_name").startswith("HP t630"),"different hardware or firmware")
    need(json.loads(rd(RELEASE)).get("release")==PIN,"different Camilla package")
    need(json.loads(rd("/etc/daphile-t2-trial.json"))==T2 and not P("/run/daphile-t2.disable").exists(),"T2 mismatch")
    f=ROOT/"policy.json"
    need(f.is_file() and not f.is_symlink() and f.stat().st_uid==0 and f.stat().st_mode&0o022==0,"unowned policy")
    spec=json.loads(rd(f))
    need(set(spec)=={"version","irq_cpu","housekeeping"} and spec["version"]==1 and spec["irq_cpu"]==1
         and (spec["housekeeping"] is None or spec["housekeeping"]==[0,1]),"unqualified policy")
    return spec


def rme_irq():
    ds=[]
    for p in P("/sys/bus/usb/devices").glob("*"):
        try:
            if rd(p/"idVendor")=="2a39" and rd(p/"idProduct")=="3fd3":
                ds.append(p.resolve(strict=True))
        except OSError:
            pass
    need(len(ds)==1 and CTRL.name in ds[0].parts,"expected physical RME/xHCI")
    msi={p.name for p in (CTRL/"msi_irqs").iterdir()}
    ids=[]
    for line in rd(PROC/"interrupts").splitlines():
        p,sep,desc=line.partition(":")
        if sep and p.strip() in msi and "PCI-MSIX-0000:00:10.0" in desc and desc.split()[-1]=="xhci_hcd":
            ids.append(p.strip())
    need(len(ids)==1,"one identified active RME xHCI MSI-X IRQ")
    return ids[0]


def irq_current(irq):
    d=PROC/"irq"/irq
    return rd(d/"smp_affinity_list"),rd(d/"effective_affinity_list")


def read_idle_rme_descriptors(irq):
    """One read-only USB transaction to complete a deferred IRQ migration."""
    need(rd(PCM)=="closed" and rme_irq()==irq,"descriptor read requires the owned idle RME")
    devices=[]
    for path in P('/sys/bus/usb/devices').glob('*'):
        try:
            if rd(path/'idVendor')=='2a39' and rd(path/'idProduct')=='3fd3':
                devices.append(path.resolve(strict=True))
        except OSError:
            continue
    need(len(devices)==1 and CTRL.name in devices[0].parts,"descriptor target changed")
    bus=rd(devices[0]/'busnum');device=rd(devices[0]/'devnum')
    need(bus.isdigit() and device.isdigit() and 1<=int(bus)<=255 and 1<=int(device)<=255,
         "invalid RME bus address")
    command=P('/usr/bin/lsusb')
    need(command.is_file() and rd(PCM)=='closed' and rme_irq()==irq,"descriptor-read preflight changed")
    result=subprocess.run([str(command),'-v','-s',f'{int(bus):03d}:{int(device):03d}'],
                          stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=10)
    need(result.returncode==0,"read-only RME descriptor request failed")


def irq_set(irq, request, effective):
    need(rme_irq()==irq,"IRQ generation changed")
    (PROC/"irq"/irq/"smp_affinity_list").write_text(request+"\n")
    for attempt in range(60):
        if irq_current(irq)==(request,effective):
            return
        if attempt==2 and rd(PCM)=="closed":
            read_idle_rme_descriptors(irq)
        time.sleep(.025)
    raise RuntimeError("IRQ delivery does not match chosen CPU")


def identity(p):
    s=rd(p/"stat")
    return int(p.name),int(s.rsplit(")",1)[1].split()[19])


def actors():
    roots={}
    for path in PROC.glob("[0-9]*/comm"):
        try:
            label=rd(path)
            if label not in ACTORS:
                continue
            root=path.parent
            binary=P(os.readlink(root/"exe")).name
            if label=="slimserver.pl":
                args=(root/"cmdline").read_bytes().split(b"\0")
                need(binary.startswith("perl") and any(x.endswith(b"/slimserver.pl") for x in args),"unverified LMS process")
            else:
                need(binary=="busybox","unverified logger process")
            need(label not in roots,"duplicate service identity")
            roots[label]=root
        except (FileNotFoundError,ProcessLookupError):
            continue
    for label,root in roots.items():
        for task in (root/"task").iterdir():
            try:
                yield label,identity(task)
            except (FileNotFoundError,ProcessLookupError):
                continue


def setmask(key, mask):
    pid=key[0]
    need(identity(PROC/str(pid))==key,"task generation changed")
    os.sched_setaffinity(pid,mask)
    need(identity(PROC/str(pid))==key and sorted(os.sched_getaffinity(pid))==list(mask),"real task mask readback")


def on_signal(*args):
    global running
    running=False


def main():
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
        signal.signal(sig,on_signal)
    os.umask(0o077)
    RUN.mkdir(mode=0o700,exist_ok=True)
    need(not RUN.is_symlink() and RUN.stat().st_uid==0,"unowned runtime directory")
    lock=open(RUN/"lock","a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    spec=authorized()
    os.sched_setaffinity(0,{0})
    os.nice(10)
    fitted=spec["housekeeping"]
    pin=str(spec["irq_cpu"])
    saved={}
    irq=rme_irq()
    irq0=irq_current(irq)
    need(irq0[0] in ("0-3","1","0","2","3") and re.fullmatch(r"[0-3]",irq0[1]),"unsupported initial IRQ affinity")
    changed=False
    errors=[]
    active=None
    try:
        # Seed the owned preimage before touching the IRQ. A foreign mask is
        # never replaced in the live loop after this ownership is established.
        status({"state":"preflight","original_irq":irq0,"irq":irq,"profile":spec})
        if irq0!=(pin,pin):
            changed=True
            irq_set(irq,pin,pin)
        while running:
            need(authorized()==spec and rme_irq()==irq,"owned policy or hardware changed")
            need(irq_current(irq)==(pin,pin),"IRQ was changed outside this service")
            live={}
            if fitted:
                for label,key in actors():
                    pid=key[0]
                    old=sorted(os.sched_getaffinity(pid))
                    if key not in saved and old!=fitted:
                        need(old==[0,1,2,3],"pre-existing separate service affinity")
                        saved[key]=(old,label)
                        setmask(key,fitted)
                    if key in saved:
                        need(sorted(os.sched_getaffinity(pid))==fitted,"service set by another owner")
                    live.setdefault(label,[]).append(sorted(os.sched_getaffinity(pid)))
            ready={"state":"active","irq":irq,"requested":pin,"effective":irq_current(irq)[1],"original_irq":irq0,
                   "services":live,"t2_audio_cpus":[2,3],"module":PIN,"owned_task_count":len(saved),"pid":os.getpid()}
            if ready!=active:
                status(ready)
                active=ready
            time.sleep(2)
    except Exception as exc:
        errors.append(type(exc).__name__+": "+str(exc).splitlines()[0][:230])
    finally:
        for key,(old,label) in reversed(list(saved.items())):
            try:
                pid=key[0]
                if identity(PROC/str(pid))==key:
                    live=sorted(os.sched_getaffinity(pid))
                    if live==fitted:
                        setmask(key,old)
                    elif live!=old:
                        errors.append("foreign mask kept for "+label)
            except (FileNotFoundError,ProcessLookupError):
                continue
            except Exception as exc:
                errors.append("service rollback: "+str(exc)[:160])
        try:
            if changed and rme_irq()==irq and irq_current(irq)[0] in (pin,irq0[0]):
                req,eff=irq0
                if irq_current(irq)[1]!=eff:
                    irq_set(irq,eff,eff)
                if irq_current(irq)!=irq0:
                    irq_set(irq,req,eff)
            if irq_current(irq)!=irq0:
                errors.append("different external or unverified IRQ state")
        except Exception as exc:
            errors.append("IRQ rollback: "+str(exc)[:160])
        status({"state":"error" if errors else "restored","original_irq":irq0,"errors":errors})
        if errors:
            raise SystemExit(1)


if __name__=="__main__":
    main()
