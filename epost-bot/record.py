"""우체국 사이트 클릭 순서를 녹화합니다. 녹화할 때마다 녹화결과1, 녹화결과2 … 로 따로 저장해요."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
n = 1
while (HERE / f"녹화결과{n}.py").exists():
    n += 1
out = HERE / f"녹화결과{n}.py"
print(f"\n이번 녹화는 '{out.name}' 에 저장돼요.")
print("크롬 창이 열리면 우체국 사이트에서 평소처럼 천천히 해 주세요. 다 끝나면 크롬 창을 닫으세요.\n")
subprocess.run([sys.executable, "-m", "playwright", "codegen", "--channel", "chrome", "--target", "python",
                "-o", str(out), "https://ship.epost.go.kr/ui/index.jsp"])
if out.exists():
    print(f"\n녹화가 끝났어요 → '{out.name}'")
    print("[중요] 메모장으로 열어서 비밀번호가 보이면 ****** 로 바꾼 뒤 Claude 에게 보내 주세요.\n")
else:
    print("\n녹화된 내용이 없어요.\n")
