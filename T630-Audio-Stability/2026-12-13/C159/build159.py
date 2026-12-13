"""C159 from verified C154, RME 0.5.30."""
from pathlib import Path as P
import hashlib, json, os, subprocess as sp, shutil, sys, stat
base=P('../c154')
def sha(p):
 with P(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(P(p).read_bytes())
def put(p,d):
 with P(p).open('xb') as f:f.write(d)
def dump(p,v):put(p,(json.dumps(v,indent=2,sort_keys=True)+'\n').encode())
old='fw2612130725'
new='fw2612130812'
assert __debug__ and shutil.disk_usage('/mnt/c').free>20*1024**3
pins={'factory154.py':'e4bba9774fc45fcef0122fe9ab826733222ccb4efd2ac0c5256a921bc486a61b','compose154.py':'965fc1ef3ffbd1e28fd55ec0ddc220fcae205ed9b306f00872059f09ff87237f','boot154.py':'b58241d0f7cb7fc0e7dc6da7d062393e972e9335a342e285815db11c0c2ff7b1','root154.sq':'84c1ce33e2d673a8573f73bf580ff87f9e5dfa582544e574a6c110f21deede6d'}
assert all(sha(base/f)==h for f,h in pins.items())
src=load(base/'C154/build.json')
assert src['rootfs_sha256']==pins['root154.sq'] and src['iso_sha256']=='64fb1b2454a30951bf6000c8bd5ea90a1707a24f5adde2d68df64e3dc176df32'
assert sha(base/'C154'/src['iso'])==src['iso_sha256']
for name in ['factory','compose','boot']:
 s=(base/(name+'154.py')).read_text().replace('from factory154','from factory159').replace(old,new).replace('26.12-b130725','26.12-b130812')
 if name=='boot':
  s=s.replace('0.5.28','0.5.30').replace("result['pages']=tests", """result['pages']=tests
      js=fetch(web,'/cgi-bin/RMEPlugin/studio.js')
      result['rme_js_sha256']=hashlib.sha256(js.encode()).hexdigest()
      result['rme_js_size']=len(js.encode())""")
 put(name+'159.py',s.encode())
import factory159 as f,compose159
assert f.VER==new
r=P('control')
def unpack(target,fs):
 assert not target.exists()
 sp.run(['unsquashfs','-no-progress','-processors','3','-d',target,fs],check=True)
unpack(r,base/'root154.sq')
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
assert all(sha(r/k)==h for k,h in expected.items())
import zipfile
plug='DaphileRME'
folder=fac+'plugins/'+plug+'/'
host=fac+'audio-host/'
ap=host+'approvals.json'
reg=load(r/ap)
prior,=[x for x in reg[plug] if x['version']=='0.5.28']
assert prior['sha256']=='429b4578e159806006dd828b0717fdf9ea335aba248ca910215e078118b12b9b'
assert all(sha(r/(folder+k))==h for k,h in prior['files'].items())
pkg=P('DaphileRME-0.5.30.zip')
assert sha(pkg)=='2aa68d5d27826931cfd261f65ba0b3de37daef2876fc3493da49fc8c287279ac'
assert not any(x['version']=='0.5.30' for x in reg[plug])
arc=host+'bundles/'+pkg.name
put(r/arc,pkg.read_bytes())
os.chmod(r/arc,0o644)
js='backend/rme/ui/studio.js'
with zipfile.ZipFile(pkg) as z:
 assert z.testzip() is None and len(z.namelist())==32 and set(z.namelist())=={plug+'/'+k for k in prior['files']}
 files={k:hashlib.sha256(z.read(plug+'/'+k)).hexdigest() for k in prior['files']}
 assert {k for k in files if files[k]!=prior['files'][k]}=={js,'install.xml'}
 assert files[js]=='848cac6b9bd745d7c3cb8ca3527f2579e59da63d94ebe14e5c92828e4500b237'
 for k in (js,'install.xml'):
  p=r/(folder+k)
  assert not p.is_symlink() and p.stat().st_nlink==1
  p.write_bytes(z.read(plug+'/'+k))
entry=dict(prior,archive=pkg.name,version='0.5.30',sha256=sha(pkg),sha1=f.sha(pkg,'sha1'),files=files)
reg[plug].append(entry)
(r/ap).write_bytes(f.jsonb(reg))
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
assert m['usb3_dac_policy']['worker_sha256']==sha(r/usb) and m['usb3_dac_policy']['helper_sha256']==sha(r/helper)
assert m['rme']=='0.5.28' and m['release_alignment']['rme_sha256']==prior['sha256']
m['rme']='0.5.30'
m['release_alignment']['rme_sha256']=sha(pkg)
m['c159']={'parent_iso_sha256':src['iso_sha256'],'studio_sha256':files[js],'rme_sha256':sha(pkg),'user_settings_in_image':False}
(r/release).write_bytes(f.jsonb(m))
after=manifest(r)
delta=sorted(k for k in set(before)|set(after) if before.get(k)!=after.get(k))
print('changed',delta)
assert set(delta)=={'version',policy,boot,idle,release,arc,ap,folder+js,folder+"install.xml"}
assert not any(k for k in after if P(k).name.startswith(('authorized_keys','ssh_host_','id_ed25519','id_rsa','volume.conf')) or k.endswith(('.orig','.rej')) and k not in before)
assert all(old.encode() not in (r/k).read_bytes() for k in delta)
root=P('root159.sq')
sp.run(['mksquashfs',r,root,'-noappend','-comp','zstd','-Xcompression-level','6','-b','131072','-processors','3','-no-progress'],check=True)
compose159.compose('A','C159',root)
a=P('C159');build=load(a/'build.json')
for k in ('kernel','kernel_sha256','initrd_sha256'):assert build[k]==src[k]
assert build['hybrid'] and build['efi_readback'] and build['verified']
u=a/'rootcheck';unpack(u,a/'readback/boot'/new/'rootfs')
retrieved=manifest(u)
assert after==retrieved
assert sha(a/build['iso'])==build['iso_sha256']
assert (u/'etc/runlevels/default/daphile-usb3-dac').resolve()==(u/'etc/init.d/daphile-usb3-dac').resolve()
assert sha(u/'etc/init.d/daphile-usb3-dac')=='2e1ee156ec3f4595fcd9409c727dbd4302d1d482350585cf1fdcb3b61cab88f9'
assert load(u/release)==m and all(sha(u/k)==h for k,h in expected.items())
assert sha(base/'inputs/test153.py')=='96a7e528ed3592d920d73d49bdd0d43405252a65565f72d35936ab78f3aad4b2'
with __import__('tempfile').TemporaryDirectory() as tmp:
 for k in expected:shutil.copyfile(u/k,P(tmp)/P(k).name)
 shutil.copyfile(base/'inputs/test153.py',P(tmp)/'test153.py')
 sp.run([sys.executable,'-BI','test153.py'],cwd=tmp,check=True)
assert load(u/ap)==reg and sha(u/arc)==sha(pkg)
assert all(sha(u/(folder+k))==h for k,h in files.items())
ns={'__name__':'verification'};exec((u/boot).read_text(),ns)
assert ns['SCRIPT_SHA']==sha(u/policy)
assert (u/'etc/runlevels/default/daphile-rme-native-idle').resolve()==(u/'etc/init.d/daphile-rme-native-idle').resolve()
assert os.readlink(u/'etc/runlevels/default/spacd')=='/'+spacd and (u/spacd).is_file()
record=dict(module=entry["sha256"],studio=files[js],members=len(files),c153_tests=14,inputs=pins,parent=src['iso_sha256'],version=new,iso=build['iso'],size=build['size'],sha256=build['iso_sha256'],kernel=build['kernel'],kernel_unchanged=True,initrd_unchanged=True,verified_entries=len(after),delta={k:[before.get(k),after[k]] for k in delta})
dump('verified159.json',record)
print('VERIFIED',record['iso'],record['size'],record['sha256'])
