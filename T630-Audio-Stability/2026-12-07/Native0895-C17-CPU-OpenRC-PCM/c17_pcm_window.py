"""Compare independently captured native DAC payloads over the same source frames."""
import hashlib

RATE=44_100
FRAME=8
WARM=2*RATE
CHECK=20*RATE
GUARD=RATE//10
ANCHOR=4*RATE
STAMP=512
MAX_SHIFT=RATE


def must(ok,label):
    if not ok: raise RuntimeError(label)


def fold(raw):
    must(len(raw)==3 and all(len(x)%FRAME==0 for x in raw),"three complete aligned PCM payloads")
    start=(ANCHOR-WARM)*FRAME
    end=(ANCHOR+CHECK+GUARD)*FRAME
    expected=raw[0][start:end]
    stamp=raw[0][ANCHOR*FRAME:(ANCHOR+STAMP)*FRAME]
    must(len(expected)==(WARM+CHECK+GUARD)*FRAME and len(stamp)==STAMP*FRAME and len(set(stamp))>8,
         "A0 observed complete, nontrivial, preselected reference")
    out=[]
    for arm,data in zip(("A0","B","A1"),raw):
        i=data.find(stamp)
        must(i>=0 and i%FRAME==0 and data.find(stamp,i+1)<0 and abs(i//FRAME-ANCHOR)<=MAX_SHIFT,
             "no unique aligned witness inside the declared replay tolerance in "+arm)
        s,e=i-WARM*FRAME,i+(CHECK+GUARD)*FRAME
        must(s>=0 and e<=len(data),"capture lacks warm-up, evaluated frames and trailing guard in "+arm)
        seen=data[s:e]
        first=next((k//FRAME for k,(a,b) in enumerate(zip(expected,seen)) if a!=b),None)
        out.append({"arm":arm,"alignment_frame":i//FRAME,"span_frames":(e-s)//FRAME,"first_differing_frame":first,
                    "window_sha256":hashlib.sha256(seen).hexdigest(),
                    "evaluated_sha256":hashlib.sha256(data[i:i+CHECK*FRAME]).hexdigest(),"total_capture_frames":len(data)//FRAME,
                    "bit_exact_to_A0":first is None})
    return {"scope":"independent host USB DAC payload between repeated plays; no dry-reference or analog claim",
            "evaluated_frames_per_arm":CHECK,"warm_frames":WARM,"guard_frames":GUARD,
            "all_equal":all(x["bit_exact_to_A0"] for x in out),"arms":out}
