"""The release setup stays consistent: release-please's release PR (which GitHub never runs workflows for,
because a workflow opens it with GITHUB_TOKEN) must be skipped cleanly by every pull_request workflow,
so it shows no failed runs. Needs PyYAML (installed in CI)."""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    import yaml
except ImportError:
    yaml = None


def load(name):
    with open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8") as f:
        wf = yaml.safe_load(f)
    return wf.get("on", wf.get(True))          # YAML 1.1 reads the key `on` as True


@unittest.skipIf(yaml is None, "needs PyYAML")
class ReleasePrChecks(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "release-please-config.json"), encoding="utf-8") as f:
            pkg = json.load(f)["packages"]["."]
        # every file a release PR changes
        self.release_files = {pkg["version-file"], pkg["changelog-path"], ".release-please-manifest.json"}

    def test_pr_workflows_skip_release_prs(self):
        for name in os.listdir(os.path.join(ROOT, ".github", "workflows")):
            if not name.endswith((".yml", ".yaml")):
                continue
            pr = (load(name) or {}).get("pull_request", "absent")
            if pr == "absent":
                continue
            pr = pr or {}
            with self.subTest(workflow=name):
                if "paths" in pr:                     # runs only for listed paths: none may be a release file
                    self.assertFalse(self.release_files & set(pr["paths"]), pr["paths"])
                else:
                    self.assertTrue(self.release_files <= set(pr.get("paths-ignore", [])),
                                    f"{name} would start runs for release PRs that never get a job")

    def test_version_file_is_the_one_release_please_updates(self):
        with open(os.path.join(ROOT, ".release-please-manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)["."]
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), manifest)


if __name__ == "__main__":
    unittest.main()
