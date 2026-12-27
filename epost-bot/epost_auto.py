"""우체국에서 지안 택배를 하루 한 번 저절로 찾아오는 때를 정합니다. (찾는 일은 epost_find.py)

저녁 6시가 지나 앱이 쉴 때 찾고, 그때 컴퓨터가 꺼져 있었으면 다음에 켰을 때 찾습니다. 안 되면 6시간 뒤 다시.
"""
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

STATE = Path(__file__).resolve().parent / "찾아오기.json"
HOUR, AGAIN = 18, timedelta(hours=6)
FIRST = date(2026, 12, 1)  # 사용자가 정한 첫날


def load():
    s = {"on": True, "ok": "", "tried": "", "text": ""}
    try:
        s.update(json.loads(STATE.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        pass
    return s


def save(**change):
    s = {**load(), **change}
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATE)
    return s


def _time(text):
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return datetime.min


def _version():
    try:
        return json.loads(Path(__file__).with_name("version.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return 0


def due(now=None):
    """지금 찾을 때인지"""
    now, s = now or datetime.now(), load()
    turn = now.replace(hour=HOUR, minute=0, second=0, microsecond=0)
    if now < turn:
        turn -= timedelta(days=1)
    tried = _time(s["tried"]) if s.get("ver") == _version() else datetime.min  # 새 버전으로 바뀌었으면 기다리지 않고 다시
    return bool(s["on"]) and _time(s["ok"]) < turn and not (tried <= now < tried + AGAIN if tried > datetime.min else False)


def start(today=None):
    """찾을 첫날: 처음에는 FIRST, 그다음은 지난번보다 7일 앞 (늦게 송장을 뽑은 것까지)"""
    today, ok = today or date.today(), _time(load()["ok"])
    first = ok.date() - timedelta(days=7) if ok > datetime.min and load().get("all") else FIRST  # all: 다른 판매처까지 처음부터 찾아온 뒤
    return min(max(first, FIRST, today - timedelta(days=366)), today)


def done(ok, text, now=None):
    now = f"{now or datetime.now():%Y-%m-%dT%H:%M:%S}"
    from epost_list import NO_CHECK
    half = ok and NO_CHECK in text
    ok = ok and not half
    save(tried=now, ver=_version(), half=half, text=text, **({"ok": now, "all": True} if ok else {}))


def told():
    """창에 보여 줄 한 줄"""
    s = load()
    ok = _time(s["ok"])
    line = f"마지막으로 찾아온 때: {ok:%m월 %d일 %H:%M}" if ok > datetime.min else "아직 우체국에서 찾아온 적이 없어요"
    if s["tried"] > s["ok"]:
        line += " · 목록은 왔지만 보냈는지 확인은 안 됐어요" if s.get("half") else " · 마지막 시도는 안 됐어요"
    return line
