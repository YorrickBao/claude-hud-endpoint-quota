#!/bin/bash
# Adds Zhipu (BigModel/Z.ai) / DeepSeek / Kiro quota/balance data to the
# endpoint status line, then starts Claude HUD directly so the endpoint is not
# printed a second time.

cols=${COLUMNS:-}
case "$cols" in ""|*[!0-9]*) cols=$( (stty size </dev/tty) 2>/dev/null | awk '{print $2}');; esac
case "$cols" in ""|*[!0-9]*) cols=120;; esac
export COLUMNS=$(( cols > 4 ? cols - 4 : 1 ))

statusline_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
base_url="${ANTHROPIC_BASE_URL:-}"
host_port="${base_url#*://}"
host_port="${host_port%%/*}"
host="${host_port%%:*}"
lowercase_host=$(printf '%s' "$host" | tr '[:upper:]' '[:lower:]')
# Extract port for per-port matching (e.g. 127.0.0.1:17890 != 127.0.0.1:9090).
port="${host_port#*:}"
if [ "$port" = "$host_port" ]; then
  port=""
fi
quota=""

case "$lowercase_host" in
  bigmodel.cn|*.bigmodel.cn|z.ai|*.z.ai)
    if command -v python3 >/dev/null 2>&1; then
      quota=$(python3 "$statusline_dir/zhipu-quota.py" 2>/dev/null)
    fi
    ;;
  api.deepseek.com)
    if command -v python3 >/dev/null 2>&1; then
      quota=$(python3 "$statusline_dir/deepseek-balance.py" 2>/dev/null)
    fi
    ;;
  127.0.0.1|localhost)
    if [ "$port" = "17890" ] && command -v python3 >/dev/null 2>&1; then
      quota=$(python3 "$statusline_dir/kiro-quota.py" 2>/dev/null)
    fi
    ;;
esac

if [ -n "$host_port" ]; then
  printf '\033[2m端点\033[0m \033[36m%s\033[0m' "$host_port"
  if [ -n "$quota" ]; then
    printf '  \033[2m额度\033[0m \033[35m%s\033[0m' "$quota"
  fi
  printf '\n'
fi

plugin_dir=$(ls -d "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"/plugins/cache/*/claude-hud/*/ 2>/dev/null | awk -F/ '{ print $(NF-1) "\t" $(0) }' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+[[:space:]]' | sort -t. -k1,1n -k2,2n -k3,3n -k4,4n | tail -1 | cut -f2-)
exec "$(command -v node 2>/dev/null || echo node)" "${plugin_dir}dist/index.js"
