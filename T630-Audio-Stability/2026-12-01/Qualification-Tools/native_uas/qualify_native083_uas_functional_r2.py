"""CTN06 R2: explicit deferred USB UAS attachment plus bounded diagnostics.

New synthetic 56 MiB medium is attached read-only. Source VM disk is pinned;
an additive guest probe is injected into a new disposable seed, used only as
the read-only backing of an OS overlay. No host block device or external NAS.
Only the process created here may be shut down. No automatic replay.
"""
from pathlib import Path
import argparse
import datetime as dt
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import secrets
import select
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request

D = Path('/opt/daphile-kernel/overnight-master-plan-20261130')
W = Path('/mnt/c/Build/Daphile-Kernel')
N = D / 'iso083-native-pci-trial-r1'
O = D / 'ctn06-native083-uas-functional-r2'
BASE = N / 'existing-data-dualboot-r3/return_83/after.raw'
BASE_SHA = 'fb4d5674c1b4d3cf5e2b79df7455167e9653a6bc88fd325e7abe1e10027ef6bc'
DUAL_SHA = 'd8f1de68307d2fa07bbed9556cfd8652c8e2da7edf0012347177af2fb94f9561'
BUILD_SHA = '8a793f434d99180a3fdf8689517f8f2a14b22c3189b64ebb035837e20376b40f'
HELPER = W / 'qualify_iso082_existing_data_reverse_vm_r7.py'
HELPER_SHA = 'eb684499eb518f7754b65887e3316a493283414296d2c277e9fc12d720fab153'
GUEST = W / 'native083_uas_guest_r2.py'
GUEST_SHA = '2f09bd6026f6c49477ba6078f06885bb5d26929e73c28e3d90ae14cfbb41d933'
VARS = N / 'existing-data-dualboot-r3/return_83/vars.fd'
MODULE_SHA = 'd792103e520f31e14bf2151c6f9d1a5e49027317859dd11d642efe500ae71ce2'
SIZE = 56 * 1024 * 1024
CHUNK = 65536
SERIAL = 'CTN06_UAS_R1_SYNTHETIC'
PREFIX = 'CTN06_UAS_R2 '


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def regular(path, root):
    need(path.is_relative_to(root), 'path scope')
    for ancestor in (path, *path.parents):
        need(not ancestor.is_symlink(), 'symlink refused')
        if ancestor == root:
            break
    st = path.stat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'single regular file required')
    return st


def load_pinned(path, pin):
    regular(path, D)
    need(sha(path) == pin, 'input pin: ' + path.name)
    return json.loads(path.read_bytes())


def save(path, data):
    need(path.parent == O, 'receipt scope')
    tmp = path.with_suffix('.tmp')
    with tmp.open('x') as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def run(*arguments, timeout=180):
    process = subprocess.run(list(map(str, arguments)), capture_output=True, timeout=timeout)
    need(process.returncode == 0, str(arguments[0]) + ': ' + process.stderr.decode(errors='replace')[-350:])
    return process.stdout


