"""Deterministic, local-only Daphile continuation documents (Python 3.13).

There are no network operations or remote actions in this module.  CURRENT is
required; STATE is optional.  One immutable snapshot is published per UTC
15-minute slot.  LATEST.json is the commit record for LATEST.txt: readers must
verify its prompt_sha256, or use the immutable snapshot that it names.

All output operations are rooted in pinned, non-reparse directories.  On Linux
they use directory descriptors and O_NOFOLLOW; on Windows directory handles
deny write/delete sharing and reject reparse points.  New snapshot directories
are published without replacing an existing entry.  Files are never deleted.
Interrupted staging entries are deliberately retained for inspection.
"""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from datetime import datetime, timezone
from typing import Any, Iterator
import uuid


APPENDIX_MARKER = (
    "ISTRUZIONI OPERATIVE PER SVILUPPO E INTEGRAZIONE SOFTWARE".encode("utf-8")
)
APPENDIX_SHA256 = "c4ec9099e72fae6b46de2ed17d287b46c28465c1d90a114f34b8e3dd97c7c3b3"
SCHEMA = "daphile.continuity.v1"
SLOT_MINUTES = 15
LATEST_NAME = "PROMPT_CONTINUITA_DAPHILE_LATEST.txt"
LATEST_METADATA_NAME = "LATEST.json"
SNAPSHOT_PROMPT_NAME = "PROMPT_CONTINUITA_DAPHILE.txt"
SNAPSHOT_METADATA_NAME = "MANIFEST.json"
MAX_SOURCE_BYTES = 4 * 1024 * 1024
MAX_CURRENT_BYTES = 16 * 1024 * 1024
MAX_STATE_BYTES = 4 * 1024 * 1024
MAX_PROMPT_BYTES = 32 * 1024 * 1024


class ContinuityError(RuntimeError):
    """Generation stopped without asserting that physical work is complete."""


class UnsafePathError(ContinuityError):
    """A path is not a regular, non-reparse entry in the intended directory."""


