import datetime as dt
import unittest
from hybrid_watchdog import assess

class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.at=dt.datetime(2026,12,2,7,0,tzinfo=dt.timezone.utc)
        self.config={"max_job_seconds":1200,"model":"gpt-6.2-sol","reasoning_effort":"high"}
        self.state={"last_scheduler_check_at":self.at.isoformat(),"jobs":{},"active_job":None}
        self.meta={"slot_utc":self.at.isoformat()}
        self.con={"at":self.at.isoformat(),"status":"READY"}
    def check(self):
        return assess(self.state,self.config,self.meta,self.con,self.at)
    def test_healthy(self):
        r=self.check()
        self.assertEqual(r["status"],"LOCAL_HEALTH_OK")
        self.assertFalse(r["automatic_restart"])
        self.assertFalse(r["model_invoked"])
    def test_stale(self):
        self.state["last_scheduler_check_at"]=(self.at-dt.timedelta(minutes=26)).isoformat()
        self.assertIn("DISPATCH_HEARTBEAT_STALE",self.check()["reasons"])
    def test_unreconciled(self):
        self.state["jobs"]["test"]={"status":"RECONCILIATION_REQUIRED"}
        self.assertIn("OFFLINE_RESULT_RECONCILIATION_REQUIRED",self.check()["reasons"])
    def test_consolidation_error(self):
        self.con["status"]="ERROR"
        self.assertIn("CONSOLIDATION_ERROR",self.check()["reasons"])
    def test_active_job_not_mistaken_for_stale_poll(self):
        self.state["active_job"]="running"
        self.state["jobs"]["running"]={"started_at":self.at.isoformat()}
        self.state["last_scheduler_check_at"]=(self.at-dt.timedelta(hours=1)).isoformat()
        self.assertEqual(self.check()["status"],"LOCAL_HEALTH_OK")
