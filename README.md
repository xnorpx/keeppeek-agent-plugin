# KeepPeek Agent Plugin

Official MIT-licensed multi-client agent plugin for [KeepPeek](https://github.com/xnorpx/keeppeek), a local-first network video recorder (NVR) and WebRTC media gateway.

KeepPeek distributes this plugin directly from GitHub. You do not need any third-party marketplace listing to install or update it.

## What this plugin provides

- **MCP server (`keeppeek`):** Connects your AI client to the local `keeppeek mcp` stdio bridge (38 MCP tools and 3 read-only resources).
- **Skill `keeppeek-mcp`:** Guides safe KeepPeek MCP setup, zero-plaintext camera onboarding (`{secret:KEY}` references, `keeppeek secret`, loopback `/mcp/secret-entry`), dry-run configuration plans, and recorder troubleshooting.
- **Skill `keeppeek-camera-debug`:** Guides opt-in camera protocol debugging, decrypted PCAPNG and bitstream capture, live log streaming (`keeppeek mcp logs`), and offline `ReplayCameraServer` reproduction fixtures.

## Prerequisites

1. Install [KeepPeek](https://github.com/xnorpx/keeppeek/releases) and place the `keeppeek` binary on your `PATH`.
2. Enable MCP in KeepPeek from a trusted local browser in **Settings → Integrations → MCP server**, or set `[mcp].enabled = true` in `config.toml` and restart KeepPeek.

KeepPeek disables MCP writes, hardware writes, snapshots, and camera debugging by default. Even without `--read-only`, write tools stay blocked until a human Administrator explicitly enables them in `config.toml`. See the [KeepPeek MCP guide](https://xnorpx.github.io/keeppeek/mcp.html).

## Install directly from GitHub

Every supported client installs this plugin directly from `https://github.com/xnorpx/keeppeek-agent-plugin`:

### Antigravity

Clone or copy this repository into your Antigravity plugins directory (`~/.gemini/config/plugins/keeppeek` on macOS/Linux or `%USERPROFILE%\.gemini\config\plugins\keeppeek` on Windows), or install with the Antigravity CLI:

```sh
agy plugin install https://github.com/xnorpx/keeppeek-agent-plugin
```

### Claude Code

Add the Git repository as a marketplace and install the plugin:

```text
/plugin marketplace add xnorpx/keeppeek-agent-plugin
/plugin install keeppeek@keeppeek
```

### OpenAI Codex

Add this repository as a Git marketplace in Codex CLI or workspace settings, then install `keeppeek` from Codex plugins:

```sh
codex plugin marketplace add https://github.com/xnorpx/keeppeek-agent-plugin
```

### Cursor

Add `xnorpx/keeppeek-agent-plugin` from Cursor's plugin marketplace settings, or clone it as a local plugin package.

### VS Code / GitHub Copilot CLI

Add this repository as a marketplace and install the plugin:

```sh
copilot plugin marketplace add xnorpx/keeppeek-agent-plugin
copilot plugin install keeppeek@keeppeek
```

### Gemini CLI

Install directly from GitHub:

```sh
gemini extensions install https://github.com/xnorpx/keeppeek-agent-plugin
```

## Remote servers and read-only overrides

By default, the plugin runs `keeppeek mcp`, which targets your local KeepPeek server (`config.toml` or `http://127.0.0.1:8081`). To target a remote HTTPS KeepPeek server or enforce a client-side read-only lock, configure your client's MCP server entry with `--server`, `--credential-file` (or `KEEPPEEK_ACCESS_KEY`), and `--read-only`. Never hardcode access keys or camera passwords in repository files or chat.

## Architecture and maintenance process

This repository separates multi-client packaging from skill authoring so skills never fork or drift across repositories:

- **Skill source of truth (`xnorpx/keeppeek`):** Both canonical skills live in [`xnorpx/keeppeek/.agents/skills/keeppeek-mcp/`](https://github.com/xnorpx/keeppeek/tree/main/.agents/skills/keeppeek-mcp) and [`xnorpx/keeppeek/.agents/skills/keeppeek-camera-debug/`](https://github.com/xnorpx/keeppeek/tree/main/.agents/skills/keeppeek-camera-debug). Each directory contains an MIT `LICENSE` file and `license: MIT` frontmatter.
- **Client packaging (`xnorpx/keeppeek-agent-plugin`):** This repository stores client manifests, self-hosted marketplace catalogs, MCP server configs, and branding assets. Do not edit files under `skills/` here.
- **Isolated provider manifests:** Do not add a root `plugin.json`. Keeping `.antigravity-plugin/plugin.json` separate from `.github/plugin/plugin.json` avoids conflicts between Antigravity fields (`displayName`, `logo`, `suggestedPrompts`) and Agent Plugins 1.0 (`additionalProperties: false`).

### Repository layout

| Path | Role |
| --- | --- |
| `skills/` | Auto-synced daily from `xnorpx/keeppeek/.agents/skills/` (read-only mirror) |
| `.antigravity-plugin/plugin.json`, `mcp_config.json` | Antigravity plugin manifest and MCP config |
| `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.mcp.json` | Claude Code plugin manifest, Git marketplace, and MCP config |
| `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `.mcp.json` | OpenAI Codex plugin manifest, Git marketplace, and MCP config |
| `.cursor-plugin/plugin.json`, `.cursor-plugin/marketplace.json`, `.mcp.json` | Cursor plugin manifest, Git marketplace, and MCP config |
| `.github/plugin/plugin.json`, `.github/plugin/marketplace.json`, `mcp.json` | VS Code and GitHub Copilot plugin manifest, Git marketplace, and Agent Plugins 1.0 MCP config |
| `gemini-extension.json` | Gemini CLI extension manifest (Gemini CLI discovers `skills/` automatically) |
| `assets/logo.svg` | Shared square KeepPeek SVG icon with high-contrast light and dark strokes |
| `scripts/sync_skills.py`, `scripts/validate_plugin.py` | Dependency-free Python 3.12 sync and validation scripts |

### Daily automated sync

The [Sync MIT Skills from KeepPeek](.github/workflows/sync-skills.yml) workflow runs once per day at `06:17 UTC` and on manual dispatch:

1. Uses sparse checkout to fetch only `.agents/skills/keeppeek-mcp` and `.agents/skills/keeppeek-camera-debug` from `xnorpx/keeppeek` (`main` by default).
2. Runs `scripts/sync_skills.py`, which enforces strict MIT `LICENSE` validation, `license: MIT` frontmatter, file/size bounds, symlink rejection, LF line endings, and atomic directory replacement with rollback.
3. Runs `scripts/validate_plugin.py` and `tests/test_scripts.py` to check every client manifest, path reference, SVG bound, and scan for secrets.
4. Commits and pushes to `main` with the upstream commit SHA only when files under `skills/` change.

To trigger a sync immediately after merging a skill change in `xnorpx/keeppeek`:

```sh
gh workflow run sync-skills.yml --repo xnorpx/keeppeek-agent-plugin
```

You can also pass `-f upstream_ref=<branch-tag-or-sha>` to test a branch, tag, or commit before merging.

### Updating skills or client manifests

- **To change skill instructions:** Open a pull request against [`xnorpx/keeppeek`](https://github.com/xnorpx/keeppeek) editing `.agents/skills/keeppeek-mcp/SKILL.md` or `.agents/skills/keeppeek-camera-debug/SKILL.md`. After it merges to `main`, the daily workflow pulls the update automatically.
- **To change client manifests, MCP config, logo, or version:** Edit the files in this repository and keep `version` identical across every plugin manifest and marketplace catalog (`plugins[0].version`). Check the repository locally with Python 3.12+ (standard library only):

```sh
python scripts/validate_plugin.py
python -m unittest discover -s tests -v
```

To run a local sync against a sibling `xnorpx/keeppeek` checkout:

```sh
python scripts/sync_skills.py --upstream-dir ../keeppeek --dest-dir skills
```

## License

This repository and the synced KeepPeek skills under `skills/` use the [MIT License](LICENSE). KeepPeek's server core in [`xnorpx/keeppeek`](https://github.com/xnorpx/keeppeek) remains `AGPL-3.0-only`.
