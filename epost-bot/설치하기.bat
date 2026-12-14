@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo 필요한 프로그램을 설치합니다. 1~2분 걸려요...
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo [문제] 파이썬이 설치되어 있지 않은 것 같아요. 사용설명서의 1단계를 먼저 해 주세요.
  pause
  exit /b
)
if not exist config.ini copy config.example.ini config.ini > nul
echo.
echo 설치가 끝났어요. 이제 "실행하기.bat" 을 더블클릭하세요.
pause
