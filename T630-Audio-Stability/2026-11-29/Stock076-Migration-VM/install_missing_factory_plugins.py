"""Candidate additive factory plugin initialization for existing LMS DATA.
Laboratory module; call before native host bootstrap, when LMS is stopped.
Never overwrite an existing plugin or explicit preference."""
from pathlib import Path
import hashlib,io,json,os,re,stat,shutil,tempfile,zipfile
import xml.etree.ElementTree as ET
import yaml
IDS=('DaphileCamillaDSP','DaphileRME')
def req(v,m):
 if not v:raise RuntimeError(m)
def sha(b):return hashlib.sha256(b).hexdigest()
class StrictLoader(yaml.SafeLoader):pass
def unique_mapping(loader,node,deep=False):
 pairs=loader.construct_pairs(node,deep=deep);d={}
 for k,v in pairs:
  req(k not in d,'duplicate preference key');d[k]=v
 return d
StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,unique_mapping)
def parse(b):
 x=yaml.load(b,Loader=StrictLoader)
 req(isinstance(x,dict),'preference mapping required');return x
def checked(path,allow_missing=False):
 path=Path(path)
 req(not path.is_symlink() and all(not p.is_symlink() for p in path.parents),'indirect path')
 if not path.exists():req(allow_missing,'missing path')
 return path
def payload(factory,name):
 approvals=json.loads((factory/'audio-host/approvals.json').read_bytes())
 entry=max(approvals[name],key=lambda x:tuple(map(int,x['version'].split('.'))))
 p=checked(factory/'audio-host/bundles'/entry['archive'])
 req(p.is_file() and p.stat().st_size<=32*1024**2,'archive type/size')
 b=p.read_bytes()
 req(sha(b)==entry['sha256'] and hashlib.sha1(b).hexdigest()==entry['sha1'],'approval archive')
 members={}
 with zipfile.ZipFile(io.BytesIO(b)) as z:
  req(len(z.namelist())==len(set(z.namelist())) and set(z.namelist())=={name+'/'+n for n in entry['files']},'archive membership')
  for n,pin in entry['files'].items():
   req(re.fullmatch(r'[A-Za-z0-9_./-]+',n) is not None and not n.startswith('/') and '..' not in n.split('/') and '.' not in n.split('/'),'unsafe member')
   info=z.getinfo(name+'/'+n);typ=stat.S_IFMT(info.external_attr>>16)
   req(typ in (0,stat.S_IFREG) and not info.is_dir() and info.file_size<=16*1024**2,'member type/size')
   data=z.read(info);req(sha(data)==pin,'member hash');members[n]=data
 x=ET.fromstring(members['install.xml']);target=x.find('targetApplication')
 req(x.findtext('version')==entry['version'] and x.findtext('module')=='Plugins::'+name+'::Plugin' and x.findtext('defaultState')=='enabled','plugin XML')
 req(target is not None and (target.findtext('minVersion'),target.findtext('maxVersion'))==('9.0.3','9.0.3'),'LMS compatibility')
 return members
def pref_add(raw,names,kind):
 old=parse(raw);s=raw.decode('utf-8')
 req('\r' not in s and s.endswith('\n'),'unsupported preference layout')
 if kind=='extensions':
  values=old.get('plugin');req(values is None or isinstance(values,dict),'extensions mapping')
  missing=[n for n in names if n not in (values or {})]
  if not missing:return raw
  headers=re.findall(r'(?m)^plugin:(?: \{\})?$',s)
  req(len(headers)==1 and (headers[0]=='plugin:' or not values),'extensions block layout')
  header=headers[0]+'\n'
  s=s.replace(header,'plugin:\n'+''.join('  '+n+': 1\n' for n in missing),1)
  expected=dict(old);expected['plugin']={**(values or {}),**{n:1 for n in missing}}
 else:
  missing=[n for n in names if n not in old]
  if not missing:return raw
  req(s.startswith('---\n') and not re.search(r'(?m)^\.\.\.$',s),'state mapping layout')
  s=s[:4]+''.join(n+': enabled\n' for n in missing)+s[4:]
  expected={**old,**{n:'enabled' for n in missing}}
 new=s.encode();req(parse(new)==expected,'preference semantic drift')
 return new
