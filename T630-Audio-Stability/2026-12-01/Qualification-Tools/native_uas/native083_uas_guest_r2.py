"""VM-only CTN06 UAS read probe R2: bounded diagnostics, unchanged identity gates."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time

PREFIX = "CTN06_UAS_R2 "
ADDONS = Path("/mnt/hdd/add-ons")
SERIAL = "CTN06_UAS_R1_SYNTHETIC"
SIZE = 56 * 1024 * 1024
CHUNK = 65536
OUT = ADDONS / "ctn06-uas-result.json"


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def emit(event, token, **fields):
    payload = {"event": event, "token": token, **fields}
    line = PREFIX + json.dumps(payload, sort_keys=True) + "\n"
    with open("/dev/ttyS0", "w", encoding="ascii") as serial:
        serial.write(line)
        serial.flush()
    print(line, end="", flush=True)
    return payload


def device_identity():
    """Find one exact SCSI serial; prove UAS binding at its USB interface."""
    candidates = []
    for node in Path("/sys/class/block").iterdir():
        if not re.fullmatch(r"sd[a-z]+", node.name):
            continue
        vpd = node / "device/vpd_pg80"
        try:
            raw = vpd.read_bytes()
        except OSError:
            continue
        if len(raw) < 4 or raw[1] != 0x80:
            continue
        count = int.from_bytes(raw[2:4], "big")
        if len(raw) != count + 4:
            continue
        if raw[4:].rstrip(b" \x00").decode("ascii", errors="replace") != SERIAL:
            continue
        target = (node / "device").resolve(strict=True)
        need(target.is_relative_to(Path("/sys/devices")), "sysfs scope")
        interfaces = [p for p in (target, *target.parents)
                      if (p / "bInterfaceProtocol").is_file()]
        need(len(interfaces) == 1, "one USB interface")
        interface = interfaces[0]
        driver = (interface / "driver").resolve(strict=True).name
        need(driver == "uas", "actual UAS driver binding required")
        need((interface / "bInterfaceClass").read_text().strip() == "08", "storage class")
        need((interface / "bInterfaceProtocol").read_text().strip().lower() == "62", "UAS protocol")
        usb = interface.parent
        need((usb / "devnum").is_file() and (usb / "busnum").is_file(), "USB identity")
        blocks = int((node / "size").read_text())
        need(blocks * 512 == SIZE and (node / "ro").read_text().strip() == "1", "exact readonly medium")
        identity = {
            "device": "/dev/" + node.name,
            "serial": SERIAL,
            "bytes": blocks * 512,
            "readonly": True,
            "driver": driver,
            "protocol_hex": "62",
            "usb_sysfs": str(usb),
            "usb_busnum": int((usb / "busnum").read_text()),
            "usb_devnum": int((usb / "devnum").read_text()),
            "usb_speed_mbps": (usb / "speed").read_text().strip(),
            "scsi_sysfs": str(target),
            "dev_major_minor": (node / "dev").read_text().strip(),
        }
        # A filesystem is deliberately absent. Refuse an unexpected automount.
        need(not any(line.split()[2] == identity["dev_major_minor"]
                     for line in Path("/proc/self/mountinfo").read_text().splitlines()), "test disk mounted")
        candidates.append(identity)
    need(len(candidates) <= 1, "ambiguous test serial")
    return candidates[0] if candidates else None


def diagnostic(token, reason):
    """Read-only inventory after the QEMU/firmware/marker admission only.

    This disposable VM exposes only its pinned boot image and our synthetic
    disk. No block payload, credential, environment or user file is collected.
    """
    def text(path, maximum=128):
        try:
            return path.read_text(errors="replace").strip()[:maximum]
        except OSError as error:
            return {"error": type(error).__name__}

    def driver(path):
        try:
            return (path / "driver").resolve(strict=True).name
        except OSError:
            return None

    blocks = []
    for node in sorted(Path("/sys/class/block").iterdir()):
        if not re.fullmatch(r"sd[a-z]+", node.name):
            continue
        entry = {"name": node.name, "dev": text(node / "dev"),
                 "sectors": text(node / "size"), "readonly": text(node / "ro"),
                 "model": text(node / "device/model"),
                 "vendor": text(node / "device/vendor")}
        try:
            raw = (node / "device/vpd_pg80").read_bytes()
            entry["vpd80"] = {"bytes": len(raw), "header_hex": raw[:4].hex(),
                              "first64_hex": raw[:64].hex(),
                              "declared_payload_bytes": int.from_bytes(raw[2:4], "big") if len(raw) >= 4 else None,
                              "payload_ascii": raw[4:68].rstrip(b" \x00").decode("ascii", errors="replace"),
                              "expected_serial_exact": raw[4:].rstrip(b" \x00").decode("ascii", errors="replace") == SERIAL}
        except OSError as error:
            entry["vpd80"] = {"error": type(error).__name__}
        try:
            target = (node / "device").resolve(strict=True)
            entry["scsi_sysfs"] = str(target)
            entry["usb_interfaces"] = [
                {"name": ancestor.name, "driver": driver(ancestor),
                 "protocol": text(ancestor / "bInterfaceProtocol")}
                for ancestor in (target, *target.parents)
                if (ancestor / "bInterfaceProtocol").is_file()]
        except OSError as error:
            entry["scsi_error"] = type(error).__name__
        blocks.append(entry)
        if len(blocks) == 8:
            break

    interfaces = []
    for node in sorted(Path("/sys/bus/usb/devices").iterdir()):
        if not (node / "bInterfaceClass").is_file():
            continue
        if text(node / "bInterfaceClass") != "08":
            continue
        real = node.resolve(strict=True)
        usb = real.parent
        interfaces.append({"name": node.name, "driver": driver(real),
                           "protocol": text(node / "bInterfaceProtocol"),
                           "subclass": text(node / "bInterfaceSubClass"),
                           "usb_busnum": text(usb / "busnum"),
                           "usb_devnum": text(usb / "devnum"),
                           "usb_vid": text(usb / "idVendor"),
                           "usb_pid": text(usb / "idProduct"),
                           "usb_speed_mbps": text(usb / "speed")})
        if len(interfaces) == 8:
            break
    kernel = []
    try:
        process = subprocess.run(["dmesg"], capture_output=True, text=True, timeout=5)
        if process.returncode == 0:
            kernel = [line[:400] for line in process.stdout.splitlines()
                      if re.search(r"\busb\b|\buas\b|\bscsi\b|\bxhci\b|\bsd \d", line, re.I)][-80:]
        else:
            kernel = ["dmesg exit " + str(process.returncode)]
    except (OSError, subprocess.TimeoutExpired) as error:
        kernel = [type(error).__name__]
    return emit("DIAGNOSTIC", token, reason=reason, blocks=blocks,
                storage_interfaces=interfaces, kernel_storage_lines=kernel)


def wait_identity(want_present, deadline, token, stage):
    started = time.monotonic()
    snapshots = iter((2, 10, 30, 90))
    next_snapshot = next(snapshots, None)
    while time.monotonic() < deadline:
        current = device_identity()
        if bool(current) == want_present:
            return current
        if next_snapshot is not None and time.monotonic() - started >= next_snapshot:
            diagnostic(token, stage + "_waiting_" + str(next_snapshot) + "s")
            next_snapshot = next(snapshots, None)
        time.sleep(0.1)
    diagnostic(token, stage + "_timeout")
    raise TimeoutError("UAS identity wait")


def verify_payload(fd, manifest):
    """Verify sequential whole-medium and parallel positioned-read oracles."""
    whole = hashlib.sha256()
    count = 0
    while count < manifest["bytes"]:
        data = os.pread(fd, min(1024 * 1024, manifest["bytes"] - count), count)
        need(data, "short sequential read")
        whole.update(data)
        count += len(data)
    need(whole.hexdigest() == manifest["sha256"], "whole-medium hash mismatch")

    def one(spec):
        data = os.pread(fd, spec["length"], spec["offset"])
        need(len(data) == spec["length"], "short positioned read")
        need(hashlib.sha256(data).hexdigest() == spec["sha256"], "positioned hash mismatch")
        return len(data)

    # Reverse order differs from the sequential pass and four reads may be in flight.
    with ThreadPoolExecutor(max_workers=4) as executor:
        sizes = list(executor.map(one, reversed(manifest["chunks"])))
    need(sum(sizes) == manifest["bytes"], "chunk coverage")
    return {"whole_sha256": whole.hexdigest(), "sequential_bytes": count,
            "positioned_bytes": sum(sizes), "positioned_reads": len(sizes),
            "threads": 4, "hash_mismatches": 0}


def probe(identity, manifest):
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
    fd = os.open(identity["device"], flags)
    try:
        info = os.fstat(fd)
        need(stat.S_ISBLK(info.st_mode), "block target")
        need(f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}" == identity["dev_major_minor"], "open target identity")
        result = verify_payload(fd, manifest)
    finally:
        os.close(fd)
    need(device_identity() == identity, "identity changed during reads")
    return result


def main():
    manifest_path = ADDONS / "ctn06-uas-manifest.json"
    marker = ADDONS / "CTN06_UAS_VM_ONLY"
    manifest = json.loads(manifest_path.read_bytes())
    token = manifest["token"]
    need(re.fullmatch(r"[a-f0-9]{32}", token) is not None, "token")
    need(marker.read_text() == "CTN06_DISPOSABLE_QEMU_ONLY " + token + "\n", "VM marker")
    need(os.geteuid() == 0, "guest root")
    dmi = " ".join(Path("/sys/class/dmi/id/" + name).read_text()
                   for name in ("sys_vendor", "product_name"))
    need("QEMU" in dmi, "QEMU only")
    need(Path("/version").read_text().strip() == "fw2611300830", "Native083 firmware")
    need(os.uname().release == "6.12.117-rt23-daphile-a07-transition-lab", "kernel")
    mounts = Path("/proc/mounts").read_text().splitlines()
    need(any(x.startswith("/dev/sda2 /boot ext4 ") for x in mounts), "BOOT identity")
    need(any(x.startswith("/dev/sda3 /mnt/hdd ext4 ") for x in mounts), "DATA identity")
    root_mounts = [x.split() for x in Path("/proc/self/mountinfo").read_text().splitlines()
                   if x.split()[4] == "/mnt/root-ro"]
    need(len(root_mounts) == 1, "one rootfs mount")
    root_mount = root_mounts[0]
    separator = root_mount.index("-")
    need(root_mount[separator + 1] == "squashfs", "rootfs type")
    root_source = root_mount[separator + 2]
    if root_source != "/boot/fw2611300830/rootfs":
        # /proc may show the loop block node while mount/mtab prints its file.
        backing = Path("/sys/dev/block") / root_mount[2] / "loop/backing_file"
        need(backing.is_file() and backing.read_text().strip().lstrip("/") ==
             "boot/fw2611300830/rootfs", "actual Native rootfs backing file")
    need(manifest["bytes"] == SIZE and manifest["chunk_bytes"] == CHUNK, "fixture size")
    need(len(manifest["chunks"]) == SIZE // CHUNK, "chunk count")
    need(all(row["offset"] == i * CHUNK and row["length"] == CHUNK
             for i, row in enumerate(manifest["chunks"])), "complete non-overlapping chunks")
    need(not OUT.exists(), "one execution only")
    need(device_identity() is None, "test device must be hot-attached")
    emit("READY", token, firmware="fw2611300830", kernel=os.uname().release)
    phases = []
    try:
        first = wait_identity(True, time.monotonic() + 120, token, "first_attach")
        diagnostic(token, "first_identity_accepted")
        phases.append({"identity": first, "io": probe(first, manifest)})
        emit("FIRST_PASS", token, phase=phases[-1])
        wait_identity(False, time.monotonic() + 60, token, "removal")
        emit("REMOVED", token, old_usb_devnum=first["usb_devnum"])
        second = wait_identity(True, time.monotonic() + 120, token, "second_attach")
        need((second["usb_busnum"], second["usb_devnum"]) !=
             (first["usb_busnum"], first["usb_devnum"]), "new USB enumeration generation")
        phases.append({"identity": second, "io": probe(second, manifest)})
        result = {"status": "NATIVE083_UAS_SYNTHETIC_READ_REENUMERATION_GUEST_PASS",
                  "token": token, "phases": phases, "physical_devices": False,
                  "raw_device_writes": 0, "medium_sha256": manifest["sha256"]}
        with OUT.open("x") as output:
            json.dump(result, output, indent=2)
            output.flush()
            os.fsync(output.fileno())
        emit("PASS", token, result=result)
    except BaseException as error:
        try:
            diagnostic(token, "exception_" + type(error).__name__)
        except Exception:
            pass
        emit("FAIL", token, error=type(error).__name__ + ": " + str(error)[:250])
        raise


if __name__ == "__main__":
    main()
