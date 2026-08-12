#!/usr/bin/env bash
# claude-hud-endpoint-quota — uninstaller
# Restores the previous statusLine (backing up first), then removes the install dir.
set -euo pipefail

CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
DEST="$CFG/claude-hud-endpoint-quota"
SETTINGS="$CFG/settings.json"
PREV="$DEST/.prev-statusline.json"

err() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; }

[ -d "$DEST" ] || { err "install dir not found: $DEST (nothing to uninstall)"; exit 1; }
command -v python3 >/dev/null 2>&1 || { err "python3 is required"; exit 1; }

if [ -f "$SETTINGS" ]; then
  python3 - "$SETTINGS" "$PREV" <<'PY'
import json, os, sys, time, tempfile
settings_path, prev_path = sys.argv[1], sys.argv[2]

with open(settings_path, 'r', encoding='utf-8') as f:
    raw = f.read()
data = json.loads(raw) if raw.strip() else {}

cur = data.get('statusLine')
cmd = cur.get('command') if isinstance(cur, dict) else None
dest_parent = os.path.dirname(os.path.abspath(prev_path))  # == install dir
ours = isinstance(cmd, str) and os.path.dirname(os.path.abspath(cmd)) == dest_parent

if not ours:
    print("statusLine not pointing to this tool; leaving settings unchanged.")
    sys.exit(0)

bak = f"{settings_path}.bak-{int(time.time())}"
with open(bak, 'w', encoding='utf-8') as f:
    f.write(raw)

try:
    with open(prev_path, 'r', encoding='utf-8') as f:
        prev_raw = f.read()
    prev = json.loads(prev_raw) if prev_raw.strip() else None
except FileNotFoundError:
    prev = None

if prev is None:
    data.pop('statusLine', None)
else:
    data['statusLine'] = prev

dirn = os.path.dirname(os.path.abspath(settings_path)) or '.'
fd, tmp = tempfile.mkstemp(dir=dirn, prefix='.settings-', suffix='.tmp')
with os.fdopen(fd, 'w', encoding='utf-8') as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
    f.write('\n')
os.replace(tmp, settings_path)
print(f"settings restored. backup: {bak}")
PY
fi

rm -rf "$DEST"
echo "Removed: $DEST"
echo "Restart Claude Code."
