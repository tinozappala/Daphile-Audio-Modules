import tempfile
from pathlib import Path
from usb_card import map_card


def must_fail(root):
    try:
        map_card(root)
    except (ValueError, RuntimeError, FileNotFoundError):
        return
    raise AssertionError("Unexpected device accepted")


def test():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        card = root / "proc/asound/card3"
        pci = root / "sys/bus/pci/devices/0000:00:10.0"
        usb = root / "sys/bus/usb/devices"
        for p in (card, pci, usb):
            p.mkdir(parents=True)
        (card / "usbid").write_text("1234:abcd")
        for bus in (1, 2):
            port = pci / f"usb{bus}" / f"{bus}-1"
            port.mkdir(parents=True)
            (usb / port.name).symlink_to(port, target_is_directory=True)
            for name, val in dict(busnum=str(bus), devnum="2", idVendor="1234", idProduct="abcd").items():
                (port / name).write_text(val)
            (card / "usbbus").write_text(f"{bus:03d}/002")
            assert map_card(root)["port"] == port.name
        (usb / "2-1.1").symlink_to(port, target_is_directory=True)
        must_fail(root)
        (usb / "2-1.1").unlink()
        (card / "usbid").write_text("1234:abce")
        must_fail(root)
        (card / "usbid").write_text("1234:abcd")
        (card / "usbbus").write_text("002/003")
        must_fail(root)
        (card / "usbbus").write_text("bad")
        must_fail(root)
        (card / "usbbus").write_text("002/002")
        (usb / "2-1").unlink()
        other = root / "sys/bus/pci/devices/0000:00:11.0"
        port.rename(other)
        (usb / "2-1").symlink_to(other, target_is_directory=True)
        must_fail(root)
    print("USB mapping passed, 2 positive cases and 5 negative cases")


if __name__ == "__main__":
    test()
