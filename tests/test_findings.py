import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import codex_findings  # noqa: E402
import findings  # noqa: E402
import publish_review as pr  # noqa: E402

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
WORKSPACE = "/home/runner/work/repo/repo"
JSON_TYPES = {str: "string", int: "integer", list: "array"}


def finding(**changes) -> dict:
    item = {"priority": 1, "title": "Guard empty input", "path": "src/a.py", "start": 4, "end": 6,
            "body": "Explain.", "suggestion": ""}
    item.update(changes)
    return item


def review(*items, summary="One issue.") -> dict:
    return {"summary": summary, "findings": list(items)}


class SchemaAgreementTest(unittest.TestCase):
    """The schema file and the hand-written checks state the same rules."""

    def setUp(self):
        self.schema = json.loads(findings.SCHEMA_FILE.read_text(encoding="utf-8"))
        self.finding = self.schema["$defs"]["finding"]

    def assert_object(self, schema: dict, fields: dict, required: tuple):
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["required"]), set(required))
        self.assertEqual({name: spec["type"] for name, spec in schema["properties"].items()},
                         {name: JSON_TYPES[kind] for name, kind in fields.items()})

    def test_review_level(self):
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assert_object(self.schema, findings.REVIEW_FIELDS, findings.REVIEW_REQUIRED)
        self.assertEqual(self.schema["properties"]["findings"]["items"], {"$ref": "#/$defs/finding"})

    def test_finding_level(self):
        self.assert_object(self.finding, findings.FINDING_FIELDS, findings.FINDING_REQUIRED)

    def test_limits(self):
        properties = self.finding["properties"]
        self.assertEqual({n: s["minimum"] for n, s in properties.items() if "minimum" in s}, findings.MINIMUM)
        self.assertEqual({n: s["maximum"] for n, s in properties.items() if "maximum" in s}, findings.MAXIMUM)
        self.assertEqual({n for n, s in properties.items() if s.get("minLength") == 1}, set(findings.NON_EMPTY))

    def test_pipeline_fields_are_not_part_of_the_format(self):
        self.assertNotIn("fingerprint", self.finding["properties"])
        self.assertNotIn("pass", self.finding["properties"])


class ValidateTest(unittest.TestCase):
    def assert_rejected(self, document, message: str):
        with self.assertRaises(findings.FindingsError) as caught:
            findings.validate(document)
        self.assertIn(message, str(caught.exception))

    def test_good_documents(self):
        findings.validate(review(finding()))
        findings.validate(review(summary=""))
        findings.validate(review(finding(), finding(priority=0, start=1, end=1, suggestion="x = 1")))
        findings.validate_finding(finding())

    def test_not_an_object(self):
        self.assert_rejected([], "the document must be an object")
        self.assert_rejected(review("x"), "findings[0] must be an object")

    def test_missing_fields(self):
        self.assert_rejected({"findings": []}, "summary is required")
        self.assert_rejected({"summary": ""}, "findings is required")
        for name in findings.FINDING_REQUIRED:
            item = finding()
            del item[name]
            self.assert_rejected(review(finding(), item), f"findings[1].{name} is required")

    def test_unknown_fields(self):
        self.assert_rejected(dict(review(), verdict="ok"), "verdict is not allowed")
        self.assert_rejected(review(finding(fingerprint="abc")), "findings[0].fingerprint is not allowed")

    def test_wrong_types(self):
        self.assert_rejected(review(summary=None), "summary must be a string, got null")
        self.assert_rejected({"summary": "", "findings": {}}, "findings must be an array")
        self.assert_rejected(review(finding(priority="1")), 'findings[0].priority must be an integer, got "1"')
        self.assert_rejected(review(finding(start=True)), "findings[0].start must be an integer, got true")
        self.assert_rejected(review(finding(end=4.0)), "findings[0].end must be an integer")
        self.assert_rejected(review(finding(body=["x"])), "findings[0].body must be a string")
        self.assert_rejected(review(finding(suggestion=None)), "findings[0].suggestion must be a string")

    def test_out_of_range(self):
        self.assert_rejected(review(finding(priority=4)), "findings[0].priority must be an integer from 0 to 3, got 4")
        self.assert_rejected(review(finding(priority=-1)), "from 0 to 3, got -1")
        self.assert_rejected(review(finding(start=0)), "findings[0].start must be an integer of at least 1, got 0")
        self.assert_rejected(review(finding(end=0)), "findings[0].end must be an integer of at least 1")

    def test_empty_title_or_path(self):
        self.assert_rejected(review(finding(title="")), "findings[0].title must not be empty")
        self.assert_rejected(review(finding(path="")), "findings[0].path must not be empty")


class LoadWriteTest(unittest.TestCase):
    def test_round_trip_keeps_keys_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(pathlib.Path(tmp, "r.json"))
            findings.write(path, review(finding()))
            loaded = findings.load(path)
        self.assertEqual(loaded, review(finding()))
        self.assertEqual(list(loaded["findings"][0]), list(finding()))

    def test_write_refuses_a_bad_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "r.json")
            with self.assertRaises(findings.FindingsError):
                findings.write(str(path), review(finding(priority=7)))
            self.assertFalse(path.exists())

    def test_load_names_broken_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "r.json")
            path.write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(findings.FindingsError, "is not valid JSON"):
                findings.load(str(path))


