"""우체국 사이트에서 복사한 지안 택배 목록(소포주문번호·포장박스명·상품명·수취인명)을 생산량에 더합니다.

앱을 쓰기 전에 보낸 택배도 세기 위한 것입니다. 앱의 접수 기록에 이미 있는 택배는 두 번 세지 않습니다.
기록은 이 컴퓨터의 '우체국목록.json' 에만 남습니다.
"""
import json
import os
import re
from datetime import datetime
from pathlib import Path

import history

LISTED = "우체국 목록"  # 앱이 아니라 우체국 목록에서 온 택배
HERE = Path(__file__).resolve().parent
DATA = HERE / "우체국목록.json"
COLS = {"no": ("소포주문번호",), "box": ("포장박스명", "박스명"), "product": ("상품명",), "name": ("수취인명",),
        "who": ("주문접수처명", "주문접수처"), "printed": ("출력여부",), "address": ("수취인주소",), "detail": ("수취인상세주소",),
        "phone": ("이동통신", "전화번호"), "tracking": ("등기번호",)}
DEFAULT = {"no": 0, "box": 1, "product": 3, "name": 4}  # 제목 줄 없이 복사했을 때


def load():
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _save(data):
    tmp = DATA.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATA)


def clear():
    DATA.unlink(missing_ok=True)


def parse(text):
    """복사한 표 → ({소포주문번호: 택배}, 뺀 수 {"2kg", "다른 곳", "안 뽑음"}, 못 읽은 줄들). 2kg 은 다른 판매처 주문이라 세지 않음"""
    got, out, bad, at = {}, {"2kg": 0, "다른 곳": 0, "안 뽑음": 0}, [], DEFAULT
    for line in (text or "").splitlines():
        cells = [c.strip().strip('"') for c in line.split("\t")]
        if not any(cells):
            continue
        if any(c in COLS["no"] for c in cells):  # 제목 줄: 칸 순서가 달라도 이름으로 찾음
            at = {k: next((cells.index(n) for n in names if n in cells), None) for k, names in COLS.items()}
            continue
        cell = lambda k: cells[at[k]] if at.get(k) is not None and at[k] < len(cells) else ""
        no, box = cell("no"), re.match(r"(\d+(?:\.\d+)?)\s*kg", cell("box"), re.I)
        try:
            day = f"{datetime.strptime(no[:8], '%Y%m%d'):%Y-%m-%d}" if re.fullmatch(r"\d{18}", no) else ""
        except ValueError:
            day = ""
        if not day or not box:
            bad.append(line.strip())
        elif cell("who") and "지안" not in cell("who"):  # 주문접수처 칸이 있으면 오지안 것만
            out["다른 곳"] += 1
        elif float(box.group(1)) == 2:
            out["2kg"] += 1
        elif cell("printed").startswith("미"):  # 송장을 아직 안 뽑은 것 = 보내지 않은 택배
            out["안 뽑음"] += 1
        else:
            got[no] = {"date": day, "weight": f"{float(box.group(1)):g}", "product": cell("product"), "name": cell("name")}
            more = {"address": f"{cell('address')} {cell('detail')}".strip(), "phone": cell("phone"), "tracking": cell("tracking")}
            got[no].update({k: v for k, v in more.items() if v})
    return got, out, bad


def _match(rows, listed):
    """앱 기록과 우체국 목록에서 같은 택배(같은 날·같은 이름)를 짝지음 → (목록에만 있는 번호들, 앱에만 있는 기록들)"""
    left = {}
    for r in rows:
        left.setdefault(history._plain(r.get("name")), []).append(r)
    only = []
    for no in sorted(listed):
        x = listed[no]
        same = left.get(history._plain(x["name"]), [])
        day = datetime.strptime(x["date"], "%Y-%m-%d")

        def gap(r):
            return abs((datetime.strptime(r["date"], "%Y-%m-%d") - day).days)
        # 옛 기록은 등록한 날이 아니라 주문이 들어온 날로 적혀 있어 3일까지 같은 것으로 봄
        near = [r for r in same if gap(r) <= (3 if r.get("note") == history.OLD else 0)]
        if near:
            same.remove(min(near, key=gap))
        else:
            only.append(no)
    return only, [r for rs in left.values() for r in rs]


def combined(rows):
    """앱의 접수 기록 + 우체국 목록에만 있는 택배 (접수 기록과 같은 모양, 송장 1장 = 1줄)"""
    listed = load()
    only, extra = _match(rows, listed)
    alone = {id(r) for r in extra}  # 목록과 짝이 맞은 앱 기록은 K번호가 없어도 지안 택배
    return [r if id(r) in alone else dict(r, receipt=r.get("receipt") or "오지안") for r in rows] + [dict({k: "" for k in history.KEEP}, id=no, name=listed[no]["name"], qty="1", weight=listed[no]["weight"],
                        phone=listed[no].get("phone", ""), address=listed[no].get("address", ""), tracking=listed[no].get("tracking", ""),
                        memo=re.sub(r"(?<!\S)토마토(?!\S)", "", listed[no]["product"]).strip(), source=LISTED, date=listed[no]["date"], time="", receipt="오지안",
                        note="우체국 목록에서 넣음") for no in only]


def add(text, rows):
    """붙여넣은 목록을 저장하고 결과를 글로 (같은 목록을 다시 넣어도 두 번 더하지 않음)"""
    import daylist
    got, skip, bad = parse(text)
    if not got and any(skip.values()):
        return "보낸 지안 택배가 없는 목록이에요. (다른 판매처 택배이거나 아직 송장을 안 뽑은 것)"
    if not got:
        return "넣을 택배를 찾지 못했어요. 엑셀에서 소포주문번호·포장박스명·초소형구분·상품명·수취인명 칸을 제목까지 복사해 주세요."
    data = load()
    new = sum(no not in data for no in got)
    for no, x in got.items():
        data[no] = {**data.get(no, {}), **x}  # 먼저 넣은 주소·전화번호는 남김
    _save(data)
    only, extra = _match(rows, data)
    out = [f"{len(got)}건을 읽었어요 (새로 넣은 것 {new}건)."]
    dup = sum(no not in only for no in got)
    if dup:
        out.append(f"{dup}건은 앱에도 있는 택배라 한 번만 세요.")
    if skip["2kg"]:
        out.append(f"2kg {skip['2kg']}건은 다른 판매처 주문이라 뺐어요.")
    if skip["다른 곳"]:
        out.append(f"주문접수처가 오지안이 아닌 {skip['다른 곳']}건은 뺐어요.")
    if skip["안 뽑음"]:
        out.append(f"아직 송장을 안 뽑은 {skip['안 뽑음']}건은 뺐어요.")
    if bad:
        out.append(f"⚠️ 읽지 못한 줄 {len(bad)}개: {bad[0][:40]}")
    days = {x["date"] for x in got.values()}
    extra = [r for r in extra if r["date"] in days and daylist.is_jian(r)]
    if extra:
        when = ", ".join(sorted({r["date"][5:] for r in extra}))
        out.append(f"⚠️ 앱에는 있는데 이 목록에 없는 송장이 {len(extra)}장 있어요 ({when}). 우체국에서 지운 것인지 확인해 주세요. 생산량에는 들어 있어요.")
    return "\n".join(out)
