@echo off
cd /d "%~dp0"
set "PYTHONPATH=%CD%\.deps"
if not exist .deps\waitress\__init__.py (
 python -m pip install --target .deps -r requirements.txt
 if errorlevel 1 goto end
)

python launch.py
:end
pause
