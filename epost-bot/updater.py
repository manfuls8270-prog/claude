"""GitHub 에서 최신 프로그램 파일을 받아 바꿉니다.

config.ini, 주문 기록, 브라우저 로그인 정보 등 사장님 컴퓨터의 자료는 건드리지 않습니다.
"""
import json
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/manfuls8270-prog/claude/claude/bold-mayer-982owf/epost-bot/"
NEVER = {".shortcut_done", "config.ini", "orders.json", "orders.json.bak", "오류기록.txt", "녹화결과.py", "바로가기기록.txt", "보낼녹화내용.txt", "주소확인기록.txt", "logo.png", "logo_view.png", "옵시디언기록.json", "입력점검.txt", "접수기록.json", "문제기록.txt", "주문목록.json", "확인한주소.json"}


REPO_API = "https://api.github.com/repos/manfuls8270-prog/claude/commits/claude/bold-mayer-982owf"
_sha = []


def _latest_sha():
    """가장 최근 올린 판의 번호. 이 번호로 받으면 GitHub 가 예전 파일을 보여 주는 일(몇 분 지연)이 없음."""
    if not _sha:
        try:
            req = urllib.request.Request(REPO_API, headers={"Accept": "application/vnd.github.sha", "User-Agent": "songjang-updater"})
            with urllib.request.urlopen(req, timeout=15) as r:
                sha = r.read().decode().strip()
            _sha.append(sha if len(sha) == 40 else "")
        except Exception:
            _sha.append("")
    return _sha[0]


def get(name):
    sha = _latest_sha()
    if sha:
        url = f"https://raw.githubusercontent.com/manfuls8270-prog/claude/{sha}/epost-bot/" + urllib.request.quote(name)
    else:
        url = BASE + urllib.request.quote(name) + f"?t={int(time.time())}"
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
    _sha.clear()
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
