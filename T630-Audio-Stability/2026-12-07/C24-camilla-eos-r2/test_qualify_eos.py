"""Known EOF and transport regressions invalidate admission of a lab build."""
import copy,json,unittest
from qualify_eos import evaluate
PIN="a"*64
CASES=((44100,132096),(44100,132097),(44100,133119),(44100,353147),(48000,143707),(96000,288091),(192000,575835))
def witness():
    cases=[]
    for rate,frames in CASES:
        comparison=dict(source_fully_identical=True,last_256_present=True,source_frames=frames,exact_prefix_frames=frames,nonzero_after_source_bytes=0,anchor_unique=True,extra_frames_after_source=32)
        row=dict(engine="r2",engine_sha256=PIN,lib="5c73e1c0f1b7f1958d7d6b94517a239341d660fc8ba6eb12233b2923149adb31",trace_overrun=0,xrun_range=[0,0],alsa_trace_events=[],alsa_trace_event_count=0,usb=dict(dropped=0,interior_unconfirmed_urbs=0,orphan_completions=0,pending=0,complete_ok=100,cancelled_index_status=[]),completed_comparison=comparison,submitted_comparison=comparison.copy())
        cases.append(dict(rate=rate,frames=frames,chunk=1024,rows=[copy.deepcopy(dict(row,profile=x)) for x in ("flat","peq24x2")]))
    return dict(cases=cases,queue_restored=True,before={"state":"stop"},after={"state":"stop"})
class Gate(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(len(evaluate(json.dumps(witness()).encode(),PIN)["results"]),14)
    def test_short_final_block(self):
        w=witness();w["cases"][0]["rows"][0]["completed_comparison"]["exact_prefix_frames"]-=20
        with self.assertRaises(ValueError):evaluate(json.dumps(w).encode(),PIN)
    def test_peq_ring_after_valid_audio(self):
        w=witness();w["cases"][2]["rows"][1]["completed_comparison"]["nonzero_after_source_bytes"]=1
        with self.assertRaises(ValueError):evaluate(json.dumps(w).encode(),PIN)
    def test_missing_submit_or_completion(self):
        for key in ("pending","orphan_completions","interior_unconfirmed_urbs","dropped"):
            w=witness();w["cases"][3]["rows"][0]["usb"][key]=1
            with self.subTest(key=key),self.assertRaises(ValueError):evaluate(json.dumps(w).encode(),PIN)
    def test_omit_rate_or_restore(self):
        for toggle in ("remove_rate","no_restore"):
            w=witness()
            if toggle=="remove_rate":w["cases"].pop()
            else:w["queue_restored"]=False
            with self.subTest(toggle=toggle),self.assertRaises(ValueError):evaluate(json.dumps(w).encode(),PIN)
if __name__=="__main__":unittest.main()
