# Local Gemma for Codex

Install: `bash install.sh` (or `bash install.sh /absolute/path/to/.venv`). Requires existing `google-antigravity`, `litert-lm` and registered `gemma4-26b`. Fresh installation does not overwrite existing files.

In one terminal run `~/.local/bin/local-gemma-serve`. In another run `~/.local/bin/local-gemma ask 'Return the word OK'`.

To use SDK agent mode, stop the standalone server with Ctrl+C (or use `local-gemma-service stop` for a managed server), then run `~/.local/bin/local-gemma agent --workspace "$PWD" 'Find potential bugs and report evidence'` in the project directory. Agent mode starts and stops its own engine. It has read-only tool policies, not an OS-level security sandbox. No automatic edits or shell execution. Only use in trusted workspaces.

Start a new local Codex session and invoke `$local-gemma`. The skill includes a single explicitly approved Codex loopback permission retry; see below. No MCP is required. Cloud inference is opt-in; local inference is the default. The HTTP server is bound to localhost. The configuration targets 16K total context for standalone serving; SDK defaults are separate. No daemon is installed automatically; see [optional macOS service](docs/launchagent.md).

## Optional Google Gemini API backend

Use the Gemini Developer API (AI Studio API key), not the local server. No new Python dependencies or model download are required. The default backend remains local; there is no automatic cloud fallback.

From a checkout, with a compatible Python 3.9+:

```sh
# Set GEMINI_API_KEY in your environment using your existing secret storage.
python3 local-gemma/scripts/gemma.py ask --backend google --stdin <<'EOF'
Return only the integer result of 17 * 23
EOF
```

For an existing installation, run `bash install.sh --upgrade-google` to replace only the two CLI runtime files (previous files are backed up). Optionally run `bash install.sh --upgrade-skill` to update the skill separately. Fresh installs already include the cloud backend.

```sh
local-gemma ask 'Return only 391' --backend google
local-gemma ask 'Review this code' --backend google --model gemma-4-31b-it --stdin < relative/path.c
local-gemma agent --backend google --workspace "$PWD" 'Investigate the project; cite file paths and lines.'
```

Default cloud model: `gemma-4-26b-a4b-it`. Any compatible Gemini API model ID can be selected with `--model`. Credentials are read from `GEMINI_API_KEY` or `GOOGLE_API_KEY` (in that order), sent in the HTTPS header, never passed on the command line. The key must be enabled for the Gemini Developer API; this does not implement Vertex AI OAuth. HTTP 429 is reported without automatic retries. Local service and engine locks are not used in cloud mode.

**Privacy:** cloud mode sends your prompt, explicitly supplied stdin and any requested tool results to Google. Use only a trusted Git workspace whose tracked content you are permitted to share; do not assume the API is private or free merely because you have a key. The cloud agent can list/find tracked paths, read small UTF-8 files and search their contents. It excludes untracked files, symlinks and common credential filenames but cannot detect secrets in ordinary source files. Tool rounds and file sizes are bounded. Commands, edits, compilation and test execution are not enabled in agent mode; use your normal shell to perform those actions. The local backend's existing policies are unchanged.

See [Gemma API documentation](https://gemma.ai/deployment/gemini-api/) for supported models. Unit tests mock the HTTP exchange; a live smoke test requires your API key and network access.

## Update an existing skill (without changing the runtime)

This skill-only upgrade does not install the new LaunchAgent CLI or guarded server wrapper. To adopt the service on an existing installation, see the migration notes in [optional macOS service](docs/launchagent.md).

Run `bash install.sh --upgrade-skill` from the updated checkout. It replaces only the installed `SKILL.md`, saves the previous file under `~/.local/state/local-gemma/backups/skill.*/SKILL.md` (the exact path is printed), and leaves the JSON configuration, scripts, wrappers and other custom files unchanged. No model download or virtual environment is needed for this operation. Review the backup and manually reapply any custom skill instructions if appropriate. To roll back, copy the printed backup file over the installed `SKILL.md`. Start a new Codex session after upgrading.

## Codex approval and smoke test

With the existing server healthy, run this in a normal terminal:

```sh
~/.local/bin/local-gemma ask 'Return only the integer result of 17 * 23'
```

Expected answer: 391 and HTTP 200 in the local server log. If no server is running, start it once in a separate terminal. In a new local Codex session, invoke `$local-gemma` with the same task and verify the actual CLI output and server log. Repeat both checks after fresh installation or skill upgrade.

If the initial Codex ask fails with EPERM/EACCES specifically on the loopback connection to 127.0.0.1:9379, the skill requests explicit approval for one retry of the same command using `sandbox_permissions="require_escalated"` and the prefix `["/absolute/path/to/local-gemma", "ask"]` (substitute the actual installed absolute path). Approval is subject to Codex policy. If denied/unavailable, or the retry fails, stop; no bypass, global policy changes, broad prefix, duplicate server or cloud fallback. Connection refused, timeouts, HTTP/model errors and unrelated permission errors are not escalation triggers.

Observed on 2026-12-02 before this repository fix: the terminal returned 391 with HTTP 200 (cold elapsed time 16.331 s); starting a second server failed with address already in use. The installed skill's single approved retry restored Codex inference. This historical result is not a post-upgrade test. Also verify denial separately (deny the approval and confirm no further attempt), and with the server deliberately stopped verify connection refusal is reported without escalation. Restore the server manually afterwards.

## Development validation (no model required)

```sh
python3 -m venv .venv-dev
source .venv-dev/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
bash -n install.sh
```

CI runs these checks on Linux and macOS with fake installation environments and validates YAML front matter and skill instructions. It does not execute real Codex approvals or inference; use the smoke test above for those.

## Experimental LiteRT-LM evaluation

See [2026-12-18 evaluation](docs/litert-lm-evaluation-2026-12-18.md) for updated Gemma 4 artifacts, M5 Max benchmarks, thinking-budget experiments, GPU allocation limits and HTTP API findings. These are experimental results, not changes to installation defaults. Follow-up: [reasoning effort #19](https://github.com/hibernick/local-gemma/issues/19), [tool calling #20](https://github.com/hibernick/local-gemma/issues/20), [benchmarks and quality #21](https://github.com/hibernick/local-gemma/issues/21).
