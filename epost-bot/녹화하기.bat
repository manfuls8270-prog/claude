@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo 크롬 창이 열리면 우체국 사이트에서 평소처럼 송장 1건을 등록하고 출력까지 해 주세요.
echo 오른쪽(또는 다른) 창에 누른 순서가 글자로 기록돼요. 다 끝나면 크롬 창을 닫으세요.
echo.
py -m playwright codegen --channel chrome --target python -o 녹화결과.py https://ship.epost.go.kr/ui/index.jsp
echo.
echo 녹화가 끝났어요. "녹화결과.py" 파일이 생겼어요.
echo [중요] 메모장으로 열어서 비밀번호가 보이면 ****** 로 바꾼 뒤 Claude 에게 보내 주세요.
pause
