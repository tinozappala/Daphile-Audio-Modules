"""C152, derived only from the verified clean C142 SquashFS and three reviewed changes."""
from pathlib import Path as P
import hashlib, json, os, subprocess as sp, shutil, sys, stat
base=P('../c142')
def sha(p):
 with P(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(P(p).read_bytes())
def put(p,d):
 with P(p).open('xb') as f:f.write(d)
def dump(p,v):put(p,(json.dumps(v,indent=2,sort_keys=True)+'\n').encode())
old='fw2612121910'
new='fw2612130634'
assert __debug__ and shutil.disk_usage('/mnt/c').free>26*1024**3
pins={'factory142.py':'7cb2fded01d01aee1007764406e43a4768f3ad61767897683be869465a91a9d6','compose142.py':'6d756bc8ffa36cb1909019ebe0b8402112df31ac3b23f15016834e1921b6a00e','boot142.py':'12c83bfeb7ed43a0b0a34be01f0c419c39062e104f824ceac9876d3d5d7a345b','root142.sq':'122a276bd3f3bbe7eaec0e5af7ee432d326a94d1bd2e36438c799e7d8f794735'}
assert all(sha(base/f)==h for f,h in pins.items())
src=load(base/'C142/build.json')
assert src['rootfs_sha256']==pins['root142.sq'] and src['iso_sha256']=='6ae451c72c50a54ed54278ef251a79e72ad24a20ae4204a41297baa9d8d5a899'
assert sha('C146.patch')=='6770f84cac1296c0225d74829e6e676a3fd966d60de2942c5b41e11819fe43a8'
assert sha('native-idle.conf')=='8c6cfbdcbe0dc0609758926d6023002b516a62743a7927b5a6f0a110584bf4e3'
for name in ['factory','compose','boot']:
 s=(base/(name+'142.py')).read_text().replace('from factory142','from factory152').replace(old,new).replace('26.12-b121910','26.12-b130634')
 put(name+'152.py',s.encode())
import factory152 as f,compose152
assert f.VER==new
r=P('control')
def unpack(target,fs):
 assert not target.exists()
 sp.run(['unsquashfs','-no-progress','-processors','3','-d',target,fs],check=True)
unpack(r,base/'root142.sq')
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
core=load(base/'inputs142.json')['files']
assert all(sha(r/p)==v for p,v in core.items())
assert sha(r/lms)=='b872b24ec4e0fd8cf69f8a607c6ac60a6a09a88048ce31798b26970fa0dde267'
assert sha(r/spacd)=='dbd718ab379e7e2a917537284c64c933b71ddade93c40f38c73b333cf39dc68d'
def change(name,a,b):
 p=r/name
 assert p.is_file() and not p.is_symlink() and p.stat().st_nlink==1
 data=p.read_bytes()
 assert a.encode() in data
 p.write_bytes(data.replace(a.encode(),b.encode()))
 if name.endswith('.py'):compile(p.read_bytes(),name,'exec')
for name in ('version',policy,boot,idle):change(name,old,new)
change(boot,before[policy][-1],sha(r/policy))
change(spacd,'--retry 10 ','--retry TERM/10/TERM/4 ')
put(r/conf,P('native-idle.conf').read_bytes());(r/conf).chmod(0o644)
for path in [spacd,conf]:sp.run(['/bin/sh','-n',r/path],check=True)
sp.run(['patch','--batch','--fuzz=0','-p1','-d',r/'opt/mediaserver'],stdin=P('C146.patch').open('rb'),check=True)
assert sha(r/lms)=='c133b44fbe4aea17bfa7bfcf1f5980bdcc487313277a908a6f5232485cd96aed'
assert sha(r/spacd)=='ad18fb87c50f8150755cdc9ba67496d526f16e3062e1529bfb7d5bc3b47826cb'
meta=(r/release).read_text().replace(old,new)
for path in (policy,boot,idle):
 assert before[path][-1] in meta
 meta=meta.replace(before[path][-1],sha(r/path))
m=json.loads(meta)
assert m['firmware']==new and not m['private_data_included']
m['c152']={'parent_iso_sha256':src['iso_sha256'],'verified_changes':{k:sha(r/k) for k in (lms,spacd,conf)},'dop_delay_ms_existing_rme_profile':100,'user_settings_in_image':False}
(r/release).write_bytes(f.jsonb(m))
after=manifest(r)
delta=sorted(k for k in set(before)|set(after) if before.get(k)!=after.get(k))
print('changed',delta)
assert set(delta)=={'version',policy,boot,idle,release,conf,lms,spacd}
assert not any(k for k in after if P(k).name.startswith(('authorized_keys','ssh_host_','id_ed25519','id_rsa','volume.conf')) or k.endswith(('.orig','.rej')) and k not in before)
assert all(old.encode() not in (r/k).read_bytes() for k in delta)
root=P('root152.sq')
sp.run(['mksquashfs',r,root,'-noappend','-comp','zstd','-Xcompression-level','6','-b','131072','-processors','3','-no-progress'],check=True)
compose152.compose('A','C152',root)
a=P('C152');build=load(a/'build.json')
for k in ('kernel','kernel_sha256','initrd_sha256'):assert build[k]==src[k]
assert build['hybrid'] and build['efi_readback'] and build['verified']
u=a/'rootcheck';unpack(u,a/'readback/boot'/new/'rootfs')
retrieved=manifest(u)
assert after==retrieved
assert all(sha(u/k)==v for k,v in core.items() if k not in delta)
ns={'__name__':'verification'};exec((u/boot).read_text(),ns)
assert ns['SCRIPT_SHA']==sha(u/policy)
assert (u/'etc/runlevels/default/daphile-rme-native-idle').resolve()==(u/'etc/init.d/daphile-rme-native-idle').resolve()
assert os.readlink(u/'etc/runlevels/default/spacd')=='/'+spacd and (u/spacd).is_file()
record=dict(inputs=pins,parent=src['iso_sha256'],version=new,iso=build['iso'],size=build['size'],sha256=build['iso_sha256'],kernel=build['kernel'],kernel_unchanged=True,initrd_unchanged=True,verified_entries=len(after),delta={k:[before.get(k),after[k]] for k in delta})
dump('verified152.json',record)
print('VERIFIED',record['iso'],record['size'],record['sha256'])
