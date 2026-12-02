#!/bin/bash
set -euo pipefail
src="$(cd "$(dirname "$0")" && pwd)"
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
