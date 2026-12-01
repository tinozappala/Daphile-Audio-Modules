"""Meaningful local tests of CTN06 I/O oracle and asynchronous QMP unplug gate."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import socket
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).parent


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


host = module('ctn06_host_test', 'qualify_native083_uas_functional_r1.py')
guest = module('ctn06_guest_test', 'native083_uas_guest_r1.py')


class ProbeTests(unittest.TestCase):
    def test_exact_sequential_and_positioned_oracles(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = b''.join(host.pattern_chunk(i) for i in range(32))
            path = Path(temporary) / 'fixture.bin'
            path.write_bytes(data)
            manifest = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                        'chunks': [{'offset': i * host.CHUNK, 'length': host.CHUNK,
                                    'sha256': hashlib.sha256(data[i * host.CHUNK:(i + 1) * host.CHUNK]).hexdigest()}
                                   for i in range(32)]}
            fd = os.open(path, os.O_RDONLY)
            try:
                result = guest.verify_payload(fd, manifest)
                self.assertEqual(result['sequential_bytes'], len(data))
                self.assertEqual(result['positioned_reads'], 32)
                self.assertEqual(result['positioned_bytes'], len(data))
            finally:
                os.close(fd)

    def test_corrupted_medium_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            good = host.pattern_chunk(0)
            path = Path(temporary) / 'fixture.bin'
            path.write_bytes(bytes([good[0] ^ 1]) + good[1:])
            fd = os.open(path, os.O_RDONLY)
            try:
                with self.assertRaisesRegex(RuntimeError, 'whole-medium hash mismatch'):
                    guest.verify_payload(fd, {'bytes': len(good), 'sha256': hashlib.sha256(good).hexdigest(), 'chunks': []})
            finally:
                os.close(fd)

    def test_positioned_oracle_failure_rejected_after_whole_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            good = host.pattern_chunk(0)
            path = Path(temporary) / 'fixture.bin'
            path.write_bytes(good)
            fd = os.open(path, os.O_RDONLY)
            try:
                with self.assertRaisesRegex(RuntimeError, 'positioned hash mismatch'):
                    guest.verify_payload(fd, {'bytes': len(good), 'sha256': hashlib.sha256(good).hexdigest(),
                                              'chunks': [{'offset': 0, 'length': len(good), 'sha256': '0' * 64}]})
            finally:
                os.close(fd)

    def test_short_medium_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'fixture.bin'
            path.write_bytes(b'123')
            fd = os.open(path, os.O_RDONLY)
            try:
                with self.assertRaisesRegex(RuntimeError, 'short sequential read'):
                    guest.verify_payload(fd, {'bytes': 4, 'sha256': '0' * 64, 'chunks': []})
            finally:
                os.close(fd)

    def exercise_qmp(self, mode):
        # This runtime disallows AF_UNIX sockets. Use a deterministic in-memory
        # protocol peer, not another transport or an attempt to bypass that limit.
        # Actual socket transport remains an explicit VM-run qualification gap.
        class FakeSocket:
            def __init__(self):
                self.lines = [{'QMP': {'capabilities': []}}]
                self.sent = []

            def settimeout(self, value):
                pass

            def connect(self, value):
                pass

            def makefile(self, mode, buffering):
                if buffering != 0:
                    raise AssertionError('unbuffered QMP reader expected')
                return self

            def readline(self):
                return (json.dumps(self.lines.pop(0)) + '\r\n').encode() if self.lines else b''

            def sendall(self, value):
                row = json.loads(value)
                self.sent.append(row)
                if row['execute'] == 'qmp_capabilities':
                    self.lines.append({'return': {}, 'id': row['id']})
                    return
                if mode == 'error':
                    self.lines.append({'error': {'class': 'GenericError', 'desc': 'owned device refused'}, 'id': row['id']})
                    return
                other = {'event': 'DEVICE_DELETED', 'data': {'device': 'unrelated'}}
                target = {'event': 'DEVICE_DELETED', 'data': {'device': 'ctn06uas1'}}
                reply = {'return': {}, 'id': row['id']}
                if mode == 'before':
                    self.lines.extend([other, target, reply])
                elif mode == 'after':
                    self.lines.extend([reply, other, target])
                elif mode == 'wrong-only':
                    self.lines.extend([other, reply])

            def close(self):
                pass

        fake = FakeSocket()
        with patch.object(host.socket, 'socket', return_value=fake), \
             patch.object(host.select, 'select', side_effect=lambda *unused: ([fake] if fake.lines else [], [], [])):
            client = host.QMP(Path('/synthetic-qmp-memory-peer'))
            try:
                if mode == 'error':
                    with self.assertRaisesRegex(RuntimeError, 'owned device refused'):
                        client.command('device_del', {'id': 'ctn06uas1'})
                else:
                    client.command('device_del', {'id': 'ctn06uas1'})
                    if mode == 'wrong-only':
                        with self.assertRaises(TimeoutError):
                            client.deleted('ctn06uas1', timeout=0.1)
                    else:
                        event = client.deleted('ctn06uas1', timeout=1)
                        self.assertEqual(event['data']['device'], 'ctn06uas1')
                        self.assertEqual(client.events[0]['data']['device'], 'unrelated')
            finally:
                client.close()
            self.assertEqual(fake.sent[-1]['arguments'], {'id': 'ctn06uas1'})

    def test_unplug_event_before_reply_retained(self):
        self.exercise_qmp('before')

    def test_unplug_event_after_reply_waited(self):
        self.exercise_qmp('after')

    def test_wrong_device_unplug_does_not_pass_gate(self):
        self.exercise_qmp('wrong-only')

    def test_qmp_error_not_silently_accepted(self):
        self.exercise_qmp('error')

    def test_serial_token_and_complete_json_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'serial.log'
            path.write_text('Boot log\nCTN06_UAS_R1 {"event":"READY","token":"abc"}\nCTN06_UAS_R1 {"event":"PASS"')
            self.assertEqual(len(host.read_events(path, 'abc')), 1)
            with self.assertRaisesRegex(RuntimeError, 'token mismatch'):
                host.read_events(path, 'other')


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ProbeTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    receipt = {'status': 'CTN06_LOCAL_HARNESS_SELFTEST_PASS_NOT_VM_QUALIFIED' if result.wasSuccessful() else 'CTN06_LOCAL_HARNESS_SELFTEST_FAIL',
               'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
               'source_sha256': {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                                 for name in ('native083_uas_guest_r1.py', 'qualify_native083_uas_functional_r1.py', Path(__file__).name)},
               'scope': 'Local I/O integrity oracle and in-memory QMP event/protocol tests. AF_UNIX sockets are unavailable in this local runtime; actual socket transport, VM, hardware, Native runtime and UAS driver have not been exercised.'}
    with (HERE / 'SELFTEST_RESULT_R1.json').open('w') as stream:
        json.dump(receipt, stream, indent=2)
    raise SystemExit(0 if result.wasSuccessful() else 1)
