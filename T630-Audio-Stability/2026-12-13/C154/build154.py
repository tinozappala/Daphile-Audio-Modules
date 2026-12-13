"""C154. Start from the verified C152 root and the two C153 files in inputs/."""
from pathlib import Path as P
import hashlib, json, os, subprocess as sp, shutil, sys, stat
base=P('../c152')
def sha(p):
 with P(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(P(p).read_bytes())
def put(p,d):
 with P(p).open('xb') as f:f.write(d)
def dump(p,v):put(p,(json.dumps(v,indent=2,sort_keys=True)+'\n').encode())
old='fw2612130634'
new='fw2612130725'
assert __debug__ and shutil.disk_usage('/mnt/c').free>20*1024**3
pins={'factory152.py':'b85e042988ffcdbf54bfa2fdfdadc46e95d281af8b61059b3bd670fb848ada9d','compose152.py':'69fee4cc2cb9ed9ae992cfd7b178e051aa9f56a9f751dd9d526327476a358249','boot152.py':'754628224abb7501e9895cd3b7db1e932f17c5bf322f9153f0ff3dbf428fbe3e','root152.sq':'24bd7b3d1ceca3f83ce5fca03dd2ca69f336c7da9377abf56b6ed1063f25b6a2'}
assert all(sha(base/f)==h for f,h in pins.items())
src=load(base/'C152/build.json')
assert src['rootfs_sha256']==pins['root152.sq'] and src['iso_sha256']=='f7796c8896798fb010952257679960473128dff9fd1779aecc0377a45edebf45'
assert sha(base/'C152'/src['iso'])==src['iso_sha256']
for name in ['factory','compose','boot']:
 s=(base/(name+'152.py')).read_text().replace('from factory152','from factory154').replace(old,new).replace('26.12-b130634','26.12-b130725')
 put(name+'154.py',s.encode())
import factory154 as f,compose154
assert f.VER==new
r=P('control')
def unpack(target,fs):
 assert not target.exists()
 sp.run(['unsquashfs','-no-progress','-processors','3','-d',target,fs],check=True)
unpack(r,base/'root152.sq')
def manifest(root):
 d={}
 for p in root.rglob('*'):
  s=p.lstat()
  val=os.readlink(p) if p.is_symlink() else sha(p) if p.is_file() else str(s.st_rdev)
  d[str(p.relative_to(root))]=[s.st_mode,s.st_uid,s.st_gid,val]
 return d
before=manifest(r)
fac='usr/local/share/daphile-release/'
policy=fac+'hdo/c33-pinned-irq/c33_policy.py'
boot=fac+'hdo/c33-pinned-irq/c33_factory_boot.py'
idle='usr/local/libexec/daphile-rme-native-idle.py'
conf='etc/conf.d/daphile-rme-native-idle'
spacd='etc/init.d/spacd'
lms='opt/mediaserver/Slim/Plugin/FullTextSearch/Plugin.pm'
release=fac+'release.json'
usb='usr/local/libexec/daphile-usb3-dac-policy.py'
helper='usr/local/libexec/daphile-helper.py'
expected={usb:'fe1a9071ef15a7c1d429565311df0aa587da7120b9e17fc72eb69d650f80dc4f',helper:'7debc972ffdcc841b4d2d2b72ed8d14bfad2b28ef79d2a97d54dcb353a93b204'}
assert sha(r/usb)=='6270fbcc132673004380534b5007105a5f23a59803dd1282dc7d1dd119d125d8'
assert sha(r/helper)=='7888339e8530c9ab6a6a8fff2b7becf230100dbea27f1bfcf2bbbf5a9dd0e091'
for k,h in expected.items():
 inp=P('inputs')/P(k).name
 assert sha(inp)==h and (r/k).stat().st_nlink==1 and not (r/k).is_symlink()
 compile(inp.read_bytes(),k,'exec')
 (r/k).write_bytes(inp.read_bytes())
 assert sha(r/k)==h and before[k][:3]==[0o100755,0,0]
def change(name,a,b):
 p=r/name
 assert p.is_file() and not p.is_symlink() and p.stat().st_nlink==1
 data=p.read_bytes()
 assert a.encode() in data
 p.write_bytes(data.replace(a.encode(),b.encode()))
 if name.endswith('.py'):compile(p.read_bytes(),name,'exec')
for name in ('version',policy,boot,idle):change(name,old,new)
change(boot,before[policy][-1],sha(r/policy))
assert sha(r/lms)=='c133b44fbe4aea17bfa7bfcf1f5980bdcc487313277a908a6f5232485cd96aed'
assert sha(r/spacd)=='ad18fb87c50f8150755cdc9ba67496d526f16e3062e1529bfb7d5bc3b47826cb'
meta=(r/release).read_text().replace(old,new)
for path in (policy,boot,idle):
 assert before[path][-1] in meta
 meta=meta.replace(before[path][-1],sha(r/path))
m=json.loads(meta)
assert m['firmware']==new and not m['private_data_included']
assert sha(r/conf)=='8c6cfbdcbe0dc0609758926d6023002b516a62743a7927b5a6f0a110584bf4e3'
assert all(sha(r/k)==h for k,h in m['c152']['verified_changes'].items())
assert m['c142']['factory_sha256']==sha(r/boot) and m['scheduler_c33']['policy_sha256']==sha(r/policy)
assert m['usb3_dac_policy']['worker_sha256']==before[usb][-1]
m['usb3_dac_policy'].update(version=2,usb2_changes=True,high_speed_disable=[2,3],high_speed_keep=[1,4],independent_usb2='unchanged',worker_sha256=sha(r/usb),helper_sha256=sha(r/helper))
m['c154']={'parent_iso_sha256':src['iso_sha256'],'verified_changes':expected,'usb_policy':'C153','user_settings_in_image':False}
(r/release).write_bytes(f.jsonb(m))
after=manifest(r)
delta=sorted(k for k in set(before)|set(after) if before.get(k)!=after.get(k))
print('changed',delta)
assert set(delta)=={'version',policy,boot,idle,release,usb,helper}
assert not any(k for k in after if P(k).name.startswith(('authorized_keys','ssh_host_','id_ed25519','id_rsa','volume.conf')) or k.endswith(('.orig','.rej')) and k not in before)
assert all(old.encode() not in (r/k).read_bytes() for k in delta)
root=P('root154.sq')
sp.run(['mksquashfs',r,root,'-noappend','-comp','zstd','-Xcompression-level','6','-b','131072','-processors','3','-no-progress'],check=True)
compose154.compose('A','C154',root)
a=P('C154');build=load(a/'build.json')
for k in ('kernel','kernel_sha256','initrd_sha256'):assert build[k]==src[k]
assert build['hybrid'] and build['efi_readback'] and build['verified']
u=a/'rootcheck';unpack(u,a/'readback/boot'/new/'rootfs')
retrieved=manifest(u)
assert after==retrieved
assert sha(a/build['iso'])==build['iso_sha256']
assert (u/'etc/runlevels/default/daphile-usb3-dac').resolve()==(u/'etc/init.d/daphile-usb3-dac').resolve()
assert sha(u/'etc/init.d/daphile-usb3-dac')=='2e1ee156ec3f4595fcd9409c727dbd4302d1d482350585cf1fdcb3b61cab88f9'
assert load(u/release)==m and all(sha(u/k)==h for k,h in expected.items())
assert sha('inputs/test153.py')=='96a7e528ed3592d920d73d49bdd0d43405252a65565f72d35936ab78f3aad4b2'
with __import__('tempfile').TemporaryDirectory() as tmp:
 for k in expected:shutil.copyfile(u/k,P(tmp)/P(k).name)
 shutil.copyfile('inputs/test153.py',P(tmp)/'test153.py')
 sp.run([sys.executable,'-BI','test153.py'],cwd=tmp,check=True)
ns={'__name__':'verification'};exec((u/boot).read_text(),ns)
assert ns['SCRIPT_SHA']==sha(u/policy)
assert (u/'etc/runlevels/default/daphile-rme-native-idle').resolve()==(u/'etc/init.d/daphile-rme-native-idle').resolve()
assert os.readlink(u/'etc/runlevels/default/spacd')=='/'+spacd and (u/spacd).is_file()
record=dict(c153_tests=14,inputs=pins,parent=src['iso_sha256'],version=new,iso=build['iso'],size=build['size'],sha256=build['iso_sha256'],kernel=build['kernel'],kernel_unchanged=True,initrd_unchanged=True,verified_entries=len(after),delta={k:[before.get(k),after[k]] for k in delta})
dump('verified154.json',record)
print('VERIFIED',record['iso'],record['size'],record['sha256'])

