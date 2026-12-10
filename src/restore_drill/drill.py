"""One-call drills and human restore runbooks."""
import json
import os
import tempfile
from pathlib import Path
from .manifest import path_value
from .snapshot import snapshot
from .restore import restore, verify


def drill(source_dir, store_dir, work_dir, snapshot_id=None):
    work = path_value(work_dir, "work_dir")
    work.mkdir(parents=True, exist_ok=True)
    manifest = snapshot(source_dir, store_dir, snapshot_id)
    target = work / f"restore-{manifest['snapshot_id']}"
    if target.exists():
        raise ValueError(f"drill target already exists: {target}")
    count = restore(store_dir, manifest["snapshot_id"], target)
    report = verify(store_dir, manifest["snapshot_id"], target)
    return {"snapshot_id": manifest["snapshot_id"], "file_count": manifest["file_count"],
            "total_bytes": manifest["total_bytes"], "restored_file_count": count, "verify": report, "ok": report["ok"]}


def latest_snapshot(store_dir):
    store = path_value(store_dir, "store_dir")
    root = store / "snapshots"
    if not root.is_dir(): raise ValueError("store has no snapshots")
    found = []
    from .manifest import validate_manifest
    for path in root.iterdir():
        if not path.is_dir() or path.name.startswith("."):
            continue
        try:
            data = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
            validate_manifest(data, path.name)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
        found.append(data)
    if not found: raise ValueError("store has no snapshots")
    return max(found, key=lambda m: (m["created_utc"], m["snapshot_id"]))


def write_restore_now(store_dir, out_path=None):
    store = path_value(store_dir, "store_dir")
    manifest = latest_snapshot(store)
    sid = manifest["snapshot_id"]
    out = path_value(out_path, "out_path") if out_path is not None else store / "RESTORE-NOW.md"
    content = (f"# RESTORE-NOW\n\nSnapshot: `{sid}`\n\n"
        f"- Created: `{manifest['created_utc']}`\n- Files: {manifest['file_count']}\n- Bytes: {manifest['total_bytes']}\n\n"
        "## Restore procedure\n\n1. Pick this snapshot and confirm its manifest.\n"
        "2. Restore its files into a fresh directory.\n3. Verify every restored file and check for extras.\n"
        "4. Only after verification succeeds, put the files back into place.\n\n"
        "```sh\nrestore-drill restore --store STORE_DIR --snapshot " + sid + " --target RESTORE_DIR\n"
        "restore-drill verify --store STORE_DIR --snapshot " + sid + " --target RESTORE_DIR\n```\n")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return {"path": str(out), "snapshot_id": sid}