class ContinuityBusyError(ContinuityError):
    """Another local continuation generator owns the persistent writer lock."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _absolute(path: Path, label: str) -> Path:
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise UnsafePathError(f"{label}: absolute path without '..' required")
    if os.name == "nt" and (str(path).startswith("\\\\") or ":" in str(path)[2:]):
        raise UnsafePathError(f"{label}: UNC/device paths and alternate streams are excluded")
    return path


def _name(name: str) -> None:
    if not name or name in (".", "..") or any(c in name for c in ("/", "\\", ":", "\0")):
        raise UnsafePathError("Invalid output entry name")


def _safe_stat(info: os.stat_result, label: str, directory: bool = False) -> None:
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    ):
        raise UnsafePathError(f"Reparse point or symbolic link refused: {label}")
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not valid:
        raise UnsafePathError(f"Unexpected file type: {label}")


def _windows_handle(path: Path, *, directory: bool, write: bool = False, create: bool = False) -> int:
    """Open the entry itself, never a reparse target; caller owns the handle."""
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    access = 0x80 if directory else 0x80000000 | (0x40000000 if write else 0)
    # Pin directories against both reparse changes and rename.  Ordinary file
    # reads permit atomic replacement; locking files permit concurrent openers.
    share = 0x1 if directory else (0x3 if write else 0x5)
    flags = 0x00200000 | (0x02000000 if directory else 0x80)
    handle = create_file(str(path), access, share, None, 4 if create else 3, flags, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())

    class AttributeTagInfo(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD), ("tag", wintypes.DWORD)]

    get_info = kernel.GetFileInformationByHandleEx
    get_info.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    get_info.restype = wintypes.BOOL
    info = AttributeTagInfo()
    if not get_info(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
        error = ctypes.get_last_error()
        close(handle)
        raise ctypes.WinError(error)
    if info.attributes & 0x400 or bool(info.attributes & 0x10) != directory:
        close(handle)
        raise UnsafePathError(f"Unexpected/reparse Windows entry: {path}")
    return int(handle)


def _windows_close(handle: int) -> None:
    from ctypes import wintypes

    close = ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    close(handle)


class _SafeDir:
    """A pinned output/read directory; paths are never silently resolved."""

    def __init__(self, path: Path, fd: int | None, handles: list[int] | None = None):
        self.path = path
        self.fd = fd
        self.handles = handles or []

    @classmethod
    def open_path(cls, path: Path, *, create_final: bool = False) -> _SafeDir:
        path = _absolute(path, "directory")
        if os.name == "nt":
            handles: list[int] = []
            cursor = Path(path.anchor)
            try:
                handles.append(_windows_handle(cursor, directory=True))
                for index, part in enumerate(path.parts[1:]):
                    cursor /= part
                    if create_final and index == len(path.parts) - 2:
                        try:
                            os.mkdir(cursor, 0o700)
                        except FileExistsError:
                            pass
                    handles.append(_windows_handle(cursor, directory=True))
                return cls(path, None, handles)
            except BaseException:
                for handle in reversed(handles):
                    _windows_close(handle)
                raise
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open(path.anchor, flags)
        try:
            for index, part in enumerate(path.parts[1:]):
                if create_final and index == len(path.parts) - 2:
                    try:
                        os.mkdir(part, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                info = os.stat(part, dir_fd=fd, follow_symlinks=False)
                _safe_stat(info, str(path), directory=True)
                new_fd = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = new_fd
            return cls(path, fd)
        except BaseException:
            os.close(fd)
            raise

    def __enter__(self) -> _SafeDir:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        for handle in reversed(self.handles):
            _windows_close(handle)
        self.handles.clear()

    def info(self, name: str, *, directory: bool = False) -> os.stat_result | None:
        _name(name)
        try:
            info = os.lstat(self.path / name) if os.name == "nt" else os.stat(
                name, dir_fd=self.fd, follow_symlinks=False
            )
        except FileNotFoundError:
            return None
        _safe_stat(info, str(self.path / name), directory=directory)
        return info

    def child(self, name: str, *, create: bool = False, exclusive: bool = False) -> _SafeDir:
        _name(name)
        if create:
            try:
                if os.name == "nt":
                    os.mkdir(self.path / name, 0o700)
                else:
                    os.mkdir(name, 0o700, dir_fd=self.fd)
            except FileExistsError:
                if exclusive:
                    raise
        info = self.info(name, directory=True)
        if info is None:
            raise FileNotFoundError(str(self.path / name))
        if os.name == "nt":
            return _SafeDir.open_path(self.path / name)
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.fd)
        return _SafeDir(self.path / name, fd)

    def open_file(self, name: str, *, write: bool = False, create: bool = False, exclusive: bool = False) -> int:
        _name(name)
        self.info(name)
        flags = os.O_RDWR if write else os.O_RDONLY
        flags |= getattr(os, "O_BINARY", 0)
        if create:
            flags |= os.O_CREAT
        if exclusive:
            flags |= os.O_EXCL
        if os.name == "nt" and not exclusive:
            import msvcrt

            handle = _windows_handle(self.path / name, directory=False, write=write, create=create)
            try:
                fd = msvcrt.open_osfhandle(handle, flags & (os.O_RDWR | os.O_BINARY))
            except BaseException:
                _windows_close(handle)
                raise
        elif os.name == "nt":
            fd = os.open(self.path / name, flags, 0o600)
        else:
            fd = os.open(name, flags | os.O_NOFOLLOW, 0o600, dir_fd=self.fd)
        try:
            _safe_stat(os.fstat(fd), str(self.path / name))
        except BaseException:
            os.close(fd)
            raise
        return fd

    def read(self, name: str, limit: int) -> bytes:
        fd = self.open_file(name)
        try:
            before = os.fstat(fd)
            if before.st_size > limit:
                raise ContinuityError(f"Input exceeds {limit} bytes: {self.path / name}")
            chunks: list[bytes] = []
            count = 0
            while True:
                chunk = os.read(fd, min(65536, limit + 1 - count))
                if not chunk:
                    break
                chunks.append(chunk)
                count += len(chunk)
                if count > limit:
                    raise ContinuityError(f"Input exceeds {limit} bytes: {self.path / name}")
            after = os.fstat(fd)
            keys = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
            if any(getattr(before, k) != getattr(after, k) for k in keys):
                raise ContinuityError(f"Input changed during read: {self.path / name}")
            return b"".join(chunks)
        finally:
            os.close(fd)

    def write_new(self, name: str, data: bytes) -> None:
        fd = self.open_file(name, write=True, create=True, exclusive=True)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())

    def sync(self) -> None:
        if self.fd is not None:
            os.fsync(self.fd)

    def rename(self, source: str, target: str, *, replace: bool = False, directory: bool = False) -> None:
        _name(source)
        _name(target)
        self.info(source, directory=directory)
        existing = self.info(target, directory=directory)
        if existing is not None and not replace:
            raise FileExistsError(str(self.path / target))
        if os.name == "nt":
            operation = os.replace if replace else os.rename
            operation(self.path / source, self.path / target)
        elif replace:
            os.replace(source, target, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        else:
            # Linux renameat2(RENAME_NOREPLACE) avoids an existence-check race.
            # Fail closed on platforms lacking this primitive; no weak fallback.
            library = ctypes.CDLL(None, use_errno=True)
            try:
                rename = library.renameat2
            except AttributeError as exc:
                raise ContinuityError("Atomic no-replace rename unavailable on this platform") from exc
            rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
            rename.restype = ctypes.c_int
            if rename(self.fd, os.fsencode(source), self.fd, os.fsencode(target), 1):
                errno = ctypes.get_errno()
                raise OSError(errno, os.strerror(errno), str(self.path / target))
        self.sync()

    def atomic_replace(self, name: str, data: bytes) -> bool:
        if self.info(name) is not None and self.read(name, MAX_PROMPT_BYTES) == data:
            return False
        temporary = ".pending-file-" + uuid.uuid4().hex
        self.write_new(temporary, data)
        self.rename(temporary, name, replace=True)
        return True


@contextlib.contextmanager
def _writer_lock(directory: _SafeDir) -> Iterator[None]:
    fd = directory.open_file(".continuity-writer.lock", write=True, create=True)
    locked = False
    try:
        if os.fstat(fd).st_nlink != 1:
            raise UnsafePathError("Hard-linked continuation writer lock refused")
        if os.name == "nt":
            import msvcrt

            if os.fstat(fd).st_size == 0:
                os.write(fd, b"\0")
                os.fsync(fd)
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ContinuityBusyError("Continuation writer already active") from exc
        else:
            import fcntl

            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ContinuityBusyError("Continuation writer already active") from exc
        locked = True
        yield
    finally:
        if locked:
            if os.name == "nt":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read_explicit(path: Path, limit: int) -> bytes:
    with _SafeDir.open_path(path.parent) as parent:
        return parent.read(path.name, limit)


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ContinuityError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ContinuityError(f"Non-finite JSON value refused: {value}")


def _json_object(raw: bytes, label: str) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs,
                           parse_constant=_invalid_constant, parse_int=int)
        if not isinstance(value, dict) or not value:
            raise ContinuityError(f"{label} must be a non-empty JSON object")
        # Also rejects numeric overflow such as 1e9999, without converting ints.
        json.dumps(value, allow_nan=False)
        return value
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ContinuityError(f"Invalid UTF-8/JSON in {label}: {exc}") from exc


def _json_bytes(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def _appendix(source: bytes) -> bytes:
    start = source.find(APPENDIX_MARKER)
    if start < 0:
        raise ContinuityError("Mandatory appendix marker is missing")
    appendix = source[start:]
    if _sha(appendix) != APPENDIX_SHA256:
        raise ContinuityError("Mandatory appendix SHA-256 mismatch; generation refused")
    try:
        source.decode("utf-8")
    except UnicodeError as exc:
        raise ContinuityError("Source prompt is not UTF-8") from exc
    return appendix


def _slot(now: datetime | None) -> datetime:
    now = datetime.now(timezone.utc) if now is None else now
    if now.tzinfo is None or now.utcoffset() is None:
        raise ContinuityError("now must be timezone-aware; timestamps are emitted in UTC")
    now = now.astimezone(timezone.utc)
    return now.replace(minute=(now.minute // SLOT_MINUTES) * SLOT_MINUTES, second=0, microsecond=0)


def _render(metadata: dict[str, Any], current: bytes, state: bytes | None, appendix: bytes) -> bytes:
    state_text = (
        state.decode("utf-8") if state is not None else
        "STATE.json assente: stato del controllore NON OSSERVATO. "
        "L'assenza non significa completamento, inattività o lease disponibile.\n"
    )
    prefix = f"""PROMPT DI CONTINUITÀ DAPHILE — HYBRID_CLI R1

