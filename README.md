# KeepPeek Agent Plugin

Official MIT-licensed multi-client agent plugin for [KeepPeek](https://github.com/xnorpx/keeppeek), a local-first network video recorder (NVR) and WebRTC media gateway.

## What this plugin provides

- **MCP server (`keeppeek`):** Connects your AI client to the local `keeppeek mcp` stdio bridge (38 MCP tools and 3 read-only resources).
- **Skill `keeppeek-mcp`:** Guides safe KeepPeek MCP setup, zero-plaintext camera onboarding (`{secret:KEY}` references, `keeppeek secret`, loopback `/mcp/secret-entry`), dry-run configuration plans, and recorder troubleshooting.
- **Skill `keeppeek-camera-debug`:** Guides opt-in camera protocol debugging, decrypted PCAPNG and bitstream capture, live log streaming (`keeppeek mcp logs`), and offline `ReplayCameraServer` reproduction fixtures.

## Prerequisites

1. Install [KeepPeek](https://github.com/xnorpx/keeppeek/releases) and place the `keeppeek` binary on your `PATH`.
2. Enable MCP in KeepPeek from a trusted local browser in **Settings -> Integrations -> MCP server**, or set `[mcp].enabled = true` in `config.toml` and restart KeepPeek.

KeepPeek disables MCP writes, hardware writes, snapshots, and camera debugging by default. Even without `--read-only`, write tools stay blocked until a human Administrator explicitly enables them in `config.toml`. See the [KeepPeek MCP guide](https://xnorpx.github.io/keeppeek/mcp.html).

## Install

### Antigravity

Clone or copy this repository into your Antigravity plugins directory (`~/.gemini/config/plugins/keeppeek` on macOS/Linux or `%USERPROFILE%\.gemini\config\plugins\keeppeek` on Windows), or install with the Antigravity CLI:

```sh
agy plugin install https://github.com/xnorpx/keeppeek-agent-plugin
```

### Claude Code

Add the KeepPeek marketplace and install the plugin:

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

Register the marketplace and install the plugin:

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

## Source of truth and daily sync

Do not edit files under `skills/` in this repository.

The canonical source of truth for `keeppeek-mcp` and `keeppeek-camera-debug` lives in [`xnorpx/keeppeek/.agents/skills/`](https://github.com/xnorpx/keeppeek/tree/main/.agents/skills) under the MIT License. The [Sync MIT Skills](.github/workflows/sync-skills.yml) workflow pulls both skills from `xnorpx/keeppeek` (`main`) once per day. It verifies each skill's MIT `LICENSE` and frontmatter, validates every provider manifest, and commits updates only when upstream skills change.

Open pull requests for skill content changes against [`xnorpx/keeppeek`](https://github.com/xnorpx/keeppeek). Open pull requests for provider manifests, marketplace metadata, or branding assets against this repository.

## Local validation

Requires Python 3.12+ (standard library only, no third-party packages):

```sh
python scripts/validate_plugin.py
python -m unittest discover -s tests -v
```

To sync manually from a local `xnorpx/keeppeek` checkout:

```sh
python scripts/sync_skills.py --upstream-dir ../keeppeek --dest-dir skills
```

## License

This repository and the synced KeepPeek skills under `skills/` use the [MIT License](LICENSE). KeepPeek's server core in [`xnorpx/keeppeek`](https://github.com/xnorpx/keeppeek) remains `AGPL-3.0-only`.
