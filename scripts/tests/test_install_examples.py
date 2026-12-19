import re
import unittest
from pathlib import Path


TOOLS = Path(__file__).resolve().parents[2] / "catalog/Tools"


class InstallExampleTests(unittest.TestCase):
    def test_chrome_launch_examples_share_one_exact_version(self) -> None:
        text = (TOOLS / "Chrome-DevTools-MCP/skills/chrome-devtools-mcp/SKILL.md").read_text()
        versions = re.findall(r'chrome-devtools-mcp@([^"\s`]+)', text)
        self.assertGreaterEqual(len(versions), 5)
        self.assertEqual(1, len(set(versions)))
        self.assertRegex(versions[0], r"^\d+\.\d+\.\d+$")
        self.assertIn(f"releases/tag/chrome-devtools-mcp-v{versions[0]}", text)

    def test_quickdup_pins_go_and_checksums_without_shell_pipelines(self) -> None:
        root = TOOLS / "QuickDup/skills/quickdup"
        for path in (root / "SKILL.md", root / "references/quickdup.md"):
            text = path.read_text()
            self.assertNotRegex(text, r"(?i)@latest|/main/install\.|\|\s*(?:bash|sh|iex|invoke-expression)\b")
            self.assertIn("cmd/quickdup@v0.6.0", text)
            self.assertIn("releases/tag/v0.6.0", text)
            self.assertIn("SHA-256", text)
        checksums = re.findall(r"(?m)^[0-9a-f]{64}  quickdup_0\.6\.0_(\w+)\.tar\.gz$", text)
        self.assertEqual({f"{os}_{arch}" for os in ("linux", "windows", "darwin") for arch in ("amd64", "arm64")}, set(checksums))
