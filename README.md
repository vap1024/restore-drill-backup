# restore-drill

A standard-library Python package for proving that a saved file copy can be restored and verified byte-for-byte. It creates local snapshots only; it does not connect to external systems.

## The three ideas

1. **Append-only snapshots.** Each snapshot is stored under `snapshots/<id>/`, with copied regular files and a SHA-256 manifest. Existing ids are refused. Symlinks are recorded as skipped, and empty directories are not tracked.
2. **Restore drills.** Restore only accepts a missing or empty target. Verification reports missing files, size or hash mismatches, and extra files. A drill combines snapshot, restore, and verification.
3. **RESTORE-NOW runbook.** Generate a deterministic Markdown set of restore steps and commands from the newest manifest, ordered by manifest creation time and snapshot id.

## Install

```sh
python -m pip install .
```

Requires Python 3.11 or newer. The package has no runtime dependencies beyond the standard library.

## CLI

```sh
restore-drill snapshot --source SOURCE_DIR --store STORE_DIR [--id ID]
restore-drill restore --store STORE_DIR --snapshot ID --target RESTORE_DIR
restore-drill verify --store STORE_DIR --snapshot ID --target RESTORE_DIR
restore-drill drill --source SOURCE_DIR --store STORE_DIR --work WORK_DIR [--id ID]
restore-drill manifest --store STORE_DIR [--out FILE]
restore-drill list --store STORE_DIR
restore-drill demo
```

Commands emit JSON on success. Invalid input exits 2; a verification failure exits 3. `demo` uses only synthetic files.

## Library

```python
from restore_drill import snapshot, restore, verify, drill, write_restore_now

manifest = snapshot("source", "backup-store", "nightly-001")
restore("backup-store", "nightly-001", "restore-target")
report = verify("backup-store", "nightly-001", "restore-target")
print(report["ok"])
```

## Failure log / limitations

Symlinks are skipped and recorded; empty directories are not tracked. There is no encryption, compression, remote storage, or cloud client. Verification proves the restored copy matches the manifest; it cannot prove the manifest itself was not replaced together with the files. Keep a manifest copy elsewhere. A file that vanishes or changes size while snapshotting causes the operation to fail. Snapshot data is local and append-only through this API, but filesystem permissions and independent storage controls remain the operator's responsibility.

A restore that fails midway can leave a partial target directory behind; delete it and re-run the restore. Special files (FIFOs, sockets, devices) are not copied or recorded. Do not place the store inside the source tree you snapshot.

All included examples and reports use synthetic data; no live hosts, paths, or deployments are involved.
