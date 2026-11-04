#!/usr/bin/env bash
set -u

if ! command -v agent-browser >/dev/null 2>&1; then
  cat <<'EOF'
agent-browser missing.

Install once:
  npm install -g agent-browser
  agent-browser install

Then rerun:
  /Users/shaoyue/.codex/skills/shenlun-daily-push/scripts/check_wechat_env.sh
EOF
  exit 1
fi

echo "agent-browser: $(command -v agent-browser)"

if agent-browser get cdp-url >/tmp/shenlun-agent-browser-cdp-url.txt 2>/tmp/shenlun-agent-browser-cdp-url.err; then
  cdp_url="$(cat /tmp/shenlun-agent-browser-cdp-url.txt)"
  echo "cdp-url: ${cdp_url}"
  echo "wechat-search environment: ready"
  exit 0
fi

cat <<'EOF'
agent-browser is installed, but CDP startup failed.

Try:
  agent-browser install
  agent-browser get cdp-url

If Chrome download is blocked but a system Chrome/Edge is already running with CDP,
connect manually:
  agent-browser connect http://127.0.0.1:9222
EOF

if [ -s /tmp/shenlun-agent-browser-cdp-url.err ]; then
  echo
  echo "agent-browser error:"
  sed -n '1,80p' /tmp/shenlun-agent-browser-cdp-url.err
fi

exit 2
