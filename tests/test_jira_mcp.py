"""Exercise the Jira MCP handler offline, substituting only credentials and HTTP."""
import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import jira_mcp as jira


KEY = "APP-123"
SITE = "https://test.atlassian.net"
ITEM = {"id": "42", "filename": "../../unsafe.pdf", "size": 3, "mimeType": "application/pdf"}


def response(data, status=200):
    stream = io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
    stream.status = status
    return stream


def story(*items, key=KEY):
    return response({"key": key, "fields": {"attachment": items}})


def rpc(method, **params):
    return jira.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})["result"]


class JiraTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        settings = {"JIRA_BASE_URL": SITE, "JIRA_EMAIL": "test", "JIRA_API_TOKEN": "fake-token"}
        for mock in (patch.object(jira, "setting", settings.__getitem__),
                     patch.object(tempfile, "tempdir", folder.name)):
            mock.start()
            self.addCleanup(mock.stop)
        opener = patch.object(jira.urllib.request, "build_opener")
        self.build = opener.start()
        self.addCleanup(opener.stop)
        self.open = self.build.return_value.open

    def call_tool(self, name, failed=False, **args):
        result = rpc("tools/call", name=name, arguments=args)
        self.assertEqual(result["isError"], failed, result)
        text = result["content"][0]["text"]
        self.assertNotIn("fake-token", text)
        if failed:
            self.assertEqual(list(self.folder.iterdir()), [])
            return text
        return json.loads(text)

    def download(self, key=KEY, ident="42", failed=False):
        return self.call_tool("jira_download_attachment", failed, key=key, attachment_id=ident)

    def test_discovery_and_listing(self):
        tools = {t["name"]: t["inputSchema"]["required"] for t in rpc("tools/list")["tools"]}
        self.assertEqual(tools, {"jira_get_issue": ["key"], "jira_list_attachments": ["key"],
                                 "jira_get_comments": ["key"],
                                 "jira_download_attachment": ["key", "attachment_id"],
                                 "jira_mark_in_review": ["key", "alias", "pr_url"]})
        self.open.side_effect = [story(), story(dict(ITEM, author="private"))]
        for expected in ([], [ITEM]):
            self.assertEqual(self.call_tool("jira_list_attachments", key=KEY), expected)

    def test_comments(self):
        body = {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [
            {"type": "text", "text": "Review", "marks": [{"type": "strong"}]}]}]}
        first = {"id": "1", "author": {"displayName": "Sam", "emailAddress": "private"},
                 "created": "2026-01-01", "updated": "2026-01-02", "body": body}
        second = dict(first, id="2", author=None, body="Plain text")
        self.open.side_effect = [
            response({"startAt": 0, "total": 0, "comments": []}),
            response({"startAt": 0, "total": 2, "comments": [first]}),
            response({"startAt": 1, "total": 2, "comments": [second]})]
        self.assertEqual(self.call_tool("jira_get_comments", key=KEY), [])
        self.assertEqual(self.call_tool("jira_get_comments", key=KEY),
                         [dict(first, author="Sam"), second])
        requests = [entry.args[0] for entry in self.open.call_args_list]
        self.assertEqual([req.get_method() for req in requests], ["GET"] * 3)
        self.assertEqual([req.full_url for req in requests],
                         [SITE + f"/rest/api/3/issue/{KEY}/comment?startAt={i}&maxResults=100"
                          for i in (0, 0, 1)])

    def test_comment_errors(self):
        self.call_tool("jira_get_comments", failed=True, key="../bad")
        self.open.assert_not_called()
        self.open.side_effect = [
            HTTPError(SITE, 403, "fake-token", {}, None),
            response({"startAt": 0, "total": 2, "comments": []}),
            response({"startAt": 1, "total": 1, "comments": []})]
        for message in ("403", "Incomplete", "pagination"):
            self.assertIn(message, self.call_tool("jira_get_comments", failed=True, key=KEY))

    def test_review_comment_on_second_page(self):
        self.open.side_effect = [
            response({"startAt": 0, "total": 2, "comments": [{"body": "Other"}]}),
            response({"startAt": 1, "total": 2, "comments": [{"body": {"value": "PR"}}]})]
        self.assertTrue(jira.comment_exists(KEY, {"value": "PR"}))

    def test_download(self):
        data = b"\x00\xff\n"
        self.open.side_effect = [story(dict(ITEM, content="https://invalid.invalid/")), response(data)]
        result = self.download()
        path = Path(result.pop("path"))
        self.assertEqual(result, ITEM)
        self.assertEqual(path.parent, self.folder)
        self.assertTrue(path.name.startswith("jira-attachment-"))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.read_bytes(), data)
        urls = []
        for call in self.open.call_args_list:
            req = call.args[0]
            self.assertEqual(req.get_method(), "GET")
            auth = "Basic " + base64.b64encode(b"test:fake-token").decode()
            self.assertEqual(req.get_header("Authorization"), auth)
            urls.append(req.full_url)
        self.assertEqual(urls, [SITE + "/rest/api/3/issue/APP-123?fields=attachment",
                                SITE + "/rest/api/3/attachment/content/42?redirect=false"])

    def test_invalid_input(self):
        self.download(key="../123", failed=True)
        for ident in ("../42", "0", "1?redirect=true", 42):
            self.download(ident=ident, failed=True)
        self.open.assert_not_called()

    def test_membership_checked_again(self):
        self.open.side_effect = [story(ITEM), story(), story(ITEM, key="OTHER-1"),
                                 story(dict(ITEM, size=jira.MAX_ATTACHMENT_BYTES + 1))]
        self.assertEqual(self.call_tool("jira_list_attachments", key=KEY), [ITEM])
        for _ in range(3):
            self.download(failed=True)
        self.assertEqual(self.open.call_count, 4)

    def test_invalid_content(self):
        for content in (response(b"12"), response(b"1234"), response(b"123", 206)):
            self.open.side_effect = [story(ITEM), content]
            self.download(failed=True)

    def test_http_errors(self):
        for status in (302, 403):
            self.open.side_effect = [story(ITEM), HTTPError(SITE, status, "fake-token", {}, None)]
            self.assertIn(str(status), self.download(failed=True))
            self.assertIsInstance(self.build.call_args.args[0], jira.NoRedirect)

    def test_existing_tools(self):
        fields = {"status": {"name": "In Review"}}
        self.open.side_effect = [response({"key": KEY, "fields": fields}),
                                 response({"key": KEY, "fields": fields}),
                                 response({"startAt": 0, "total": 0, "comments": []}), response({})]
        read = self.call_tool("jira_get_issue", key=KEY)
        self.assertEqual(read["status"], fields["status"])
        self.assertIsNone(read["deliveryRepository"])
        url = "https://github.com/example/repo/pull/1"
        with patch.object(jira, "target", return_value=(None, "example/repo")):
            result = self.call_tool("jira_mark_in_review", key=KEY, alias="web", pr_url=url)
        self.assertEqual(result, {"key": KEY, "status": "In Review", "pr_url": url})
        request = self.open.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertTrue(request.full_url.endswith("/issue/APP-123/comment"))
