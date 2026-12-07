import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

from c16_policy import Identity, State, experimental_t2, mutation_plan, score, transact, validate_profile

M="wake_run_p99_ns"


def arma(a,n,unc=0,**kw):
    return {"arm":a,"comparison_contract":"same physical PCM, track and rate",
            "window_exact":True,"trace_loss":0,"xruns":0,"payload_identity":True,
            "rollback_verified":True,"same_output_and_rate":True,M:{"value":n,"uncertainty":unc}}|kw


def data(v0=10000,v1=9850,v2=10000,unc=0):
    return [{"arms":[arma("A0",v0,unc),arma("B",v1,unc),arma("A1",v2,unc)],
             "single_factor_readback_verified":True,
             "effective_treatment_differs_from_controls":True} for _ in range(3)]


class Fixture:
    def __init__(self):
        self.gen={r:Identity("simulated-boot",100+i,100+i,946,r)
                  for i,r in enumerate(("feeder","FileCapture","processing","AlsaPlayback","lms","logger"))}
        self.initial=State((0,1,2,3),os.SCHED_OTHER,0,0)
        self.values={r:self.initial for r in self.gen}
        self.power={("governor","policy0"):"userspace",("idle","cpu2"):{"state":"C2","disable":False}}
        self.write_history=[]
        self.fail_on=""

    def available_cpus(self):return {0,1,2,3}
    def find(self,r):return self.gen[r]
    def get_thread(self, i):
        if self.gen[i.role]!=i:raise RuntimeError("unowned generation")
        return self.values[i.role]
    def set_thread(self, i, v):
        self.get_thread(i)
        self.write_history.append((i,v))
        if i.role==self.fail_on:raise OSError("permission denied")
        self.values[i.role]=v
    def get_setting(self, key):return self.power[key]
    def validate_setting(self, key, v):
        if key[0]=="idle" and self.power[key]["state"]!=v["state"]:raise RuntimeError("idle state label changed")
    def set_setting(self,key,v):
        self.write_history.append((key,v))
        self.power[key]=v
    def is_own_partial(self,*a):return False


class Score(unittest.TestCase):
    def test_exact_one_percent(self):
        self.assertTrue(score(data(v1=9900),M)["qualified"])
    def test_less_than_one_rejected(self):
        self.assertFalse(score(data(v1=9901),M)["qualified"])
    def test_uncertainty_can_hide_point_gain(self):
        self.assertFalse(score(data(v1=9850,unc=45),M)["qualified"])
    def test_drift_between_controls(self):
        self.assertFalse(score(data(v2=9880),M)["qualified"])
    def test_lost_trace(self):
        x=data();x[1]["arms"][1]["trace_loss"]=1
        self.assertFalse(score(x,M)["qualified"])
    def test_xrun(self):
        x=data();x[0]["arms"][1]["xruns"]=1
        self.assertFalse(score(x,M)["qualified"])
    def test_unmeasured_payload_is_not_payload_pass(self):
        x=data();x[0]["arms"][1]["payload_identity"]=False
        self.assertFalse(score(x,M)["qualified"])
    def test_one_run_descriptive_not_promoted(self):
        self.assertFalse(score(data()[:1],M)["qualified"])
    def test_unmatched_windows(self):
        x=data();x[0]["arms"][1]["comparison_contract"]="another t630 audio path"
        self.assertFalse(score(x,M)["qualified"])
    def test_same_treatment_as_baseline_is_not_an_improvement(self):
        x=data(v1=9500)
        x[0]["effective_treatment_differs_from_controls"]=False
        self.assertFalse(score(x,M)["qualified"])
    def test_compound_or_unverified_treatment_is_not_promoted(self):
        x=data(v1=9500)
        del x[0]["single_factor_readback_verified"]
        self.assertFalse(score(x,M)["qualified"])


class Policy(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.j=Path(self.t.name)/"journal.json"
        self.s=Fixture()
        self.p=experimental_t2()
    def tearDown(self):
        self.t.cleanup()
    def state(self):
        return json.loads(self.j.read_bytes())
    def test_t2_only_four_roles(self):
        self.assertEqual(len(mutation_plan(self.p,self.s)),4)
        self.assertEqual({x[1].role for x in mutation_plan(self.p,self.s)},set(self.p["factors"]["t2_affinity"]))
    def test_already_applied_profile_has_no_writes(self):
        for r in self.p["factors"]["t2_affinity"]:
            self.s.values[r]=State((2,3),os.SCHED_FIFO,10,0)
        self.assertEqual(mutation_plan(self.p,self.s),[])
        transact(self.p,self.s,self.j,lambda:None)
        self.assertEqual(self.s.write_history,[])
    def test_exact_return(self):
        def while_effective():self.assertEqual(self.s.values["processing"].affinity,(2,3))
        transact(self.p,self.s,self.j,while_effective)
        self.assertTrue(all(x==self.s.initial for x in self.s.values.values()))
        self.assertEqual(self.state()["phase"],"RESTORED")
    def test_abort(self):
        def stop():raise InterruptedError("test")
        with self.assertRaises(InterruptedError):transact(self.p,self.s,self.j,stop)
        self.assertEqual(self.state()["restoration"],["VERIFIED"]*4)
        self.assertFalse(self.state()["measurement_ok"])
    def test_mid_application_failure_restores_earlier_role(self):
        self.s.fail_on="processing"
        with self.assertRaises(OSError):transact(self.p,self.s,self.j,lambda:None)
        self.assertTrue(all(x==self.s.initial for x in self.s.values.values()))
    def test_dont_write_reused_tid(self):
        def restart():
            old=self.s.gen["feeder"]
            self.s.gen["feeder"]=Identity(old.boot,old.tid,old.tgid,old.birth+1,old.role)
        with self.assertRaises(RuntimeError):transact(self.p,self.s,self.j,restart)
        self.assertEqual(sum(r.role=="feeder" for r,_ in self.s.write_history),1)
        self.assertEqual(self.state()["phase"],"ROLLBACK_UNCONFIRMED")
    def test_disagreeing_external_setting_not_overwritten(self):
        def something():self.s.values["feeder"]=State((0,),os.SCHED_OTHER,0,0)
        with self.assertRaises(RuntimeError):transact(self.p,self.s,self.j,something)
        self.assertEqual(self.s.values["feeder"].affinity,(0,))
    def test_combined_power_and_audio_are_reversible(self):
        self.p["factors"]|={"governor":{"policy0":"performance"},"idle":{"cpu2":{"state":"C2","disable":True}}}
        saved=copy.deepcopy(self.s.power)
        transact(self.p,self.s,self.j,lambda:self.assertEqual(self.s.power["governor","policy0"],"performance"))
        self.assertEqual(self.s.power,saved)
    def test_reject_frequency_policy_without_full_preconditions(self):
        self.p["factors"]|={"idle":{"cpu2":{"state":"C2","disable":True}}}
        self.s.power["idle","cpu2"]["state"]="C1"
        with self.assertRaises(RuntimeError):transact(self.p,self.s,self.j,lambda:None)
        self.assertEqual(self.s.write_history,[])
    def test_reject_protected_irq_as_actor(self):
        self.p["factors"]["priority"]={"irq/27":{"policy":"FIFO","priority":20,"reset_on_fork":False}}
        with self.assertRaises(RuntimeError):validate_profile(self.p)


if __name__=="__main__":unittest.main()