DOCUMENTO LOCALE DI RIPRESA
Slot documentale di 15 minuti iniziato il {metadata['slot_utc']} (UTC).
Questo timestamp identifica lo snapshot documentale: NON è il timestamp di
una nuova osservazione del t630. Il generatore ha letto solo i file locali
esplicitamente indicati; non ha misurato, contattato o modificato sistemi remoti.
Versioni, PID, boot, risultati e stato fisico in CURRENT/STATE sono osservazioni
storiche con la data e la provenienza registrate. Non presentarli come appena
verificati. Un campo assente, un job non citato o una lease scaduta non provano
che il lavoro sia concluso o che non esistano processi attivi.

PUNTO CORRENTE E RIPRESA
Leggere anzitutto il CURRENT.json canonico più recente al percorso sotto,
poi STATE.json, journal e ricevute pertinenti. Il JSON incluso qui è una copia
integrale dello snapshot; CURRENT successivo prevale sulle copie documentali.
Riconciliare in sola lettura attività, boot e stato utente prima di nuovi passi.
Conservare i cambiamenti legittimi dell'utente; individuare il prossimo punto
aperto già autorizzato nel piano e definire una postcondizione osservabile.
Non rilanciare job DONE. Non rilanciare mutatori INCERTI/UNCERTAIN, neppure dopo
timeout o perdita di sessione: verificare journal, processi e postcondizioni.
Una voce non riconosciuta resta da riconciliare, non viene convertita in DONE.
Le prove e i job conclusi conservano le proprie ricevute e identificativi.

