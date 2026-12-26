@echo off
rem Every command of the lead engine: le find dentist Kochi   |   le app   |   le --help
setlocal
cd /d "%~dp0"
set "PYTHONPATH="
set "LEAD_ENGINE_HOME=%~dp0."
set "TEMP=%~dp0cache\tmp"
set "TMP=%~dp0cache\tmp"
set "TLDEXTRACT_CACHE=%~dp0cache\tld"
set "PYTHONUTF8=1"
if not exist "cache\tmp" mkdir "cache\tmp"
".venv\Scripts\python.exe" -I -X utf8 -m lead_engine %*
