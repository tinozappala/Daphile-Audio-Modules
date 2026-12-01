"""Owned capture -> DoP gate -> per-stream FIFO -> persistent CamillaDSP."""
import json
import contextlib
from concurrent.futures import ThreadPoolExecutor
import os
import re
import select
from pathlib import Path
import stat
import subprocess
import sys
import time
from uuid import uuid4

from common import atomic,started_identity,stop_owned,pin_engine_namespace,identity
from datc_output_owner import verify_output_owner,verify_output_released,OutputNotReady,OutputNotRunning
from datc_pcm_effect import PCMCommitReceipt,PCMCommitError,owner_key,PCMReleaseReceipt,PCMReleaseError
from peq import engine as engine_client
from peq.engine import Engine,WebSocket
from peq.model import compile_config
from peq.buffering import parameters,apply_targets,capture_buffer


def _t2_read(p):
    return Path(p).read_text().strip()

def _t2_identity(tid):
    p = Path('/proc') / str(tid)
    s = _t2_read(p / 'stat').rsplit(')', 1)[1].split()
    st = _t2_read(p / 'status')
    return {'tid': int(tid), 'tgid': int(re.search('(?m)^Tgid:\\s*(\\d+)', st)[1]), 'ppid': int(s[1]), 'start_ticks': int(s[19]), 'comm': _t2_read(p / 'comm'), 'mask': sorted(os.sched_getaffinity(int(tid))), 'policy': os.sched_getscheduler(int(tid)), 'priority': os.sched_getparam(int(tid)).sched_priority}

def _t2_key(z):
    return tuple((z[k] for k in ('tid', 'tgid', 'start_ticks', 'comm', 'policy', 'priority')))

def _t2_descriptor(pid, fd):
    p = Path('/proc') / str(pid) / 'fd' / str(fd)
    s = p.stat()
    if not stat.S_ISFIFO(s.st_mode):
        return None
    f = _t2_read(p.parent.parent / 'fdinfo' / str(fd))
    m = re.search('(?m)^flags:\\s*([0-7]+)', f)
    assert m
    return {'pid': int(pid), 'fd': int(fd), 'dev': s.st_dev, 'ino': s.st_ino, 'access': int(m[1], 8) & os.O_ACCMODE, 'named': not os.readlink(p).startswith('pipe:'), 'flags': int(m[1], 8)}

def _t2_pipe_key(d):
    return (d['dev'], d['ino'])

def _t2_fifo_descriptors(pid):
    out = []
    for p in (Path('/proc') / str(pid) / 'fd').glob('[0-9]*'):
        try:
            d = _t2_descriptor(pid, p.name)
            if d:
                out.append(d)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return out

def _t2_holders(target):
    """Enumerate descriptor metadata only; never read payload/arguments of unrelated processes."""
    out = []
    unreadable = []
    for p in Path('/proc').glob('[0-9]*'):
        try:
            fs = list((p / 'fd').iterdir())
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError:
            unreadable.append(int(p.name))
            continue
        for f in fs:
            try:
                s = f.stat()
                if not stat.S_ISFIFO(s.st_mode) or (s.st_dev, s.st_ino) != target:
                    continue
                z = _t2_descriptor(int(p.name), int(f.name))
                if z and _t2_pipe_key(z) == target:
                    out.append(z)
            except (FileNotFoundError, ProcessLookupError):
                continue
            except PermissionError:
                unreadable.append(int(p.name))
    return (out, sorted(set(unreadable)))

