@echo off
cd /d "%~dp0"
where python >nul 2>nul && (python chat.py open) || (py chat.py open)
pause
