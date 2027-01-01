"""Offline delivery checks. All external calls are simulated."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, call
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import feature
import git_support
import jira_mcp
import policy
import provision


NAME = "weather-app"
REPO = "alice/" + NAME
USER = {"login": "alice", "type": "User"}
REMOTE = {"full_name": REPO, "id": 123, "private": True, "archived": False,
          "disabled": False, "default_branch": "main"}
MAIN = {"name": "main"}
WEB = {"web": {"path": "web-app", "github": "example/web-app"}}
KNOWN = {"site": {"path": "weather", "github": REPO}}


class DescriptionTests(unittest.TestCase):
    def route(self, description):
        fields = {"summary": "Repository: ignore", "description": description}
        with patch.object(jira_mcp, "issue_fields", return_value=fields):
            result = jira_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": "jira_get_issue", "arguments": {"key": "APP-1"}}})
        self.assertFalse(result["result"]["isError"])
        return json.loads(result["result"]["content"][0]["text"])["deliveryRepository"]

    def test_plain(self):
        self.assertEqual(self.route("Repository settings are private\n~~~\nRepository: demo\n~~~\n"
                                    "Repository: weather-app\nUse someone/else instead."), NAME)

    def test_adf(self):
        nodes = [{"type": "text", "text": "Other"}, {"type": "hardBreak"},
                 {"type": "text", "text": "Reposi"}, {"type": "text", "text": "tory: weather-app"}]
        paragraph = {"type": "paragraph", "content": nodes}
        doc = {"type": "doc", "content": [dict(paragraph, type="codeBlock"), paragraph]}
        self.assertEqual(self.route(doc), NAME)
        doc["content"].append(paragraph)
        self.assertIsNone(self.route(doc))

    def test_reject(self):
        for value in (None, "", "Repository: a\nRepository: a", "Repository: x\nrepository: y",
                      "Repository: ../a", "Repository: /a", "Repository: me/app", "Repository: repo.git",
                      "Repository: --help", "Repository: a; echo foo", "Repository: a.b..c",
                      "Repository: a b", "Repository : weather", "~~~\nRepository: a\n~~~"):
            with self.subTest(value=value):
                self.assertIsNone(self.route(value))


class CommitMessageTests(unittest.TestCase):
    def validate(self, message):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "COMMIT_EDITMSG"
            path.write_text(message)
            with patch.object(feature, "current", return_value="feature/kan-6-smtp-env"):
                feature.hook("commit-msg", [str(path)])

    def test_one_line_subject_and_coauthor_trailer(self):
        self.validate("Add SMTP environment configuration\n")
        self.validate(
            "Add SMTP environment configuration\n\n"
            "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>\n"
        )

    def test_rejects_commit_body_and_malformed_trailers(self):
        messages = (
            "Add SMTP environment configuration\n\nDetails here\n",
            "Add SMTP environment configuration\n"
            "Co-authored-by: Copilot <copilot@example.com>\n",
            "Add SMTP environment configuration\n\nCo-authored-by: \n",
            "x" * 73 + "\n",
        )
        for message in messages:
            with self.subTest(message=message), self.assertRaises(ValueError):
                self.validate(message)


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "control"
        self.root.mkdir()
        self.registry = self.root / "repositories.json"
        self.save(WEB)
        self.workspace = self.root.parent / "workspace"
        self.workspace.mkdir()
        self.checkout = self.workspace / NAME
        # Patch all network and command boundaries, including unexpected calls.
        for module in (policy, provision):
            self.mock(module, "CONTROL", self.root)
        self.mock(policy, "setting", lambda _: str(self.workspace))
        self.mock(provision, "setting", lambda _: "fake")
        self.mock(git_support.subprocess, "run", side_effect=AssertionError("unexpected subprocess"))
        self.opener = self.mock(provision.urllib.request, "build_opener")
        self.api = self.mock(provision, "github")
        self.git = self.mock(provision, "git")
        self.git.side_effect = self.command
        self.mock(provision, "current", return_value="main")
        self.hooks = self.mock(provision, "hooks")
        self.repo = self.mock(provision, "check_repo")

    def mock(self, module, name, *args, **kwargs):
        mock = patch.object(module, name, *args, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def save(self, data):
        self.registry.write_text(json.dumps(data))

    def command(self, *args):
        if args[0] == "clone":
            (Path(args[-1]) / ".git").mkdir()
        return "abc" if args[0] == "rev-parse" else ""

    def test_registered_clone(self):
        self.save(KNOWN)
        self.api.side_effect = [REMOTE, REMOTE, MAIN]
        plan = provision.inspect_target(NAME, "site")
        self.assertFalse(plan["approval_required"])
        self.assertEqual(plan["alias"], "site")
        path = provision.prepare(NAME, "site", plan["plan"], False)
        self.assertEqual(path, self.workspace / "weather")
        self.assertEqual(policy.target("site"), (path, REPO))
        self.assertEqual(self.git.call_args_list[0].args[0], "clone")
        self.hooks.assert_called_once_with(install=True)
        self.assertEqual(policy.registry(), KNOWN)

    def test_registered_missing_or_ambiguous(self):
        self.save(KNOWN)
        self.api.side_effect = ValueError("404")
        with self.assertRaises(ValueError):
            provision.inspect_target(NAME)
        self.api.assert_called_once_with("repos/" + REPO, allow_missing=False)
        self.save(dict(KNOWN, extra={"path": "two", "github": "bob/WEATHER-APP"}))
        with self.assertRaises(ValueError):
            provision.inspect_target(NAME)
        self.git.assert_not_called()

    def test_private_create_and_rename(self):
        self.api.side_effect = [USER, None, USER, None, USER, None,
                                dict(REMOTE, default_branch="master"), MAIN, REMOTE, MAIN]
        plan = provision.inspect_target(NAME)
        self.assertTrue(plan["approval_required"])
        self.assertEqual(plan["action"], "create-private-and-clone")
        with self.assertRaises(ValueError):
            provision.prepare(NAME, None, plan["plan"], False)
        self.git.assert_not_called()
        provision.prepare(NAME, None, plan["plan"], True)
        self.api.assert_has_calls([call("user/repos", {"name": NAME, "private": True, "auto_init": True}),
                                   call("repos/" + REPO + "/branches/master/rename", {"new_name": "main"})])
        self.assertEqual(policy.registry(), {**WEB, NAME: {"github": REPO, "path": NAME}})
        self.assertEqual(policy.target(NAME), (self.checkout, REPO))
        self.assertNotIn("push", [c.args[0] for c in self.git.call_args_list])

    def test_placeholder_approval_and_local_reuse(self):
        checkout = self.workspace / "web-app"
        (checkout / ".git").mkdir(parents=True)
        self.api.side_effect = [USER, dict(REMOTE, full_name="alice/web-app")] * 2 + [MAIN]
        plan = provision.inspect_target("web-app")
        self.assertEqual(plan["registration"], "replace-placeholder")
        self.assertEqual(plan["action"], "reuse")
        self.assertTrue(plan["approval_required"])
        provision.prepare("web-app", "web", plan["plan"], True)
        self.assertEqual(policy.target("web"), (checkout, "alice/web-app"))
        self.assertNotIn("clone", [c.args[0] for c in self.git.call_args_list])

    def test_invalid_paths_and_aliases(self):
        for entry in ("../x", "/tmp", ".", "foo/../x"):
            self.save({"site": {"path": entry, "github": REPO}})
            with self.assertRaises(ValueError):
                provision.inspect_target(NAME)
        self.save(KNOWN)
        with self.assertRaises(ValueError):
            provision.inspect_target(NAME, "web")
        self.save(WEB)
        for name in ("web", "WEB", "../x", "other/app"):
            with self.assertRaises(ValueError):
                provision.inspect_target(name)
        self.save({"other": {"path": NAME, "github": "alice/other"}})
        with self.assertRaises(ValueError):
            provision.inspect_target(NAME)
        self.save(WEB)
        self.checkout.symlink_to(self.root)
        with self.assertRaises(ValueError):
            provision.inspect_target(NAME)
        self.api.assert_not_called()

    def test_stale_approval(self):
        self.api.side_effect = [USER, None, USER, REMOTE, USER, None]
        plan = provision.inspect_target(NAME)
        with self.assertRaises(ValueError):
            provision.prepare(NAME, None, plan["plan"], True)
        self.save({})
        with self.assertRaises(ValueError):
            provision.prepare(NAME, None, plan["plan"], True)
        self.git.assert_not_called()

    def test_changed_visibility(self):
        self.api.side_effect = [USER, REMOTE, USER, dict(REMOTE, private=False)]
        plan = provision.inspect_target(NAME)
        self.assertTrue(plan["private"])
        with self.assertRaisesRegex(ValueError, "changed"):
            provision.prepare(NAME, None, plan["plan"], True)
        self.git.assert_not_called()
        self.assertEqual(policy.registry(), WEB)

    def test_missing_main(self):
        self.api.side_effect = [USER, REMOTE, USER, REMOTE, ValueError("404")]
        plan = provision.inspect_target(NAME)
        with self.assertRaisesRegex(ValueError, "404"):
            provision.prepare(NAME, None, plan["plan"], True)
        self.git.assert_not_called()
        self.assertFalse(self.checkout.exists())
        self.assertEqual(policy.registry(), WEB)

    def test_failed_creation(self):
        for info in (dict(REMOTE, private=False), dict(REMOTE, full_name="bob/other")):
            self.api.side_effect = [USER, None, USER, None, info]
            plan = provision.inspect_target(NAME)
            with self.assertRaises(ValueError):
                provision.prepare(NAME, None, plan["plan"], True)
            self.git.assert_not_called()
            self.assertEqual(policy.registry(), WEB)

    def test_reject_incompatible_local(self):
        self.checkout.mkdir()
        self.api.return_value = USER
        with self.assertRaises(ValueError):
            provision.inspect_target(NAME)
        (self.checkout / ".git").mkdir()
        self.git.side_effect = None
        self.git.return_value = " M changed"
        with self.assertRaises(ValueError):
            provision.inspect_target(NAME)
        self.hooks.assert_not_called()

    def test_wrong_origin(self):
        checkout = Path.cwd()
        self.mock(git_support, "git", side_effect=[str(checkout), str(checkout / ".git"),
                                                  "https://github.com/bob/other"])
        with self.assertRaisesRegex(ValueError, "origin"):
            git_support.check_repo(REPO)

    def test_hook_failure_preserves_registry(self):
        self.api.side_effect = [USER, REMOTE, USER, REMOTE, MAIN]
        plan = provision.inspect_target(NAME)
        self.hooks.side_effect = ValueError("conflict")
        with self.assertRaises(ValueError):
            provision.prepare(NAME, None, plan["plan"], True)
        self.assertEqual(policy.registry(), WEB)

    def test_branch_and_pr(self):
        self.mock(feature, "current", side_effect=["main", "feature/change"])
        git = self.mock(feature, "git", side_effect=["", "", "", "", "abc", "Change", ""])
        feature.start("feature/change")
        url = "https://github.com/" + REPO + "/pull/1"
        row = {"url": url, "headRefName": "feature/change", "baseRefName": "main",
               "headRefOid": "abc", "isCrossRepository": False, "isDraft": False}
        gh = self.mock(feature, "run", side_effect=["[]", url, json.dumps([row])])
        with patch("builtins.print") as output:
            feature.publish("feature/change", "APP-1", REPO)
            output.assert_called_once_with(url)
        self.assertEqual(git.call_args.args[-1], "refs/heads/feature/change:refs/heads/feature/change")
        self.assertEqual(gh.call_args_list[1].args[:3], ("gh", "pr", "create"))


class ApiTests(unittest.TestCase):
    @patch.object(provision, "setting", return_value="fake")
    @patch.object(provision.urllib.request, "build_opener")
    def test_only_explicit_404_is_missing(self, opener, setting):
        for status in (301, 403, 404, 500):
            opener.return_value.open.side_effect = HTTPError("url", status, "fake", {}, None)
            with self.assertRaises(ValueError):
                provision.github("repos/" + REPO)
            if status == 404:
                self.assertIsNone(provision.github("repos/" + REPO, allow_missing=True))
            else:
                with self.assertRaises(ValueError):
                    provision.github("repos/" + REPO, allow_missing=True)


class LocalGitTests(unittest.TestCase):
    def test_real_checkout_and_hooks(self):
        """Use only a temporary local repository. The GitHub origin is never contacted."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "fixture"
            git_support.git("init", "--initial-branch=main", str(path))
            git_support.git("-C", str(path), "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.invalid", "commit", "--allow-empty", "-m", "Fixture")
            git_support.git("-C", str(path), "remote", "add", "origin", "https://github.com/" + REPO)
            head = provision.local_state(path, REPO, install=True)
            self.assertEqual(head, git_support.git("-C", str(path), "rev-parse", "HEAD"))
            configured = git_support.git("-C", str(path), "config", "--get", "core.hooksPath")
            self.assertEqual(configured, str(policy.CONTROL / ".githooks"))
            with self.assertRaisesRegex(ValueError, "origin"):
                provision.local_state(path, "alice/other")
            (path / "untracked").write_text("preserve me")
            with self.assertRaisesRegex(ValueError, "clean"):
                provision.local_state(path, REPO)
