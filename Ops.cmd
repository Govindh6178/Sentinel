@echo off
setlocal
set "PYTHONPATH=%~dp0.deps"
python "%~dp0ops.py" %*
