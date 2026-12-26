"""Unit tests for sync_skills.py and validate_plugin.py."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import sync_skills
import validate_plugin

MIT_LICENSE_SAMPLE = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")


def write_skill(
    root: Path,
    name: str,
    *,
    mit_frontmatter: bool = True,
    license_text: str | None = MIT_LICENSE_SAMPLE,
    extra_frontmatter: str = "",
) -> None:
    skill_dir = root / ".agents" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    license_line = "license: MIT\n" if mit_frontmatter else ""
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Test skill for {name}.\n"
        f"{license_line}{extra_frontmatter}---\n\n# {name}\n",
        encoding="utf-8",
        newline="\n",
    )
    if license_text is not None:
        (skill_dir / "LICENSE").write_text(license_text, encoding="utf-8", newline="\n")


def copy_repo(dest: Path) -> Path:
    shutil.copytree(
        REPO_ROOT,
        dest,
        ignore=shutil.ignore_patterns(".git", "__pycache__", ".upstream-keeppeek"),
    )
    return dest


class SyncAndValidateTests(unittest.TestCase):
    def test_sync_copies_only_canonical_mit_skills_normalizes_crlf_and_prunes_stale(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            upstream = tmp_path / "upstream"
            dest = tmp_path / "skills"
            write_skill(upstream, "keeppeek-mcp")
            write_skill(upstream, "keeppeek-camera-debug")
            write_skill(
                upstream, "internal-agpl", mit_frontmatter=False, license_text=None
            )

            crlf_path = upstream / ".agents" / "skills" / "keeppeek-mcp" / "SKILL.md"
            crlf_path.write_bytes(crlf_path.read_bytes().replace(b"\n", b"\r\n"))

            stale = dest / "stale-skill"
            stale.mkdir(parents=True)
            (stale / "SKILL.md").write_text("old", encoding="utf-8")

            synced = sync_skills.sync_skills(upstream, dest)
            self.assertEqual(
                synced,
                [
                    "keeppeek-camera-debug/LICENSE",
                    "keeppeek-camera-debug/SKILL.md",
                    "keeppeek-mcp/LICENSE",
                    "keeppeek-mcp/SKILL.md",
                ],
            )
            self.assertNotIn(b"\r", (dest / "keeppeek-mcp" / "SKILL.md").read_bytes())
            self.assertFalse((dest / "stale-skill").exists())
            self.assertFalse((dest / "internal-agpl").exists())

    def test_sync_rejects_spoofed_mit_license_duplicate_keys_bom_and_oversized_files(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            upstream = Path(tmp) / "upstream"
            write_skill(
                upstream,
                "keeppeek-mcp",
                license_text="MIT License\n\nCopyright (c) 2026 X\n\nAll rights reserved.\n",
            )
            write_skill(upstream, "keeppeek-camera-debug")
            with self.assertRaisesRegex(ValueError, "MIT License"):
                sync_skills.sync_skills(upstream, Path(tmp) / "skills")

        with tempfile.TemporaryDirectory() as tmp:
            upstream = Path(tmp) / "upstream"
            write_skill(
                upstream, "keeppeek-mcp", extra_frontmatter="license: AGPL-3.0-only\n"
            )
            write_skill(upstream, "keeppeek-camera-debug")
            with self.assertRaisesRegex(ValueError, "duplicate frontmatter key"):
                sync_skills.sync_skills(upstream, Path(tmp) / "skills")

        with tempfile.TemporaryDirectory() as tmp:
            upstream = Path(tmp) / "upstream"
            write_skill(upstream, "keeppeek-mcp")
            write_skill(upstream, "keeppeek-camera-debug")
            target = upstream / ".agents" / "skills" / "keeppeek-mcp" / "SKILL.md"
            target.write_bytes(b"\xef\xbb\xbf" + target.read_bytes())
            with self.assertRaisesRegex(ValueError, "BOM"):
                sync_skills.sync_skills(upstream, Path(tmp) / "skills")

        with tempfile.TemporaryDirectory() as tmp:
            upstream = Path(tmp) / "upstream"
            write_skill(upstream, "keeppeek-mcp")
            write_skill(upstream, "keeppeek-camera-debug")
            big = upstream / ".agents" / "skills" / "keeppeek-mcp" / "big.txt"
            big.write_bytes(b"a" * (sync_skills.MAX_FILE_BYTES + 1))
            with self.assertRaisesRegex(ValueError, "exceeds"):
                sync_skills.sync_skills(upstream, Path(tmp) / "skills")

    def test_sync_rolls_back_destination_when_replace_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            upstream = tmp_path / "upstream"
            dest = tmp_path / "skills"
            write_skill(upstream, "keeppeek-mcp")
            write_skill(upstream, "keeppeek-camera-debug")
            dest.mkdir()
            sentinel = dest / "keep-sentinel.txt"
            sentinel.write_text("intact", encoding="utf-8")

            real_replace = sync_skills.os.replace
            calls = {"count": 0}

            def failing_second_replace(src: Path, dst: Path) -> None:
                calls["count"] += 1
                if calls["count"] == 2:
                    raise OSError("simulated swap failure")
                real_replace(src, dst)

            with (
                mock.patch.object(
                    sync_skills.os, "replace", side_effect=failing_second_replace
                ),
                self.assertRaisesRegex(OSError, "simulated swap failure"),
            ):
                sync_skills.sync_skills(upstream, dest)

            self.assertEqual(sentinel.read_text(encoding="utf-8"), "intact")

    def test_parse_frontmatter_handles_folded_blocks_and_rejects_empty_block(
        self,
    ) -> None:
        parsed = sync_skills.parse_frontmatter(
            "---\nname: sample\ndescription: >-\n  Line one\n  line two.\nlicense: MIT\n---\n"
        )
        self.assertEqual(parsed["description"], "Line one line two.")
        empty_block = sync_skills.parse_frontmatter(
            "---\nname: sample\ndescription: >-\nlicense: MIT\n---\n"
        )
        self.assertEqual(empty_block["description"], "")

    def test_validate_live_repository_and_reject_schema_root_and_path_violations(
        self,
    ) -> None:
        version = validate_plugin.validate_repository(REPO_ROOT)
        self.assertRegex(version, r"^\d+\.\d+\.\d+")

        with tempfile.TemporaryDirectory() as tmp:
            copy_root = copy_repo(Path(tmp) / "repo")
            (copy_root / "plugin.json").write_text(
                '{"name": "keeppeek"}\n', encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "root plugin.json"):
                validate_plugin.validate_repository(copy_root)

        with tempfile.TemporaryDirectory() as tmp:
            copy_root = copy_repo(Path(tmp) / "repo")
            agy_path = copy_root / ".antigravity-plugin" / "plugin.json"
            data = json.loads(agy_path.read_text(encoding="utf-8"))
            data["unexpectedKey"] = True
            agy_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "disallowed keys"):
                validate_plugin.validate_repository(copy_root)

        with tempfile.TemporaryDirectory() as tmp:
            copy_root = copy_repo(Path(tmp) / "repo")
            cursor_path = copy_root / ".cursor-plugin" / "plugin.json"
            data = json.loads(cursor_path.read_text(encoding="utf-8"))
            data["skills"] = "../outside"
            cursor_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "escapes repo root"):
                validate_plugin.validate_repository(copy_root)

        with tempfile.TemporaryDirectory() as tmp:
            copy_root = copy_repo(Path(tmp) / "repo")
            cursor_path = copy_root / ".cursor-plugin" / "plugin.json"
            data = json.loads(cursor_path.read_text(encoding="utf-8"))
            data["logo"] = r"assets\logo.svg"
            cursor_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid relative path"):
                validate_plugin.validate_repository(copy_root)

    def test_validate_rejects_svg_attacks_stray_skill_files_secrets_and_version_drift(
        self,
    ) -> None:
        for bad_svg, pattern in (
            ('<!DOCTYPE svg><svg viewBox="0 0 256 256"/>', "DOCTYPE"),
            (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 inf inf"/>',
                "viewBox",
            ),
            (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 128"/>',
                "viewBox",
            ),
            ('<fakesvg viewBox="0 0 256 256"/>', "root element"),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                copy_root = copy_repo(Path(tmp) / "repo")
                (copy_root / "assets" / "logo.svg").write_text(
                    bad_svg, encoding="utf-8"
                )
                with self.assertRaisesRegex(ValueError, pattern):
                    validate_plugin.validate_repository(copy_root)

        with tempfile.TemporaryDirectory() as tmp:
            copy_root = copy_repo(Path(tmp) / "repo")
            (copy_root / "skills" / "stray.txt").write_text("oops", encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "only non-symlink skill directories"
            ):
                validate_plugin.validate_repository(copy_root)

        with tempfile.TemporaryDirectory() as tmp:
            copy_root = copy_repo(Path(tmp) / "repo")
            mcp_path = copy_root / "mcp.json"
            mcp_data = json.loads(mcp_path.read_text(encoding="utf-8"))
            synthetic_key = str(uuid.UUID(int=1))
            mcp_data["mcpServers"]["keeppeek"]["env"] = {
                "KEEPPEEK_ACCESS_KEY": synthetic_key
            }
            mcp_path.write_text(json.dumps(mcp_data, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "potential secret"):
                validate_plugin.validate_repository(copy_root)

        with tempfile.TemporaryDirectory() as tmp:
            copy_root = copy_repo(Path(tmp) / "repo")
            gemini_path = copy_root / "gemini-extension.json"
            gemini_data = json.loads(gemini_path.read_text(encoding="utf-8"))
            gemini_data["version"] = "9.9.9"
            gemini_path.write_text(
                json.dumps(gemini_data, indent=2) + "\n", encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "version mismatch"):
                validate_plugin.validate_repository(copy_root)

    def test_github_workflows_enforce_sha_pinning_permissions_and_actor_gates(
        self,
    ) -> None:
        import re

        workflows = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertGreaterEqual(len(workflows), 4)
        sha_pin = re.compile(r"^\s*-?\s*uses:\s*[^@\s]+@[0-9a-f]{40}(?:\s+#.*)?$")
        any_uses = re.compile(r"^\s*-?\s*uses:\s*(.+)$")
        for workflow in workflows:
            text = workflow.read_text(encoding="utf-8")
            self.assertIn(
                "permissions:\n  contents: read",
                text,
                f"{workflow.name} must declare read-only top-level permissions",
            )
            self.assertIn(
                "github.repository == 'xnorpx/keeppeek-agent-plugin'",
                text,
                f"{workflow.name} must pin repository",
            )
            self.assertIn(
                "github.actor == 'xnorpx'",
                text,
                f"{workflow.name} must pin actor",
            )
            self.assertIn(
                "github.triggering_actor == 'xnorpx'",
                text,
                f"{workflow.name} must pin triggering_actor",
            )
            if "pull_request:" in text:
                self.assertIn(
                    "github.event.pull_request.head.repo.full_name == 'xnorpx/keeppeek-agent-plugin'",
                    text,
                    f"{workflow.name} must block fork pull requests",
                )
            for line in text.splitlines():
                if any_uses.match(line):
                    self.assertRegex(
                        line,
                        sha_pin,
                        f"{workflow.name} has unpinned action: {line.strip()}",
                    )


if __name__ == "__main__":
    unittest.main()