def pattern_chunk(index):
    # Distinct offset-specific deterministic pattern, never user/media data.
    return hashlib.sha256(b'CTN06 UAS synthetic block R1\x00' + index.to_bytes(8, 'big')).digest() * (CHUNK // 32)


def make_medium(path, token):
    need(path.parent == O and not path.exists(), 'new medium only')
    full = hashlib.sha256()
    chunks = []
    with path.open('xb') as stream:
        for index in range(SIZE // CHUNK):
            data = pattern_chunk(index)
            stream.write(data)
            full.update(data)
            chunks.append({'offset': index * CHUNK, 'length': CHUNK,
                           'sha256': hashlib.sha256(data).hexdigest()})
        stream.flush()
        os.fsync(stream.fileno())
    path.chmod(0o400)
    need(path.stat().st_size == SIZE and sha(path) == full.hexdigest(), 'medium readback')
    return {'token': token, 'bytes': SIZE, 'chunk_bytes': CHUNK,
            'sha256': full.hexdigest(), 'chunks': chunks}


class QMP:
    """Keep async events while waiting for command replies; do not lose unplug."""
    def __init__(self, path):
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.socket.settimeout(8)
        self.socket.connect(str(path))
        # Unbuffered: select() below must also see events following a reply.
        self.reader = self.socket.makefile('rb', buffering=0)
        self.events = []
        self.sequence = 0
        need('QMP' in self._read(), 'QMP greeting')
        self.command('qmp_capabilities')

    def _read(self):
        raw = self.reader.readline()
        need(raw, 'QMP disconnected')
        return json.loads(raw)

    def command(self, name, arguments=None):
        self.sequence += 1
        ident = self.sequence
        payload = {'execute': name, 'id': ident}
        if arguments is not None:
            payload['arguments'] = arguments
        self.socket.sendall((json.dumps(payload) + '\r\n').encode())
        while True:
            message = self._read()
            if 'event' in message:
                self.events.append(message)
                continue
            need(message.get('id') == ident, 'QMP response identity')
            if 'error' in message:
                raise RuntimeError('QMP ' + name + ': ' + message['error']['desc'])
            return message['return']

    def deleted(self, device, timeout=30):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for index, event in enumerate(self.events):
                if event.get('event') == 'DEVICE_DELETED' and event.get('data', {}).get('device') == device:
                    return self.events.pop(index)
            readable, _, _ = select.select([self.socket], [], [], max(0, end - time.monotonic()))
            if not readable:
                break
            message = self._read()
            need('event' in message, 'unexpected QMP reply while waiting unplug')
            self.events.append(message)
        raise TimeoutError('DEVICE_DELETED: ' + device)

    def close(self):
        self.reader.close()
        self.socket.close()


def read_events(path, token):
    if not path.exists():
        return []
    content = path.read_text(errors='replace')
    rows = []
    for line in content.splitlines():
        position = line.find(PREFIX)
        if position < 0:
            continue
        try:
            row = json.loads(line[position + len(PREFIX):])
        except ValueError:
            continue
        need(row.get('token') == token, 'serial token mismatch')
        rows.append(row)
    return rows


def await_event(path, token, event, process, end, timeout):
    limit = min(end, time.monotonic() + timeout)
    diagnostic_count = -1
    while time.monotonic() < limit:
        need(process.poll() is None, 'VM exited before ' + event)
        rows = read_events(path, token)
        diagnostics = [row for row in rows if row.get('event') == 'DIAGNOSTIC']
        if len(diagnostics) != diagnostic_count:
            save(O / 'GUEST_DIAGNOSTICS_R2.json', {'token': token, 'snapshots': diagnostics})
            diagnostic_count = len(diagnostics)
        for row in rows:
            need(row.get('event') != 'FAIL', 'guest: ' + row.get('error', 'failure'))
            if row.get('event') == event:
                return row
        time.sleep(0.2)
    raise TimeoutError('guest event: ' + event)


def http(port, resource, timeout=8):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:' + str(port) + '/cgi-bin/' + resource, timeout=timeout) as response:
        return response.read(5000000)


def await_firmware(port, process, end):
    limit = min(end, time.monotonic() + 60)
    while time.monotonic() < limit:
        need(process.poll() is None, 'VM exited before HTTP metadata')
        try:
            if json.loads(http(port, 'daphile.json', timeout=4)).get('build') == 'fw2611300830':
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise TimeoutError('Native VM metadata readiness')


def attach(control, number):
    bridge = 'ctn06uas' + str(number)
    control.command('device_add', {'driver': 'usb-uas', 'id': bridge,
                                  'bus': 'usbcontroller.0', 'port': '2'})
    path = '/machine/peripheral/' + bridge
    before = control.command('qom-get', {'path': path, 'property': 'attached'})
    need(before is False, 'expected deferred USB UAS hotplug attachment')
    control.command('device_add', {'driver': 'scsi-hd', 'id': 'ctn06disk' + str(number),
                                  'drive': 'ctn06raw', 'bus': bridge + '.0',
                                  'scsi-id': 0, 'lun': 0, 'serial': SERIAL})
    # QEMU usb-uas hotplug has auto_attach=0: publish only after the LUN exists.
    # QEMU docs/system/devices/usb.rst, "Hotplugging USB storage", and
    # hw/usb/dev-uas.c (usb_uas_realize, attached_settable) define this contract.
    control.command('qom-set', {'path': path, 'property': 'attached', 'value': True})
    after = control.command('qom-get', {'path': path, 'property': 'attached'})
    need(after is True, 'UAS bridge attachment readback')
    return bridge, {'qom_path': path, 'attached_before_lun': before,
                    'attached_after_lun': after, 'lun_before_attach': True}


def main(args):
    deadline = dt.datetime.fromisoformat(args.deadline_utc.replace('Z', '+00:00'))
    need(deadline.tzinfo is not None, 'timezone-aware deadline required')
    remaining = (deadline - dt.datetime.now(dt.timezone.utc)).total_seconds()
    need(args.execute_vm and 60 < remaining <= 900, 'explicit bounded 1–15 minute VM dispatch')
    end = time.monotonic() + remaining
    def expired(signum, frame):
        raise TimeoutError('absolute dispatch deadline reached')
    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, remaining)
    need(os.geteuid() == 0 and not O.exists(), 'root and new output required')
    need(shutil.disk_usage(D).free >= 14 * 1024**3 and shutil.disk_usage('/mnt/c').free >= 14 * 1024**3, '14 GiB free required')
    for binary in ('qemu-system-x86_64', 'qemu-img', 'debugfs', 'e2fsck', 'cp'):
        need(shutil.which(binary) is not None, 'missing ' + binary)
    need(os.access('/dev/kvm', os.R_OK | os.W_OK), 'KVM access')
    regular(BASE, D)
    need(BASE.stat().st_size == 4294967296 and sha(BASE) == BASE_SHA, 'exact 4 GiB Native installed fixture')
    regular(VARS, D)
    varpin = sha(VARS)
    regular(HELPER, W)
    regular(GUEST, W)
    need(sha(HELPER) == HELPER_SHA and sha(GUEST) == GUEST_SHA, 'reviewed helper/guest pin')
    dual = load_pinned(N / 'existing-data-dualboot-r3/RESULT.json', DUAL_SHA)
    build = load_pinned(N / 'BUILD_RESULT.json', BUILD_SHA)
    need(dual['status'] == 'NATIVE083_EXISTING_DATA_DUAL_BOOT_REVERSE_RETURN_VM_PASS'
         and dual['runs'][-1]['image_sha256'] == BASE_SHA, 'Native base qualification')
    need(build['component_hashes']['rootfs'] == 'fe56f32ec0b1eda2d66e1fb2b25020c681587b2d66f27b390e7cfce967bb8b65', 'Native rootfs pin')
    # Capability admission is read-only and does not start a VM.
    uas_help = subprocess.run(['qemu-system-x86_64', '-device', 'usb-uas,help'],
                              capture_output=True, timeout=20)
    need(uas_help.returncode == 0 and b'usb-uas' in uas_help.stdout + uas_help.stderr,
         'UAS emulator unavailable')
    spec = importlib.util.spec_from_file_location('ctn06_qualified_disk_helpers', HELPER)
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    helpers.O = O
    O.mkdir(mode=0o700)
    result = {'status': 'CTN06_PREPARING', 'revision': 'R2', 'source_disk_sha256': BASE_SHA,
              'scope': 'one Native083 boot; synthetic read-only UAS read integrity and idle unplug/re-enumeration; VM only',
              'physical_devices': False, 'started_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
              'deadline_utc': deadline.isoformat(), 'guest_sha256': GUEST_SHA}
    output = O / 'RESULT.json'
    save(output, result)
    print('CTN06_PREPARING', flush=True)
    process = None
    control = None
    try:
        token = secrets.token_hex(16)
        medium = O / 'ctn06-synthetic-56m.raw'
        manifest = make_medium(medium, token)
        seed = O / 'seed.raw'
        data = O / 'data-probe.ext4'
        helpers.clone(BASE, seed)
        data_start, data_size = 1179648000, 3115319296
        helpers.partition(BASE, data, data_start, data_size)
        helpers.fsck(data)
        need(b'ctn06-' not in helpers.dbg(data, 'ls -l /add-ons'), 'new guest filenames')
        script = GUEST.read_bytes()
        payloads = [
            ('CTN06_UAS_VM_ONLY', ('CTN06_DISPOSABLE_QEMU_ONLY ' + token + '\n').encode(), 0o600),
            ('ctn06-uas-manifest.json', json.dumps(manifest, sort_keys=True).encode(), 0o600),
            ('ctn06-uas-probe.py', script, 0o600),
            ('ctn06-uas-probe.start', b'#!/bin/sh\nnohup /usr/bin/python3 -B /mnt/hdd/add-ons/ctn06-uas-probe.py </dev/null >/mnt/hdd/add-ons/ctn06-uas-probe.log 2>&1 &\nexit 0\n', 0o755),
        ]
        for name, content, mode in payloads:
            helpers.payload(data, '/add-ons/' + name, content, new=True, mode=mode)
        helpers.fsck(data)
        helpers.putpart(data, seed, data_start, data_size)
        seedpin = sha(seed)
        need(sha(BASE) == BASE_SHA, 'original fixture preserved after injection')
        overlay = O / 'os-overlay.qcow2'
        run('qemu-img', 'create', '-f', 'qcow2', '-F', 'raw', '-b', seed, overlay)
        need(json.loads(run('qemu-img', 'info', '--output=json', overlay))['full-backing-filename'] == str(seed), 'OS backing')
        varcopy = O / 'vars.fd'
        shutil.copyfile(VARS, varcopy)
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        qdir = Path(tempfile.mkdtemp(prefix='ctn06-uas-qmp-'))
        qsock = qdir / 'q.sock'
        seriallog = O / 'serial.log'
        argv = ['qemu-system-x86_64', '-name', 'daphile-native083-ctn06-uas-readonly',
                '-machine', 'q35,accel=kvm', '-cpu', 'host', '-m', '3072', '-smp', '4',
                '-display', 'none', '-monitor', 'none', '-serial', 'file:' + str(seriallog),
                '-qmp', 'unix:' + str(qsock) + ',server=on,wait=off',
                '-nic', f'user,restrict=on,model=e1000,hostfwd=tcp:127.0.0.1:{port}-:80',
                '-device', 'qemu-xhci,id=usbcontroller',
                '-drive', f'file={overlay},format=qcow2,if=none,id=bootusb',
                '-device', 'usb-storage,bus=usbcontroller.0,port=1,drive=bootusb,serial=DAPHILE_VM_BOOT,removable=on,bootindex=1',
                '-boot', 'strict=on',
                '-drive', 'if=pflash,unit=0,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd',
                '-drive', f'if=pflash,unit=1,format=raw,file={varcopy}']
        need(time.monotonic() + 300 < end, 'insufficient remaining VM window')
        need(shutil.disk_usage(D).free >= 5 * 1024**3, 'VM overlay reserve')
        result.update(status='CTN06_VM_STARTED', seed_sha256=seedpin, medium_sha256=manifest['sha256'], medium_bytes=SIZE)
        save(output, result)
        with (O / 'qemu.log').open('xb') as log:
            process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        result['owned_vm_pid'] = process.pid
        save(output, result)
        print('CTN06_VM_STARTED', process.pid, flush=True)
        limit = min(end, time.monotonic() + 20)
        while not qsock.exists() and time.monotonic() < limit:
            need(process.poll() is None, 'VM early exit')
            time.sleep(0.1)
        control = QMP(qsock)
        result['qemu_version'] = control.command('query-version')
        save(output, result)
        ready = await_event(seriallog, token, 'READY', process, end, 180)
        await_firmware(port, process, end)
        result.update(status='CTN06_GUEST_READY', ready=ready)
        save(output, result)
        print('CTN06_GUEST_READY', flush=True)
        # Use the same signed-in-free metadata endpoint as existing VM probes;
        # the integrity target is UAS, not repeated audio qualification.
        nodes = control.command('query-block')
        actual_files = {row['inserted']['file'] for row in nodes if row.get('inserted')}
        need(actual_files == {str(overlay), '/usr/share/OVMF/OVMF_CODE_4M.fd', str(varcopy)}, 'exact VM block set before UAS')
        control.command('blockdev-add', {'driver': 'file', 'node-name': 'ctn06file',
                                      'filename': str(medium), 'read-only': True})
        control.command('blockdev-add', {'driver': 'raw', 'node-name': 'ctn06raw',
                                      'file': 'ctn06file', 'read-only': True})
        blocknodes = control.command('query-named-block-nodes')
        matched = {row['node-name']: row for row in blocknodes if row.get('node-name') in ('ctn06file', 'ctn06raw')}
        need(set(matched) == {'ctn06file', 'ctn06raw'} and all(row.get('ro') is True for row in matched.values()), 'readonly QEMU block nodes')
        first_bridge, first_attachment = attach(control, 1)
        result.update(first_attachment=first_attachment,
                      qmp_blocks_after_first_attach=control.command('query-block'),
                      qmp_nodes_after_first_attach=control.command('query-named-block-nodes'))
        save(output, result)
        first = await_event(seriallog, token, 'FIRST_PASS', process, end, 175)
        result.update(status='CTN06_FIRST_READ_PASS', first_phase=first['phase'])
        save(output, result)
        print('CTN06_FIRST_READ_PASS', flush=True)
        control.command('device_del', {'id': first_bridge})
        deleted = control.deleted(first_bridge, timeout=30)
        removed = await_event(seriallog, token, 'REMOVED', process, end, 90)
        result.update(status='CTN06_UNPLUG_CONFIRMED', unplug_event=deleted, removal=removed)
        save(output, result)
        print('CTN06_UNPLUG_CONFIRMED', flush=True)
        second_bridge, second_attachment = attach(control, 2)
        result.update(second_attachment=second_attachment,
                      qmp_blocks_after_second_attach=control.command('query-block'),
                      qmp_nodes_after_second_attach=control.command('query-named-block-nodes'))
        save(output, result)
        passed = await_event(seriallog, token, 'PASS', process, end, 175)
        guest = passed['result']
        need(guest['status'] == 'NATIVE083_UAS_SYNTHETIC_READ_REENUMERATION_GUEST_PASS', 'guest PASS status')
        need(guest['medium_sha256'] == manifest['sha256'] and len(guest['phases']) == 2, 'guest result identity')
        for phase in guest['phases']:
            need(phase['identity']['driver'] == 'uas' and phase['identity']['readonly'] is True, 'actual readonly UAS')
            need(phase['io']['whole_sha256'] == manifest['sha256']
                 and phase['io']['sequential_bytes'] == SIZE and phase['io']['positioned_bytes'] == SIZE
                 and phase['io']['positioned_reads'] == SIZE // CHUNK and phase['io']['hash_mismatches'] == 0, 'I/O scope')
        need(guest['phases'][0] == first['phase'], 'first phase serial consistency')
        identities = [phase['identity'] for phase in guest['phases']]
        need((identities[0]['usb_busnum'], identities[0]['usb_devnum']) !=
             (identities[1]['usb_busnum'], identities[1]['usb_devnum']), 'new USB generation')
        try:
            http(port, 'Info?ACTION=shutdown', timeout=20)
        except OSError:
            pass
        need(process.wait(timeout=min(150, max(1, end - time.monotonic()))) == 0, 'normal VM shutdown')
        need(sha(BASE) == BASE_SHA and sha(seed) == seedpin and sha(VARS) == varpin, 'all source/backing files unchanged')
        need(sha(medium) == manifest['sha256'], 'synthetic input unchanged')
        result.update(status='NATIVE083_UAS_SYNTHETIC_READ_REENUMERATION_VM_PASS',
                      guest=guest, ready=ready, unplug_event=deleted, removal=removed,
                      second_bridge=second_bridge, normal_shutdown=True,
                      original_fixture_unchanged=True, seed_backing_unchanged=True,
                      synthetic_medium_unchanged=True, source_vars_unchanged=True,
                      total_verified_bytes=4 * SIZE,
                      guest_diagnostics=[row for row in read_events(seriallog, token) if row.get('event') == 'DIAGNOSTIC'],
                      limitations=['Synthetic QEMU USB UAS only; no physical USB hardware or DAC qualification',
                                   'Raw read integrity only; no write, filesystem, NAS/CIFS, or performance claim',
                                   'Unplug occurs after reads finish; no surprise-removal/inflight-recovery claim'])
        save(output, result)
        print(json.dumps({'status': result['status'], 'result_sha256': sha(output),
                          'verified_bytes': 4 * SIZE, 'phases': 2, 'normal_shutdown': True}), flush=True)
    except BaseException as error:
        result.update(status='CTN06_BLOCKED_NO_REPLAY', error=type(error).__name__ + ': ' + str(error)[:400])
        if 'seriallog' in locals() and 'token' in locals():
            result['guest_events_at_failure'] = read_events(seriallog, token)
        if control is not None and process is not None and process.poll() is None:
            for command in ('query-block', 'query-named-block-nodes'):
                try:
                    result['failure_' + command] = control.command(command)
                except Exception as qmp_error:
                    result['failure_' + command] = {'error': type(qmp_error).__name__ + ': ' + str(qmp_error)[:150]}
        save(output, result)
        raise
    finally:
        # Permit bounded cleanup of only this owned VM after the run deadline.
        signal.setitimer(signal.ITIMER_REAL, 0)
        if process is not None and process.poll() is None:
            # Only this Popen process, never an arbitrary PID or other session.
            if control is not None:
                try:
                    control.command('system_powerdown')
                    process.wait(timeout=30)
                except Exception:
                    try:
                        control.command('quit')
                    except Exception:
                        process.terminate()
            else:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            result['failure_cleanup_owned_vm_stopped'] = True
            save(output, result)
        if control is not None:
            control.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute-vm', action='store_true')
    parser.add_argument('--deadline-utc', required=True)
    arguments = parser.parse_args()
    sys.path.insert(0, str(W / 'overnight_master_plan_20261130'))
    from matteo_ctn_worker import other_jobs
    with (D / 'day-runner.lock').open('a+b') as day, (D / 'runner.lock').open('a+b') as runlock:
        fcntl.flock(day, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(runlock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        need(not other_jobs(), 'another build/VM/Python job is active')
        try:
            main(arguments)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
