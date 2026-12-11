"""Command line interface."""
import argparse
import json
import sys
from .snapshot import snapshot
from .restore import restore, verify
from .drill import drill, write_restore_now
from .manifest import path_value
from .demo import render_demo


def parser():
    p = argparse.ArgumentParser(prog="restore-drill")
    sub = p.add_subparsers(dest="command", required=True)
    q = sub.add_parser("snapshot"); q.add_argument("--source", required=True); q.add_argument("--store", required=True); q.add_argument("--id")
    q = sub.add_parser("restore"); q.add_argument("--store", required=True); q.add_argument("--snapshot", required=True); q.add_argument("--target", required=True)
    q = sub.add_parser("verify"); q.add_argument("--store", required=True); q.add_argument("--snapshot", required=True); q.add_argument("--target", required=True)
    q = sub.add_parser("drill"); q.add_argument("--source", required=True); q.add_argument("--store", required=True); q.add_argument("--work", required=True); q.add_argument("--id")
    q = sub.add_parser("manifest"); q.add_argument("--store", required=True); q.add_argument("--out")
    q = sub.add_parser("list"); q.add_argument("--store", required=True)
    sub.add_parser("demo")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "snapshot":
            m = snapshot(args.source, args.store, args.id)
            result = {"snapshot_id": m["snapshot_id"], "file_count": m["file_count"], "total_bytes": m["total_bytes"], "skipped_count": len(m["skipped"])}
        elif args.command == "restore":
            result = {"restored_file_count": restore(args.store, args.snapshot, args.target)}
        elif args.command == "verify":
            result = verify(args.store, args.snapshot, args.target)
            print(json.dumps(result, sort_keys=True)); return 0 if result["ok"] else 3
        elif args.command == "drill":
            result = drill(args.source, args.store, args.work, args.id)
            print(json.dumps(result, sort_keys=True)); return 0 if result["ok"] else 3
        elif args.command == "manifest":
            result = write_restore_now(args.store, args.out)
        elif args.command == "list":
            from .drill import latest_snapshot
            from .manifest import validate_manifest
            from pathlib import Path
            root = path_value(args.store, "store_dir") / "snapshots"
            items = []
            if root.is_dir():
                import json as _json
                for directory in root.iterdir():
                    if not directory.is_dir() or directory.name.startswith("."):
                        continue
                    file = directory / "manifest.json"
                    try:
                        m = _json.loads(file.read_text(encoding="utf-8"))
                        validate_manifest(m, directory.name)
                    except (OSError, ValueError, TypeError, _json.JSONDecodeError):
                        continue
                    items.append({k: m[k] for k in ("snapshot_id", "created_utc", "file_count", "total_bytes")})
            result = sorted(items, key=lambda m: (m["created_utc"], m["snapshot_id"]))
        else:
            print(render_demo(), end=""); return 0
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ValueError, TypeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
