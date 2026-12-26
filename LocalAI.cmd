@echo off
setlocal
cd /d "%~dp0"
set "OLLAMA_HOST=127.0.0.1:11434"
set "OLLAMA_NO_CLOUD=1"
where ollama >nul 2>nul
if errorlevel 1 (
 echo Install Ollama from ollama.com and pull qwen2.5-coder:3b first.
 pause
 exit /b 1
)
ollama list >nul 2>nul
if not errorlevel 1 (
 echo Ollama is already running. Open Agent.cmd and select Ollama.
 ollama list
 pause
 exit /b 0
)
echo Keep this window open. Open Agent.cmd and select Ollama.
ollama serve
pause
