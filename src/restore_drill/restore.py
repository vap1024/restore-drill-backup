"""Restore and byte-level verification."""
import os
import shutil
from pathlib import Path
from .manifest import hash_file, load_manifest, path_value, validate_manifest_path


def restore(store_dir, snapshot_id, target_dir):
    store = path_value(store_dir, "store_dir")
    target = path_value(target_dir, "target_dir")
    manifest = load_manifest(store, snapshot_id)
    # Validate every path before creating target or writing anything.
    for item in manifest["files"]:
        validate_manifest_path(item["path"])
    if target.exists():
        if not target.is_dir() or any(target.iterdir()):
            raise ValueError("target_dir must not exist or must be an empty directory")
    else:
        target.mkdir(parents=True)
    source = store / "snapshots" / manifest["snapshot_id"] / "files"
    try:
        for item in manifest["files"]:
            rel = item["path"]
            src = source.joinpath(*rel.split("/"))
            dest = target.joinpath(*rel.split("/"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    except Exception:
        # The caller can discard a failed target; no snapshot data is mutated.
        raise
    return len(manifest["files"])


def verify(store_dir, snapshot_id, target_dir):
    manifest = load_manifest(store_dir, snapshot_id)
    target = path_value(target_dir, "target_dir")
    expected = {x["path"]: x for x in manifest["files"]}
    mismatches, missing, extra = [], [], []
    for name in sorted(expected):
        item = expected[name]
        path = target.joinpath(*name.split("/"))
        if not path.is_file() or path.is_symlink():
            missing.append({"path": name, "reason": "missing"})
            continue
        size = path.stat().st_size
        if size != item["size"]:
            mismatches.append({"path": name, "reason": "size_mismatch"})
        elif hash_file(path) != item["sha256"]:
            mismatches.append({"path": name, "reason": "sha256_mismatch"})
    if target.exists() and target.is_dir():
        for root, dirs, names in os.walk(target, followlinks=False):
            base = Path(root)
            for name in list(dirs):
                p = base / name
                if p.is_symlink():
                    rel = p.relative_to(target).as_posix()
                    if rel not in expected: extra.append({"path": rel, "reason": "extra"})
                    dirs.remove(name)
            for name in names:
                p = base / name
                rel = p.relative_to(target).as_posix()
                if rel not in expected: extra.append({"path": rel, "reason": "extra"})
    mismatches.sort(key=lambda x: (x["path"], x["reason"]))
    missing.sort(key=lambda x: x["path"]); extra.sort(key=lambda x: x["path"])
    checked = len(expected)
    ok = not mismatches and not missing and not extra and checked == manifest["file_count"]
    return {"ok": ok, "checked": checked, "mismatches": mismatches, "missing": missing, "extra": extra}
