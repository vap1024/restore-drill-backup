"""Deterministic synthetic demonstration rendering."""
import json
import tempfile
from pathlib import Path
from .drill import drill
from .restore import verify


def render_demo():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp); source = root / "source"; source.mkdir()
        (source / "notes.txt").write_text("sample notes\n", encoding="utf-8")
        (source / "empty.txt").write_bytes(b"")
        (source / "nested").mkdir(); (source / "nested" / "record.txt").write_text("nested sample\n", encoding="utf-8")
        (source / "binary.dat").write_bytes(bytes([0, 1, 2, 127, 128, 255]))
        report = drill(source, root / "store", root / "work", "demo")
        target = root / "work" / "restore-demo"
        with (target / "notes.txt").open("r+b") as f:
            data = f.read(); f.seek(0); f.write(bytes([data[0] ^ 1]) + data[1:])
        tampered = verify(root / "store", "demo", target)
    clean = {"ok": report["ok"], "checked": report["verify"]["checked"], "mismatches": report["verify"]["mismatches"], "missing": [], "extra": []}
    return ("# Synthetic demo report\n\n"
            "The initial restore matches all four files. After one byte is flipped in `notes.txt`, verification reports one mismatch.\n\n"
            "```json\n" + json.dumps({"initial": clean, "after_tampering": tampered}, sort_keys=True, indent=2) + "\n```\n")


def main():
    print(render_demo(), end="")
