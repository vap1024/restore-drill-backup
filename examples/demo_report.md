# Synthetic demo report

The initial restore matches all four files. After one byte is flipped in `notes.txt`, verification reports one mismatch.

```json
{
  "after_tampering": {
    "checked": 4,
    "extra": [],
    "mismatches": [
      {
        "path": "notes.txt",
        "reason": "sha256_mismatch"
      }
    ],
    "missing": [],
    "ok": false
  },
  "initial": {
    "checked": 4,
    "extra": [],
    "mismatches": [],
    "missing": [],
    "ok": true
  }
}
```
