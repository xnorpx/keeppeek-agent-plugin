#!/usr/bin/env python3
"""Validate all KeepPeek multi-client plugin manifests, assets, and synced MIT skills."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from sync_skills import (
    CANONICAL_SKILLS,
    parse_frontmatter,
    read_bounded_utf8,
    validate_mit_license,
)

EXPECTED_PLUGIN_NAME = "keeppeek"
EXPECTED_CLASSIC_MCP_SERVER = {"command": "keeppeek", "args": ["mcp"]}
EXPECTED_AP1_MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
EXPECTED_AP1_MCP_SERVER = {"type": "stdio", "command": "keeppeek", "args": ["mcp"]}
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
SVG_TAGS: frozenset[str] = frozenset({"svg", "{http://www.w3.org/2000/svg}svg"})
SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"KEEPPEEK_ACCESS_KEY[\"'\s:=]+[0-9a-fA-F-]{16,}"),
    re.compile(r"Authorization[\"'\s:=]+Bearer\s+[A-Za-z0-9._-]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]+ PRIVATE KEY-----"),
)

ANTIGRAVITY_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "displayName",
        "version",
        "description",
        "logo",
        "suggestedPrompts",
        "author",
        "homepage",
        "repository",
        "disabled",
    }
)
AGENT_PLUGINS_1_0_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "$schema",
        "name",
        "version",
        "description",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "extensions",
    }
)
CLAUDE_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "$schema",
        "name",
        "displayName",
        "version",
        "description",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "commands",
        "agents",
        "skills",
        "hooks",
        "outputStyles",
        "themes",
        "mcpServers",
        "lspServers",
        "userConfig",
    }
)
CODEX_ALLOWED_KEYS: frozenset[str] = frozenset(
    {"name", "version", "description", "skills", "mcpServers", "interface"}
)
CODEX_INTERFACE_ALLOWED_KEYS: frozenset[str] = frozenset(
    {"displayName", "shortDescription", "category", "logo", "composerIcon"}
)
CURSOR_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "displayName",
        "description",
        "version",
        "minClientVersions",
        "author",
        "publisher",
        "homepage",
        "repository",
        "license",
        "logo",
        "keywords",
        "category",
        "tags",
        "commands",
        "agents",
        "skills",
        "rules",
        "hooks",
        "mcpServers",
        "variables",
    }
)
GEMINI_ALLOWED_KEYS: frozenset[str] = frozenset(
    {"name", "version", "description", "contextFileName", "mcpServers", "settings"}
)
CURSOR_MARKETPLACE_ENTRY_KEYS: frozenset[str] = frozenset(
    {"name", "source", "description"}
)


def require_str(obj: dict[str, object], key: str, source_file: str) -> str:
    """Return a required non-empty string field or raise TypeError/ValueError."""
    value = obj.get(key)
    if not isinstance(value, str):
        raise TypeError(f"{source_file}: field {key!r} must be a string")
    if not value.strip():
        raise ValueError(f"{source_file}: field {key!r} must be non-empty")
    return value


def assert_allowed_keys(
    obj: dict[str, object], allowed: frozenset[str], source_file: str
) -> None:
    unknown = set(obj) - allowed
    if unknown:
        raise ValueError(f"{source_file}: disallowed keys: {sorted(unknown)}")


def load_json(repo_root: Path, rel_path: str) -> dict[str, object]:
    """Load and parse a bounded JSON object relative to repo_root."""
    full_path = repo_root / rel_path
    if not full_path.exists():
        raise ValueError(f"missing required JSON file: {rel_path}")
    data = json.loads(read_bounded_utf8(full_path))
    if not isinstance(data, dict):
        raise TypeError(f"{rel_path} must contain a top-level JSON object")
    return data


def assert_relative_path_exists(
    repo_root: Path, rel_ref: object, *, expect_dir: bool, source_file: str
) -> Path:
    """Resolve a strict POSIX relative path and verify it stays inside repo_root."""
    if not isinstance(rel_ref, str):
        raise TypeError(f"{source_file}: relative path must be a string")
    if not rel_ref or "\\" in rel_ref or ":" in rel_ref or rel_ref.startswith("/"):
        raise ValueError(f"{source_file}: invalid relative path {rel_ref!r}")
    if Path(rel_ref).is_absolute():
        raise ValueError(f"{source_file}: absolute path forbidden: {rel_ref!r}")
    root_resolved = repo_root.resolve(strict=True)
    target = (repo_root / rel_ref).resolve(strict=False)
    try:
        target.relative_to(root_resolved)
    except ValueError as error:
        raise ValueError(
            f"{source_file}: path escapes repo root: {rel_ref!r}"
        ) from error
    if expect_dir and not target.is_dir():
        raise ValueError(f"{source_file}: expected directory at {rel_ref!r}")
    if not expect_dir and not target.is_file():
        raise ValueError(f"{source_file}: expected file at {rel_ref!r}")
    return target


def validate_logo(repo_root: Path, logo_rel: object, source_file: str) -> None:
    """Verify logo is a safe square >=128px SVG without DOCTYPE/ENTITY declarations."""
    logo_path = assert_relative_path_exists(
        repo_root, logo_rel, expect_dir=False, source_file=source_file
    )
    if logo_path.suffix.lower() != ".svg":
        raise ValueError(f"{source_file}: expected .svg logo, got {logo_rel!r}")
    svg_text = read_bounded_utf8(logo_path)
    upper = svg_text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError(f"{logo_rel}: DOCTYPE and ENTITY declarations are forbidden")
    root = ET.fromstring(svg_text)
    if root.tag not in SVG_TAGS:
        raise ValueError(f"{logo_rel}: root element must be <svg>, got {root.tag!r}")
    view_box = root.attrib.get("viewBox", "")
    tokens = [tok for tok in re.split(r"[\s,]+", view_box.strip()) if tok]
    parts = [float(tok) for tok in tokens]
    if (
        len(parts) != 4
        or not all(math.isfinite(val) for val in parts)
        or parts[2] != parts[3]
        or parts[2] < 128
    ):
        raise ValueError(
            f"{logo_rel}: viewBox must be square and >= 128x128, got {view_box!r}"
        )


def validate_mcp_configs(repo_root: Path) -> None:
    """Ensure every MCP config exposes the exact credential-free keeppeek stdio server."""
    for rel_path in ("mcp_config.json", ".mcp.json"):
        data = load_json(repo_root, rel_path)
        assert_allowed_keys(data, frozenset({"mcpServers"}), rel_path)
        if data.get("mcpServers") != {
            EXPECTED_PLUGIN_NAME: EXPECTED_CLASSIC_MCP_SERVER
        }:
            raise ValueError(f"{rel_path}: mcpServers mismatch")

    ap1_mcp = load_json(repo_root, "mcp.json")
    assert_allowed_keys(ap1_mcp, frozenset({"$schema", "mcpServers"}), "mcp.json")
    if ap1_mcp.get("$schema") != EXPECTED_AP1_MCP_SCHEMA:
        raise ValueError(f"mcp.json: $schema must be {EXPECTED_AP1_MCP_SCHEMA!r}")
    if ap1_mcp.get("mcpServers") != {EXPECTED_PLUGIN_NAME: EXPECTED_AP1_MCP_SERVER}:
        raise ValueError(
            "mcp.json: mcpServers must declare Agent Plugins 1.0 stdio server"
        )


def validate_antigravity_and_ap1(repo_root: Path) -> dict[str, dict[str, object]]:
    """Validate Antigravity and GitHub Copilot / Agent Plugins 1.0 manifests."""
    if (repo_root / "plugin.json").exists():
        raise ValueError(
            "root plugin.json must not exist; isolate provider manifests to avoid schema conflicts"
        )
    agy_path = ".antigravity-plugin/plugin.json"
    agy = load_json(repo_root, agy_path)
    assert_allowed_keys(agy, ANTIGRAVITY_ALLOWED_KEYS, agy_path)
    prompts = agy.get("suggestedPrompts")
    if (
        not isinstance(prompts, list)
        or not (1 <= len(prompts) <= 3)
        or not all(isinstance(p, str) and p.strip() for p in prompts)
    ):
        raise ValueError(
            f"{agy_path}: suggestedPrompts must contain 1..3 non-empty strings"
        )
    validate_logo(repo_root, require_str(agy, "logo", agy_path), agy_path)

    gh_path = ".github/plugin/plugin.json"
    gh_plugin = load_json(repo_root, gh_path)
    assert_allowed_keys(gh_plugin, AGENT_PLUGINS_1_0_ALLOWED_KEYS, gh_path)
    if (
        gh_plugin.get("$schema")
        != "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    ):
        raise ValueError(f"{gh_path}: must declare Agent Plugins 1.0.0 $schema")
    return {agy_path: agy, gh_path: gh_plugin}


def validate_claude_codex_cursor_gemini(
    repo_root: Path,
) -> dict[str, dict[str, object]]:
    """Validate Claude Code, Codex, Cursor, and Gemini CLI manifests."""
    claude_path = ".claude-plugin/plugin.json"
    claude = load_json(repo_root, claude_path)
    assert_allowed_keys(claude, CLAUDE_ALLOWED_KEYS, claude_path)
    assert_relative_path_exists(
        repo_root, claude.get("skills"), expect_dir=True, source_file=claude_path
    )
    assert_relative_path_exists(
        repo_root, claude.get("mcpServers"), expect_dir=False, source_file=claude_path
    )

    codex_path = ".codex-plugin/plugin.json"
    codex = load_json(repo_root, codex_path)
    assert_allowed_keys(codex, CODEX_ALLOWED_KEYS, codex_path)
    assert_relative_path_exists(
        repo_root, codex.get("skills"), expect_dir=True, source_file=codex_path
    )
    assert_relative_path_exists(
        repo_root, codex.get("mcpServers"), expect_dir=False, source_file=codex_path
    )
    iface = codex.get("interface")
    if not isinstance(iface, dict):
        raise TypeError(f"{codex_path}: 'interface' must be an object")
    assert_allowed_keys(iface, CODEX_INTERFACE_ALLOWED_KEYS, f"{codex_path}#interface")
    require_str(iface, "displayName", f"{codex_path}#interface")
    validate_logo(repo_root, iface.get("logo"), f"{codex_path}#interface.logo")
    validate_logo(
        repo_root, iface.get("composerIcon"), f"{codex_path}#interface.composerIcon"
    )

    cursor_path = ".cursor-plugin/plugin.json"
    cursor = load_json(repo_root, cursor_path)
    assert_allowed_keys(cursor, CURSOR_ALLOWED_KEYS, cursor_path)
    validate_logo(repo_root, cursor.get("logo"), cursor_path)
    assert_relative_path_exists(
        repo_root, cursor.get("skills"), expect_dir=True, source_file=cursor_path
    )
    assert_relative_path_exists(
        repo_root, cursor.get("mcpServers"), expect_dir=False, source_file=cursor_path
    )

    gemini_path = "gemini-extension.json"
    gemini = load_json(repo_root, gemini_path)
    assert_allowed_keys(gemini, GEMINI_ALLOWED_KEYS, gemini_path)
    if gemini.get("mcpServers") != {EXPECTED_PLUGIN_NAME: EXPECTED_CLASSIC_MCP_SERVER}:
        raise ValueError(f"{gemini_path}: mcpServers mismatch")

    return {
        claude_path: claude,
        codex_path: codex,
        cursor_path: cursor,
        gemini_path: gemini,
    }


def validate_marketplaces(repo_root: Path, version: str) -> None:
    """Validate all provider marketplace catalogs point cleanly at the root plugin."""
    for rel_path in (
        ".claude-plugin/marketplace.json",
        ".cursor-plugin/marketplace.json",
        ".github/plugin/marketplace.json",
    ):
        catalog = load_json(repo_root, rel_path)
        plugins = catalog.get("plugins")
        if not isinstance(plugins, list) or len(plugins) != 1:
            raise ValueError(f"{rel_path}: expected exactly one plugin entry")
        entry = plugins[0]
        if not isinstance(entry, dict):
            raise TypeError(f"{rel_path}: plugin entry must be an object")
        if rel_path == ".cursor-plugin/marketplace.json":
            assert_allowed_keys(entry, CURSOR_MARKETPLACE_ENTRY_KEYS, f"{rel_path}[0]")
        if entry.get("name") != EXPECTED_PLUGIN_NAME or entry.get("source") != "./":
            raise ValueError(f"{rel_path}: plugin name/source mismatch")
        if "version" in entry and entry["version"] != version:
            raise ValueError(f"{rel_path}: plugin version mismatch")

    codex_path = ".agents/plugins/marketplace.json"
    codex_market = load_json(repo_root, codex_path)
    codex_plugins = codex_market.get("plugins")
    if not isinstance(codex_plugins, list) or len(codex_plugins) != 1:
        raise ValueError(f"{codex_path}: expected exactly one plugin entry")
    entry = codex_plugins[0]
    if not isinstance(entry, dict) or entry.get("name") != EXPECTED_PLUGIN_NAME:
        raise ValueError(f"{codex_path}: plugin name mismatch")
    if entry.get("source") != {"source": "local", "path": "./"}:
        raise ValueError(f"{codex_path}: invalid local source")


def validate_manifests(repo_root: Path) -> str:
    """Validate every manifest and marketplace catalog and enforce version/name parity."""
    manifests = validate_antigravity_and_ap1(repo_root)
    manifests.update(validate_claude_codex_cursor_gemini(repo_root))
    version = require_str(
        manifests[".antigravity-plugin/plugin.json"], "version", "plugin.json"
    )
    if not SEMVER_RE.match(version):
        raise ValueError(f"invalid semver version: {version!r}")
    for rel_path, manifest in manifests.items():
        if require_str(manifest, "name", rel_path) != EXPECTED_PLUGIN_NAME:
            raise ValueError(f"{rel_path}: name must be {EXPECTED_PLUGIN_NAME!r}")
        if require_str(manifest, "version", rel_path) != version:
            raise ValueError(f"{rel_path}: version mismatch")
        require_str(manifest, "description", rel_path)
    validate_marketplaces(repo_root, version)
    return version


def validate_skills_and_licenses(repo_root: Path) -> None:
    """Verify root MIT LICENSE and synced MIT skills have no stray files or drift."""
    validate_mit_license(read_bounded_utf8(repo_root / "LICENSE"), "LICENSE")
    skills_root = repo_root / "skills"
    if not skills_root.is_dir() or skills_root.is_symlink():
        raise ValueError("missing non-symlink skills/ directory")
    entries = sorted(skills_root.iterdir(), key=lambda p: p.name)
    if any(not entry.is_dir() or entry.is_symlink() for entry in entries):
        raise ValueError("skills/ may contain only non-symlink skill directories")
    if [entry.name for entry in entries] != sorted(CANONICAL_SKILLS):
        raise ValueError(
            f"skills/ directories {[e.name for e in entries]!r} != {sorted(CANONICAL_SKILLS)!r}"
        )
    for skill_name in CANONICAL_SKILLS:
        skill_dir = skills_root / skill_name
        validate_mit_license(
            read_bounded_utf8(skill_dir / "LICENSE"), f"skills/{skill_name}/LICENSE"
        )
        fields = parse_frontmatter(read_bounded_utf8(skill_dir / "SKILL.md"))
        if fields.get("name") != skill_name:
            raise ValueError(f"skills/{skill_name}/SKILL.md frontmatter name mismatch")
        if fields.get("license") != "MIT":
            raise ValueError(
                f"skills/{skill_name}/SKILL.md must declare 'license: MIT'"
            )
        if not fields.get("description"):
            raise ValueError(
                f"skills/{skill_name}/SKILL.md must declare a non-empty description"
            )


def scan_for_symlinks_and_secrets(repo_root: Path) -> None:
    """Reject symlinks and accidental secret literals across all tracked repository files."""
    skip_dirs = {".git", ".upstream-keeppeek", "__pycache__"}
    for root, dirs, files in os.walk(repo_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs)
        root_path = Path(root)
        for dirname in dirs:
            if (root_path / dirname).is_symlink():
                raise ValueError(
                    f"symlink directory is forbidden: {root_path / dirname}"
                )
        for filename in sorted(files):
            file_path = root_path / filename
            if file_path.is_symlink():
                raise ValueError(f"symlink file is forbidden: {file_path}")
            content = read_bounded_utf8(file_path)
            for pattern in SECRET_PATTERNS:
                if pattern.search(content):
                    raise ValueError(f"potential secret detected in {file_path}")


def validate_repository(repo_root: Path) -> str:
    """Run all plugin validation checks and return the validated plugin version."""
    scan_for_symlinks_and_secrets(repo_root)
    validate_mcp_configs(repo_root)
    version = validate_manifests(repo_root)
    validate_skills_and_licenses(repo_root)
    return version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate KeepPeek multi-client plugin manifests and synced skills."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path("."),
        help="Repository root directory (default: current working directory).",
    )
    args = parser.parse_args(argv)
    try:
        version = validate_repository(args.repo_root)
    except (
        ValueError,
        TypeError,
        OSError,
        json.JSONDecodeError,
        ET.ParseError,
    ) as error:
        print(f"validate_plugin failed: {error}", file=sys.stderr)
        return 1

    print(
        f"Validated KeepPeek plugin v{version} across 6 clients and {len(CANONICAL_SKILLS)} MIT skills."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
