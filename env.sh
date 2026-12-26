# source this before every command:  source ./env.sh     (keeps every cache inside lead_engine/)
LE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -W 2>/dev/null || pwd)"
export LEAD_ENGINE_HOME="$LE" UV_CACHE_DIR="$LE/cache/uv" PIP_CACHE_DIR="$LE/cache/pip" npm_config_cache="$LE/cache/npm"
export TEMP="$LE/cache/tmp" TMP="$LE/cache/tmp" TMPDIR="$LE/cache/tmp" UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT="$LE/.venv" UV_LINK_MODE=copy
export PLAYWRIGHT_BROWSERS_PATH="$LE/cache/ms-playwright" PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 TLDEXTRACT_CACHE="$LE/cache/tld" XDG_CACHE_HOME="$LE/cache/home"
export DO_NOT_TRACK=1 SCARF_ANALYTICS=false PYTHONUTF8=1
unset PYTHONPATH
PY="$LE/.venv/Scripts/python.exe"
