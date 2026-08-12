#!/usr/bin/env bash
# claude-hud-endpoint-quota — installer
#
# Adds an "端点 + 额度" (endpoint + quota) line on top of claude-hud.
# Supports Zhipu (z.ai / BigModel), DeepSeek, and kiro-api.
#
# Usage:
#   ./install.sh                                # from a clone (uses local src/)
#   curl -fsSL <repo>/install.sh | bash         # remote (fetches src/ from GitHub)
set -euo pipefail

# ----- config (fill GH_REPO after pushing to GitHub) -----
GH_REPO="YorrickBao/claude-hud-endpoint-quota"
INSTALL_NAME="claude-hud-endpoint-quota"

# ----- resolve -----
CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
DEST="$CFG/$INSTALL_NAME"
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"

say() { printf '%s\n' "$*"; }
err() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; }

# ----- locate payload (local src/ vs remote fetch) -----
if [ -f "$SCRIPT_DIR/src/hud-launcher.sh" ] && [ -f "$SCRIPT_DIR/uninstall.sh" ]; then
  SRC="$SCRIPT_DIR/src"
  UNINSTALL_SRC="$SCRIPT_DIR/uninstall.sh"
else
  if [ "$GH_REPO" = "OWNER/claude-hud-endpoint-quota" ]; then
    err "Running piped from a URL, but GH_REPO is not set in install.sh."
    err "Clone the repo and run ./install.sh, or set GH_REPO first."
    exit 1
  fi
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  SRC="$tmp/src"; mkdir -p "$SRC"
  base="https://raw.githubusercontent.com/$GH_REPO/main"
  for f in hud-launcher.sh zhipu-quota.py deepseek-balance.py kiro-quota.py; do
    curl -fsSL "$base/src/$f" -o "$SRC/$f" || { err "failed to fetch src/$f"; exit 1; }
  done
  UNINSTALL_SRC="$tmp/uninstall.sh"
  curl -fsSL "$base/uninstall.sh" -o "$UNINSTALL_SRC" || { err "failed to fetch uninstall.sh"; exit 1; }
fi

# ----- dependency checks -----
command -v python3 >/dev/null 2>&1 || {
  err "python3 is required. Install via 'brew install python3' or your package manager."
  exit 1
}
if [ ! -d "$CFG/plugins/cache/claude-hud" ]; then
  err "claude-hud plugin not found under $CFG/plugins/cache/claude-hud."
  err "This tool extends claude-hud — install it first: https://github.com/jarrodwatts/claude-hud"
  exit 1
fi

# ----- install files -----
mkdir -p "$DEST"
cp "$SRC/hud-launcher.sh" "$SRC/zhipu-quota.py" "$SRC/deepseek-balance.py" "$SRC/kiro-quota.py" "$DEST/"
cp "$UNINSTALL_SRC" "$DEST/uninstall.sh"
chmod +x "$DEST/hud-launcher.sh" "$DEST"/*.py "$DEST/uninstall.sh"

# ----- wire up settings.json (python3, atomic, with backup) -----
SETTINGS="$CFG/settings.json"
PREV="$DEST/.prev-statusline.json"
python3 - "$SETTINGS" "$PREV" "$DEST/hud-launcher.sh" <<'PY'
import json, os, sys, time, tempfile
settings_path, prev_path, command = sys.argv[1], sys.argv[2], sys.argv[3]

try:
    with open(settings_path, 'r', encoding='utf-8') as f:
        raw = f.read()
    data = json.loads(raw) if raw.strip() else {}
except FileNotFoundError:
    raw, data = '', {}

current = data.get('statusLine')
already = isinstance(current, dict) and current.get('command') == command

if already:
    print("statusLine already points to this tool; settings unchanged.")
else:
    bak = f"{settings_path}.bak-{int(time.time())}"
    with open(bak, 'w', encoding='utf-8') as f:
        f.write(raw)
    with open(prev_path, 'w', encoding='utf-8') as f:
        json.dump(current, f, ensure_ascii=False, indent=2)
    data['statusLine'] = {"type": "command", "command": command, "refreshInterval": 1}
    dirn = os.path.dirname(os.path.abspath(settings_path)) or '.'
    fd, tmp = tempfile.mkstemp(dir=dirn, prefix='.settings-', suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    os.replace(tmp, settings_path)
    print(f"settings updated. backup: {bak}")
PY

# ----- done -----
echo
echo "✓ Installed to: $DEST"
echo "✓ Status line command: $DEST/hud-launcher.sh"
echo
echo "Restart Claude Code for the new status line to take effect."
echo "Uninstall: $DEST/uninstall.sh"
