# Dot-source this before every command:  . .\env.ps1     (keeps every cache inside lead_engine\)
$LE = $PSScriptRoot
$env:UV_CACHE_DIR = "$LE\cache\uv"; $env:PIP_CACHE_DIR = "$LE\cache\pip"; $env:npm_config_cache = "$LE\cache\npm"
$env:TEMP = "$LE\cache\tmp"; $env:TMP = "$LE\cache\tmp"; $env:LEAD_ENGINE_HOME = $LE
$env:UV_PYTHON_DOWNLOADS = "never"; $env:UV_PROJECT_ENVIRONMENT = "$LE\.venv"; $env:UV_LINK_MODE = "copy"
$env:PLAYWRIGHT_BROWSERS_PATH = "$LE\cache\ms-playwright"; $env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = "1"
$env:TLDEXTRACT_CACHE = "$LE\cache\tld"; $env:XDG_CACHE_HOME = "$LE\cache\home"
$env:DO_NOT_TRACK = "1"; $env:SCARF_ANALYTICS = "false"
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
$PY = "$LE\.venv\Scripts\python.exe"
