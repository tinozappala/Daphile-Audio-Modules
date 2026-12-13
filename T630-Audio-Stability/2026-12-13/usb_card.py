"""Read the USB parent of an ALSA card. No writes, fixed bus number or serial output."""
from pathlib import Path
import json
import re


def map_card(root=Path("/"), card=3, controller="0000:00:10.0"):
    card_dir = root / "proc/asound" / f"card{int(card)}"
    endpoint = (card_dir / "usbbus").read_text().strip()
    if not re.fullmatch(r"[0-9]+/[0-9]+", endpoint):
        raise ValueError("Invalid ALSA endpoint")
    bus, dev = map(int, endpoint.split("/"))
    expected = (card_dir / "usbid").read_text().strip().lower()
    if not re.fullmatch(r"[a-f0-9]{4}:[a-f0-9]{4}", expected):
        raise ValueError("Invalid USB ID")
    pci = (root / "sys/bus/pci/devices" / controller).resolve(strict=True)
    matches = []
    for path in (root / "sys/bus/usb/devices").iterdir():
        if not re.fullmatch(r"[0-9]+-[0-9]+(?:\.[0-9]+)*", path.name):
            continue
        def read(name):
            return (path / name).read_text().strip()
        try:
            if (int(read("busnum")), int(read("devnum"))) != (bus, dev):
                continue
            if (read("idVendor") + ":" + read("idProduct")).lower() != expected:
                continue
            if not path.resolve(strict=True).is_relative_to(pci):
                continue
            matches.append(path.name)
        except FileNotFoundError:
            continue
    if len(matches) != 1 or (card_dir / "usbbus").read_text().strip() != endpoint:
        raise RuntimeError("Missing, ambiguous or changing USB endpoint")
    if (card_dir / "usbid").read_text().strip().lower() != expected:
        raise RuntimeError("USB identity changed")
    return dict(card=card, usb=endpoint, port=matches[0], pci=controller)


if __name__ == "__main__":
    print(json.dumps(map_card(), sort_keys=True))
