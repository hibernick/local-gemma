#!/bin/bash
set -euo pipefail
src="$(cd "$(dirname "$0")" && pwd)"
# Opt-in Google backend upgrade for existing installations; preserve wrappers/config.
if [[ "${1:-}" == "--upgrade-google" ]]; then
  if [[ $# -ne 1 ]]; then echo 'Usage: bash install.sh --upgrade-google' >&2; exit 1; fi
  scripts="$HOME/.agents/skills/local-gemma/scripts"
  if [[ ! -d "$scripts" || -L "$scripts" || ! -f "$scripts/gemma.py" || -L "$scripts/gemma.py" ]]; then
    echo 'Expected existing regular runtime files' >&2; exit 1
  fi
  if [[ -L "$scripts/google_backend.py" || ( -e "$scripts/google_backend.py" && ! -f "$scripts/google_backend.py" ) ]]; then
    echo 'Unexpected Google backend target (not overwritten)' >&2; exit 1
  fi
  umask 077
  backups="$HOME/.local/state/local-gemma/backups"
  mkdir -p "$backups"
  backup="$(mktemp -d "$backups/google.XXXXXXXX")"
  cp -p "$scripts/gemma.py" "$backup/"
  if [[ -f "$scripts/google_backend.py" ]]; then cp -p "$scripts/google_backend.py" "$backup/"; fi
  staged="$(mktemp -d "$scripts/.google.XXXXXXXX")"
  trap 'rm -rf "$staged"' EXIT
  cp "$src/local-gemma/scripts/gemma.py" "$src/local-gemma/scripts/google_backend.py" "$staged/"
  mv -f "$staged/google_backend.py" "$scripts/google_backend.py"
  mv -f "$staged/gemma.py" "$scripts/gemma.py"
  printf 'Updated Google runtime. Previous files backed up: %s\n' "$backup"
  exit 0
fi
# Explicit skill-only upgrade: leave the runtime, wrappers and user config intact.
if [[ "${1:-}" == "--upgrade-skill" ]]; then
  if [[ $# -ne 1 ]]; then echo 'Usage: bash install.sh --upgrade-skill' >&2; exit 1; fi
  skill="$HOME/.agents/skills/local-gemma"
  target="$skill/SKILL.md"
  if [[ ! -d "$skill" || -L "$skill" || ! -f "$target" || -L "$target" ]]; then
    echo "Expected existing regular skill file: $target (not overwritten)" >&2; exit 1
  fi
  # Backups outside skill discovery; private directory, unique per upgrade.
  umask 077
  backups="$HOME/.local/state/local-gemma/backups"
  mkdir -p "$backups"
  backup="$(mktemp -d "$backups/skill.XXXXXXXX")"
  cp -p "$target" "$backup/SKILL.md"
  staged="$(mktemp "$skill/.SKILL.md.XXXXXXXX")"
  trap 'rm -f "$staged"' EXIT
  cp "$src/local-gemma/SKILL.md" "$staged"
  chmod 644 "$staged"
  mv -f "$staged" "$target"
  printf 'Updated: %s\nPrevious skill backed up: %s/SKILL.md\n' "$target" "$backup"
  exit 0
fi
venv="${1:-$HOME/litert/.venv}"
venv="$(cd "$venv" && pwd)"
if [[ ! -x "$venv/bin/python" || ! -x "$venv/bin/litert-lm" ]]; then
  echo 'LiteRT Python environment not found. Pass its path as the first argument.' >&2; exit 1
fi
skill="$HOME/.agents/skills/local-gemma"
bin="$HOME/.local/bin"
mkdir -p "$HOME/.agents/skills" "$bin"
for path in "$skill" "$bin/local-gemma" "$bin/local-gemma-serve" "$bin/local-gemma-service"; do
  if [[ -e "$path" || -L "$path" ]]; then echo "Already exists: $path (not overwritten)" >&2; exit 1; fi
done
mkdir -p "$skill"
cp -R "$src/local-gemma/." "$skill/"
# Generate wrappers with escaped shell paths, preserving arguments.
"$venv/bin/python" - "$venv" "$skill" "$bin" <<'PY'
from pathlib import Path
from shlex import quote
import sys
v, skill, b = map(Path, sys.argv[1:])
for name, argv in {
    'local-gemma': [v/'bin/python', skill/'scripts/gemma.py'],
    'local-gemma-serve': [v/'bin/python', skill/'scripts/service.py', 'serve'],
    'local-gemma-service': [v/'bin/python', skill/'scripts/service.py'],
}.items():
    p = b/name
    p.write_text('#!/bin/sh\nexec ' + ' '.join(quote(str(x)) for x in argv) + ' "$@"\n')
    p.chmod(0o755)
PY
printf 'Installed: %s\nStart server: %s/local-gemma-serve\n' "$skill" "$bin"
