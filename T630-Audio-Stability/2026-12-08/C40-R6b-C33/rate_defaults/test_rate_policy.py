"""Qualification of default/override PCM rate inference; no audio effects."""
import sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
BACKEND=HERE.parent.parent/'C36_source'/'DaphileCamillaDSP'/'backend'
sys.path[:0]=[str(HERE),str(BACKEND)]
if not BACKEND.is_dir():
 for name,attrs in {
  'native_queue':{'current_row':None,'snapshot_rows':None},
  'native_route':{'NATIVE_SHA256':''},
  'player_router':{'selected_card':None,'usb_identity':None},
 }.items():
  module=types.ModuleType(name)
  for key,value in attrs.items():setattr(module,key,value)
  sys.modules[name]=module
import native_player as np

class EffectiveSettings(unittest.TestCase):
 def setUp(self):self.defaults='RESAMPLE=exception\nRATELIMIT=0\nRESAMPLE_QUALITY=veryhigh\n'
 def resolve(self,p='',d=None):return np.effective_pcm_settings(p,lambda:self.defaults if d is None else d)
 def test_existing_explicit_policy_does_not_read_defaults(self):
  def fail():raise AssertionError('must not need defaults')
  self.assertEqual(np.effective_pcm_settings('RESAMPLE=exception\nRATELIMIT=0\n',fail),
                   {'RESAMPLE':'exception','RATELIMIT':'0'})
 def test_native_defaults_used(self):
  self.assertEqual(self.resolve('VOLUME=100\n'),{'RESAMPLE':'exception','RATELIMIT':'0'})
 def test_per_card_override_wins(self):
  self.assertEqual(self.resolve('RESAMPLE=always\n')['RESAMPLE'],'always')
  self.assertEqual(self.resolve('RATELIMIT=48000\n')['RATELIMIT'],'48000')
 def test_comment_does_not_override(self):
  self.assertEqual(self.resolve('# RESAMPLE=always\n')['RESAMPLE'],'exception')
 def test_missing_default_is_unqualified(self):self.assertIsNone(self.resolve('', 'RESAMPLE=exception\n'))
 def test_multiple_overrides_rejected(self):
  self.assertIsNone(self.resolve('RESAMPLE=exception\nRESAMPLE=always\n'))
 def test_multiple_defaults_rejected(self):
  self.assertIsNone(self.resolve('',self.defaults+'RATELIMIT=48000\n'))
 def test_nonliteral_preference_rejected(self):
  for line in ('export RESAMPLE=exception','RESAMPLE="exception"','RESAMPLE=$(true)',
               'RESAMPLE=exception # comment',' RESAMPLE=exception'):
   with self.subTest(line=line):self.assertIsNone(self.resolve(line+'\n'))
 def test_nonliteral_default_rejected(self):
  self.assertIsNone(self.resolve('', 'RESAMPLE=${SETTING}\nRATELIMIT=0\n'))
 def test_unavailable_default_rejected(self):
  def fail():raise FileNotFoundError()
  self.assertIsNone(np.effective_pcm_settings('',fail))

class ExpectedRate(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  root=Path(self.temp.name);self.pref=root/'volume.conf';self.default=root/'defaults.conf';self.info=root/'3.0'
  self.pref.write_text('VOLUME=100\n');self.default.write_text('RESAMPLE=exception\nRATELIMIT=0\n')
  self.info.write_text('PCM_RATES=44100 48000 96000 192000\n')
  self.realpath=Path
  self.player=np.NativePlayer();self.player.guard=lambda target:None
  self.target={'path':str(self.pref),'card':3}
  def path(value):
   if value=='/opt/spac/share/defaults.conf':return self.default
   if value=='/run/spacd/info':return self.info.parent
   return self.realpath(value)
  self.patcher=patch.object(np,'Path',side_effect=path);self.patcher.start();self.addCleanup(self.patcher.stop)
 def rate(self,value):return self.player.expected_pcm_rate(self.target,{'metadata':{'samplerate':value}})
 def test_declared_native_rates(self):
  for rate in (44100,48000,96000,192000):
   with self.subTest(rate=rate):self.assertEqual(self.rate(str(rate)),rate)
 def test_unsupported_rate_is_not_inferred(self):self.assertIsNone(self.rate(88200))
 def test_bad_rate_is_not_inferred(self):
  for rate in (None,True,'NaN','44100.5',-1):
   with self.subTest(rate=rate):self.assertIsNone(self.rate(rate))
 def test_resampling_override_is_rejected(self):
  self.pref.write_text('RESAMPLE=always\n');self.assertIsNone(self.rate(44100))
 def test_rate_limit_override_is_rejected(self):
  self.pref.write_text('RATELIMIT=48000\n');self.assertIsNone(self.rate(44100))
 def test_ambiguous_defaults_are_rejected(self):
  self.default.write_text('RESAMPLE=exception\nRATELIMIT=0\nRATELIMIT=44100\n')
  self.assertIsNone(self.rate(44100))
 def test_missing_defaults_are_rejected(self):self.default.unlink();self.assertIsNone(self.rate(44100))
 def test_explicit_settings_work_when_default_file_is_missing(self):
  self.default.unlink();self.pref.write_text('RESAMPLE=exception\nRATELIMIT=0\n')
  self.assertEqual(self.rate(44100),44100)
 def test_missing_rate_information_is_rejected(self):self.info.unlink();self.assertIsNone(self.rate(44100))
 def test_conflicting_card_assignments_are_rejected(self):
  self.pref.write_text('RESAMPLE=always\nRESAMPLE=exception\nRATELIMIT=0\n')
  self.assertIsNone(self.rate(44100))

if __name__=='__main__':unittest.main(verbosity=2)
