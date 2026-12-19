#!/usr/bin/env python3
"""Sync MIT-licensed canonical skills from xnorpx/keeppeek into skills/."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path

CANONICAL_SKILLS: tuple[str, ...] = ("keeppeek-mcp", "keeppeek-camera-debug")
MAX_FILES_PER_SKILL = 16
MAX_DIRS_PER_SKILL = 8
MAX_DEPTH = 4
MAX_FILE_BYTES = 262_144
MAX_SKILL_TOTAL_BYTES = 524_288
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
COPYRIGHT_LINE_RE = re.compile(r"^Copyright \(c\) \d{4}(?:-\d{4})? .+$")

CANONICAL_MIT_BODY_WORDS = (
    "Permission is hereby granted, free of charge, to any person obtaining a copy "
    'of this software and associated documentation files (the "Software"), to deal '
    "in the Software without restriction, including without limitation the rights "
    "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell "
    "copies of the Software, and to permit persons to whom the Software is "
    "furnished to do so, subject to the following conditions: "
    "The above copyright notice and this permission notice shall be included in all "
    "copies or substantial portions of the Software. "
    'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR '
    "IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, "
    "FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE "
    "AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER "
    "LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, "
    "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE "
    "SOFTWARE."
)


def _strip_single_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value


def parse_frontmatter(markdown: str) -> dict[str, str]:
    """Parse top-level YAML frontmatter scalars, rejecting duplicates and empty blocks."""
    match = FRONTMATTER_RE.match(markdown)
    if match is None:
        raise ValueError("missing valid YAML frontmatter delimited by ---")
    fields: dict[str, str] = {}
    lines = match.group(1).splitlines()
    index = 0
    while index < len(lines):
        raw_line = lines[index]
        stripped = raw_line.strip()
        index += 1
        if not stripped or stripped.startswith("#"):
            continue
        if raw_line[0].isspace() or ":" not in raw_line:
            raise ValueError(f"unsupported frontmatter line: {raw_line!r}")
        key, raw_value = raw_line.split(":", 1)
        key = key.strip()
        if not key or key in fields:
            raise ValueError(f"invalid or duplicate frontmatter key: {key!r}")
        value = raw_value.strip()
        if value in (">", ">-", "|", "|-"):
            block_lines: list[str] = []
            while index < len(lines) and (
                not lines[index].strip() or lines[index][0].isspace()
            ):
                if lines[index].strip():
                    block_lines.append(lines[index].strip())
                index += 1
            value = " ".join(block_lines).strip()
        else:
            value = _strip_single_quotes(value)
        fields[key] = value
    return fields


def validate_mit_license(license_text: str, source_label: str) -> None:
    """Verify exact standard MIT License header, copyright line, and body terms."""
    normalized = license_text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [
        part.strip() for part in normalized.strip().split("\n\n") if part.strip()
    ]
    if len(paragraphs) != 5:
        raise ValueError(f"{source_label}: expected standard 5-paragraph MIT License")
    if paragraphs[0] != "MIT License":
        raise ValueError(f"{source_label}: must start with 'MIT License'")
    if not COPYRIGHT_LINE_RE.match(paragraphs[1]):
        raise ValueError(f"{source_label}: invalid copyright line: {paragraphs[1]!r}")
    body_words = " ".join(" ".join(paragraphs[2:]).split())
    if body_words != CANONICAL_MIT_BODY_WORDS:
        raise ValueError(
            f"{source_label}: MIT License body does not match canonical terms"
        )


def read_bounded_utf8(path: Path, max_bytes: int = MAX_FILE_BYTES) -> str:
    """Stat before read to enforce regular non-symlink UTF-8 files without BOM."""
    st = path.stat(follow_symlinks=False)
    if stat.S_ISLNK(st.st_mode):
        raise ValueError(f"refusing symlink: {path}")
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"expected regular file: {path}")
    if st.st_size > max_bytes:
        raise ValueError(f"file exceeds {max_bytes} bytes ({st.st_size}): {path}")
    with path.open("rb") as handle:
        raw = handle.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"file exceeds {max_bytes} bytes: {path}")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"UTF-8 BOM is forbidden: {path}")
    return raw.decode("utf-8")


def _assert_real_dir(path: Path, label: str) -> Path:
    st = path.stat(follow_symlinks=False)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise ValueError(f"{label} must be a non-symlink directory: {path}")
    return path.resolve(strict=True)


def validate_upstream_skill(
    skill_name: str, skill_dir: Path
) -> list[tuple[Path, bytes]]:
    """Verify MIT licensing and traversal bounds, returning relative paths and LF bytes."""
    resolved_root = _assert_real_dir(skill_dir, f"upstream skill {skill_name}")
    collected: list[tuple[Path, bytes]] = []
    dir_count = 0
    total_bytes = 0
    for root, dirs, files in os.walk(skill_dir, followlinks=False):
        dirs.sort()
        files.sort()
        root_path = Path(root)
        depth = len(root_path.relative_to(skill_dir).parts)
        if depth > MAX_DEPTH:
            raise ValueError(
                f"skill {skill_name} exceeds max directory depth {MAX_DEPTH}"
            )
        for dirname in dirs:
            dir_count += 1
            if dir_count > MAX_DIRS_PER_SKILL:
                raise ValueError(
                    f"skill {skill_name} exceeds {MAX_DIRS_PER_SKILL} directories"
                )
            if (root_path / dirname).is_symlink():
                raise ValueError(f"refusing symlink directory: {root_path / dirname}")
        for filename in files:
            if len(collected) >= MAX_FILES_PER_SKILL:
                raise ValueError(
                    f"skill {skill_name} exceeds {MAX_FILES_PER_SKILL} files"
                )
            candidate = root_path / filename
            text = read_bounded_utf8(candidate)
            candidate.resolve(strict=True).relative_to(resolved_root)
            lf_bytes = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
            total_bytes += len(lf_bytes)
            if total_bytes > MAX_SKILL_TOTAL_BYTES:
                raise ValueError(
                    f"skill {skill_name} exceeds {MAX_SKILL_TOTAL_BYTES} total bytes"
                )
            collected.append((candidate.relative_to(skill_dir), lf_bytes))

    files_by_rel = {rel.as_posix(): data for rel, data in collected}
    if "SKILL.md" not in files_by_rel:
        raise ValueError(f"skill {skill_name} is missing SKILL.md")
    if "LICENSE" not in files_by_rel:
        raise ValueError(f"skill {skill_name} is missing MIT LICENSE file")
    validate_mit_license(
        files_by_rel["LICENSE"].decode("utf-8"), f"upstream {skill_name}/LICENSE"
    )
    frontmatter = parse_frontmatter(files_by_rel["SKILL.md"].decode("utf-8"))
    if frontmatter.get("name") != skill_name:
        raise ValueError(f"skill {skill_name} frontmatter name mismatch")
    if frontmatter.get("license") != "MIT":
        raise ValueError(f"skill {skill_name} frontmatter must declare 'license: MIT'")
    if not frontmatter.get("description"):
        raise ValueError(f"skill {skill_name} frontmatter is missing description")
    return collected


def _atomic_replace_dir(stage_dir: Path, dest_dir: Path) -> None:
    """Swap stage_dir into dest_dir with backup and rollback on error."""
    if dest_dir.is_symlink():
        raise ValueError(f"refusing symlink destination: {dest_dir}")
    backup_dir: Path | None = None
    if dest_dir.exists():
        backup_dir = Path(
            tempfile.mkdtemp(dir=dest_dir.parent, prefix=".skills-backup-")
        )
        backup_dir.rmdir()
        os.replace(dest_dir, backup_dir)
    try:
        os.replace(stage_dir, dest_dir)
    except Exception:
        if backup_dir is not None and backup_dir.exists() and not dest_dir.exists():
            os.replace(backup_dir, dest_dir)
        raise
    if backup_dir is not None and backup_dir.exists():
        shutil.rmtree(backup_dir)


def sync_skills(upstream_dir: Path, dest_dir: Path) -> list[str]:
    """Validate and atomically mirror canonical MIT skills from upstream_dir into dest_dir."""
    _assert_real_dir(upstream_dir, "upstream directory")
    _assert_real_dir(upstream_dir / ".agents", "upstream .agents")
    source_root = _assert_real_dir(
        upstream_dir / ".agents" / "skills", "upstream .agents/skills"
    )

    staged_payloads = {
        skill_name: validate_upstream_skill(skill_name, source_root / skill_name)
        for skill_name in CANONICAL_SKILLS
    }

    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(dir=dest_dir.parent, prefix=".skills-stage-"))
    try:
        written_files: list[str] = []
        for skill_name, entries in staged_payloads.items():
            for rel_path, payload in entries:
                target = stage_dir / skill_name / rel_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                written_files.append(f"{skill_name}/{rel_path.as_posix()}")
        _atomic_replace_dir(stage_dir, dest_dir)
        return sorted(written_files)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sync canonical MIT skills from a xnorpx/keeppeek checkout."
    )
    parser.add_argument(
        "--upstream-dir",
        type=Path,
        required=True,
        help="Path to the checked-out xnorpx/keeppeek repository root.",
    )
    parser.add_argument(
        "--dest-dir",
        type=Path,
        default=Path("skills"),
        help="Destination skills directory (default: skills).",
    )
    args = parser.parse_args(argv)

    try:
        synced = sync_skills(args.upstream_dir, args.dest_dir)
    except (ValueError, TypeError, OSError) as error:
        print(f"sync_skills failed: {error}", file=sys.stderr)
        return 1

    print(f"Synced {len(synced)} files across {len(CANONICAL_SKILLS)} MIT skills:")
    for rel in synced:
        print(f"  - {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
