"""Everything publish_review.py posts and writes, pinned for fixed Codex reviews.

tests/fixtures/publish-golden.json was recorded before the review started
travelling as JSON (schemas/findings.schema.json), from the Markdown path that
parsed REVIEW_FILE inside publish_review.py. Each scenario now goes Markdown ->
codex_findings.py -> JSON -> publish_review.py, and every GitHub call, step
output, job summary and file must still match it byte for byte.

One scenario was recorded after the change, on purpose: "line-0-next-to-valid".
The old path posted a finding at line 0; the findings format rejects it, so it is
now dropped and counted as not shown, the way a P4 to P9 finding always was
("p7-next-to-valid", recorded from the old path, shows that case is unchanged).

After an intentional change to what gets posted, rerun with UPDATE_GOLDEN=1 to
record the new output, and review the diff of the golden file.
"""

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
import history  # noqa: E402
import publish_review as pr  # noqa: E402

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
GOLDEN = FIXTURES / "publish-golden.json"
WORKSPACE = "/home/runner/work/repo/repo"
SHA = "0123456789abcdef0123456789abcdef01234567"
OLD_SHA = "fedcba9876543210fedcba9876543210fedcba98"


def patch(start: int, count: int) -> str:
    return f"@@ -{start},{count} +{start},{count} @@\n" + "\n".join(" line" for _ in range(count))


PR_FILES = [
    {"filename": "src/pricing.ts", "patch": patch(10, 20)},
    {"filename": "e2e/pricing.ts", "patch": patch(14, 4)},
    {"filename": "src/cart.ts", "patch": patch(38, 10)},
]


def previous(*pairs) -> dict:
    """A plan with an earlier review that reported these (title, path) findings."""
    entries = [history.entry({"priority": 1, "title": title, "path": path, "start": 15 + index})
               for index, (title, path) in enumerate(pairs)]
    return {"previous": {"v": 1, "sha": OLD_SHA, "findings": entries}}


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


SCENARIOS = {
    "two-findings-review": (fixture("review-two-findings.md"), {"POST_MODE": "review"}, None),
    "two-findings-none-fail-on-p1": (fixture("review-two-findings.md"),
                                     {"POST_MODE": "none", "FAIL_ON_PRIORITY": "P1"}, None),
    "suggestions-review-with-history": (
        fixture("review-suggestions.md"), {"POST_MODE": "review", "REVIEW_EVENT": "auto"},
        previous(("Convert the percentage to a fraction", "e2e/pricing.ts"),
                 ("Reject negative quantities", "e2e/pricing.ts"))),
    "suggestions-review-plain-blocks": (fixture("review-suggestions.md"),
                                        {"POST_MODE": "review", "SUGGESTIONS": "false", "ICONS": "false"}, None),
    "prefixed-comment-filtered": (fixture("review-prefixed-relative.md"),
                                  {"POST_MODE": "comment", "MAX_PRIORITY": "P2"}, None),
    "full-merged-review": (fixture("review-full-merged.md"), {"POST_MODE": "review"}, None),
    "full-merged-comment-excluded": (fixture("review-full-merged.md"),
                                     {"POST_MODE": "comment", "EXCLUDE_PATHS": "src/cart.ts"}, None),
    "no-findings": ("No issues found in the changes.\n", {"POST_MODE": "review"},
                    previous(("Handle zero units", "src/pricing.ts"))),
    "unparsable-findings": ("Some summary.\n\nFull review comments:\n\n- P1 broken line without a location\n  Body.\n",
                            {"POST_MODE": "review"}, None),
    "empty": ("   \n", {"POST_MODE": "review"}, None),
    "p7-next-to-valid": (
        "Two notes.\n\nFull review comments:\n\n"
        f"- [P1] Guard the empty cart \u2014 {WORKSPACE}/src/pricing.ts:15\n  Divides by zero.\n\n"
        f"- [P7] Rename a local \u2014 {WORKSPACE}/src/pricing.ts:18-19\n  Style only.\n",
        {"POST_MODE": "review"}, None),
    "line-0-next-to-valid": (
        "Two notes.\n\nFull review comments:\n\n"
        f"- [P1] Guard the empty cart \u2014 {WORKSPACE}/src/pricing.ts:15\n  Divides by zero.\n\n"
        f"- [P2] Missing license header \u2014 {WORKSPACE}/src/pricing.ts:0\n  Add one.\n",
        {"POST_MODE": "review"}, None),
}


