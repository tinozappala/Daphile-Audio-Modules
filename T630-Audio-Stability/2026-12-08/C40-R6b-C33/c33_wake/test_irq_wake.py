"""Exercise C33 delayed migration without touching a real IRQ or USB device."""
import importlib.util,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

here=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('candidate_c33',here/'c33_policy.py')
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)

class IRQMigration(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name);(self.root/'irq'/'27').mkdir(parents=True)
  (self.root/'irq'/'27'/'smp_affinity_list').write_text('0-3\n')
  for key,val in (('PROC',self.root),('rme_irq',lambda:'27'),('rd',lambda x:'closed'),
                  ('irq_current',lambda x:('1','1'))):
   p=patch.object(c,key,val);p.start();self.addCleanup(p.stop)
  p=patch.object(c.time,'sleep',lambda _:None);p.start();self.addCleanup(p.stop)
 def test_already_effective_does_not_read_usb(self):
  with patch.object(c,'read_idle_rme_descriptors') as wake:
   c.irq_set('27','1','1');wake.assert_not_called()
  self.assertEqual((self.root/'irq'/'27'/'smp_affinity_list').read_text(),'1\n')
 def test_deferred_idle_migration_uses_one_read(self):
  values=iter([('1','2'),('1','2'),('1','2'),('1','1')])
  with patch.object(c,'irq_current',side_effect=lambda _:next(values)),patch.object(c,'read_idle_rme_descriptors') as wake:
   c.irq_set('27','1','1');wake.assert_called_once_with('27')
 def test_active_pcm_never_triggers_descriptor_read(self):
  values=iter([('1','2'),('1','2'),('1','2'),('1','1')])
  with patch.object(c,'irq_current',side_effect=lambda _:next(values)),patch.object(c,'rd',return_value='RUNNING'),patch.object(c,'read_idle_rme_descriptors') as wake:
   c.irq_set('27','1','1');wake.assert_not_called()
 def test_unconfirmed_migration_fails_closed(self):
  with patch.object(c,'irq_current',return_value=('1','2')),patch.object(c,'read_idle_rme_descriptors') as wake:
   with self.assertRaises(RuntimeError):c.irq_set('27','1','1')
   wake.assert_called_once_with('27')
 def test_changed_irq_is_rejected_before_write(self):
  with patch.object(c,'rme_irq',return_value='28'):
   with self.assertRaises(RuntimeError):c.irq_set('27','1','1')
  self.assertEqual((self.root/'irq'/'27'/'smp_affinity_list').read_text(),'0-3\n')
 def test_failed_usb_read_does_not_claim_success(self):
  with patch.object(c,'irq_current',return_value=('1','2')),patch.object(c,'read_idle_rme_descriptors',side_effect=RuntimeError('usb')):
   with self.assertRaises(RuntimeError):c.irq_set('27','1','1')

if __name__=='__main__':unittest.main(verbosity=2)
