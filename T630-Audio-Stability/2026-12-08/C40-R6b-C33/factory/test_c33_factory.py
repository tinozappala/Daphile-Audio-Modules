import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import c33_factory_boot_fixed as b


class Response:
    status=200
    def __init__(self,result):self.result=result
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def read(self,n):return json.dumps({"id":1,"result":self.result}).encode()


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base=Path(self.tmp.name)
        proc=base/"proc"
        proc.mkdir()
        t=proc/"5155"
        t.mkdir()
        (t/"status").write_text("Name:\tsqueezelite\nTgid:\t5155\n")
        (t/"stat").write_text("5155 (squeezelite) S "+"0 "*18+"12345\n")
        (t/"exe").symlink_to("/usr/bin/squeezelite")
        (t/"cmdline").write_bytes(b"\0".join([b"/usr/bin/squeezelite",b"-m",b"5a",b"31",b"3f",b"46",b"1b",b"4f",b"-s",b"127.0.0.1",b"-o",b"hw:3,0",b""]))
        status=base/"status"
        status.write_text("state: RUNNING\nowner_pid   : 5155\nxrun_counter: 0\n")
        self.base=base
        self.proc=proc
        self.status=status
        self.player={"mode":"stop","playlist_timestamp":41,"playlist_tracks":0,"power":1}
        for name,value in (("PROC",proc),("RME_STATUS",status)):
            p=patch.object(b,name,value);p.start();self.addCleanup(p.stop)
        for name,value in (("supported",True),("module_ready",True)):
            p=patch.object(b,name,return_value=value);p.start();self.addCleanup(p.stop)
        p=patch.object(b.time,"sleep");p.start();self.addCleanup(p.stop)
        p=patch.object(b.urllib.request,"urlopen",side_effect=lambda *a,**kw:Response(self.player))
        p.start();self.addCleanup(p.stop)
        self.impl={"rme_irq":lambda:"27","rd":lambda v:"open","PCM":"hw_params"}

    def test_native_stopped_squeezelite(self):
        self.assertTrue(b.can_start(self.impl))

    def test_closed_pcm_retained(self):
        self.assertTrue(b.can_start(self.impl|{"rd":lambda _:"closed"}))

    def test_play_rejected(self):
        self.player["mode"]="play"
        self.assertFalse(b.can_start(self.impl))

    def test_pause_rejected(self):
        self.player["mode"]="pause"
        self.assertFalse(b.can_start(self.impl))

    def test_group_rejected(self):
        self.player["sync_master"]="another"
        self.assertFalse(b.can_start(self.impl))

    def test_foreign_pcm_owner_rejected(self):
        x=self.proc/"5155"/"exe";x.unlink();x.symlink_to("/usr/bin/other")
        self.assertFalse(b.can_start(self.impl))

    def test_missing_player_id_rejected(self):
        p=self.proc/"5155"/"cmdline"
        p.write_bytes(b"/usr/bin/squeezelite\0-s\0127.0.0.1\0")
        self.assertFalse(b.can_start(self.impl))

    def test_foreign_lms_server_rejected(self):
        p=self.proc/"5155"/"cmdline"
        p.write_bytes(b"\0".join([b"squeezelite",b"-m",b"5a:31:3f:46:1b:4f",b"-s",b"192.0.2.1"]))
        self.assertFalse(b.can_start(self.impl))

    def test_mutated_process_generation_rejected(self):
        original=b._stopped_player
        def change(mac):
            x=original(mac)
            (self.proc/"5155"/"stat").write_text("5155 (squeezelite) S "+"0 "*18+"98765\n")
            return x
        with patch.object(b,"_stopped_player",side_effect=change):
            self.assertFalse(b.can_start(self.impl))

    def test_queue_changed_between_reads_rejected(self):
        first=self.player.copy();second=first|{"playlist_timestamp":42}
        with patch.object(b,"_stopped_player",side_effect=[("stop",41,0,None,None,1),("stop",42,0,None,None,1)]):
            self.assertFalse(b.can_start(self.impl))

    def test_missing_lms_rejected(self):
        with patch.object(b.urllib.request,"urlopen",side_effect=OSError("offline")):
            self.assertFalse(b.can_start(self.impl))

    def test_missing_pcm_owner_rejected(self):
        self.status.write_text("state: RUNNING\n")
        self.assertFalse(b.can_start(self.impl))

    def test_mismatched_target_controller_rejected(self):
        def wrong():raise RuntimeError("wrong controller")
        self.assertFalse(b.can_start(self.impl|{"rme_irq":wrong}))

    def test_lms_not_local_rejected(self):
        p=self.proc/"5155"/"cmdline"
        p.write_bytes(b"\0".join([b"squeezelite",b"-m",b"5a:31:3f:46:1b:4f",b"-s",b"other-host"]))
        self.assertFalse(b.can_start(self.impl))

    def test_exact_mac_passes_request(self):
        seen=[]
        def answer(req,**kw):
            seen.append(json.loads(req.data)["params"][0])
            return Response(self.player)
        with patch.object(b.urllib.request,"urlopen",side_effect=answer):
            self.assertTrue(b.can_start(self.impl))
        self.assertEqual(seen,["5a:31:3f:46:1b:4f"]*2)

    def test_rme_only_when_supported_and_broker_ready(self):
        with patch.object(b,"module_ready",return_value=False):
            self.assertFalse(b.can_start(self.impl))


if __name__=="__main__":
    unittest.main()
