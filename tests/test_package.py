import hashlib
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from restore_drill import snapshot, restore, verify, drill, write_restore_now


def tree(root):
    root.mkdir()
    (root / "z.txt").write_bytes(b"zeta")
    (root / "empty").write_bytes(b"")
    (root / "sub").mkdir()
    (root / "sub" / "a.bin").write_bytes(bytes([0, 1, 255]))


def make_snapshot(tmp_path, sid="s"):
    src = tmp_path / "src"
    tree(src)
    store = tmp_path / "store"
    manifest = snapshot(src, store, sid)
    return src, store, manifest


def test_manifest_exactness_sorted_sizes_and_independent_hashes(tmp_path):
    src, store, manifest = make_snapshot(tmp_path, "known")
    expected = []
    for path in sorted([p for p in src.rglob("*") if p.is_file()]):
        rel = path.relative_to(src).as_posix()
        content = path.read_bytes()
        expected.append({"path": rel, "size": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    assert manifest["files"] == expected
    assert manifest["file_count"] == len(expected) == 3
    assert manifest["total_bytes"] == sum(x["size"] for x in expected) == 7


def test_duplicate_snapshot_id_is_append_only(tmp_path):
    src, store, _ = make_snapshot(tmp_path, "same")
    with pytest.raises(ValueError, match="already exists"):
        snapshot(src, store, "same")


def test_partial_copy_failure_leaves_no_snapshot_or_temp_sibling(tmp_path, monkeypatch):
    src, store, _ = make_snapshot(tmp_path, "first")
    (src / "vanished.bin").write_bytes(b"will disappear")
    module = importlib.import_module("restore_drill.snapshot")
    original_open = Path.open

    def vanish_during_copy(path, *args, **kwargs):
        if path == src / "vanished.bin" and args and args[0] == "rb":
            raise FileNotFoundError("simulated source disappearance")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", vanish_during_copy)
    with pytest.raises(OSError, match="cannot snapshot source file vanished.bin"):
        snapshot(src, store, "failed")
    snapshots = store / "snapshots"
    assert not (snapshots / "failed").exists()
    assert not list(snapshots.glob(".failed.*"))


def test_symlink_is_skipped_and_target_is_not_copied(tmp_path):
    src, store, _ = make_snapshot(tmp_path)
    (src / "linked").symlink_to(src / "z.txt")
    manifest = snapshot(src, store, "with-link")
    assert {"path": "linked", "reason": "symlink"} in manifest["skipped"]
    assert not (store / "snapshots" / "with-link" / "files" / "linked").exists()


def restored_tree(tmp_path):
    _, store, _ = make_snapshot(tmp_path)
    target = tmp_path / "out"
    restore(store, "s", target)
    return store, target


def test_verify_flipped_byte_reports_named_mismatch(tmp_path):
    store, target = restored_tree(tmp_path)
    (target / "z.txt").write_bytes(b"zetX")
    report = verify(store, "s", target)
    assert report["ok"] is False
    assert {"path": "z.txt", "reason": "sha256_mismatch"} in report["mismatches"]


def test_verify_truncated_file_reports_named_size_mismatch(tmp_path):
    store, target = restored_tree(tmp_path)
    (target / "z.txt").write_bytes(b"z")
    report = verify(store, "s", target)
    assert report["ok"] is False
    assert {"path": "z.txt", "reason": "size_mismatch"} in report["mismatches"]


def test_verify_missing_file_reports_named_missing(tmp_path):
    store, target = restored_tree(tmp_path)
    (target / "z.txt").unlink()
    report = verify(store, "s", target)
    assert report["ok"] is False
    assert {"path": "z.txt", "reason": "missing"} in report["missing"]


def test_verify_extra_file_reports_named_extra(tmp_path):
    store, target = restored_tree(tmp_path)
    (target / "unexpected.txt").write_text("extra")
    report = verify(store, "s", target)
    assert report["ok"] is False
    assert {"path": "unexpected.txt", "reason": "extra"} in report["extra"]


@pytest.mark.parametrize("bad_path", ["../escape"])
def test_tampered_parent_manifest_path_rejected_before_writes(tmp_path, bad_path):
    _, store, _ = make_snapshot(tmp_path)
    mf = store / "snapshots" / "s" / "manifest.json"
    data = json.loads(mf.read_text())
    data["files"][0]["path"] = bad_path
    mf.write_text(json.dumps(data))
    target = tmp_path / "new"
    with pytest.raises(ValueError, match="unsafe manifest path"):
        restore(store, "s", target)
    assert not target.exists() or list(target.rglob("*")) == []


def test_tampered_absolute_manifest_path_rejected_before_writes(tmp_path):
    _, store, _ = make_snapshot(tmp_path)
    mf = store / "snapshots" / "s" / "manifest.json"
    data = json.loads(mf.read_text())
    data["files"][0]["path"] = "/tmp/escape"
    mf.write_text(json.dumps(data))
    target = tmp_path / "new"
    with pytest.raises(ValueError, match="unsafe manifest path"):
        restore(store, "s", target)
    assert not target.exists() or list(target.rglob("*")) == []


def test_restore_refuses_nonempty_target(tmp_path):
    _, store, _ = make_snapshot(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep").touch()
    with pytest.raises(ValueError, match="empty"):
        restore(store, "s", target)
    assert (target / "keep").exists()


def test_restore_allows_existing_empty_target(tmp_path):
    _, store, manifest = make_snapshot(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    assert restore(store, "s", target) == manifest["file_count"]
    assert verify(store, "s", target)["ok"]


@pytest.mark.parametrize("sid", ["..", "a/b", "", "has space"])
def test_invalid_snapshot_ids_rejected(tmp_path, sid):
    src = tmp_path / "src"
    tree(src)
    with pytest.raises((ValueError, TypeError), match="snapshot_id"):
        snapshot(src, tmp_path / "store", sid)


def test_restore_now_contains_manifest_id_and_counts_and_is_deterministic(tmp_path):
    _, store, manifest = make_snapshot(tmp_path, "restore-now-id")
    first = write_restore_now(store)
    first_bytes = Path(first["path"]).read_bytes()
    assert b"restore-now-id" in first_bytes
    assert f"Files: {manifest['file_count']}".encode() in first_bytes
    assert f"Bytes: {manifest['total_bytes']}".encode() in first_bytes
    second = write_restore_now(store)
    assert Path(second["path"]).read_bytes() == first_bytes


def test_latest_snapshot_uses_created_utc_not_directory_mtime(tmp_path):
    src = tmp_path / "src"
    tree(src)
    store = tmp_path / "store"
    snapshot(src, store, "older")
    snapshot(src, store, "newer")
    for sid, created in (("older", "2024-01-01T00:00:00Z"), ("newer", "2025-01-01T00:00:00Z")):
        path = store / "snapshots" / sid
        mf = path / "manifest.json"
        data = json.loads(mf.read_text())
        data["created_utc"] = created
        mf.write_text(json.dumps(data))
    os.utime(store / "snapshots" / "older", (2_000_000_000, 2_000_000_000))
    assert write_restore_now(store)["snapshot_id"] == "newer"


def test_manifest_cli_empty_store_returns_two_with_error(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run([sys.executable, "-m", "restore_drill.cli", "manifest", "--store", str(tmp_path / "empty")], env=env, capture_output=True, text=True)
    assert result.returncode == 2
    assert result.stderr.startswith("error:")


def test_listing_and_latest_skip_leftover_dot_directory(tmp_path):
    root = Path(__file__).resolve().parents[1]
    src = tmp_path / "src"
    tree(src)
    store = tmp_path / "store"
    snapshot(src, store, "valid")
    leftover = store / "snapshots" / ".valid.abcd"
    leftover.mkdir()
    (leftover / "manifest.json").write_text('{"snapshot_id":', encoding="utf-8")

    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run([sys.executable, "-m", "restore_drill.cli", "list", "--store", str(store)], env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert [item["snapshot_id"] for item in json.loads(result.stdout)] == ["valid"]
    assert write_restore_now(store)["snapshot_id"] == "valid"


def test_manifest_cli_leftover_temp_directory_is_empty_store(tmp_path):
    root = Path(__file__).resolve().parents[1]
    snapshots = tmp_path / "store" / "snapshots"
    leftover = snapshots / ".in-progress.xxxx"
    leftover.mkdir(parents=True)
    (leftover / "manifest.json").write_text("{partial", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run([sys.executable, "-m", "restore_drill.cli", "manifest", "--store", str(tmp_path / "store")], env=env, capture_output=True, text=True)
    assert result.returncode == 2
    assert result.stderr.startswith("error:")


def test_cli_snapshot_success_returns_zero(tmp_path):
    root = Path(__file__).resolve().parents[1]
    src = tmp_path / "src"
    tree(src)
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run([sys.executable, "-m", "restore_drill.cli", "snapshot", "--source", str(src), "--store", str(tmp_path / "store"), "--id", "s"], env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert json.loads(result.stdout)["snapshot_id"] == "s"


def test_cli_verify_tampered_restore_returns_three(tmp_path):
    root = Path(__file__).resolve().parents[1]
    src = tmp_path / "src"
    tree(src)
    store, target = tmp_path / "store", tmp_path / "target"
    snapshot(src, store, "s")
    restore(store, "s", target)
    (target / "z.txt").write_text("bad")
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run([sys.executable, "-m", "restore_drill.cli", "verify", "--store", str(store), "--snapshot", "s", "--target", str(target)], env=env, capture_output=True, text=True)
    assert result.returncode == 3
    assert json.loads(result.stdout)["ok"] is False


def test_cli_verify_unknown_snapshot_returns_two_without_traceback(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run([sys.executable, "-m", "restore_drill.cli", "verify", "--store", str(tmp_path), "--snapshot", "unknown", "--target", str(tmp_path / "out")], env=env, capture_output=True, text=True)
    assert result.returncode == 2
    assert result.stderr.startswith("error:")
    assert "Traceback" not in result.stderr


def test_cli_drill_full_flow_returns_zero(tmp_path):
    root = Path(__file__).resolve().parents[1]
    src = tmp_path / "src"
    tree(src)
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run([sys.executable, "-m", "restore_drill.cli", "drill", "--source", str(src), "--store", str(tmp_path / "store"), "--work", str(tmp_path / "work"), "--id", "drill-id"], env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert json.loads(result.stdout)["ok"] is True


def test_cli_list_orders_by_created_utc(tmp_path):
    root = Path(__file__).resolve().parents[1]
    src = tmp_path / "src"
    tree(src)
    store = tmp_path / "store"
    snapshot(src, store, "late")
    snapshot(src, store, "early")
    for sid, created in (("late", "2025-01-01T00:00:00Z"), ("early", "2024-01-01T00:00:00Z")):
        mf = store / "snapshots" / sid / "manifest.json"
        data = json.loads(mf.read_text())
        data["created_utc"] = created
        mf.write_text(json.dumps(data))
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run([sys.executable, "-m", "restore_drill.cli", "list", "--store", str(store)], env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert [x["snapshot_id"] for x in json.loads(result.stdout)] == ["early", "late"]


def test_snapshot_rejects_boolean_source_with_field_name(tmp_path):
    with pytest.raises(TypeError, match="source_dir"):
        snapshot(True, tmp_path / "store")


def test_snapshot_rejects_non_path_store_with_field_name(tmp_path):
    src = tmp_path / "src"
    tree(src)
    with pytest.raises(TypeError, match="store_dir"):
        snapshot(src, True)


def test_restore_rejects_non_string_snapshot_id_with_field_name(tmp_path):
    with pytest.raises(TypeError, match="snapshot_id"):
        restore(tmp_path / "store", True, tmp_path / "target")


def test_empty_nested_and_binary_files_round_trip(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "empty").write_bytes(b"")
    (src / "nested").mkdir()
    payload = bytes(range(256))
    (src / "nested" / "binary.dat").write_bytes(payload)
    store = tmp_path / "store"
    manifest = snapshot(src, store, "roundtrip")
    target = tmp_path / "target"
    assert restore(store, "roundtrip", target) == 2
    assert (target / "empty").read_bytes() == b""
    assert (target / "nested" / "binary.dat").read_bytes() == payload
    assert verify(store, "roundtrip", target)["ok"]


def test_demo_reproduces_committed_and_names_one_mismatch():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, str(root / "examples" / "run_demo.py")], capture_output=True, text=True, check=True)
    committed = (root / "examples" / "demo_report.md").read_text()
    assert result.stdout == committed
    report = json.loads(result.stdout.split("```json\n", 1)[1].split("\n```", 1)[0])
    assert len(report["after_tampering"]["mismatches"]) == 1
    assert report["after_tampering"]["mismatches"][0]["path"] == "notes.txt"


def test_drill_api_reports_verified_counts(tmp_path):
    src = tmp_path / "src"
    tree(src)
    result = drill(src, tmp_path / "store", tmp_path / "work", "api-drill")
    assert result["ok"] is True
    assert result["file_count"] == 3 and result["total_bytes"] == 7
    assert result["verify"]["checked"] == 3


def test_manifest_file_is_json_and_matches_return_value(tmp_path):
    _, store, manifest = make_snapshot(tmp_path)
    saved = json.loads((store / "snapshots" / "s" / "manifest.json").read_text())
    assert saved == manifest


def test_verify_clean_restore_checks_all_manifest_files(tmp_path):
    store, target = restored_tree(tmp_path)
    result = verify(store, "s", target)
    assert result["ok"] is True
    assert result["checked"] == 3
    assert result["mismatches"] == result["missing"] == result["extra"] == []


def test_snapshot_records_zero_byte_file(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "zero").touch()
    manifest = snapshot(src, tmp_path / "store", "empty-file")
    assert manifest["files"] == [{"path": "zero", "size": 0, "sha256": hashlib.sha256(b"").hexdigest()}]


def test_snapshot_rejects_existing_id_without_changing_first_manifest(tmp_path):
    src, store, original = make_snapshot(tmp_path, "fixed")
    manifest_path = store / "snapshots" / "fixed" / "manifest.json"
    before = manifest_path.read_bytes()
    with pytest.raises(ValueError):
        snapshot(src, store, "fixed")
    assert manifest_path.read_bytes() == before
    assert json.loads(before) == original
