"""Append-only snapshot creation."""
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from .manifest import build_manifest, hash_file, path_value, validate_id


def snapshot(source_dir, store_dir, snapshot_id=None):
    source = path_value(source_dir, "source_dir")
    store = path_value(store_dir, "store_dir")
    if not source.is_dir():
        raise ValueError(f"source_dir must be an existing directory: {source}")
    if snapshot_id is None:
        sid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    else:
        sid = validate_id(snapshot_id)
    snapshots = store / "snapshots"
    snapshots.mkdir(parents=True, exist_ok=True)
    final = snapshots / sid
    if final.exists():
        raise ValueError(f"snapshot already exists: {sid}")
    temp = Path(tempfile.mkdtemp(prefix=f".{sid}.", dir=snapshots))
    try:
        files_dir = temp / "files"
        files_dir.mkdir()
        entries, skipped = [], []
        for root, dirs, names in os.walk(source, followlinks=False):
            root_path = Path(root)
            dirs[:] = sorted(dirs)
            for d in list(dirs):
                candidate = root_path / d
                if candidate.is_symlink():
                    rel = candidate.relative_to(source).as_posix()
                    skipped.append({"path": rel, "reason": "symlink"})
                    dirs.remove(d)
            for name in sorted(names):
                src = root_path / name
                rel = src.relative_to(source).as_posix()
                if src.is_symlink():
                    skipped.append({"path": rel, "reason": "symlink"})
                    continue
                if not src.is_file():
                    continue
                before = src.stat().st_size
                dest = files_dir.joinpath(*rel.split("/"))
                dest.parent.mkdir(parents=True, exist_ok=True)
                digest = __import__("hashlib").sha256()
                copied = 0
                try:
                    with src.open("rb") as inp, dest.open("xb") as out:
                        while True:
                            block = inp.read(1024 * 1024)
                            if not block: break
                            out.write(block); digest.update(block); copied += len(block)
                    if copied != before or src.stat().st_size != before:
                        raise OSError(f"source file changed during copy: {rel}")
                except OSError as exc:
                    raise OSError(f"cannot snapshot source file {rel}: {exc}") from exc
                entries.append({"path": rel, "size": copied, "sha256": digest.hexdigest()})
        manifest = build_manifest(sid, entries, skipped)
        (temp / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        if final.exists():
            raise ValueError(f"snapshot already exists: {sid}")
        temp.rename(final)
        return manifest
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
