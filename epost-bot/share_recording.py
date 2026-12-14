"""녹화결과 파일에서 비밀번호를 자동으로 ****** 로 가리고, 내용을 복사해 둡니다.
그다음 Claude 대화창에 Ctrl+V 로 붙여넣기만 하면 됩니다. (원본 파일은 그대로 둬요)
"""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
files = sorted(HERE.glob("녹화결과*.py"), key=lambda p: p.stat().st_mtime)
if not files:
    print("\n녹화결과 파일이 없어요. 먼저 '녹화하기' 를 해 주세요.\n")
    raise SystemExit

PW = re.compile(r"비밀번호|비번|암호|password|passwd|pwd|pw\b|pass\b|_pw|userpw|loginpw", re.I)
FILL = re.compile(r'(\.(?:fill|type|press_sequentially)\(\s*)(["\'])(.*?)(?<!\\)\2')
parts, hidden = [], 0
for f in files:
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    out = []
    for i, line in enumerate(lines):
        # 비밀번호 칸을 클릭한 바로 다음 줄에서 입력해도 가립니다
        near = line + " " + (lines[i - 1] if i else "")
        if PW.search(near) and FILL.search(line):
            line, n = FILL.subn(lambda m: m.group(1) + m.group(2) + "******" + m.group(2), line)
            hidden += n
        out.append(line)
    parts.append(f"# ===== {f.name} =====\n" + "\n".join(out))
text = "\n\n".join(parts)
(HERE / "보낼녹화내용.txt").write_text(text, encoding="utf-8")

copied = False
try:
    import tkinter as tk
    r = tk.Tk()
    r.withdraw()
    r.clipboard_clear()
    r.clipboard_append(text)
    r.update()
    r.after(500, r.destroy)
    r.mainloop()
    copied = True
except Exception:
    pass

print(f"\n녹화 파일 {len(files)}개를 모았고, 비밀번호 {hidden}곳을 ****** 로 가렸어요.")
if hidden == 0:
    print("※ 비밀번호를 찾지 못했어요. '보낼녹화내용.txt' 를 메모장으로 열어 비밀번호가 없는지 한 번 확인해 주세요.")
if copied:
    print("내용이 복사됐어요. Claude 대화창에 Ctrl+V 로 붙여넣으세요.")
print("(같은 내용이 '보낼녹화내용.txt' 파일로도 저장돼 있어요.)\n")