def _t2_resolve_chain(cam_pid, arecord_pid, *, keeper_source_verified=False):
    cam = _t2_identity(cam_pid)
    ar = _t2_identity(arecord_pid)
    roles = {}
    for p in (Path('/proc') / str(cam_pid) / 'task').glob('[0-9]*'):
        try:
            z = _t2_identity(int(p.name))
        except (FileNotFoundError, ProcessLookupError):
            continue
        if z['comm'] in _T2_ROLES:
            assert z['comm'] not in roles, 'duplicate role'
            assert z['tgid'] == cam_pid
            roles[z['comm']] = z
    assert set(roles) == set(_T2_ROLES), 'missing role'
    readers = [z for z in _t2_fifo_descriptors(cam_pid) if z['access'] == os.O_RDONLY and z['named']]
    assert len(readers) == 1, ('ambiguous capture FIFO', len(readers))
    fifo = readers[0]
    allh, unreadable = _t2_holders(_t2_pipe_key(fifo))
    assert not unreadable, ('incomplete holder scan', unreadable)
    writers = [z for z in allh if z['access'] == os.O_WRONLY]
    keepers = [z for z in allh if z['access'] == os.O_RDWR]
    assert len(writers) == 1 and writers[0]['fd'] == 1, 'not exclusive FIFO stdout writer'
    writer = writers[0]
    feed = _t2_identity(writer['pid'])
    keeper = None
    if keepers:
        assert keeper_source_verified and len(keepers) == 1, 'unverified O_RDWR FIFO holder'
        kd = keepers[0]
        ki = _t2_identity(kd['pid'])
        assert kd['pid'] == cam['ppid'] == ar['ppid'] == feed['ppid'], 'keeper not common parent'
        assert ki['comm'] == 'python3' and ki['tid'] == ki['tgid'] and (ki['policy'] == os.SCHED_OTHER), 'keeper identity'
        required = os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW
        assert kd['flags'] & required == required, 'keeper flags mismatch'
        keeper = {'descriptor': kd, 'identity': ki, 'capable_of_writing': True, 'source_verified': True}
    assert all((z == fifo or z == writer or (keeper and z == keeper['descriptor']) for z in allh)), 'unrecognized capture FIFO holder'
    assert feed['comm'] == 'python3' and feed['tgid'] == feed['tid'], 'unexpected feeder identity'
    assert len(list((Path('/proc') / str(feed['tid']) / 'task').glob('[0-9]*'))) == 1, 'multi-thread feeder'
    inp = _t2_descriptor(feed['tid'], 0)
    producer = _t2_descriptor(arecord_pid, 1)
    assert inp and producer and (not inp['named']) and (not producer['named']) and (_t2_pipe_key(inp) == _t2_pipe_key(producer)) and (inp['access'] == os.O_RDONLY) and (producer['access'] == os.O_WRONLY), 'upstream pipe mismatch'
    upstream, unreadable = _t2_holders(_t2_pipe_key(inp))
    assert not unreadable
    uw = [z for z in upstream if z['access'] in (os.O_WRONLY, os.O_RDWR)]
    assert len(uw) == 1 and uw[0]['pid'] == arecord_pid and (uw[0]['fd'] == 1) and (uw[0]['access'] == os.O_WRONLY), 'upstream writer not exclusive'
    for z in (cam, ar, feed, *roles.values(), *([keeper['identity']] if keeper else [])):
        assert _t2_key(_t2_identity(z['tid'])) == _t2_key(z)
    assert _t2_descriptor(cam_pid, fifo['fd']) == fifo and _t2_descriptor(feed['tid'], 1) == writer and (_t2_descriptor(feed['tid'], 0) == inp) and (_t2_descriptor(arecord_pid, 1) == producer)
    if keeper:
        assert _t2_descriptor(keeper['descriptor']['pid'], keeper['descriptor']['fd']) == keeper['descriptor']
    return {'camilla': cam, 'arecord': ar, 'feeder': feed, 'roles': roles, 'capture_fifo': {'dev': fifo['dev'], 'ino': fifo['ino'], 'reader': fifo, 'writer': writer, 'holder_count': len(allh)}, 'upstream_pipe': {'dev': inp['dev'], 'ino': inp['ino'], 'reader': inp, 'writer': producer, 'holder_count': len(upstream)}, 'exclusive_writers': keeper is None, 'unique_explicit_writer': True, 'keeper': keeper, 'requires_keeper_write_observation': keeper is not None}

def _t2_planned(chain, full=False):
    a = [chain['feeder'], chain['roles']['FileCapture'], chain['roles']['processing']]
    if full:
        a.append(chain['roles']['AlsaPlayback'])
    assert len({z['tid'] for z in a}) == len(a)
    return a

# Candidate-only T2 role affinity. No periodic worker and no audio-engine change.
# This code is inserted into the existing pcm_pipeline.py, after the imports.
import hashlib
_T2_POLICY = Path('/etc/daphile-t2-trial.json')
_T2_DISABLED = Path('/run/daphile-t2.disable')
_T2_ROLES = ('FileCapture','processing','AlsaPlayback')
_T2_FULL = [0,1,2,3]
_T2_MASK = [2,3]