def review_input(tmp: str, text: str) -> dict:
    """The environment the publish step gets for this review text: the Codex
    Markdown converted to the findings JSON, as action.yml's review step does."""
    markdown = pathlib.Path(tmp, "codex-review.md")
    markdown.write_text(text, encoding="utf-8")
    review_json = pathlib.Path(tmp, "codex-review.json")
    outputs = pathlib.Path(tmp, "convert-output")
    env = {"REVIEW_FILE": str(markdown), "REVIEW_JSON": str(review_json), "REVIEW_WORKSPACE": WORKSPACE,
           "GITHUB_OUTPUT": str(outputs)}
    with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(io.StringIO()):
        assert codex_findings.main() == 0
    dropped = dict(line.split("=", 1) for line in outputs.read_text().splitlines())["dropped-count"]
    return {"REVIEW_JSON": str(review_json), "DROPPED_COUNT": dropped}


def run(name: str) -> dict:
    text, extra, plan = SCENARIOS[name]
    calls = []

    def api(method, path, token, payload=None, url=None):
        calls.append([method, path, payload, url])
        if method == "GET" and path.startswith("/repos/o/r/pulls/1/files"):
            return PR_FILES
        return []

    with tempfile.TemporaryDirectory() as tmp:
        files = {key: pathlib.Path(tmp, key) for key in ("output", "step-summary", "summary", "health", "state")}
        if plan is not None:
            files["state"].write_text(json.dumps(plan), encoding="utf-8")
        env = {
            "GITHUB_REPOSITORY": "o/r", "PR_NUMBER": "1", "GH_TOKEN": "t", "HEAD_SHA": SHA,
            "BASE_REF": "origin/main", "MODEL": "gpt-6.1-sol", "REASONING_EFFORT": "medium",
            "RUN_URL": "https://github.com/o/r/actions/runs/7", "RUNNER_TEMP": tmp,
            # Pinned, so a release that moves icons.PINNED_REF does not change the recording.
            "ICON_BASE_URL": "https://cdn.jsdelivr.net/gh/piyush-gambhir/codex-pr-review@v1.3.0/icons",
            "GITHUB_OUTPUT": str(files["output"]), "GITHUB_STEP_SUMMARY": str(files["step-summary"]),
            "SUMMARY_FILE": str(files["summary"]), "HEALTH_FILE": str(files["health"]),
            "STATE_FILE": str(files["state"]), **extra,
        }
        env.update(review_input(tmp, text))
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(pr, "github", api), \
                contextlib.redirect_stdout(out):
            code = pr.main()

        def read(path: pathlib.Path) -> str | None:
            return path.read_text(encoding="utf-8").replace(tmp, "$TMP") if path.is_file() else None

        findings = pathlib.Path(tmp, "codex-review-findings.json")
        return {
            "code": code,
            "stdout": out.getvalue(),
            "calls": calls,
            "outputs": read(files["output"]),
            "step-summary": read(files["step-summary"]),
            "summary-file": read(files["summary"]),
            "health-file": read(files["health"]),
            "findings-file": read(findings),
        }


class PublishGoldenTest(unittest.TestCase):
    def test_output_matches_the_recording(self):
        actual = {name: run(name) for name in SCENARIOS}
        if os.environ.get("UPDATE_GOLDEN") == "1":
            GOLDEN.write_text(json.dumps(actual, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
        self.assertEqual(sorted(actual), sorted(expected))
        for name in SCENARIOS:
            with self.subTest(name):
                # Round-trip through JSON, as the recording was, so lists and tuples compare alike.
                self.assertEqual(json.loads(json.dumps(actual[name])), expected[name])


if __name__ == "__main__":
    unittest.main()
