"""Recompute the admission evidence from the full physical USB campaign."""
import hashlib, json, statistics, sys
from pathlib import Path
def check(v,why):
    if not v:raise ValueError(why)
def evaluate(raw,engine):
    r=json.loads(raw)
    check(r.get("queue_restored") is True and "error" not in r and r["before"]==r["after"],"physical handback")
    expect={(44100,132096),(44100,132097),(44100,133119),(44100,353147),(48000,143707),(96000,288091),(192000,575835)}
    profiles={"flat","peq24x2"}
    seen=set();summary=[]
    for case in r["cases"]:
        key=(case["rate"],case["frames"])
        check(key in expect and key not in seen and case["chunk"]==1024,f"case {key}")
        seen.add(key)
        check({row.get("profile") for row in case["rows"]}==profiles and len(case["rows"])==2,"coverage")
        for a in case["rows"]:
            check("error" not in a and a["engine"]=="r2" and a["engine_sha256"]==engine and
                  a["lib"]=="5c73e1c0f1b7f1958d7d6b94517a239341d660fc8ba6eb12233b2923149adb31","exact native ELF, library and successful process")
            check(a["usb"]["dropped"]==a["usb"]["interior_unconfirmed_urbs"]==a["usb"]["orphan_completions"]==0 and a["trace_overrun"]==0 and a["xrun_range"]==[0,0],"transport integrity")
            check(a["usb"]["pending"]==0 and a["usb"]["complete_ok"]>0 and not a["usb"]["cancelled_index_status"],"all USB submissions completed")
            for tap in ("submitted_comparison","completed_comparison"):
                c=a[tap]
                check(c["source_fully_identical"] and c["last_256_present"] and c["source_frames"]==key[1] and c["exact_prefix_frames"]==key[1] and c["nonzero_after_source_bytes"]==0 and c["anchor_unique"],"exact full signal and silent tail")
            warns=a["alsa_trace_events"]
            check(len(warns)==a["alsa_trace_event_count"] and all("hw_ptr_error:" in l and "Lost interrupts?" in l for l in warns),"unclassified trace event")
            if key[0]<=48000:check(not warns,"44.1/48 trace")
            summary.append({"rate":key[0],"frames":key[1],"profile":a["profile"],"padding_observed":a["completed_comparison"]["extra_frames_after_source"],"hw_ptr_warnings":len(warns)})
    check(seen==expect,"mandatory rate/edge coverage")
    return {"engine":engine,"physical_flat_exact":True,"physical_peq_exact":True,"zero_nonzero_postroll":True,
            "stock_libasound":True,"iso_scope":"laboratory","transport":"host USB submissions paired with successful completion, stereo S32_LE on RME 2a39:3fd3",
            "source_receipt_sha256":hashlib.sha256(raw).hexdigest(),"results":summary,"high_rate_warnings":sum(x["hw_ptr_warnings"] for x in summary)}
if __name__=="__main__":
    result=evaluate(Path(sys.argv[1]).read_bytes(),sys.argv[2])
    Path(sys.argv[3]).write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