def _t2_policy(rate):
    # A missing marker means the exact legacy behavior on all other images.
    if not _T2_POLICY.exists():return False,'not-enabled'
    st=_T2_POLICY.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o022 or st.st_size>1024:
        return False,'policy-file-invalid'
    cfg=json.loads(_T2_POLICY.read_text())
    if cfg!={'schema':1,'profile':'t630-t2-trial','rates':[44100,48000,96000,192000],'cpus':[2,3],'experimental':True}:
        return False,'policy-value-invalid'
    if os.path.lexists(_T2_DISABLED):return False,'operator-disabled'
    if rate not in cfg['rates']:return False,'rate-not-selected'
    if Path('/sys/class/dmi/id/product_name').read_text().strip()!='HP t630 Thin Client':
        return False,'hardware-not-t630'
    if sorted(os.sched_getaffinity(0))!=_T2_FULL:return False,'parent-affinity-not-full'
    if Path('/sys/devices/system/cpu/online').read_text().strip()!='0-3':return False,'cpu-topology-changed'
    groups=set()
    for cpu in _T2_FULL:
        p=Path('/sys/devices/system/cpu')/('cpu'+str(cpu))/'cache'
        l2=[x for x in p.glob('index*') if (x/'level').read_text().strip()=='2' and (x/'type').read_text().strip()=='Unified']
        if len(l2)!=1:return False,'l2-missing'
        groups.add((l2[0]/'shared_cpu_list').read_text().strip())
    if groups!={'0-1','2-3'}:return False,'l2-topology-differs'
    return True,'admitted'

def _t2_task_generation(z):
    return (z['tid'],z['tgid'],z['start_ticks'])

def _t2_restore_owned(tasks,mask,read_task=None,set_mask=None):
    """Restore only the original owned identities; never overwrite a foreign mask."""
    read_task=read_task or _t2_identity
    set_mask=set_mask or os.sched_setaffinity
    failures=[]
    for z in reversed(tasks):
        try:
            a=read_task(z['tid'])
            if _t2_task_generation(a)!=_t2_task_generation(z):continue
            if _t2_key(a)!=_t2_key(z) or a['mask'] not in (list(mask),z['mask']):
                raise RuntimeError('T2 policy or affinity changed externally')
            if a['mask']!=z['mask']:set_mask(z['tid'],set(z['mask']))
            a=read_task(z['tid'])
            if _t2_task_generation(a)!=_t2_task_generation(z) or _t2_key(a)!=_t2_key(z) or a['mask']!=z['mask']:
                raise RuntimeError('T2 affinity restoration not verified')
        except (FileNotFoundError,ProcessLookupError):
            # That generation no longer exists. No persistent mask survives its exit.
            continue
        except Exception as e:failures.append((z['tid'],type(e).__name__))
    if failures:raise RuntimeError('T2 restore requires pipeline teardown: '+str(failures))

def _t2_bind_owned(tasks,mask,read_task=None,set_mask=None):
    """One bounded apply, no hot-loop calls. Roll back every possibly changed task on error."""
    read_task=read_task or _t2_identity
    set_mask=set_mask or os.sched_setaffinity
    orig=[dict(x) for x in tasks];mask=sorted(mask);attempted=[]
    def verify(z,want):
        a=read_task(z['tid'])
        if _t2_key(a)!=_t2_key(z) or a['mask']!=list(want):
            raise RuntimeError('T2 task changed before/after affinity write')
    try:
        if len({x['tid'] for x in orig})!=len(orig) or not orig or not mask:raise ValueError('T2 task set')
        for z in orig:verify(z,z['mask'])
        for z in orig:
            verify(z,z['mask'])
            if z['mask']!=mask:
                attempted.append(z)
                set_mask(z['tid'],set(mask))
            verify(z,mask)
        for z in orig:verify(z,mask)
        return {'applied':True,'tasks':attempted}
    except Exception as e:
        # A failed rollback is deliberately not suppressed: the existing owned
        # pipeline startup failure path stops all recorded audio processes.
        _t2_restore_owned(attempted,mask,read_task,set_mask)
        return {'applied':False,'tasks':[],'reason':type(e).__name__}

def _t2_select_owned(children,records):
    if len(children)!=3 or len(records)!=3:raise RuntimeError('T2 child count')
    if any(c.poll() is not None or identity(c.pid)!=r for c,r in zip(children,records)):
        raise RuntimeError('T2 child identity')
    cam,gate,ar=(x.pid for x in children)
    chain=_t2_resolve_chain(cam,ar,keeper_source_verified=True)
    if chain['feeder']['tid']!=gate or chain['camilla']['ppid']!=os.getpid() or not chain['keeper'] or chain['keeper']['identity']['tid']!=os.getpid():
        raise RuntimeError('T2 ownership')
    tasks=_t2_planned(chain,full=True)
    if any(x['policy']&~0x40000000!=os.SCHED_FIFO or x['priority']!=10 or x['mask']!=_T2_FULL for x in tasks):
        raise RuntimeError('T2 initial role policy')
    return tasks


_B02_POLICY=Path('/etc/daphile-b02-trial.json')
_B02_DISABLED=Path('/run/daphile-b02.disable')
_B02_LAZY=Path('/run/daphile-b02.lazy-stereo')