class CodexConversionTest(unittest.TestCase):
    def test_fixture_matches_the_parser(self):
        for name in ("review-two-findings.md", "review-suggestions.md", "review-prefixed-relative.md",
                     "review-full-merged.md"):
            with self.subTest(name):
                text = (FIXTURES / name).read_text(encoding="utf-8")
                document = codex_findings.document(text, WORKSPACE)
                findings.validate(document)
                summary, parsed = pr.parse_review(text.strip(), WORKSPACE)
                self.assertEqual(document, {"summary": summary, "findings": parsed})
                self.assertTrue(parsed)

    def test_paths_are_relative_to_the_workspace(self):
        document = codex_findings.document((FIXTURES / "review-two-findings.md").read_text(), WORKSPACE)
        self.assertEqual([f["path"] for f in document["findings"]], ["src/pricing.ts", "src/pricing.ts"])
        self.assertEqual(list(document["findings"][0]), list(finding()))

    def test_no_findings_keeps_the_whole_message(self):
        text = "Summary.\n\nFull review comments:\n\n- not a finding\n"
        self.assertEqual(codex_findings.document(text, WORKSPACE), {"summary": text.strip(), "findings": []})
        self.assertEqual(codex_findings.document("  \n", WORKSPACE), {"summary": "", "findings": []})

    def test_bad_findings_are_dropped_one_by_one(self):
        text = ("Notes.\n\nReview comments:\n\n"
                f"- [P1] Keep me \u2014 {WORKSPACE}/a.py:3\n  Body.\n"
                f"- [P7] Odd priority \u2014 {WORKSPACE}/a.py:5-6\n  Body.\n"
                f"- [P2] Line zero \u2014 {WORKSPACE}/a.py:0\n  Body.\n"
                f"- [P2] No path \u2014 {WORKSPACE}/:4\n  Body.\n")
        document, dropped = codex_findings.convert(text, WORKSPACE)
        self.assertEqual([f["title"] for f in document["findings"]], ["Keep me"])
        self.assertEqual(document["summary"], "Notes.")
        self.assertEqual([(f["title"], reason) for f, reason in dropped], [
            ("Odd priority", "finding.priority must be an integer from 0 to 3, got 7"),
            ("Line zero", "finding.start must be an integer of at least 1, got 0"),
            ("No path", "finding.path must not be empty"),
        ])

    def test_only_bad_findings_keeps_the_parsed_summary(self):
        text = f"Notes.\n\nReview comments:\n\n- [P7] Odd \u2014 {WORKSPACE}/a.py:3\n  Body.\n"
        self.assertEqual(codex_findings.document(text, WORKSPACE), {"summary": "Notes.", "findings": []})

    def test_main_writes_warns_and_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            markdown, output = pathlib.Path(tmp, "r.md"), pathlib.Path(tmp, "r.json")
            step_output = pathlib.Path(tmp, "out")
            env = {"REVIEW_FILE": str(markdown), "REVIEW_JSON": str(output), "REVIEW_WORKSPACE": WORKSPACE,
                   "GITHUB_OUTPUT": str(step_output)}
            markdown.write_text((FIXTURES / "review-suggestions.md").read_text(), encoding="utf-8")
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(codex_findings.main(), 0)
            self.assertEqual(len(findings.load(str(output))["findings"]), 3)
            self.assertEqual(step_output.read_text(), "dropped-count=0\n")

            step_output.unlink()
            markdown.write_text(f"Bad.\n\nReview comments:\n\n- [P7] Odd \u2014 {WORKSPACE}/a.py:3-4\n  Body.\n")
            out = io.StringIO()
            with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out):
                self.assertEqual(codex_findings.main(), 0)
            self.assertEqual(out.getvalue(), '::warning::Dropped a Codex finding outside the findings format: '
                             '[P7] "Odd" at a.py:3-4 (finding.priority must be an integer from 0 to 3, got 7).\n')
            self.assertEqual(findings.load(str(output)), {"summary": "Bad.", "findings": []})
            self.assertEqual(step_output.read_text(), "dropped-count=1\n")

    def test_publish_counts_dropped_findings_as_not_shown(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, out = pathlib.Path(tmp, "r.json"), pathlib.Path(tmp, "out")
            findings.write(str(path), {"summary": "", "findings": []})
            env = {"REVIEW_JSON": str(path), "DROPPED_COUNT": "2", "GITHUB_REPOSITORY": "o/r", "PR_NUMBER": "1",
                   "POST_MODE": "none", "GITHUB_OUTPUT": str(out), "RUNNER_TEMP": tmp}
            with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pr.main(), 0)
            outputs = dict(line.split("=", 1) for line in out.read_text().splitlines())
            self.assertEqual((outputs["findings-count"], outputs["filtered-count"]), ("0", "2"))

    def test_publish_rejects_a_document_outside_the_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "r.json")
            path.write_text(json.dumps(review(finding(priority=9))), encoding="utf-8")
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"REVIEW_JSON": str(path)}, clear=True), contextlib.redirect_stdout(out):
                self.assertEqual(pr.main(), 1)
            self.assertIn("findings[0].priority", out.getvalue())


if __name__ == "__main__":
    unittest.main()
