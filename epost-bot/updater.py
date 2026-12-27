"""GitHub 에서 최신 프로그램 파일을 받아 바꿉니다.

config.ini, 주문 기록, 브라우저 로그인 정보 등 사장님 컴퓨터의 자료는 건드리지 않습니다.
"""
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/manfuls8270-prog/claude/claude/bold-mayer-982owf/epost-bot/"
STATE = HERE / "업데이트상태.json"
OLD, TRIAL = HERE / "이전버전", HERE / "새버전시험"
NEVER = {"업데이트상태.json", ".shortcut_done", "config.ini", "orders.json", "orders.json.bak", "오류기록.txt", "녹화결과.py", "바로가기기록.txt", "보낼녹화내용.txt", "주소확인기록.txt", "logo.png", "logo_view.png", "옵시디언기록.json", "입력점검.txt", "접수기록.json", "문제기록.txt", "주문목록.json", "주문목록.bak", "저녁저장.json", "우체국목록.json", "판매처실적.json", "오프라인판매.json", "우체국화면.txt", "찾아오기.json", "확인한주소.json"}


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


def prepare():
    """새 파일을 모두 받아 시험까지 마칩니다. 아직 아무것도 바꾸지 않음. (새 버전, 설명, {파일: 내용}) — 최신이면 내용이 빔"""
    cur, new, note, files = check()
    if new <= cur:
        return new, note, {}
    data = {}
    for f in files + ["version.json"]:
        if f in NEVER or "/" in f or "\\" in f or f.startswith("."):
            continue
        data[f] = get(f)  # 하나라도 실패하면 여기서 멈추고 아무것도 바꾸지 않음
    trial(data)
    return new, note, data


def trial(data):
    """새 파일을 따로 둔 폴더에서 한 번 열어 봅니다. 열리지 않으면 오류 → 지금 쓰는 프로그램은 그대로."""
    shutil.rmtree(TRIAL, ignore_errors=True)
    TRIAL.mkdir()
    try:
        for f, b in data.items():
            (TRIAL / f).write_bytes(b)
        mods = [f[:-3] for f in data if f.endswith(".py") and f[:-3].isidentifier() and f[:-3] not in ("record", "share_recording")]
        code = "import sys; sys.path.insert(0, sys.argv[1])\nfor m in sys.argv[2:]: __import__(m)"
        r = subprocess.run([sys.executable, "-B", "-c", code, str(TRIAL)] + mods, cwd=str(TRIAL), timeout=120, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            raise RuntimeError("새 버전이 열리지 않아 바꾸지 않았어요: " + r.stderr.decode("utf-8", "replace").strip()[-200:])
    finally:
        shutil.rmtree(TRIAL, ignore_errors=True)


def apply(data, note=""):
    """시험을 마친 새 파일로 바꿉니다. 지금 파일은 '이전버전' 폴더에 둠 (문제가 있으면 되돌리려고)."""
    new = json.loads(data["version.json"].decode("utf-8"))["version"]
    shutil.rmtree(OLD, ignore_errors=True)
    OLD.mkdir()
    for f in data:
        if (HERE / f).exists():
            shutil.copyfile(HERE / f, OLD / f)
    _state(dict(_read_state(), trying=new, tries=0, note=note))
    try:
        for f, b in sorted(data.items(), key=lambda x: x[0] == "version.json"):  # 버전 번호는 맨 나중에
            tmp = HERE / (f + ".new")
            tmp.write_bytes(b)
            tmp.replace(HERE / f)
    except Exception:
        rollback()
        raise
    return len(data)


def update():
    """받기 → 시험 → 바꾸기. 바뀐 파일 수를 돌려줍니다."""
    new, note, data = prepare()
    return (apply(data, note) if data else 0), note


def _read_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _state(d):
    STATE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def rollback():
    """바로 앞 버전으로 되돌리고, 문제가 있던 버전은 자동으로 다시 받지 않게 적어 둡니다."""
    st = _read_state()
    if not OLD.exists() or not st.get("trying"):
        return False
    for f in OLD.iterdir():
        shutil.copyfile(f, HERE / f.name)
    _state({"skip": st["trying"], "back": True})
    return True


def starting():
    """프로그램이 켜질 때: 새 버전이 두 번이나 켜지다 말았으면 되돌림. 되돌렸으면 True"""
    st = _read_state()
    if not st.get("trying"):
        return False
    if st.get("tries", 0) >= 2:
        return rollback()
    _state(dict(st, tries=st.get("tries", 0) + 1))
    return False


def started():
    """잘 켜졌음. 방금 바뀐 것이면 알려 줄 글을 돌려줌"""
    st = _read_state()
    if st.get("trying"):
        _state({})
        return f"버전 {st['trying']}(으)로 바뀌었어요. {st.get('note', '')}"
    if st.get("back"):
        _state({"skip": st.get("skip")})
        return f"⚠️ 버전 {st.get('skip')} 이(가) 켜지지 않아 앞 버전으로 되돌렸어요. Claude 에게 알려 주세요."
    return ""


def skipped():
    return _read_state().get("skip")


if __name__ == "__main__":
    n, note = update()
    print(f"{n}개 파일을 새로 받았어요. {note}" if n else "이미 최신 버전이에요.")
