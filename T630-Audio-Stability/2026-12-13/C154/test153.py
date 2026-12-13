import importlib.util
import tempfile
import unittest
from pathlib import Path

here = Path(__file__).parent
spec = importlib.util.spec_from_file_location("policy", here/"daphile-usb3-dac-policy.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)

class Usb3(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.put("sys/class/dmi/id/product_name", policy.BOARD)
        self.ctrl = self.root/"sys/devices/pci0000:00"/policy.PCI
        self.ctrl.mkdir(parents=True)
        for key, value in policy.PCI_IDS.items():
            (self.ctrl/key).write_text(value)
        driver = self.root/"xhci_hcd"
        driver.mkdir()
        (self.ctrl/"driver").symlink_to(driver)
        self.hs = self.hub(self.ctrl, "usb7", "480", 4)
        self.ss = self.hub(self.ctrl, "usb2", "5000", 4)
        self.eh = self.hub(self.ctrl.parent, "usb3", "480", 2)
        self.dev = self.hs/"7-1"
        self.dev.mkdir()
        for key, value in policy.DAC.items():
            (self.dev/key).write_text(value)
        (policy.ports(self.hs)[1]/"device").symlink_to(self.dev)
        self.put(policy.PCM,"closed")
        self.sp = policy.ports(self.ss)
        self.hp=policy.ports(self.hs)
        for i in (2,3):
            (self.hp[i]/"peer").symlink_to(self.sp[i])
            (self.sp[i]/"peer").symlink_to(self.hp[i])

    def put(self, rel, content):
        p = self.root/rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)

    def hub(self, parent, name, speed, count):
        h = parent/name
        h.mkdir()
        (h/"speed").write_text(speed)
        (h/"interface_authorized_default").write_text("1")
        for i in range(1, count+1):
            port = policy.interface(h)/(name+f"-port{i}")
            port.mkdir(parents=True)
            (port/"disable").write_text("0")
        p = self.root/"sys/bus/usb/devices"/name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.symlink_to(h)
        return h

    def flags(self):
        return [policy.flag(p) for p in self.sp.values()]

    def test_exact_ports_alternate_bus_numbering_idempotent(self):
        r = policy.apply(self.root)
        self.assertEqual(r["changed"], [2,3,4])
        self.assertEqual(r["usb3"],{1:"0",2:"1",3:"1",4:"1"})
        self.assertEqual(r["usb2"],policy.usb2_snapshot(self.root))
        self.assertEqual({k for k,v in r["usb2"].items() if v=="1"},{"usb7-port2","usb7-port3"})
        self.assertEqual(r["changed_hs"],[2,3])
        self.assertEqual(policy.apply(self.root)["changed_hs"],[])
        self.assertEqual((r["usb3_root"],r["usb2_root"]),("usb2","usb7"))
        self.assertEqual(policy.apply(self.root)["changed"],[])

    def test_other_board_does_nothing(self):
        self.put("sys/class/dmi/id/product_name","QEMU")
        with self.assertRaisesRegex(policy.Skip,"not-target"):
            policy.apply(self.root)
        self.assertEqual(set(self.flags()),{"0"})

    def test_wrong_controller(self):
        (self.ctrl/"subsystem_device").write_text("0x9876")
        with self.assertRaisesRegex(policy.Skip,"different-controller"):
            policy.apply(self.root)

    def test_other_dac(self):
        (self.dev/"serial").write_text("other")
        with self.assertRaisesRegex(policy.Skip,"different-device"):
            policy.apply(self.root)
        self.assertEqual(set(self.flags()),{"0"})

    def test_missing_dac(self):
        (policy.ports(self.hs)[1]/"device").unlink()
        with self.assertRaisesRegex(policy.Pending,"dac-not-ready"):
            policy.apply(self.root)

    def test_other_ss_device(self):
        (self.ss/"2-3:1.0").mkdir()
        with self.assertRaisesRegex(policy.Pending,"device-changing"):
            policy.apply(self.root)
        self.assertEqual(set(self.flags()),{"0"})

    def test_existing_usb2_disabled(self):
        policy.write(policy.ports(self.eh)[1],"1")
        with self.assertRaisesRegex(policy.Skip,"usb2-not-all-enabled"):
            policy.apply(self.root)
        self.assertEqual(policy.flag(policy.ports(self.eh)[1]),"1")
        self.assertEqual(set(self.flags()),{"0"})

    def test_protected_usb3_disabled(self):
        policy.write(self.sp[1],"1")
        with self.assertRaisesRegex(policy.Skip,"protected-usb3-port-disabled"):
            policy.apply(self.root)

    def test_preexisting_disabled_lane_preserved_on_failure(self):
        policy.write(self.sp[2],"1")
        def broken(port,val):
            if port == self.sp[4] and val == "1":
                policy.write(port,val)
                raise OSError("test fixture")
            policy.write(port,val)
        with self.assertRaisesRegex(RuntimeError,"rolled-back"):
            policy.apply(self.root,broken)
        self.assertEqual({i:policy.flag(p) for i,p in self.sp.items()},{1:"0",2:"1",3:"0",4:"0"})

        self.assertEqual(set(policy.usb2_snapshot(self.root).values()),{"0"})

    def test_no_peer(self):
        (self.hp[3]/"peer").unlink()
        with self.assertRaises(policy.Pending):policy.apply(self.root)
        self.assertEqual(set(self.flags()),{"0"})

    def test_mounted(self):
        dev=self.hs/"7-2"
        disk=dev/"7-2:1.0"/"block"/"sdx"
        disk.mkdir(parents=True)
        (dev/"7-2:1.0"/"bInterfaceClass").write_text("08")
        (disk/"dev").write_text("8:64")
        b=self.root/"sys/class/block"
        b.mkdir(parents=True)
        (b/"sdx").symlink_to(disk)
        self.put("proc/self/mountinfo","12 1 8:64 / /media/test rw")
        with self.assertRaisesRegex(policy.Skip,"mounted"):policy.apply(self.root)
        self.assertEqual(set(policy.usb2_snapshot(self.root).values()),{"0"})

    def test_helper(self):
        import json
        spec=importlib.util.spec_from_file_location('helper',here/'daphile-helper.py')
        h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
        r=policy.apply(self.root)
        r.update(version=2,boot="test",invocation="boot")
        path=self.root/'status'
        path.write_text(json.dumps(r))
        self.assertTrue(h.validate_receipt("usb",path,None,"test"))
        r['usb2']['usb7-port2']='0'
        path.write_text(json.dumps(r))
        self.assertFalse(h.validate_receipt("usb",path,None,"test"))

    def test_disable_marker(self):
        self.put(policy.MARKER,"")
        with self.assertRaisesRegex(policy.Skip,"disabled-by-administrator"):
            policy.apply(self.root)

    def test_active_pcm(self):
        self.put(policy.PCM,"format: S32_LE")
        with self.assertRaisesRegex(policy.Pending,"dac-pcm-busy"):
            policy.apply(self.root)

if __name__ == "__main__":
    unittest.main()
