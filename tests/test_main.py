import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from main import ROOT, read_inquiry, validate, mock_analyze, process_batch, write_output, analyse


def response(content, reason="stop"):
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason=reason, message=SimpleNamespace(content=content))])


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.rows = read_inquiry(ROOT / "data/inquiries.csv")
        self.valid = mock_analyze(self.rows[0][1])

    def check_csv(self, text):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "test.csv"
            p.write_text(text, encoding="utf-8-sig")
            return read_inquiry(p)

    def test_read(self):
        self.assertEqual(len(self.rows), 6)
        self.assertEqual(self.check_csv('id,inquiry\n1,"a,b"\n'), [("1", "a,b")])

    def test_missing_columns(self):
        with self.assertRaises(ValueError):
            self.check_csv("id,text\n1,a\n")

    def test_duplicate_id(self):
        with self.assertRaises(ValueError):
            self.check_csv("id,inquiry\n1,a\n1,b\n")

    def test_empty_id(self):
        with self.assertRaises(ValueError):
            self.check_csv("id,inquiry\n ,a\n")

    def test_valid_json(self):
        self.assertEqual(validate(json.dumps(self.valid)), self.valid)

    def test_malformed_json(self):
        with self.assertRaises(ValueError):
            validate("not json")

    def test_missing_field(self):
        data = dict(self.valid)
        del data["summary"]
        with self.assertRaises(ValueError):
            validate(json.dumps(data))

    def test_extra_field(self):
        with self.assertRaises(ValueError):
            validate(json.dumps(dict(self.valid, extra=1)))

    def test_invalid_category(self):
        for category in ("invalid", [], None):
            with self.subTest(category=category), self.assertRaises(ValueError):
                validate(json.dumps(dict(self.valid, category=category)))

    def test_invalid_numbers(self):
        for field in ("budget_cny", "booth_size_sqm"):
            for value in (-1, 0, True, "36", float("inf"), float("nan")):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    validate(json.dumps(dict(self.valid, **{field: value})))

    def test_invalid_follow_up(self):
        for value in ("true", 1, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(json.dumps(dict(self.valid, requires_follow_up=value)))

    def test_invalid_text_fields(self):
        for patch in ({"requirements": "electricity"}, {"requirements": [""]}, {"summary": " "}, {"company_name": 42}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate(json.dumps(dict(self.valid, **patch)))

    def test_all_mock_fixtures(self):
        for identifier, inquiry in self.rows:
            with self.subTest(identifier=identifier):
                result = mock_analyze(inquiry)
                self.assertEqual(validate(json.dumps(result)), result)

    def test_extraction_policy_fixtures(self):
        self.assertIsNone(self.valid["company_name"])
        self.assertEqual(self.valid["budget_cny"], 50000)
        self.assertEqual(mock_analyze(self.rows[1][1])["location"], "上海")
        foreign = mock_analyze(self.rows[2][1])
        self.assertIsNone(foreign["budget_cny"])
        self.assertIsNone(foreign["location"])
        self.assertFalse(mock_analyze(self.rows[4][1])["requires_follow_up"])

    def test_unknown_fixture(self):
        with self.assertRaises(ValueError):
            mock_analyze("not in fixtures")

    def test_retry_invalid_response(self):
        for invalid in (response("not json"), response("   "), response("{}", "length")):
            with self.subTest(invalid=invalid):
                client = Mock()
                client.chat.completions.create.side_effect = [invalid, response(json.dumps(self.valid))]
                self.assertEqual(analyse(client, "deepseek-flash", "prompt", "text"), self.valid)
                self.assertEqual(client.chat.completions.create.call_count, 2)
                kwargs = client.chat.completions.create.call_args.kwargs
                self.assertEqual(kwargs["response_format"], {"type": "json_object"})
                self.assertEqual(kwargs["extra_body"], {"thinking": {"type": "disabled"}})

    def test_retry_exhausted(self):
        client = Mock()
        client.chat.completions.create.return_value = response(" ")
        with self.assertRaises(ValueError):
            analyse(client, "deepseek-flash", "prompt", "text")
        self.assertEqual(client.chat.completions.create.call_count, 2)

    def test_api_failure_not_retried_by_business_layer(self):
        client = Mock()
        client.chat.completions.create.side_effect = RuntimeError("simulated permanent API failure")
        with self.assertRaises(RuntimeError):
            analyse(client, "deepseek-flash", "prompt", "text")
        self.assertEqual(client.chat.completions.create.call_count, 1)

    def test_batch_failure_isolation(self):
        rows = self.rows[:2] + [("bad", "unknown")] + self.rows[2:]
        with contextlib.redirect_stdout(io.StringIO()):
            results = process_batch(rows, mock_analyze)
        self.assertEqual([r["status"] for r in results], ["ok", "ok", "error", "ok", "ok", "ok", "ok"])
        self.assertEqual(results[2]["error"], "ValueError")

    def test_debug_does_not_store_raw_exception(self):
        def fail(_):
            raise RuntimeError("SECRET_VALUE")
        stderr = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            results = process_batch([("x", "test")], fail, debug=True)
        self.assertEqual(results[0]["error"], "RuntimeError")
        self.assertNotIn("SECRET_VALUE", json.dumps(results))
        self.assertIn("RuntimeError", stderr.getvalue())
        self.assertNotIn("SECRET_VALUE", stderr.getvalue())

    def test_output_json(self):
        with contextlib.redirect_stdout(io.StringIO()):
            results = process_batch(self.rows + [("bad", "")], mock_analyze)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "nested/out.json"
            payload = write_output(path, results, "mock", None)
            self.assertEqual((payload["successful"], payload["failed"]), (6, 1))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), payload)

    def test_cli_mock_from_other_directory(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "out.json"
            run = subprocess.run([sys.executable, str(ROOT / "main.py"), "--mock", "--output", str(output)], cwd=d, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual((payload["mode"], payload["successful"], payload["failed"]), ("mock", 6, 0))

    def test_cli_nonzero_on_failed_row(self):
        with tempfile.TemporaryDirectory() as d:
            source, output = Path(d) / "in.csv", Path(d) / "out.json"
            source.write_text("id,inquiry\nX,unknown\n", encoding="utf-8")
            run = subprocess.run([sys.executable, str(ROOT / "main.py"), "--mock", "--input", str(source), "--output", str(output)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertEqual(json.loads(output.read_text())["failed"], 1)


if __name__ == "__main__":
    unittest.main()
