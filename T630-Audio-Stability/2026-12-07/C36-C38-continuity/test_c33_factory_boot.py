import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import json
import c33_factory_boot as b


class Gate(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        s=Path(self.temp.name)
        self.paths={k:s/k for k in ("DMI","FW","T2","T2_DISABLE","PERSISTED","BROKER")}
        self.paths["DMI"].write_text("HP t630 Thin Client\n")
        self.paths["FW"].write_text("fw2612050895\n")
        self.paths["T2"].write_bytes(b"fixture")
        self.paths["BROKER"].mkdir()
        (self.paths["BROKER"]/"data").mkdir()
        (self.paths["BROKER"]/"current.json").write_text(json.dumps({"release":b.PIN}))
        (self.paths["BROKER"]/"process.json").write_text(json.dumps({"pid":os.getpid()}))
        (self.paths["BROKER"]/"data/ready.json").write_text('{"module":"DaphileCamillaDSP"}')
        for k,v in (self.paths|{"T2_SHA":b.sha(b"fixture")}).items():
            p=patch.object(b,k,v)
            p.start(); self.addCleanup(p.stop)
        p=patch.object(b.os,"geteuid",return_value=0)
        p.start(); self.addCleanup(p.stop)
        self.impl={"rme_irq":lambda:"27","rd":lambda v:"closed","PCM":"hw_params"}

    def test_target_admitted(self):
        self.assertTrue(b.can_start(self.impl))

    def test_qemu_skipped_before_boot_loop(self):
        self.paths["DMI"].write_text("Standard PC (Q35 + ICH9, 2009)")
        self.assertFalse(b.supported())
        with patch.object(b,"artifact",side_effect=AssertionError):
            self.assertEqual(b.launch(),0)

    def test_existing_owner_skipped(self):
        self.paths["PERSISTED"].mkdir()
        self.assertFalse(b.can_start(self.impl))

    def test_persistent_dangling_owner_skipped(self):
        self.paths["PERSISTED"].symlink_to(self.paths["PERSISTED"].parent/"missing")
        self.assertFalse(b.supported())

    def test_t2_not_active(self):
        self.paths["T2_DISABLE"].touch()
        self.assertFalse(b.can_start(self.impl))

    def test_t2_has_wrong_digest(self):
        self.paths["T2"].write_bytes(b"different")
        self.assertFalse(b.supported())

    def test_broker_cold_or_wrong_release(self):
        p=self.paths["BROKER"]/"current.json"
        p.unlink()
        self.assertFalse(b.can_start(self.impl))
        p.write_text(json.dumps({"release":"0.4.96"}))
        self.assertFalse(b.can_start(self.impl))

    def test_broker_not_live(self):
        (self.paths["BROKER"]/"process.json").write_text(json.dumps({"pid":2147483647}))
        self.assertFalse(b.can_start(self.impl))

    def test_rme_absent_or_on_different_controller(self):
        def wrong():
            raise RuntimeError("expected physical RME/xHCI")
        self.assertFalse(b.can_start(self.impl|{"rme_irq":wrong}))

    def test_no_profiler_mutation_when_pcm_open(self):
        self.assertFalse(b.can_start(self.impl|{"rd":lambda _: "rate: 44100 "}))
