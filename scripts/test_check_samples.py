import json
import unittest

from check_samples import audit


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
