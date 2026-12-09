"""Manifest creation, loading, and validation."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

_ID = re.compile(r"[A-Za-z0-9._-]+\Z")


def path_value(value, field):
    if not isinstance(value, (str, os.PathLike)):
        raise TypeError(f"{field} must be str or os.PathLike")
    try:
        return Path(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} is invalid") from exc


def validate_id(value):
    if not isinstance(value, str):
        raise TypeError("snapshot_id must be str")
    if value in (".", "..") or not _ID.fullmatch(value):
        raise ValueError("snapshot_id must match [A-Za-z0-9._-]+ and cannot be . or ..")
    return value


def hash_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_manifest(snapshot_id, files, skipped=(), created_utc=None):
    validate_id(snapshot_id)
    entries = sorted(files, key=lambda item: item["path"])
    for entry in entries:
        p = entry.get("path")
        if not isinstance(p, str):
            raise ValueError("manifest file path must be str")
        validate_manifest_path(p)
        if type(entry.get("size")) is not int or entry["size"] < 0:
            raise ValueError(f"invalid size for {p}")
        if not isinstance(entry.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise ValueError(f"invalid sha256 for {p}")
    now = created_utc or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return {"snapshot_id": snapshot_id, "created_utc": now, "file_count": len(entries),
            "total_bytes": sum(x["size"] for x in entries), "files": entries,
            "skipped": sorted(skipped, key=lambda x: x["path"])}


def validate_manifest_path(path):
    p = PurePosixPath(path)
    if p.is_absolute() or ".." in p.parts or not path or "\\" in path:
        raise ValueError(f"unsafe manifest path: {path!r}")
    return p


def load_manifest(store_dir, snapshot_id):
    store = path_value(store_dir, "store_dir")
    sid = validate_id(snapshot_id)
    filename = store / "snapshots" / sid / "manifest.json"
    try:
        data = json.loads(filename.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"unknown snapshot id: {sid}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read manifest for snapshot {sid}: {exc}") from exc
    validate_manifest(data, sid)
    return data


def validate_manifest(data, expected_id=None):
    if not isinstance(data, dict):
        raise ValueError("manifest must be an object")
    required = ("snapshot_id", "created_utc", "file_count", "total_bytes", "files")
    if any(k not in data for k in required):
        raise ValueError("manifest is missing required fields")
    validate_id(data["snapshot_id"])
    if expected_id is not None and data["snapshot_id"] != expected_id:
        raise ValueError("manifest snapshot_id does not match directory")
    if type(data["file_count"]) is not int or type(data["total_bytes"]) is not int:
        raise ValueError("manifest counts must be integers")
    if not isinstance(data["files"], list) or data["file_count"] != len(data["files"]):
        raise ValueError("manifest file_count does not match files")
    seen = set()
    for item in data["files"]:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ValueError("manifest file entry must include path")
        validate_manifest_path(item["path"])
        if item["path"] in seen:
            raise ValueError(f"duplicate manifest path: {item['path']}")
        seen.add(item["path"])
        if type(item.get("size")) is not int or item["size"] < 0:
            raise ValueError(f"invalid size for {item['path']}")
        if not isinstance(item.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
            raise ValueError(f"invalid sha256 for {item['path']}")
    if sum(x["size"] for x in data["files"]) != data["total_bytes"]:
        raise ValueError("manifest total_bytes does not match files")
    return data
