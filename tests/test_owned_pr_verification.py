import importlib.util
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch


PATH = Path(__file__).resolve().parents[1] / "codex/skills/codex-git-publish/scripts/verify-owned-pr.py"
SPEC = importlib.util.spec_from_file_location("verify_owned_pr", PATH)
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)


class OwnedPRVerificationTests(unittest.TestCase):
    def setUp(self):
        self.pr_url = "https://github.example/group/project/pull/4"
        self.push_url = "git@github.example:person/project.git"
        self.refs = "refs/heads/topic/fix"
        self.mirror = (1, "")
        self.account = "person"
        self.head_repo = {
            "id": 10, "default_branch": "main", "full_name": "person/project",
            "ssh_url": self.push_url, "clone_url": "https://github.example/person/project.git",
        }
        self.pr = {
            "state": "open",
            "user": {"id": 12},
            "head": {"ref": "topic/fix", "repo": self.head_repo, "sha": "a" * 40},
            "base": {"ref": "topic/fix", "repo": {"id": 20}},
        }
        self.viewer = {"id": 12, "login": "person", "type": "User"}
        self.branch = {"name": "topic/fix", "protected": False, "commit": {"sha": "a" * 40}}
        responses = patch.object(VERIFY.subprocess, "run", side_effect=self.response)
        responses.start()
        self.addCleanup(responses.stop)

    def response(self, command, **_kwargs):
        outputs = {
            ("git", "symbolic-ref", "--quiet", "HEAD"): (0, self.refs),
            ("git", "remote", "get-url", "--push", "--all", "fork"): (0, self.push_url),
            ("git", "config", "--type=bool", "--get", "remote.fork.mirror"): self.mirror,
        }
        for endpoint, data in {
            "user": self.viewer,
            "repos/group/project/pulls/4": self.pr,
            "repos/person/project/branches/topic%2Ffix": self.branch,
        }.items():
            outputs[(VERIFY.GH_READONLY, "api", "--hostname", "github.example", endpoint)] = (
                0, json.dumps(data),
            )
        # Fail on any unexpected command, including a mutation or a wrong destination.
        returncode, output = outputs[tuple(command)]
        return subprocess.CompletedProcess(command, returncode, output + "\n")

    def verify(self):
        return VERIFY.verify(self.pr_url, "fork", self.account)

    def test_open_pr_head_is_verified_even_when_it_is_in_a_fork(self):
        self.assertEqual(self.verify(), {
            "pr": self.pr_url, "remote": "fork", "branch": "topic/fix", "sha": "a" * 40, "author": "person",
        })

    def test_checkout_and_push_destination_must_match_the_verified_head(self):
        original_url = self.push_url
        self.refs = "refs/heads/another"
        with self.assertRaisesRegex(VERIFY.Ineligible, "Current branch"):
            self.verify()
        self.refs = "refs/heads/topic/fix"
        for self.push_url in ("git@github.example:group/project.git", f"{original_url}\n{original_url}"):
            with self.subTest(push_url=self.push_url):
                with self.assertRaisesRegex(VERIFY.Ineligible, "one push URL"):
                    self.verify()
        self.push_url = original_url
        self.mirror = (0, "true")
        with self.assertRaisesRegex(VERIFY.Ineligible, "non-mirror"):
            self.verify()

    def test_another_owner_or_closed_pr_is_ineligible(self):
        self.pr["user"]["id"] = 99
        with self.assertRaisesRegex(VERIFY.Ineligible, "open and created"):
            self.verify()
        self.pr["user"]["id"] = self.viewer["id"]
        self.pr["state"] = "closed"
        with self.assertRaisesRegex(VERIFY.Ineligible, "open and created"):
            self.verify()

    def test_authentication_must_match_the_account_that_granted_permission(self):
        self.account = "another"
        with self.assertRaisesRegex(VERIFY.Ineligible, "configured personal account"):
            self.verify()

    def test_default_base_and_protected_branches_are_ineligible(self):
        self.head_repo["default_branch"] = "topic/fix"
        with self.assertRaisesRegex(VERIFY.Ineligible, "default or base"):
            self.verify()
        self.head_repo["default_branch"] = "main"
        self.pr["base"]["repo"]["id"] = self.head_repo["id"]
        with self.assertRaisesRegex(VERIFY.Ineligible, "default or base"):
            self.verify()
        self.pr["base"]["repo"]["id"] = 20
        self.branch["protected"] = True
        with self.assertRaisesRegex(VERIFY.Ineligible, "unprotected"):
            self.verify()

    def test_a_moving_head_must_be_reconciled_before_push(self):
        self.branch["commit"]["sha"] = "b" * 40
        with self.assertRaisesRegex(VERIFY.Ineligible, "tip differ"):
            self.verify()
