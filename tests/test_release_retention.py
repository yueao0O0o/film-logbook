from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest
from unittest.mock import patch

from tools import retain_latest_installers as retention


def release(rid, tag, **changes):
    return dict({"id": rid, "tag_name": tag, "draft": False, "prerelease": False, "published_at": "2026-12-30",
                 "assets": [dict(id=rid*10+i, name=n, state="uploaded", size=64, digest="sha256:"+"f"*64)
                            for i, n in enumerate(retention.INSTALLERS)]}, **changes)


class ReleaseRetentionTests(unittest.TestCase):
    def setUp(self):
        self.latest = release(9, "v1.10.0")
        self.old = release(4, "v1.9.0")
        self.old["assets"].append({"id": 42, "name": "release-notes.pdf"})
        self.releases = [self.latest, self.old, release(1, "v0.8.0", draft=True),
                         release(2, "v1.7.0", prerelease=True), release(3, "nightly"),
                         release(5, "v2.0.0"), release(6, "v1.1.0", published_at=None)]
        self.removed = []
        self.remote = patch.object(retention, "api", side_effect=self.fake_api).start()
        self.probe = patch.object(retention, "check_download").start()
        self.addCleanup(patch.stopall)

    def fake_api(self, repo, path, *, pages=False, delete=False):
        if delete:
            self.removed.append(path);return
        if path == "releases/latest":
            return deepcopy(self.latest)
        if path == "releases?per_page=100" and pages:
            return self.releases
        if path == "releases/4/assets?per_page=100" and pages:
            return self.old["assets"]
        self.fail(f"Unexpected release or unpaginated query: {path}")

    def run_retention(self, apply=False):
        out = StringIO()
        with redirect_stdout(out):
            retention.retain("example/album", "v1.10.0", apply)
        return out.getvalue()

    def test_dry_run_and_apply_target_only_the_two_older_stable_installers(self):
        report = self.run_retention()
        self.assertEqual(report.count("Would remove:"), 2)
        self.assertEqual(self.removed, [])
        self.assertNotIn("release-notes", report)
        self.run_retention(True)
        self.assertEqual(self.removed, ["releases/assets/40", "releases/assets/41"])
        self.assertEqual([c.kwargs["full"] for c in self.probe.call_args_list], [False,False,True,True])

    def test_missing_asset_incomplete_upload_or_wrong_latest_never_removes_anything(self):
        for change in ("missing", "incomplete", "digest", "stale", "draft", "prerelease"):
            with self.subTest(change=change):
                self.latest = release(9, "v1.10.0")
                if change == "missing":self.latest["assets"].pop()
                elif change == "incomplete":self.latest["assets"][0]["state"]="open"
                elif change == "digest":self.latest["assets"][0]["digest"]=None
                elif change == "stale":self.latest["tag_name"]="v1.11.0"
                else:self.latest[change]=True
                with self.assertRaises(RuntimeError):self.run_retention(True)
                self.assertEqual(self.removed, [])
                self.probe.assert_not_called()

    def test_inaccessible_download_and_replaced_latest_file_preserve_old_downloads(self):
        self.probe.side_effect = [None, OSError("Windows download unavailable")]
        with self.assertRaises(OSError):self.run_retention(True)
        self.assertFalse(self.removed)
        def replace_after_verifying(*_, **__):
            self.latest["assets"][0]["id"] += 1
        self.probe.side_effect = replace_after_verifying
        with self.assertRaisesRegex(RuntimeError, "changed"):self.run_retention(True)
        self.assertFalse(self.removed)