def syncdir(p):
 fd=os.open(p,os.O_DIRECTORY);os.fsync(fd);os.close(fd)
def install_missing(factory,media,uid,gid):
 factory=Path(factory);media=Path(media)
 plugins=checked(media/'cache/InstalledPlugins/Plugins');prefs=checked(media/'prefs/plugin')
 req(plugins.is_dir() and prefs.is_dir(),'existing LMS directories')
 paths={name:checked(plugins/name,True) for name in IDS}
 for name,path in paths.items():
  if path.exists():req(path.is_dir() and (path/'install.xml').is_file() and not (path/'install.xml').is_symlink(),'existing plugin incomplete: '+name)
 missing=[n for n,p in paths.items() if not p.exists()]
 if not missing:return {'installed':[],'prefs_changed':[]}
 # All archive and preference checks before writes.
 data={n:payload(factory,n) for n in missing}
 changes={}
 for name,kind,default in (('extensions.prefs','extensions',b'plugin:\n'),('state.prefs','state',b'---\n{}\n')):
  p=checked(prefs/name,True)
  req(not p.exists() or p.is_file(),'preference file')
  old=p.read_bytes() if p.exists() else None
  if old is None:
   raw=(b'plugin:\n' if kind=='extensions' else b'---\n'+''.join(n+': enabled\n' for n in missing).encode())
   new=pref_add(raw,missing,kind) if kind=='extensions' else raw
   mode=0o644;owner=(uid,gid)
  else:
   st=p.stat();mode=stat.S_IMODE(st.st_mode);owner=(st.st_uid,st.st_gid);new=pref_add(old,missing,kind)
  if new!=old:changes[p]=(old,new,mode,owner)
 stage=Path(tempfile.mkdtemp(prefix='.native-plugin-init-',dir=plugins.parent))
 staged={};installed=[];applied=[]
 def atomic(p,b,mode,owner,expect):
  req((p.read_bytes() if p.exists() else None)==expect and not p.is_symlink(),'changed preference preimage')
  fd,t=tempfile.mkstemp(prefix='.'+p.name+'.native-',dir=p.parent)
  try:
   with os.fdopen(fd,'wb') as f:f.write(b);os.fchmod(f.fileno(),mode);os.fchown(f.fileno(),*owner);f.flush();os.fsync(f.fileno())
   req((p.read_bytes() if p.exists() else None)==expect and not p.is_symlink(),'changed preference preimage')
   os.replace(t,p);syncdir(p.parent)
  finally:
   if os.path.exists(t):os.unlink(t)
 try:
  for name,files in data.items():
   d=stage/name;d.mkdir()
   for n,b in files.items():
    p=d/n;p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
    os.chmod(p,0o644);os.chown(p,uid,gid);req(p.read_bytes()==b,'stage readback')
   for p in [d]+[x for x in d.rglob('*') if x.is_dir()]:os.chmod(p,0o755);os.chown(p,uid,gid)
   staged[name]=d
  req(all(not paths[n].exists() and not paths[n].is_symlink() for n in missing),'plugin changed during stage')
  for name,d in staged.items():
   os.rename(d,paths[name]);installed.append(name);syncdir(plugins)
  for p,(old,new,mode,owner) in changes.items():atomic(p,new,mode,owner,old);applied.append(p)
  req(all((paths[n]/f).read_bytes()==b for n in missing for f,b in data[n].items()),'plugin readback')
  req(all(p.read_bytes()==v[1] for p,v in changes.items()),'preferences readback')
 except BaseException:
  for p in reversed(applied):
   old,new,mode,owner=changes[p]
   if p.read_bytes()!=new:raise RuntimeError('external preference change; no automatic rollback')
   if old is None:p.unlink();syncdir(p.parent)
   else:atomic(p,old,mode,owner,new)
  for n in reversed(installed):
   req(all((paths[n]/f).read_bytes()==b for f,b in data[n].items()),'plugin changed; no rollback')
   os.rename(paths[n],stage/n);syncdir(plugins)
  raise
 finally:shutil.rmtree(stage)
 return {'installed':installed,'prefs_changed':[p.name for p in changes]}
