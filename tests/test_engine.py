import importlib
import os
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import engine  # noqa: E402
import history  # noqa: E402
import publish_review  # noqa: E402
import sarif  # noqa: E402
import shards  # noqa: E402
import status  # noqa: E402
import verdict  # noqa: E402

MODULES = (engine, publish_review, history, status, verdict, shards, sarif)


def reload_with(name):
    """Module constants read REVIEW_ENGINE at import, so reload them in dependency order."""
    env = {k: v for k, v in os.environ.items() if k != "REVIEW_ENGINE"}
    if name is not None:
        env["REVIEW_ENGINE"] = name
    with mock.patch.dict(os.environ, env, clear=True):
        for module in MODULES:
            importlib.reload(module)


class EngineNamesTest(unittest.TestCase):
    def tearDown(self):
        reload_with(None)

    def test_default_keeps_every_old_literal(self):
        reload_with(None)
        self.assertEqual(publish_review.MARKER, "<!-- codex-pr-review -->")
        self.assertEqual(publish_review.MARKER_PREFIX, "<!-- codex-pr-review")
        self.assertEqual(status.STATUS_MARKER, "<!-- codex-pr-review-status -->")
        self.assertEqual(history.STATE_PREFIX, "<!-- codex-pr-review-state ")
        self.assertEqual(history.FINDING_PREFIX, "<!-- codex-pr-review-finding ")
        self.assertEqual(verdict.LABELS[verdict.READY],
                         ("codex: ready", "0e8a16", "Codex review: ready to merge"))
        self.assertEqual(verdict.LABELS[verdict.BLOCKED][0], "codex: blocked")
        self.assertEqual(sarif.TOOL_NAME, "Codex PR Review")
        self.assertEqual(sarif.rule(2)["name"], "CodexReviewP2")
        self.assertEqual(sarif.rule(2)["id"], "codex-review/p2")
        self.assertEqual(shards.COMMIT_ENV["GIT_AUTHOR_NAME"], "codex-pr-review")
        self.assertEqual(shards.COMMIT_ENV["GIT_COMMITTER_EMAIL"], "codex-pr-review@localhost")

    def test_other_name_changes_every_identifier(self):
        reload_with("claude")
        self.assertEqual(publish_review.MARKER, "<!-- claude-pr-review -->")
        self.assertEqual(status.STATUS_MARKER, "<!-- claude-pr-review-status -->")
        self.assertIn("claude-pr-review-state", history.STATE_PREFIX)
        self.assertIn("claude-pr-review-finding", history.FINDING_PREFIX)
        self.assertEqual(verdict.LABELS[verdict.NITS][0], "claude: nits")
        self.assertEqual(verdict.LABELS[verdict.NITS][2], "Claude review: mergeable, with nits")
        self.assertEqual(sarif.TOOL_NAME, "Claude PR Review")
        self.assertEqual(sarif.rule(1)["name"], "ClaudeReviewP1")
        self.assertNotEqual(publish_review.MARKER, "<!-- codex-pr-review -->")

    def test_invalid_names_are_rejected(self):
        for bad in ("Claude", "my engine", "a_b", "x/y", "codex!"):
            with self.subTest(bad=bad), self.assertRaises(SystemExit) as ctx:
                engine.engine_name({"REVIEW_ENGINE": bad})
            self.assertIn("REVIEW_ENGINE", str(ctx.exception))

    def test_valid_names_and_default(self):
        self.assertEqual(engine.engine_name({}), "codex")
        self.assertEqual(engine.engine_name({"REVIEW_ENGINE": "my-bot-2"}), "my-bot-2")


if __name__ == "__main__":
    unittest.main()
