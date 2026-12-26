import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "local-gemma" / "SKILL.md"


def validate_skill(test, path):
    text = path.read_text(encoding="utf-8")
    opening, metadata, body = text.split("---", 2)
    test.assertEqual(opening, "")
    frontmatter = yaml.safe_load(metadata)
    test.assertEqual(set(frontmatter), {"name", "description"})
    test.assertEqual(frontmatter["name"], "local-gemma")
    description = frontmatter["description"]
    test.assertIsInstance(description, str)
    test.assertTrue(0 < len(description) <= 1024)
    for marker in (
        "EPERM / EACCES", "127.0.0.1:9379", "explicit user approval",
        "exactly one retry", 'sandbox_permissions="require_escalated"',
        'prefix_rule=["/absolute/path/to/local-gemma", "ask"]',
        "actual resolved absolute CLI path", "denies approval",
        "approvals are unavailable", "retry fails", "Never retry again",
        "do not escalate", "does not authorize elevated agent mode",
        "switch to a cloud model", "modify global permissions",
        "do not start a duplicate server",
    ):
        test.assertIn(marker, body)


class SkillValidation(unittest.TestCase):
    def test_repository_skill(self):
        validate_skill(self, SKILL)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home with spaces"
        self.home.mkdir()
        self.venv = Path(self.tmp.name) / "fake venv"
        bin_dir = self.venv / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "python").symlink_to(sys.executable)
        litert = bin_dir / "litert-lm"
        litert.write_text("#!/bin/sh\nexit 0\n")
        litert.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.home))
        self.skill = self.home / ".agents/skills/local-gemma"
        self.bin = self.home / ".local/bin"
        self.backups = self.home / ".local/state/local-gemma/backups"

    def install(self, *args, success=True):
        result = subprocess.run(
            ["bash", str(ROOT / "install.sh"), *map(str, args)],
            env=self.env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result

    def test_fresh_install_and_no_overwrite(self):
        self.install(self.venv)
        installed = self.skill / "SKILL.md"
        self.assertEqual(installed.read_bytes(), SKILL.read_bytes())
        validate_skill(self, installed)
        for name in ("local-gemma", "local-gemma-serve", "local-gemma-service"):
            self.assertTrue(os.access(self.bin / name, os.X_OK))
        installed.write_text("custom skill\n")
        self.install(self.venv, success=False)
        self.assertEqual(installed.read_text(), "custom skill\n")

    def test_upgrade_preserves_runtime_and_backups(self):
        self.install(self.venv)
        installed = self.skill / "SKILL.md"
        installed.write_text("custom skill\n")
        config = self.skill / "litert-config.json"
        config.write_text('{"custom": true}\n')
        extra = self.skill / "custom.txt"
        extra.write_text("keep\n")
        script = self.skill / "scripts/gemma.py"
        script.write_text("# custom script\n")
        wrapper = self.bin / "local-gemma"
        wrapper.write_text("#!/bin/sh\n# custom wrapper\n")
        preserved = {p: p.read_bytes() for p in (config, extra, script, wrapper, self.bin / "local-gemma-serve", self.bin / "local-gemma-service")}
        result = self.install("--upgrade-skill")
        self.assertEqual(installed.read_bytes(), SKILL.read_bytes())
        validate_skill(self, installed)
        backups = list(self.backups.glob("*/SKILL.md"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), "custom skill\n")
        self.assertIn(str(backups[0]), result.stdout)
        for path, data in preserved.items():
            self.assertEqual(path.read_bytes(), data)
        self.install("--upgrade-skill")
        self.assertEqual(len(list(self.backups.glob("*/SKILL.md"))), 2)
        self.assertEqual(backups[0].read_text(), "custom skill\n")

    def test_google_upgrade_preserves_config_and_backs_up_runtime(self):
        self.install(self.venv)
        runtime = self.skill / "scripts/gemma.py"
        runtime.write_text("# custom runtime")
        config = self.skill / "litert-config.json"
        config.write_text('{"custom": true}')
        self.install("--upgrade-google")
        self.assertEqual(runtime.read_bytes(), (ROOT / "local-gemma/scripts/gemma.py").read_bytes())
        self.assertEqual(config.read_text(), '{"custom": true}')
        self.assertEqual(list(self.backups.glob("google.*/gemma.py"))[0].read_text(), "# custom runtime")
        self.assertTrue((self.skill / "scripts/google_backend.py").is_file())

    def test_upgrade_requires_existing_skill(self):
        self.install("--upgrade-skill", success=False)
        self.assertFalse(self.skill.exists())

    def test_upgrade_rejects_symlink(self):
        self.install(self.venv)
        target = self.home / "outside.md"
        target.write_text("untouched")
        installed = self.skill / "SKILL.md"
        installed.unlink()
        installed.symlink_to(target)
        self.install("--upgrade-skill", success=False)
        self.assertTrue(installed.is_symlink())
        self.assertEqual(target.read_text(), "untouched")


if __name__ == "__main__":
    unittest.main()
