"""GitHub 에서 최신 프로그램 파일을 받아 바꿉니다.

config.ini, 주문 기록, 브라우저 로그인 정보 등 사장님 컴퓨터의 자료는 건드리지 않습니다.
"""
import json
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/manfuls8270-prog/claude/claude/bold-mayer-982owf/epost-bot/"
NEVER = {".shortcut_done", "config.ini", "orders.json", "오류기록.txt", "녹화결과.py", "바로가기기록.txt", "보낼녹화내용.txt", "주소확인기록.txt", "logo.png", "logo_view.png", "옵시디언기록.json", "입력점검.txt"}


def get(name):
    url = BASE + urllib.request.quote(name)
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "songjang-updater"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def local_version():
    try:
        return json.loads((HERE / "version.json").read_text(encoding="utf-8"))["version"]
    except Exception:
        return 0


def check():
    """(지금 버전, 새 버전, 새 버전 설명, 파일 목록)"""
    info = json.loads(get("version.json").decode("utf-8"))
    return local_version(), info["version"], info.get("note", ""), info["files"]


def update():
    """새 파일을 모두 받은 뒤에 한꺼번에 바꿉니다. 바뀐 파일 수를 돌려줍니다."""
    cur, new, note, files = check()
    if new <= cur:
        return 0, note
    data = {}
    for f in files + ["version.json"]:
        if f in NEVER or "/" in f or "\\" in f or f.startswith("."):
            continue
        data[f] = get(f)  # 하나라도 실패하면 여기서 멈추고 아무것도 바꾸지 않음
    for f, b in data.items():
        tmp = HERE / (f + ".new")
        tmp.write_bytes(b)
        tmp.replace(HERE / f)
    return len(data), note


if __name__ == "__main__":
    n, note = update()
    print(f"{n}개 파일을 새로 받았어요. {note}" if n else "이미 최신 버전이에요.")
