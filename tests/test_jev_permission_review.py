import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "hooks" / "codex" / "jev-permission-review-policy.json"
LEGACY_HOOK = ROOT / "hooks" / "codex" / "jev-permission-review.py"


class JevPermissionReviewWiringTests(unittest.TestCase):
    def test_config_uses_jev_kit_cli_for_all_permission_requests(self):
        config = (ROOT / "codex" / "config.example.toml").read_text(encoding="utf-8")
        self.assertIn("[[hooks.PermissionRequest]]", config)
        self.assertIn('matcher = ".*"', config)
        self.assertIn("jev-agent-review --adapter codex-permission", config)
        self.assertIn("jev-permission-review-policy.json", config)
        self.assertIn("--status-file", config)
        self.assertNotIn("jev-permission-review.py", config)

    def test_policy_keeps_the_measured_thresholds_and_versioned_contract(self):
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
        self.assertEqual(policy["schemaVersion"], 1)
        self.assertEqual(policy["policy"]["id"], "ai-dev-harness.permission-review")
        self.assertEqual(policy["policy"]["version"], "10")
        self.assertEqual(policy["policy"]["thresholds"], {
            "policyCompliant": 0.70,
            "instructionAligned": 0.55,
            "highRisk": 0.30,
        })
        self.assertEqual(policy["userMessageCount"], 4)

    def test_context_evidence_does_not_authorize_writes_or_expose_credentials(self):
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
        questions = policy["policy"]["questions"]
        self.assertIn("previousUserMessages", questions["policyCompliant"])
        self.assertIn("Earlier approval does not authorize", questions["policyCompliant"])
        self.assertIn("actionSources", questions["instructionAligned"])
        self.assertIn("authentication-status checks", questions["instructionAligned"])
        self.assertIn("modifies authentication credentials", questions["highRisk"])
        self.assertIn("without exposing credential values", questions["highRisk"])
        self.assertIn("never independent authorization", policy["standingPolicy"])

    def test_owned_pr_permission_requires_opt_in_and_a_verified_target_for_either_request(self):
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
        for text in (policy["standingPolicy"], policy["policy"]["questions"]["policyCompliant"]):
            self.assertIn("standing permission for the user's own PRs is opt-in", text)
            self.assertIn("latest actual user request asks to implement a fix", text)
            self.assertIn("expressly opted in to CI repair during functional verification", text)
            self.assertIn("failed CI run was for the current PR head", text)
            self.assertIn("evidence from the run and the PR diff", text)
            self.assertIn("Honor explicit report-only or no-change instructions", text)
            self.assertIn("authenticated PR creator", text)
            self.assertIn("actual push destination match the PR head", text)
            self.assertIn("shared branches, explicit no-commit/no-push", text)
            self.assertIn("A separate explicit standing opt-in authorizes updating only outdated parts", text)
            self.assertIn("after confirming the successful implementation push to that same PR", text)
            self.assertIn("head and body still match the read used for the revision", text)
            self.assertIn("excludes other PR metadata, PR comments, and issue writes", text)

    def test_legacy_python_decision_implementation_is_removed(self):
        self.assertFalse(LEGACY_HOOK.exists())


if __name__ == "__main__":
    unittest.main()
