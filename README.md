# Local Gemma for Codex

Install: `bash install.sh` (or `bash install.sh /absolute/path/to/.venv`). Requires existing `google-antigravity`, `litert-lm` and registered `gemma4-26b`. The installer does not overwrite existing files.

In one terminal run `~/.local/bin/local-gemma-serve`. In another run `~/.local/bin/local-gemma ask 'Return the word OK'`.

To use SDK agent mode, stop the standalone server with Ctrl+C (or use `local-gemma-service stop` for a managed server), then run `~/.local/bin/local-gemma agent --workspace "$PWD" 'Find potential bugs and report evidence'` in the project directory. Agent mode starts and stops its own engine. It has read-only tool policies, not an OS-level security sandbox. No automatic edits or shell execution. Only use in trusted workspaces.

Start a new local Codex session and invoke `$local-gemma`. The skill may need local shell/loopback permissions. No MCP or cloud endpoint is configured. The HTTP server is bound to localhost. The configuration targets 16K total context for standalone serving; SDK defaults are separate. No daemon is installed automatically; see [optional macOS service](docs/launchagent.md).