def _b02_gate_options(rate,sample_format):
    # Independent of T2; all settings read only at stream generation.
    try:
        if os.path.lexists(_B02_DISABLED) or not _B02_POLICY.exists():return []
        st=_B02_POLICY.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o022 or st.st_size>1024:return []
        cfg=json.loads(_B02_POLICY.read_text())
        if cfg!={'schema':1,'profile':'t630-b02-trial','direct_rates':[44100,96000],'lazy_opt_in_rates':[44100],'format':'S32_LE','experimental':True}:return []
        if Path('/sys/class/dmi/id/product_name').read_text().strip()!='HP t630 Thin Client':return []
        if sample_format!=cfg['format']:return []
        if os.path.lexists(_B02_LAZY):
            st=_B02_LAZY.lstat()
            if stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and rate in cfg['lazy_opt_in_rates']:
                return ['--lazy-stereo']
            return []
        return ['--direct-io'] if rate in cfg['direct_rates'] else []
    except (OSError,ValueError,TypeError):
        return []


class CommitNotReady(RuntimeError):
    """The verified route is temporarily unable to complete this commit."""


def remove_abandoned_inputs(state):
    """Called by startup recovery after retiring recorded audio children."""
    for path in Path(state).glob('pcm-input-*.fifo'):
        if not re.fullmatch(r'pcm-input-[0-9a-f]{32}\.fifo', path.name):
            continue
        info = path.lstat()
        if (stat.S_ISFIFO(info.st_mode) and info.st_uid == os.geteuid()
                and info.st_nlink == 1 and not info.st_mode & 0o077):
            path.unlink()


