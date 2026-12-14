@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo 최신 버전을 받는 중...
py updater.py
pause
