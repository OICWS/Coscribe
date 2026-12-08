#!/bin/bash
set -euo pipefail

# Every session, local ones too: the commit-msg hook that rejects AI attribution lines.
# --git-path follows core.hooksPath and worktrees. A commit-msg hook that is not ours is
# left alone, with a note, rather than overwritten.
install_commit_msg_hook() {
  local src="$CLAUDE_PROJECT_DIR/.githooks/commit-msg" dir dst
  dir=$(cd "$CLAUDE_PROJECT_DIR" && git rev-parse --path-format=absolute --git-path hooks) || return 0
  dst="$dir/commit-msg"
  if [ -e "$dst" ] && ! grep -q "coscribe commit-msg hook" "$dst"; then
    echo "session-start: $dst exists and is not coscribe's; attribution lines are not checked at commit." >&2
    return 0
  fi
  mkdir -p "$dir" && cp "$src" "$dst" && chmod +x "$dst"
}
install_commit_msg_hook || true

# Only needed for Claude Code on the web's remote sessions -- a local
# checkout already has its own dev environment set up by hand.
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

# The container's NO_PROXY lists pypi.org/files.pythonhosted.org/
# registry.npmjs.org, sending them direct, and the direct path answers
# 403 "Host not in allowlist" -- the same hosts are reachable through
# HTTPS_PROXY. Keep only loopback off the proxy for this script.
if [ -n "${HTTPS_PROXY:-}" ]; then
  export NO_PROXY="localhost,127.0.0.1,::1,127.0.0.0/8"
  export no_proxy="$NO_PROXY"
  export npm_config_noproxy="$NO_PROXY"
fi

# office-agent (the "coscribe" package): Python deps at the versions in
# uv.lock, per its own README's documented setup. Idempotent: pip skips
# what the venv already has at the locked version.
cd "$CLAUDE_PROJECT_DIR/office-agent"
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
command -v uv >/dev/null || .venv/bin/pip install -q uv
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python scripts/install_locked.py --extra dev --extra web >/dev/null

if [ ! -d frontend/node_modules ]; then
  (cd frontend && npm ci --no-audit --no-fund)
fi
if ! command -v ocr >/dev/null 2>&1; then
  npm install -g @alibaba-group/open-code-review || true
fi

# LibreOffice: this environment's base image ships only
# libreoffice-core/libreoffice-common, missing the actual application
# modules (impress/writer/calc) that provide the document-loading
# filters. Without them `soffice --headless --convert-to ...` fails on
# every input file, including a trivial one, with "Error: source file
# could not be loaded" -- confirmed via `strace`: the failure is
# `openat("/usr/lib/libreoffice/program/libswdlo.so", ...) = -1 ENOENT`
# (and the Impress/Calc equivalents), not a sandboxing or rendering-
# backend problem. This silently breaks WritePresentation/write_docx/
# write_xlsx's own visual-QA step (overflow_warnings/preview
# generation), which degrades gracefully but was mistaken all session
# for "this environment can't render PPTX at all" before this was
# actually diagnosed.
#
# poppler-utils (pdftoppm): needed to render a PDF's pages as images for
# visual inspection (e.g. of a LibreOffice-converted .pptx/.docx).
missing=()
for pkg in libreoffice-impress libreoffice-writer libreoffice-calc poppler-utils; do
  dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
done
if [ ${#missing[@]} -gt 0 ]; then
  # The proxy only carries HTTPS (CONNECT); the image's Ubuntu sources
  # are plain http:// and get a 403, so fetch the same mirrors over https.
  if [ -n "${HTTPS_PROXY:-}" ]; then
    sed -i 's|http://archive.ubuntu.com|https://archive.ubuntu.com|; s|http://security.ubuntu.com|https://security.ubuntu.com|' \
      /etc/apt/sources.list.d/ubuntu.sources 2>/dev/null || true
    echo "Acquire::https::Proxy \"$HTTPS_PROXY\";" > /etc/apt/apt.conf.d/99ccrproxy
    apt-get update -qq
  fi
  apt-get install -y -qq "${missing[@]}"
fi