class PCMPipeline:
    COMMIT_RECOVERY_SECONDS = .4
    COMMIT_RECHECK_SECONDS = .02

    def __init__(self,release,state,port,subdevice=6):
        if type(subdevice)!=int or subdevice not in (6,7):raise ValueError('Reserved Loopback substream required')
        self.subdevice=subdevice
        self.release=Path(release);self.state=Path(state);self.port=port
        self.children=[];self.records=[];self.namespace_fd=None;self.route=None
        self.input_path=None;self.input_hold=None;self.suspended=False
        self.output_guard=None;self.pending_config=None;self.pending_token=None;self.release_playback=None;self.released=None
        self.commit_note=None
        self._t2_tasks=[]
        # Linux PDEATHSIG follows the creating thread's lifetime, not merely
        # its thread group. An HTTP handler ends immediately after activation.
        # This dedicated creator remains alive until all audio children stop.
        self.creator=ThreadPoolExecutor(max_workers=1,thread_name_prefix='camilla-child-owner')

    def _t2_note(self,status,rate=None,reason=None):
        # One diagnostic record per stream boundary. No polling/extra daemon.
        try:
            with (self.state/'audio-pipeline.log').open('ab') as log:
                log.write(('T2_TRIAL '+json.dumps({'status':status,'rate':rate,'reason':reason})+'\n').encode())
        except OSError:
            pass

    def _apply_t2_trial(self,rate):
        if self._t2_tasks:raise RuntimeError('Previous T2 generation still active')
        try:
            admitted,reason=_t2_policy(rate)
            if not admitted:
                self._t2_note('SKIPPED',rate,reason);return
            tasks=_t2_select_owned(self.children,self.records)
        except Exception as exc:
            self._t2_note('SKIPPED',rate,type(exc).__name__);return
        result=_t2_bind_owned(tasks,_T2_MASK)
        self._t2_tasks=result['tasks']
        self._t2_note('APPLIED' if result['applied'] else 'ROLLED_BACK',rate,result.get('reason'))

    def _restore_t2_trial(self):
        if self._t2_tasks:
            _t2_restore_owned(self._t2_tasks,_T2_MASK)
            self._t2_tasks=[]
            self._t2_note('RESTORED')

    def verify_output(self,playback,rate):
        if self.output_guard is None:raise RuntimeError("Native DAC identity guard required")
        self.output_guard()
        if len(self.records)!=3 or not self.alive():raise OutputNotReady("PCM process set incomplete")
        return verify_output_owner(playback,rate,self.records[0],identity)

    def commit_observation(self,ws,route,config,muted):
        stage='prima di togliere il mute' if muted else 'dopo aver tolto il mute'
        if ws.command('GetMute') is not muted:
            raise PCMCommitError(f'Stato mute PCM non confermato {stage}')
        state=ws.command('GetState')
        if not Engine.matches(config,json.loads(ws.command('GetConfigJson'))):
            raise PCMCommitError(f'Configurazione PCM diversa {stage} (motore {state})')
        if state not in ('Running','Stalled','Paused'):
            raise PCMCommitError(f'CamillaDSP in stato {state} {stage}')
        try:
            owner=owner_key(self.verify_output(route['playback'],route['rate']),route['rate'])
        except OutputNotRunning as exc:
            error=f'ALSA {exc.state}, CamillaDSP {state} {stage}'
            if exc.state not in ('PREPARED','PAUSED','XRUN','SETUP'):
                raise PCMCommitError(error) from exc
            raise CommitNotReady(error) from exc
        if state!='Running':
            raise CommitNotReady(f'CamillaDSP {state} {stage}')
        return owner

    def commit_attempt(self,ws,route,config,fence,token):
        fence()
        before=self.commit_observation(ws,route,config,muted=True)
        fence()
        try:
            ws.command('SetMute',False,True)
            after=self.commit_observation(ws,route,config,muted=False)
            receipt=PCMCommitReceipt(route['rate'],route['playback']['device'],before,after,False,'Running',True,token)
            receipt.verify(route,token)
            fence()
            return receipt
        except BaseException:
            try:
                ws.command('SetMute',True,True)
                if ws.command('GetMute') is not True:
                    raise PCMCommitError('Mute PCM non verificato dopo un commit incompleto')
            except Exception as exc:
                raise PCMCommitError('Ripristino del mute PCM non confermato') from exc
            raise

    def commit_output(self,fence,token):
        """Retry only recoverable startup states, on this same fenced PCM route."""
        if token is None or self.pending_token is not token or self.pending_config is None or self.route is None or self.suspended:
            raise RuntimeError('Nessuna preparazione PCM da confermare')
        route=self.route;config=self.pending_config
        deadline=None
        attempts=0
        with contextlib.closing(WebSocket(self.port)) as ws:
            while True:
                try:
                    receipt=self.commit_attempt(ws,route,config,fence,token)
                    break
                except CommitNotReady as exc:
                    now=time.monotonic()
                    if deadline is None:
                        deadline=min(token.deadline,now+self.COMMIT_RECOVERY_SECONDS)
                        if self.commit_note is not None:
                            self.commit_note('pcm-commit-waiting',rate=route['rate'],reason=str(exc))
                    if now>=deadline:
                        raise PCMCommitError(f'Ripresa del commit PCM non confermata: {exc}') from exc
                    attempts+=1
                    time.sleep(min(self.COMMIT_RECHECK_SECONDS,deadline-now))
        self.pending_config=None;self.pending_token=None
        if attempts and self.commit_note is not None:
            self.commit_note('pcm-commit-recovered',rate=route['rate'],rechecks=attempts)
        return receipt

    def save_children(self):
        atomic(self.state/'audio-processes.json',{'children':self.records})

    def spawn(self,arguments,log,isolated=False,gate_deferred=False,**options):
        output=options.pop('stdout',log)
        # HTTP and monitoring threads already exist. Run namespace/PDEATH
        # setup in a fresh interpreter, never Python preexec_fn after a
        # multithreaded fork (which can inherit permanently locked mutexes).
        launcher='''import ctypes,fcntl,os,signal,socket,struct,sys
parent=int(sys.argv[1]);isolated=sys.argv[2]=='1';deferred=sys.argv[3]=='1'
if ctypes.CDLL(None,use_errno=True).prctl(1,signal.SIGTERM,0,0,0)!=0:
 raise RuntimeError('Cannot arm audio child parent-death signal')
if os.getppid()!=parent:
 raise RuntimeError('Audio child parent changed before startup')
# Only owned, blocking audio children inherit this modest RT priority.
# Do not change IRQs, the native player, global RT limits or CPU affinity.
if not deferred:
 os.sched_setscheduler(0,os.SCHED_FIFO,os.sched_param(10))
 if os.sched_getscheduler(0)!=os.SCHED_FIFO or os.sched_getparam(0).sched_priority!=10:
  raise RuntimeError('Audio child scheduling readback differs')
if isolated:
 os.unshare(os.CLONE_NEWNET)
 with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as control:
  request=struct.pack('16sH14s',b'lo',0,b'')
  name,flags,padding=struct.unpack('16sH14s',fcntl.ioctl(control,0x8913,request))
  fcntl.ioctl(control,0x8914,struct.pack('16sH14s',name,flags|1,padding))
os.execv(sys.argv[4],sys.argv[4:])
'''
        process=self.creator.submit(subprocess.Popen,
            [sys.executable,'-c',launcher,str(os.getpid()),'1' if isolated else '0','1' if gate_deferred else '0',*arguments],
            stdout=output,stderr=log,**options).result(timeout=10)
        process.args=arguments # identity is journalled only after the final exec
        self.children.append(process)
        record=started_identity(process);self.records.append(record);self.save_children()
        return process,record


    def _launch_stream(self,params,log):
        """Each stream receives a fresh DoP gate; only the qualified engine is kept."""
        sample_format=params['format'];rate=params['rate']
        chunksize,_=parameters(self.state)
        capture_frames,capture_period=capture_buffer(rate,chunksize)
        gate_options=_b02_gate_options(rate,sample_format)
        try:
            with (self.state/'audio-pipeline.log').open('ab') as b02log:
                b02log.write(('B02_TRIAL '+json.dumps({'rate':rate,'format':sample_format,'mode':gate_options[0] if gate_options else 'original'})+'\n').encode())
        except OSError:pass
        ready_read,ready_write=os.pipe2(os.O_CLOEXEC)
        try:
            # The gate owns only a writer. Closing the last reader during
            # teardown also wakes a gate blocked by a full old-generation FIFO.
            with self.input_path.open('wb', buffering=0) as writer:
                gate,_=self.spawn([sys.executable,'-m','peq.pcm_gate','--format',sample_format,
                                   '--fifo-after-init','--ready-fd',str(ready_write),*gate_options],log,
                    stdin=subprocess.PIPE,stdout=writer,cwd=self.release,
                    gate_deferred=True,pass_fds=(ready_write,))
            os.close(ready_write);ready_write=None
            if not select.select([ready_read],[],[],3)[0] or os.read(ready_read,1)!=b'R':
                raise RuntimeError('PCM gate FIFO readiness not confirmed')
        finally:
            os.close(ready_read)
            if ready_write is not None:os.close(ready_write)
        alsa_format={'S24_4_RJ_LE':'S24_LE','S24_3_LE':'S24_3LE'}.get(sample_format,sample_format)
        self.spawn(['/usr/bin/arecord','-q','-D','hw:Loopback,1,'+str(self.subdevice),
            '-t','raw','-f',alsa_format,'-r',str(rate),'-c','2',
            '--buffer-size='+str(capture_frames),'--period-size='+str(capture_period)],log,
            stdin=subprocess.DEVNULL,stdout=gate.stdin)
        gate.stdin.close()

    def _stop_stream(self):
        """Stop ONLY owned capture and fresh DoP gate, without exiting the engine."""
        errors=[]
        for i in reversed(range(1,len(self.children))):
            child=self.children[i]
            try:
                if child.poll() is None:stop_owned(self.records[i],timeout=3)
                child.wait(timeout=3)
            except Exception:errors.append('pcm-child-stop-unverified')
        if errors:raise RuntimeError('Cannot verify stopped capture and DoP gate')
        self.children=self.children[:1];self.records=self.records[:1]
        self.save_children()

    def _open_input(self, sample_format):
        if self.input_path is not None:
            raise PCMReleaseError('Ingresso PCM precedente ancora presente')
        path = self.state / ('pcm-input-' + uuid4().hex + '.fifo')
        os.mkfifo(path, 0o600)
        self.input_path = path
        try:
            self.input_hold = os.open(path, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
        except BaseException:
            self._close_input()
            raise
        return dict(type='RawFile', filename=str(path), channels=2, format=sample_format)

    def _close_input(self):
        if self.input_hold is not None:
            os.close(self.input_hold)
            self.input_hold = None
        if self.input_path is not None:
            self.input_path.unlink(missing_ok=True)
            self.input_path = None

    def _engine_holds_input(self):
        process = self.children[0]
        if process.poll() is not None:
            raise PCMReleaseError('Motore PCM terminato durante il rilascio')
        target = os.fstat(self.input_hold)
        for fd in (Path('/proc') / str(process.pid) / 'fd').iterdir():
            try:
                opened = fd.stat()
            except FileNotFoundError:
                continue
            if os.path.samestat(opened, target):
                return True
        return False

    def _confirm_capture_release(self):
        peer = Path('/proc/asound/Loopback/pcm1c') / ('sub' + str(self.subdevice))
        if any((peer / name).read_text().strip() != 'closed' for name in ('hw_params', 'status')):
            raise PCMReleaseError('Peer di cattura Loopback ancora aperto')

    def _confirm_output_release(self):
        if self.release_playback is None:return 'not-opened'
        deadline=time.monotonic()+.5
        while True:
            try:verify_output_released(self.release_playback);return 'closed'
            except OutputNotReady:
                if time.monotonic()>=deadline:raise PCMReleaseError('Chiusura ALSA non confermata')
                time.sleep(.02)
    def suspend(self,token=None):
        """Leave CamillaDSP process alive but release output and drop old PCM."""
        if self.suspended:
            scope=self._confirm_output_release()
            if len(self.children)!=1 or len(self.records)!=1 or not self.alive():
                raise PCMReleaseError('Motore PCM sospeso non verificato')
            receipt=PCMReleaseReceipt(True,1,scope,False,token);receipt.verify(True,token);return receipt
        if len(self.children)!=3 or len(self.records)!=3 or self.children[0].poll() is not None:
            raise RuntimeError('Cannot suspend unqualified PCM process set')
        # Keep actual capture and gate alive until the old DAC and input
        # have closed. Each generation has its own kernel FIFO and path.
        with contextlib.closing(WebSocket(self.port)) as ws:
            ws.command('SetMute',True,True)
            if ws.command('GetMute') is not True:raise PCMReleaseError('Mute non confermato prima del rilascio PCM')
            self._restore_t2_trial()
            ws.command('Stop')
            deadline=time.monotonic()+4
            while time.monotonic()<deadline:
                state=ws.command('GetState')
                if state=='Inactive' and not self._engine_holds_input():break
                time.sleep(.02)
            else:raise RuntimeError('CamillaDSP did not release its old rate: '+str(state))
        scope=self._confirm_output_release()
        self._close_input()
        self._stop_stream()
        self._confirm_capture_release()
        receipt=PCMReleaseReceipt(True,1,scope,False,token);receipt.verify(True,token)
        self.route=None;self.suspended=True;self.pending_config=None;self.pending_token=None
        return receipt

    def reconfigure(self,params,playback,profile,token):
        """Retain CamillaDSP PID while re-opening only the PCM stream endpoints."""
        if not self.suspended or len(self.children)!=1 or len(self.records)!=1 or self.children[0].poll() is not None:
            raise RuntimeError('Warm PCM engine not qualified for reuse')
        if self.release_playback!=playback or self._confirm_output_release()!='closed':
            raise PCMReleaseError('Uscita PCM precedente non rilasciata')
        rate=params['rate'];sample_format=params['format']
        chunksize,target_chunks=parameters(self.state)
        capture_frames,capture_period=capture_buffer(rate,chunksize)
        try:
            capture=self._open_input(sample_format)
            config=compile_config(profile,rate,chunksize,capture,playback)
            route=dict(rate=rate,chunksize=chunksize,capture=capture,playback=playback,verified_pcm=True,
                       capture_ring_frames=capture_frames,capture_period_frames=capture_period)
            if target_chunks>1:route.update(target_level=chunksize*target_chunks,queuelimit=target_chunks+2)
            apply_targets(config,route)
            with contextlib.closing(WebSocket(self.port)) as ws:
                if ws.command('GetVersion')!='5.0.0-beta.2' or ws.command('GetState')!='Inactive':
                    raise RuntimeError('CamillaDSP engine is not stopped at the rate boundary')
                ws.command('ValidateConfigJson',json.dumps(config),True)
                ws.command('SetConfigJson',json.dumps(config),True)
                ws.command('SetMute',True,True)
            atomic(self.state/'engine-config.json',config)
            with (self.state/'audio-pipeline.log').open('ab') as log:
                self._launch_stream(params,log)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                if not self.alive():raise RuntimeError('Reused PCM process exited unexpectedly')
                with contextlib.closing(WebSocket(self.port)) as ws:
                    state=ws.command('GetState')
                    actual=json.loads(ws.command('GetConfigJson'))
                    if Engine.matches(config,actual) and state=='Running':
                        try:self.verify_output(playback,rate)
                        except OutputNotReady:pass
                        else:
                            if ws.command('GetMute') is not True:
                                raise RuntimeError('Mute PCM non confermato durante preparazione')
                            self._apply_t2_trial(rate)
                            self.route=route;self.suspended=False;self.pending_config=config;self.pending_token=token
                            return route
                time.sleep(.05)
            raise RuntimeError('Reused CamillaDSP did not confirm Running')
        except BaseException:
            self.stop()
            raise

    def start(self,params,playback,profile,token):
        if self.children or self.released is not None:raise RuntimeError('Pipeline già avviata o chiusa')
        self.release_playback=dict(playback)
        rate=params['rate'];sample_format=params['format']
        chunksize,target_chunks=parameters(self.state)
        capture_frames,capture_period=capture_buffer(rate,chunksize)
        try:
            capture=self._open_input(sample_format)
            config=compile_config(profile,rate,chunksize,capture,playback)
            self.route=dict(rate=rate,chunksize=chunksize,capture=capture,playback=playback,verified_pcm=True)
            self.route.update(capture_ring_frames=capture_frames,capture_period_frames=capture_period)
            if target_chunks>1:self.route.update(target_level=chunksize*target_chunks,queuelimit=target_chunks+2)
            apply_targets(config,self.route);atomic(self.state/'engine-config.json',config)
            with (self.state/'audio-pipeline.log').open('ab') as log:
                engine,record=self.spawn([str(self.release/'bin/camilladsp'),'-w','-m','-p',str(self.port),
                    '-a','127.0.0.1'],log,
                    stdin=subprocess.DEVNULL,isolated=True)
                self.namespace_fd=pin_engine_namespace(engine,record)
                engine_client.ENGINE_NAMESPACE_FD=self.namespace_fd
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    try:
                        with contextlib.closing(WebSocket(self.port)) as ws:
                            if ws.command('GetVersion')!='5.0.0-beta.2':raise RuntimeError('CamillaDSP version changed')
                            ws.command('ValidateConfigJson',json.dumps(config),True)
                            ws.command('SetConfigJson',json.dumps(config),True)
                            ws.command('SetMute',True,True)
                        break
                    except OSError:time.sleep(.05)
                else:raise RuntimeError('CamillaDSP wait-mode not ready')
                self._launch_stream(params,log)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                if any(child.poll() is not None for child in self.children):
                    raise RuntimeError('Pipeline PCM terminata durante l’avvio')
                try:
                    ws=WebSocket(self.port)
                    try:
                        actual=json.loads(ws.command('GetConfigJson'))
                        if ws.command('GetState')=='Running' and Engine.matches(config,actual):
                            try:self.verify_output(playback,rate)
                            except OutputNotReady:pass
                            else:
                                if ws.command('GetMute') is not True:
                                    raise RuntimeError('Mute PCM non confermato durante preparazione')
                                self._apply_t2_trial(rate)
                                self.pending_config=config;self.pending_token=token
                                return self.route
                    finally:ws.close()
                except OSError:pass
                time.sleep(.05)
            raise RuntimeError('Avvio della pipeline PCM non confermato')
        except BaseException:
            self.stop();raise

    def alive(self):return bool(self.children) and all(child.poll() is None for child in self.children)

    def stop(self,token=None):
        if self.released is not None:
            if self.released.token is token:return self.released
            if self.children or self.records or os.path.lexists(self.state/'audio-processes.json'):
                raise PCMReleaseError('Registro residuo dopo arresto')
            # A different transaction must re-observe the physical release.
            return PCMReleaseReceipt(False,0,self._confirm_output_release(),True,token)
        errors=[]
        if self.namespace_fd is not None:
            try:
                ws=WebSocket(self.port)
                try:
                    ws.command('SetMute',True,True)
                    ws.command('Exit')
                finally:ws.close()
            except Exception:pass
        self._close_input()
        for index in reversed(range(min(len(self.children),len(self.records)))):
            child,record=self.children[index],self.records[index]
            try:
                # Once arecord closes stdout, let the gate finish and the
                # engine consume EOF naturally. Signalling an engine already
                # handling EOF can race its shutdown control channel.
                if index<len(self.children)-1 and child.poll() is None:
                    try:child.wait(timeout=3)
                    except subprocess.TimeoutExpired:pass
                if child.poll() is None:stop_owned(record,timeout=5)
                child.wait(timeout=2)
            except Exception:errors.append('owned-child-stop-failed')
        # A child whose identity could not be committed is still held by its
        # Popen object. Never signal an unrelated PID from a stale integer.
        for child in self.children[len(self.records):]:
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:errors.append('uncommitted-child-stop-failed')
        if errors or any(child.poll() is None for child in self.children):
            raise PCMReleaseError('Arresto dei processi audio non confermato; recupero conservato')
        self.creator.shutdown(wait=True)
        scope=self._confirm_output_release()
        engine_client.ENGINE_NAMESPACE_FD=None
        if self.namespace_fd is not None:os.close(self.namespace_fd);self.namespace_fd=None
        (self.state/'audio-processes.json').unlink(missing_ok=True)
        if os.path.lexists(self.state/'audio-processes.json'):raise PCMReleaseError('Registro processi audio non ritirato')
        self.children=[];self.records=[];self.route=None;self.suspended=False;self.pending_config=None;self.pending_token=None
        self._t2_tasks=[]
        # Retain the selected device contract for independent repeat verification.
        self.released=PCMReleaseReceipt(False,0,scope,True,token)
        return self.released
