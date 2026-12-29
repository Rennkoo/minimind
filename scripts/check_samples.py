"""Read-only preflight for plain text and simple conversational JSONL."""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing, nullcontext
import sys
import unicodedata
from collections import Counter


def normalize(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("empty_content")
    return " ".join(unicodedata.normalize("NFKC", value).split())


def key(row, mode):
    if not isinstance(row, dict):
        raise ValueError("not_object")
    if mode == "pretrain":
        return normalize(row.get("text"))
    messages = row.get("conversations")
    if not isinstance(messages, list) or not messages:
        raise ValueError("missing_conversations")
    result = []
    expected = "user"
    for i, msg in enumerate(messages):
        if not isinstance(msg, dict):
            raise ValueError("invalid_message")
        if msg.get("tools") or msg.get("tool_calls") or msg.get("role") == "tool":
            raise ValueError("unsupported_tool_format")
        role = msg.get("role")
        if i == 0 and role == "system":
            pass
        elif role != expected:
            raise ValueError("role_order")
        else:
            expected = "assistant" if role == "user" else "user"
        result.append((role, normalize(msg.get("content"))))
    if result[-1][0] != "assistant":
        raise ValueError("missing_reply")
    return tuple(result)


class DiskIndex:
    """Bound SQLite's page cache and store only digests and first line numbers."""

    def __init__(self, db, split):
        self.db = db
        self.split = split
        self.size = 0

    def setdefault(self, item, line):
        digest = fingerprint(item)
        cursor = self.db.execute(
            "INSERT INTO samples VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            (self.split, digest, line),
        )
        if cursor.rowcount:
            self.size += 1
            return line
        return self._lookup(digest)

    def _lookup(self, digest):
        row = self.db.execute(
            "SELECT line FROM samples WHERE split=? AND digest=?",
            (self.split, digest),
        ).fetchone()
        return row[0] if row else None

    def get(self, item):
        return self._lookup(fingerprint(item))

    def __len__(self):
        return self.size


def fingerprint(item):
    # Structured encoding keeps role and message boundaries unambiguous.
    payload = json.dumps(item, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("ascii")).digest()


def make_indexes(db):
    if db is None:
        return {}, {}
    db.execute("PRAGMA cache_size=-2048")
    db.execute("CREATE TABLE samples (split INTEGER, digest BLOB, line INTEGER, "
               "PRIMARY KEY (split, digest)) WITHOUT ROWID")
    return DiskIndex(db, 0), DiskIndex(db, 1)


def reference_index(lines, mode, index=None):
    """Fail closed on a malformed reference so overlap cannot be understated."""
    index = {} if index is None else index
    for number, line in enumerate(lines, 1):
        try:
            item = key(json.loads(line), mode)
        except (ValueError, RecursionError):
            raise ValueError(f"Invalid reference at line {number}") from None
        index.setdefault(item, number)
    if not index:
        raise ValueError("Empty reference file")
    return index


def audit(lines, mode, reference=None, seen=None):
    seen = {} if seen is None else seen
    counts, examples = Counter(), []
    total = 0
    for total, line in enumerate(lines, 1):
        try:
            item = key(json.loads(line), mode)
            original = reference.get(item) if reference is not None else None
            if original is not None:
                reason = "split_overlap"
                extra = {"reference_line": original}
            else:
                first = seen.setdefault(item, total)
                if first == total:
                    continue
                reason = "duplicate"
                extra = {"first_line": first}
        except (json.JSONDecodeError, RecursionError):
            reason, extra = "invalid_json", {}
        except ValueError as exc:
            reason, extra = str(exc) if str(exc).isidentifier() else "invalid_json", {}
        counts[reason] += 1
        if len(examples) < 50:
            examples.append(dict(line=total, issue=reason, **extra))
    if not total:
        counts["empty_file"] = 1
    return dict(rows=total, unique_valid=len(seen), issues=dict(counts), examples=examples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples from the repository root
  python scripts/check_samples.py pretrain dataset/pretrain_demo.jsonl
  python scripts/check_samples.py sft valid.jsonl --against train.jsonl --disk-index

For small files open scripts/review_samples.html locally.
Exit 0 passes, 1 indicates findings, 2 indicates an input or usage error.""",
    )
    parser.add_argument("mode", choices=["pretrain", "sft"])
    parser.add_argument("file", help="UTF-8 JSONL file to check.")
    parser.add_argument("--against", metavar="TRAIN.jsonl",
                        help="Flag normalized exact matches against a training split. "
                             "Overlap takes priority over within-file duplicates.")
    parser.add_argument("--disk-index", action="store_true",
                        help="Use a temporary SQLite index for large inputs. "
                             "Only digests and line numbers are stored.")
    args = parser.parse_args()
    try:
        # SQLite uses a private temporary database for an empty filename.
        with (closing(sqlite3.connect("")) if args.disk_index else nullcontext()) as db:
            reference, seen = make_indexes(db)
            if args.against:
                with open(args.against, encoding="utf-8-sig") as train:
                    reference_index(train, args.mode, reference)
            with open(args.file, encoding="utf-8-sig") as stream:
                result = audit(stream, args.mode, reference, seen)
    except sqlite3.Error:
        parser.error("Temporary SQLite index unavailable. Check temporary disk space.")
    except (OSError, UnicodeError):
        parser.error("Cannot read UTF-8 input")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(int(bool(result["issues"])))
