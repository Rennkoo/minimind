import json
import unittest

from check_samples import audit, reference_index


class PreflightTest(unittest.TestCase):
    def test_normalized_duplicate_preserves_first_line(self):
        rows = [json.dumps({"text": t}) for t in ["Ａ b", "A  b", "A b"]]
        result = audit(rows, "pretrain")
        self.assertEqual(result["unique_valid"], 1)
        self.assertEqual([e["first_line"] for e in result["examples"]], [1, 1])

    def test_invalid_records_do_not_abort(self):
        result = audit(["{", "[]", '{"text":" "}', '{"text":"ok"}'], "pretrain")
        self.assertEqual(result["unique_valid"], 1)
        self.assertEqual(sum(result["issues"].values()), 3)

    def test_turn_order(self):
        def row(*roles):
            return json.dumps({"conversations": [
                {"role": role, "content": "x"} for role in roles
            ]})
        result = audit([row("system", "user", "assistant"), row("assistant"),
                        row("user"), row("tool")], "sft")
        self.assertEqual(result["unique_valid"], 1)
        self.assertEqual(set(result["issues"]),
                         {"role_order", "missing_reply", "unsupported_tool_format"})

    def test_empty(self):
        self.assertEqual(audit([], "sft")["issues"], {"empty_file": 1})

    def test_split_overlap_retains_first_reference_line(self):
        index = reference_index(['{"text":"Ａ  B"}', '{"text":"A B"}'], "pretrain")
        result = audit(['{"text":"A B"}', '{"text":"other"}'], "pretrain", index)
        self.assertEqual(result["issues"], {"split_overlap": 1})
        self.assertEqual(result["examples"][0]["reference_line"], 1)
        self.assertEqual(result["unique_valid"], 1)
        self.assertNotIn("A B", str(result))

    def test_reference_cannot_silently_skip_corruption(self):
        for rows in [[], ["{"], ['{"text":""}']]:
            with self.assertRaises(ValueError):
                reference_index(rows, "pretrain")

    def test_sft_checks_entire_turn_sequence(self):
        def pair(answer):
            return json.dumps({"conversations": [
                {"role": "user", "content": "question"},
                {"role": "assistant", "content": answer}]})
        index = reference_index([pair("yes")], "sft")
        result = audit([pair("no"), pair("yes")], "sft", index)
        self.assertEqual(result["examples"], [
            {"line": 2, "issue": "split_overlap", "reference_line": 1}])


class DiskModeTest(unittest.TestCase):
    def test_index_parity_for_mixed_rows(self):
        import sqlite3
        from contextlib import closing
        from check_samples import make_indexes

        rows = ['{"text":" A "}', '{"text":"Ａ"}', '[]', '{"text":"B"}', '{"text":"C"}']
        train = ['{"text":"B"}', '{"text":"B"}']
        expected = audit(rows, "pretrain", reference_index(train, "pretrain"))
        with closing(sqlite3.connect("")) as db:
            ref, seen = make_indexes(db)
            reference_index(train, "pretrain", ref)
            self.assertEqual(audit(rows, "pretrain", ref, seen), expected)
            self.assertEqual(len(ref), 1)
            self.assertEqual(len(seen), 2)
            self.assertEqual(db.execute("SELECT min(length(digest)) FROM samples").fetchone(), (32,))

    def test_command_line_mode_exits_and_report_limit(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "rows.jsonl"
            data.write_text('{"text":"repeat"}\n' * 55, encoding="utf-8")
            cmd = [sys.executable, str(Path(__file__).with_name("check_samples.py")),
                   "pretrain", str(data), "--disk-index"]
            run = subprocess.run(cmd, capture_output=True)
            self.assertEqual(run.returncode, 1)
            result = json.loads(run.stdout)
            self.assertEqual(result["issues"], {"duplicate": 54})
            self.assertEqual(len(result["examples"]), 50)