ACCESSO RDC E ESCLUSIONE DELLA CONCORRENZA
WIN / WIN-6SF9JDS4F97: deviceId 19bbe61f-b5e4-4b13-afbb-3cb0f47a9c1d.
MATTEO / LAPTOP-B0EF6H35: deviceId 0a31cc9d-15d5-44b6-895a-2ce4a0d0d750.
Riscoprire con Remote Desktop Commander i dispositivi e lo stato online quando
necessario. Su WIN usare PowerShell e Python 3.13 con -B. Riusare il trasporto
qualificato già presente; non avviare main legacy o entrypoint mutatori per
ottenere una lettura. Non inventare credenziali e non modificare account/SSH.
Un solo titolare delle scritture sul t630. Rispettare lease valida, owner,
shared lock del progetto e processi/task effettivi. Su WIN acquisire r.locked()
e verificare active_other; non bypassare lock occupati o residui incerti.
Su MATTEO rispettare day-runner.lock, runner.lock, other_jobs, spazio e memoria.
Non liberare lock altrui né avviare build/VM concorrenti sul medesimo slot.
Questo documento non acquisisce lease o shared lock e non autorizza replay.

VINCOLI PERMANENTI
Nessuna scrittura su E:, musica o NAS. Non operare su t620 o ZAP_PC.
B12 (affinità) e B14 (hash dell'eseguibile vivo, inclusi /proc/PID/exe e
relativi byte) restano esclusi. Evitare hashing su larga scala.
P0 resta il riferimento; mantenere RME .23, senza downgrade a .22/.20.
Non alterare credenziali, SSH, host key, firewall o GRUB fisico; non aggirare gate.
Non ripetere una prova conclusa per rendere PASS un risultato inconclusivo.
Ogni eventuale nuova campagna richiede motivo concreto e nuovo identificativo.

SESSIONI E RECOVERY OSSERVATO
La chat web non è ispezionabile da questo generatore: salute, ultimo messaggio
e avanzamento della chat sono NON OSSERVATI. Non dichiarare failover attivo,
sincronizzazione della conversazione o trasferimento automatico della chat.
La sessione CLI è una sessione distinta. Aprire una nuova sessione CLI soltanto
per recovery di un problema concretamente osservato e documentato, rispettando
lease/shared lock/processi; non duplicare una sessione ancora attiva.
Il recovery non deve rigiocare mutatori DONE o INCERTI. Ripartire dalla
riconciliazione read-only e dai file persistenti, senza inventare esiti.

