"""매일 저녁(기본 8시) 지안 주문 기록 전체를 엑셀 하나로 고른 폴더에 저장합니다.

보통은 이 컴퓨터 안의 폴더이고, 사용자의 다른 프로그램(그록봇)이 그 파일을 가져갑니다. 구글 드라이브·원드라이브
폴더를 고르면 인터넷에도 올라가므로 창에서 누구의 계정인지 확인하게 합니다 (손님 정보).
설정과 마지막으로 저장한 때는 이 컴퓨터의 '저녁저장.json' 에만 남습니다.
"""
import json
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import daylist

HERE = Path(__file__).resolve().parent
STATE = HERE / "저녁저장.json"
FMT = "%Y-%m-%d %H:%M:%S"
FOLDER, NAME = "송장취합", "지안주문기록.xlsx"


def load():
    s = {"on": False, "at": "20:00", "folder": "", "last": "", "saved": ""}
    try:
        s.update(json.loads(STATE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return s


def save(**new):
    s = dict(load(), **new)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE)
    return s


def _google():
    """구글 드라이브 프로그램이 만든 '내 드라이브' 폴더들"""
    roots = [Path.home()]
    try:
        import ctypes
        kind = ctypes.windll.kernel32.GetDriveTypeW
        roots += [Path(f"{c}:\\") for c in "DEFGHIJKLMNOPQRSTUVWXYZ" if kind(f"{c}:\\") == 3]  # 네트워크·USB 는 느려질 수 있어 뺌
    except (ImportError, AttributeError, OSError):
        pass
    return [r / n for r in roots for n in ("내 드라이브", "My Drive") if (r / n).is_dir()]


def clouds():
    """이 컴퓨터에 연결된 드라이브 [(폴더, 이름)]. 구글 드라이브 먼저"""
    return [(str(p), "구글 드라이브") for p in _google()] + [
        (d, "원드라이브" + (f" ({mail})" if mail else "")) for d, mail in _onedrives()]


def _onedrives():
    """로그인된 원드라이브 [(폴더, 계정 이메일)]"""
    out = {}
    try:
        import winreg
        top = r"Software\Microsoft\OneDrive\Accounts"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, top) as k:
            names = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        for n in names:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, top + "\\" + n) as a:
                    folder = winreg.QueryValueEx(a, "UserFolder")[0]
                    try:
                        mail = winreg.QueryValueEx(a, "UserEmail")[0]
                    except OSError:
                        mail = ""
                if folder and Path(folder).is_dir():
                    out[str(Path(folder))] = mail
            except OSError:
                pass
    except (ImportError, OSError):
        pass
    for v in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        p = os.environ.get(v)
        if p and Path(p).is_dir():
            out.setdefault(str(Path(p)), "")
    return list(out.items())


def due(s, now=None):
    """저장할 때가 됐는지. 컴퓨터가 꺼져 있어 지나간 저녁 것도 다음에 켜면 한 번 저장"""
    if not s["on"] or not s["folder"]:
        return False
    now = now or datetime.now()
    h, m = map(int, s["at"].split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=1)
    try:
        return datetime.strptime(s["last"], FMT) < slot
    except ValueError:
        return True


def summary(today=None):
    """오늘·지금까지 지안 주문이 몇 건 몇 kg 인지 (하나도 없으면 빈 글)"""
    today = today or daylist.today()
    got = [(d, r) for d, rs in daylist.days(daylist.JIAN) for r in rs]
    now = [r for d, r in got if d == today]
    return got and f"오늘 {len(now)}건 {daylist._kg(now)}kg · 지금까지 {len(got)}건 {daylist._kg([r for _, r in got])}kg" or ""


def _with_production(path):
    """받은 주문 엑셀 맨 앞에, 우체국에 실제로 접수한 지안 주문의 생산량 장을 넣음"""
    import direct
    import epost_list
    import history
    from openpyxl import load_workbook
    done = [r for r in epost_list.combined(history.load()) if daylist.is_jian(r)]
    if done or direct.good():
        wb = load_workbook(path)
        history.add_production(wb, history.orders_of(done) + direct.orders())
        direct.add_sheet(wb)
        wb.save(path)


def write():
    """엑셀을 폴더에 저장 (늘 같은 이름 하나를 새것으로 바꿈). 저장한 내용을 글로 돌려줌, 주문이 없으면 빈 글"""
    s, start = load(), f"{datetime.now():{FMT}}"
    text = summary()
    if text:
        folder = Path(s["folder"])
        if not folder.is_dir() and not (folder.name == FOLDER and folder.parent.is_dir()):  # 고른 폴더가 없어졌으면 엉뚱한 곳에 새로 만들지 않음
            raise RuntimeError(f"폴더가 없어요: {folder}")
        folder.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory() as t:
            path = daylist.save_excel(Path(t), daylist.JIAN)
            _with_production(path)
            data = path.read_bytes()
        tmp = folder / "지안주문기록.tmp"
        tmp.write_bytes(data)
        try:
            os.replace(tmp, folder / NAME)  # 다 쓴 뒤에 바꿔 넣어 반쪽 파일이 올라가지 않게
        except PermissionError:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"{NAME} 이 이 컴퓨터에서 열려 있어요. 엑셀을 닫아 주세요") from None
        except OSError:  # 이름 바꾸기를 못 하는 드라이브면 바로 덮어씀
            tmp.unlink(missing_ok=True)
            (folder / NAME).write_bytes(data)
        save(last=start, saved=start)
    else:
        save(last=start)
    return text
