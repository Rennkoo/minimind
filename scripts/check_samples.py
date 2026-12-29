"""Read-only preflight for plain text and simple conversational JSONL."""
import argparse
import json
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


def reference_index(lines, mode):
    """Fail closed on a malformed reference so overlap cannot be understated."""
    index = {}
    for number, line in enumerate(lines, 1):
        try:
            item = key(json.loads(line), mode)
        except (ValueError, RecursionError):
            raise ValueError(f"Invalid reference at line {number}") from None
        index.setdefault(item, number)
    if not index:
        raise ValueError("Empty reference file")
    return index


def audit(lines, mode, reference=None):
    seen, counts, examples = {}, Counter(), []
    total = 0
    for total, line in enumerate(lines, 1):
        try:
            item = key(json.loads(line), mode)
            if reference is not None and item in reference:
                reason = "split_overlap"
                extra = {"reference_line": reference[item]}
            elif item not in seen:
                seen[item] = total
                continue
            else:
                reason = "duplicate"
                extra = {"first_line": seen[item]}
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["pretrain", "sft"])
    parser.add_argument("file")
    parser.add_argument("--against", metavar="TRAIN.jsonl",
                        help="Flag normalized exact matches against a training split. "
                             "Overlap takes priority over within-file duplicates.")
    args = parser.parse_args()
    try:
        index = None
        if args.against:
            with open(args.against, encoding="utf-8-sig") as train:
                index = reference_index(train, args.mode)
        with open(args.file, encoding="utf-8-sig") as stream:
            result = audit(stream, args.mode, index)
    except (OSError, UnicodeError):
        parser.error("Cannot read UTF-8 input")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(int(bool(result["issues"])))
