"""Exercise the existing-PR commands offline, including the pre-push race check."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import feature

REPO = "alice/weather-app"
URL = "https://github.com/" + REPO + "/pull/27"
BRANCH = "feature/weather"
BASE, HEAD, OTHER = ("a" * 40, "b" * 40, "c" * 40)


def pull(sha):
    return dict(html_url=URL, state="open", draft=False, title="Weather", body="Implements APP-123.",
                head=dict(repo=dict(full_name=REPO), ref=BRANCH, sha=sha),
                base=dict(repo=dict(full_name=REPO), ref="main"))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.git = self.mock("git", side_effect=self.command)
        self.api = self.mock("github")
        self.mock("current", return_value=BRANCH)
        self.mock("target", return_value=(Path.cwd(), REPO))
        self.repo = self.mock("check_repo")
        self.hooks = self.mock("hooks")
        self.pushes = []

    def mock(self, name, **kwargs):
        mock = patch.object(feature, name, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def command(self, op, *args):
        if op == "status":
            return ""
        if op == "rev-parse":
            return HEAD
        if op == "rev-list":
            self.assertEqual(args, ("--reverse", BASE + ".." + HEAD))
            return HEAD
        if op == "merge-base":
            self.assertEqual(args, ("--is-ancestor", BASE, HEAD))
            return ""
        if op == "push":
            ref = "refs/heads/" + BRANCH
            self.assertEqual(args, ("--no-follow-tags", "origin", ref + ":" + ref))
            self.assertEqual(os.environ["TEAM_REVIEW_BASE"], BASE)
            self.assertEqual(os.environ["TEAM_REVIEW_HEAD"], HEAD)
            self.pushes.append(args)
            return ""
        self.fail(op)

    def cli(self, action="update", url=URL, head=HEAD):
        args = ["feature.py", action, "web", BRANCH, "APP-123", "--checkout", str(Path.cwd()), "--pr", url]
        if action == "update":
            args += ["--base", BASE, "--head", head]
        with patch.object(sys, "argv", args), patch.dict(os.environ), redirect_stdout(io.StringIO()) as output:
            feature.main()
            return output.getvalue().strip()

    def test_inspect_local_commits(self):
        self.api.return_value = pull(BASE)
        plan = json.loads(self.cli("inspect-review"))
        self.repo.assert_called_once_with(REPO)
        self.hooks.assert_called_once_with(False)
        self.assertEqual((plan["base"], plan["head"], plan["ahead"]), (BASE, HEAD, [HEAD]))
        self.assertFalse(self.pushes)

    def test_update_and_retry(self):
        self.api.side_effect = [pull(BASE), pull(HEAD), pull(HEAD)]
        self.assertEqual(self.cli(), URL)
        self.assertEqual(self.cli(), URL)
        self.assertEqual(len(self.pushes), 1)
        for call in self.api.call_args_list:
            self.assertEqual(call.args, ("repos/alice/weather-app/pulls/27",))

    def test_reject_bad_target_before_push(self):
        for edit in (dict(state="closed"), dict(draft=True), dict(html_url=URL + "9"),
                     dict(body="APP-1234"), dict(head=dict(pull(BASE)["head"], ref="feature/other")),
                     dict(base=dict(pull(BASE)["base"], ref="release")),
                     dict(head=dict(pull(BASE)["head"], repo=dict(full_name="fork/weather-app"))),
                     dict(head=pull(OTHER)["head"])):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.api.return_value = dict(pull(BASE), **edit)
                self.cli()
        with self.assertRaises(ValueError):
            self.cli(url="https://github.com/alice/other/pull/27")
        self.api.return_value = pull(BASE)
        with self.assertRaises(ValueError):
            self.cli(head=OTHER)
        self.assertFalse(self.pushes)

    def test_post_push_unconfirmed(self):
        self.api.side_effect = [pull(BASE), pull(OTHER)]
        with self.assertRaisesRegex(ValueError, "unconfirmed"):
            self.cli()
        self.assertEqual(len(self.pushes), 1)

    def test_reject_push_if_branch_moved_or_deleted(self):
        ref = "refs/heads/" + BRANCH
        for old, new in ((OTHER, HEAD), ("0" * 40, HEAD), (BASE, OTHER)):
            with patch.dict(os.environ, TEAM_REVIEW_BASE=BASE, TEAM_REVIEW_HEAD=HEAD), \
                    patch.object(sys, "stdin", io.StringIO(f"{ref} {new} {ref} {old}\n")), \
                    patch.object(feature, "git", return_value=new), self.assertRaises(ValueError):
                feature.hook("pre-push", ["origin"])
