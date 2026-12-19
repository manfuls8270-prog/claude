@echo off
chcp 65001 >nul
cd /d "%~dp0"
python 1_find_magma_data.py
if errorlevel 9009 (
  echo 파이썬이 설치되어 있지 않습니다. python.org 에서 설치해 주세요.
  pause
)