PROVENIENZA DOCUMENTALE
CURRENT: {json.dumps(metadata['current_path'], ensure_ascii=False)}
SHA-256 byte CURRENT: {metadata['current_sha256']}
SHA-256 JSON CURRENT serializzato: {metadata['current_canonical_sha256']}
STATE: {json.dumps(metadata['state_path'], ensure_ascii=False)}
SHA-256 byte STATE: {metadata['state_sha256'] or 'ASSENTE / NON OSSERVATO'}
Prompt sorgente: {json.dumps(metadata['source_prompt_path'], ensure_ascii=False)}
SHA-256 prompt sorgente: {metadata['source_prompt_sha256']}
Gli interi JSON sono preservati senza conversione JavaScript o float.

===== INIZIO CURRENT JSON CANONICO =====
{current.decode('utf-8')}===== FINE CURRENT JSON CANONICO =====

===== INIZIO STATE JSON DEL CONTROLLORE =====
{state_text}===== FINE STATE JSON DEL CONTROLLORE =====

APPENDICE OBBLIGATORIA — ISTRUZIONI ORIGINALI INTEGRALI
I byte dal marker seguente fino a EOF sono quelli originali, senza conversione
di newline. SHA-256 appendice: {APPENDIX_SHA256}.

"""
    result = prefix.encode("utf-8") + appendix
    if len(result) > MAX_PROMPT_BYTES:
        raise ContinuityError("Rendered prompt exceeds the bounded document size")
    return result


def _snapshot(directory: _SafeDir, name: str, *, slot_utc: str, current_path: Path,
              source_prompt_path: Path, appendix: bytes) -> tuple[bytes, dict[str, Any]]:
    with directory.child(name) as snapshot:
        raw = snapshot.read(SNAPSHOT_METADATA_NAME, 1024 * 1024)
        metadata = _json_object(raw, "snapshot manifest")
        prompt = snapshot.read(SNAPSHOT_PROMPT_NAME, MAX_PROMPT_BYTES)
    expected = {
        "schema": SCHEMA, "slot_utc": slot_utc, "appendix_sha256": APPENDIX_SHA256,
        "current_path": str(current_path), "source_prompt_path": str(source_prompt_path),
        "snapshot_path": str(directory.path / name / SNAPSHOT_PROMPT_NAME),
        "snapshot_metadata_path": str(directory.path / name / SNAPSHOT_METADATA_NAME),
        "latest_path": str(directory.path / LATEST_NAME),
        "latest_metadata_path": str(directory.path / LATEST_METADATA_NAME),
    }
    if any(metadata.get(key) != value for key, value in expected.items()):
        raise ContinuityError("Existing snapshot identity/paths do not match this request")
    if metadata.get("prompt_sha256") != _sha(prompt) or not prompt.endswith(appendix):
        raise ContinuityError("Existing snapshot integrity check failed; no replacement performed")
    for key in ("current_sha256", "current_canonical_sha256", "source_prompt_sha256"):
        value = metadata.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ContinuityError(f"Invalid snapshot hash: {key}")
    return prompt, metadata


def generate(root: Path, current_path: Path, source_prompt_path: Path,
             now: datetime | None = None) -> dict[str, Any]:
    """Publish/reuse a local continuation snapshot and repair LATEST if needed.

    Inputs must be explicit absolute paths with no '..', symbolic links or
    Windows reparse points.  CURRENT must be a non-empty UTF-8 JSON object;
    malformed/missing inputs raise, never produce a fabricated complete state.
    STATE.json, when absent, is explicitly recorded as unknown.

    A slot's first successfully published snapshot is immutable.  Changes to
    CURRENT within that slot are reported by current_changed_since_snapshot;
    they are included in the next slot, not retroactively applied to history.
    LATEST.txt and LATEST.json are each atomic; the latter is committed last.
    """
    root = _absolute(root, "root")
    current_path = _absolute(current_path, "CURRENT")
    source_prompt_path = _absolute(source_prompt_path, "source prompt")
    if root == Path(root.anchor):
        raise UnsafePathError("The filesystem root cannot be the HYBRID_CLI root")
    slot = _slot(now)
    slot_utc = slot.isoformat(timespec="seconds").replace("+00:00", "Z")
    snapshot_name = "SNAPSHOT_" + slot.strftime("%Y%m%dT%H%MZ")

    # Validate required inputs before creating output directories or lock files.
    source_raw = _read_explicit(source_prompt_path, MAX_SOURCE_BYTES)
    appendix = _appendix(source_raw)
    current_raw = _read_explicit(current_path, MAX_CURRENT_BYTES)
    current_json = _json_bytes(_json_object(current_raw, "CURRENT.json"))

    with _SafeDir.open_path(root, create_final=True) as safe_root:
        try:
            state_raw: bytes | None = safe_root.read("STATE.json", MAX_STATE_BYTES)
        except FileNotFoundError:
            state_raw = None
        state_json = _json_bytes(_json_object(state_raw, "STATE.json")) if state_raw is not None else None
        with safe_root.child("continuity", create=True) as output:
            with _writer_lock(output):
                reused = output.info(snapshot_name, directory=True) is not None
                if reused:
                    prompt, metadata = _snapshot(output, snapshot_name, slot_utc=slot_utc,
                                                 current_path=current_path,
                                                 source_prompt_path=source_prompt_path, appendix=appendix)
                else:
                    snapshot_path = output.path / snapshot_name
                    metadata = {
                        "schema": SCHEMA,
                        "slot_utc": slot_utc,
                        "slot_minutes": SLOT_MINUTES,
                        "snapshot_path": str(snapshot_path / SNAPSHOT_PROMPT_NAME),
                        "snapshot_metadata_path": str(snapshot_path / SNAPSHOT_METADATA_NAME),
                        "latest_path": str(output.path / LATEST_NAME),
                        "latest_metadata_path": str(output.path / LATEST_METADATA_NAME),
                        "current_path": str(current_path),
                        "current_sha256": _sha(current_raw),
                        "current_canonical_sha256": _sha(current_json),
                        "source_prompt_path": str(source_prompt_path),
                        "source_prompt_sha256": _sha(source_raw),
                        "appendix_sha256": APPENDIX_SHA256,
                        "state_path": str(root / "STATE.json"),
                        "state_present": state_raw is not None,
                        "state_sha256": _sha(state_raw) if state_raw is not None else None,
                        "remote_observation_performed": False,
                        "web_chat_observation": "NOT_OBSERVED",
                        "cli_session_is_separate": True,
                    }
                    prompt = _render(metadata, current_json, state_json, appendix)
                    metadata["prompt_sha256"] = _sha(prompt)
                    staging_name = ".pending-snapshot-" + uuid.uuid4().hex
                    with output.child(staging_name, create=True, exclusive=True) as staging:
                        staging.write_new(SNAPSHOT_PROMPT_NAME, prompt)
                        staging.write_new(SNAPSHOT_METADATA_NAME, _json_bytes(metadata))
                        staging.sync()
                    output.rename(staging_name, snapshot_name, directory=True)
                # Preflight both destinations before changing either one.
                output.info(LATEST_NAME)
                output.info(LATEST_METADATA_NAME)
                text_changed = output.atomic_replace(LATEST_NAME, prompt)
                metadata_changed = output.atomic_replace(LATEST_METADATA_NAME, _json_bytes(metadata))
                return {
                    **metadata,
                    "reused_snapshot": reused,
                    "current_changed_since_snapshot": metadata["current_sha256"] != _sha(current_raw),
                    "source_changed_since_snapshot": metadata["source_prompt_sha256"] != _sha(source_raw),
                    "latest_updated": text_changed or metadata_changed,
                }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate a local Daphile continuation prompt")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--source-prompt", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        result = generate(arguments.root, arguments.current, arguments.source_prompt)
    except (ContinuityError, OSError) as exc:
        print(f"Continuity generation refused: {exc}", file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
