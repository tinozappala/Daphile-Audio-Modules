"""Start the sealed C33 policy only on the qualified t630/RME path."""
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import time

NAME="daphile-audio-scheduler-c33"
ASSETS=Path("/usr/local/share/daphile-release/hdo/c33-pinned-irq")
DATA=Path("/mnt/hdd/system")
FW=Path("/version")
DMI=Path("/sys/class/dmi/id/product_name")
T2=Path("/etc/daphile-t2-trial.json")
T2_DISABLE=Path("/run/daphile-t2.disable")
BROKER=DATA/"daphile-audio-host/modules/DaphileCamillaDSP"
PERSISTED=DATA/NAME
PIN="e15ec10e766e4851cf86d357788a97e9f2845d54c2031639a8b0148dbc17157a"
SCRIPT_SHA="4bf0efb5e8ab55ef7c9ff748e5d9a089179e31488c0c0fd12b1d5b8a4b721d61"
POLICY_SHA="f3831802799f0f6a6ce2865e23cd5379bc2850690e3ee3afe4f8ffe9ad3b030d"
T2_SHA="be513ed23716d66d6b8763c124cc6b2e320a937c0fae83de8845476d8cf3a872"
JOIN=Path("/run")/NAME/"boot-admission.json"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def supported():
    try:
        return (os.geteuid()==0 and DMI.read_text().strip().startswith("HP t630")
            and FW.read_text().strip()=="fw2612050895"
            and sha(T2.read_bytes())==T2_SHA and not T2_DISABLE.exists()
            and not os.path.lexists(PERSISTED))
    except OSError:
        return False


def artifact(path,pin):
    st=path.stat()
    if path.is_symlink() or not path.is_file() or st.st_uid!=0 or st.st_mode&0o022:
        raise RuntimeError("untrusted factory file")
    b=path.read_bytes()
    if sha(b)!=pin:
        raise RuntimeError("unexpected factory digest")
    return b


def module_ready():
    try:
        current=json.loads((BROKER/"current.json").read_bytes())
        proc=json.loads((BROKER/"process.json").read_bytes())
        ready=json.loads((BROKER/"data/ready.json").read_bytes())
        pid=proc["pid"]
        if type(pid) is not int or pid<2:
            return False
        return (current["release"]==PIN and ready["module"]=="DaphileCamillaDSP"
            and Path("/proc",str(pid),"status").is_file())
    except (OSError,ValueError,TypeError,KeyError):
        return False


def can_start(impl):
    if not supported() or not module_ready():
        return False
    try:
        irq=impl["rme_irq"]()
        return bool(irq and impl["rd"](impl["PCM"])=="closed")
    except (OSError,RuntimeError,ValueError,KeyError):
        return False


def record(state):
    JOIN.parent.mkdir(mode=0o700,exist_ok=True)
    if JOIN.parent.is_symlink() or JOIN.parent.stat().st_uid!=0:
        raise RuntimeError("unowned runtime directory")
    temp=JOIN.with_suffix(".pending")
    temp.write_text(json.dumps({"state":state,"module":PIN,"pid":os.getpid()})+"\n")
    temp.replace(JOIN)


def launch():
    if not supported():
        return 0
    code=artifact(ASSETS/"c33_policy.py",SCRIPT_SHA)
    artifact(ASSETS/"policy.json",POLICY_SHA)
    impl={"__name__":"c33_sealed_factory"}
    exec(compile(code,str(ASSETS/"c33_policy.py"),"exec"),impl)
    impl["ROOT"]=ASSETS
    if impl["PIN"]!=PIN:
        raise RuntimeError("unexpected policy release")
    for s in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
        signal.signal(s,lambda *_:sys.exit(0))
    os.umask(0o077)
    record("waiting")
    due=time.monotonic()+120
    while time.monotonic()<due:
        if not supported():
            record("not-applicable")
            return 0
        if can_start(impl):
            record("admitted")
            impl["main"]()
            return 0
        time.sleep(2)
    record("not-ready")
    return 0


if __name__=="__main__":
    if sys.argv[1:]==["--applies"]:
        sys.exit(0 if supported() else 1)
    sys.exit(launch())
