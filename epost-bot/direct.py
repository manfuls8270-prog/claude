"""택배 없이 직접(오프라인) 보낸 물량. 텔레그램이나 붙여넣기에서 '직접' 으로 시작하는 글, 또는 [오프라인 판매] 창에서 넣음.

송장을 만들지 않고 판매 물량에만 더합니다. 기록은 이 컴퓨터의 '오프라인판매.json' 에만 남습니다.
"""
import json
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import daylist

DATA = Path(__file__).resolve().parent / "오프라인판매.json"
BOX_KG = "5"  # 오프라인 한 박스 (사용자 설명)
NAME = "오프라인 판매"  # 누가 적었든 한 줄로
START = re.compile(r"^[^\w가-힣]*(?:직접|오프라인)(?:\s*(?:출고|배송|배달|판매|전달|거래|납품))?(?![가-힣A-Za-z0-9])[\s:/,.\-·)\]]*")
ISO = re.compile(r"(?<!\d)(20\d\d)[-./](\d{1,2})[-./](\d{1,2})(?!\d)")
DAY = re.compile(r"(?<![\d.])(1[0-2]|0?[1-9])(?:\s*월\s*(\d{1,2})\s*일?|/(\d{1,2}))(?!\d|\s*(?:kg|㎏|키로|킬로|번|박스|상자))", re.I)
_N = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
_BOX = r"(?:박스|상자|box|개)"
KG = re.compile(r"(?:(?:(?<![\d.])(\d+)\s*" + _BOX + r"\s*(?:[x×*=(/]|총|합계|합)?\s*)?(?<![\d.,])" + _N + r"\s*(kg|㎏|키로|킬로|톤)(?:\s*[x×*]\s*(\d+)|\s*[/(]?\s*(\d+)\s*" + _BOX + r"\)?)?|(?<![\d.])(\d+)\s*" + _BOX + ")", re.I)  # 무게, 또는 박스 수만
PHONE = re.compile(r"0\d{1,2}[-. ]?\d{3,4}[-. ]?\d{4}")


def _all():
    if not DATA.exists():
        return {"box_kg": "", "rows": []}
    return json.loads(DATA.read_text(encoding="utf-8"))


def load():
    """기록들. 박스 수만 적은 것의 빈 무게는 한 박스 무게로 채움"""
    data = _all()
    kg = float(data["box_kg"] or BOX_KG)
    return [dict(r, weight=f"{kg * r['boxes']:g}") if r.get("boxes") and not r["weight"] else r for r in data["rows"]]


def box_kg():
    """박스 수만 적은 글에 쓰는 한 박스 무게"""
    return _all()["box_kg"] or BOX_KG


def set_box_kg(text):
    """앞으로 적는 것의 한 박스 무게를 정함. 이미 적힌 것의 무게는 바꾸지 않음"""
    kg = _number(text)
    if not 0 < kg <= 30:
        raise ValueError("한 박스 무게를 5 나 10 처럼 적어 주세요.")
    _save(load(), f"{kg:g}")


def _number(text):
    try:
        return float(re.sub(r"(?i)\s*(kg|키로|킬로)\s*$|,", "", text.strip()))
    except ValueError:
        return 0


def _save(rows, box=None):
    data = {"box_kg": box_kg() if box is None else box, "rows": rows}
    tmp = DATA.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATA)


def split(text):
    """보낸 글 → (택배 주문 글, 오프라인 판매 글). 빈 줄로 나눈 덩어리가 '직접' 으로 시작하면 오프라인 판매.
    '직접' 만 쓴 줄 다음 덩어리들도 오프라인 판매"""
    orders, mine, title = [], [], False
    for block in re.split(r"\n[ \t]*\n", (text or "").strip()):
        if START.match(block):
            mine.append(block)
            title = not KG.search(block)
        elif title and not PHONE.search(block):  # 전화번호가 있으면 택배 주문
            mine[-1] += "\n" + block
        else:
            orders.append(block)
            title = False
    return "\n\n".join(orders), mine


def title_only(text):
    """'오프라인 판매' 만(또는 날짜·받는 곳까지만) 적고 내용은 다음 글로 보내려는 것인지"""
    return bool(START.match(text)) and not KG.search(text) and not kind_of(START.sub("", text, count=1))


def follows(text):
    """제목 다음에 따로 보낸 내용인지: 무게나 박스가 있고, 전화번호·K번호(택배 주문)는 없는 글"""
    return bool(KG.search(text)) and not PHONE.search(text) and not daylist.K_CODE.search(text)


def _date(text, today):
    """글에 적힌 날짜 → (날짜, 날짜를 뺀 글)"""
    for rx in (ISO, DAY):
        m = rx.search(text)
        if not m:
            continue
        got = [int(g) for g in m.groups() if g]
        try:
            d = date(*got) if rx is ISO else date(today.year, *got)
        except ValueError:
            continue
        if rx is DAY and d > today + timedelta(days=7):  # 1월에 적은 12/31 은 지난해
            d = d.replace(year=d.year - 1)
        return d, text[:m.start()] + " " + text[m.end():]
    m = re.search(r"(?<![가-힣])(오늘|어제|그제|그저께)(?![가-힣])", text)
    if m:
        return today - timedelta(days={"오늘": 0, "어제": 1}.get(m.group(1), 2)), text[:m.start()] + " " + text[m.end():]
    return None, text


def kind_of(text):
    """'5번'·'초록'·'대과' 같은 종류. 없으면 빈 글"""
    from sellers import NONE, grade
    k = daylist.kind({"item": "", "memo": text})
    if k != daylist.NO_KIND:
        return k
    g = grade(0, text)
    return "" if g == NONE else g


def _name(text):
    for rx in (KG, PHONE, daylist.NUMBER, daylist.GRADE, daylist.VARIETY):
        text = rx.sub(" ", text)
    text = re.sub(r"(?<![가-힣])(?:못난이|중소과|소과|대과|로얄과|로열과|토마토)(?![가-힣])", " ", text)
    return re.sub(r"\s+", " ", re.sub(r"[/,|:·()\[\]]+", " ", text)).strip(" .-~+")


def _weight(m, box):
    """→ (kg, 박스 수). '5kg 10박스' → 50. 박스 수만 있으면 한 박스 무게(box)로. 10kg 이 넘는 무게는 이미 합계로 봄 ('50kg 5박스' → 50)"""
    if m.group(6):
        n = int(m.group(6))
        return (float(box) * n if box else 0), n
    kg = float(m.group(2).replace(",", "")) * (1000 if m.group(3) == "톤" else 1)
    n = int(m.group(1) or m.group(4) or m.group(5) or 0)
    return (kg * n if n and kg <= 10 else kg), n


def parse(text, today=None, box=""):
    """오프라인 판매 글 하나 → [{date, name, kind, weight, boxes}]. 무게를 못 읽으면 weight 가 빈 채로 하나 (빠뜨리지 않게)"""
    today = today or date.today()
    body = re.sub(r"(\d)\s*번\s*과(?![가-힣])", r"\1번", START.sub("", text, count=1))  # 4번과(果) = 4번
    day, out, wait, name = today, [], "", ""
    for line in body.splitlines():
        got, line = _date(line, today)
        day = got or day
        wait = f"{wait} {line}".strip()
        hits = list(KG.finditer(wait))
        if not hits:
            continue
        if len(hits) == 1:
            parts = [wait]
        else:
            first = wait[:hits[0].end()]
            if not kind_of(first) and kind_of(wait[hits[-1].end():]):  # '20kg 5번, 10kg 4번' 처럼 무게가 앞
                cuts = [0] + [h.start() for h in hits[1:]] + [len(wait)]
            else:
                cuts = [0] + [h.end() for h in hits[:-1]] + [len(wait)]
            parts = [wait[a:b] for a, b in zip(cuts, cuts[1:])]
        for p, h in zip(parts, hits):
            name = _name(p) or name
            kg, n = _weight(h, box)
            out.append({"date": f"{day:%Y-%m-%d}", "name": name, "kind": kind_of(KG.sub(" ", p)), "weight": f"{kg:g}" if kg else "", "boxes": n})
        wait = ""
    if wait and (not out or kind_of(wait)):
        out.append({"date": f"{day:%Y-%m-%d}", "name": _name(wait) or name, "kind": kind_of(wait), "weight": "", "boxes": 0})
    return out


def add(text, who="", key="", today=None):
    """글을 읽어 저장 → 새로 넣은 것들. key 가 같은 글(텔레그램이 두 번 준 것)은 한 번만"""
    rows = load()
    key = key or f"{time.time_ns()}"
    if any(r["id"].rsplit("_", 1)[0] == key for r in rows):
        return []
    new = [dict(r, id=f"{key}_{i}", who=who, text=text.strip()) for i, r in enumerate(parse(text, today, box_kg()))]
    if new:
        _save(rows + new)
    return new


def put(day, name, kind, boxes, weight, rid="", who="앱에서 넣음"):
    """창에서 넣거나(rid 없음) 고침. 틀린 칸이 있으면 ValueError"""
    try:
        day = f"{datetime.strptime(re.sub(r'[^0-9]', '', day), '%Y%m%d'):%Y-%m-%d}"
    except ValueError:
        raise ValueError("날짜를 2026-12-25 처럼 적어 주세요.") from None
    n = int(re.sub(r"\D", "", boxes) or 0)
    kg = _number(weight) if weight.strip() else float(box_kg() or 0) * n
    if not 0 < kg < 100000:
        raise ValueError("무게를 kg 숫자로 적어 주세요. 예: 50 (박스 수만 적어도 돼요)")
    new, rows = {"date": day, "name": name.strip(), "kind": kind.strip(), "weight": f"{kg:g}", "boxes": n}, load()
    if rid:
        rows = [dict(r, **new) if r["id"] == rid else r for r in rows]
    else:
        rows.append(dict(new, id=f"{time.time_ns()}_0", who=who, text=""))
    _save(rows)


def remove(ids):
    _save([r for r in load() if r["id"] not in ids])


def good():
    """물량에 셀 것 (무게를 읽은 것)"""
    return [r for r in load() if r["weight"]]


def orders():
    """생산량 표에 넣을 모양 (history.orders_of 와 같게, labels 는 박스 수)"""
    out = []
    for r in good():
        o = {"item": r["kind"], "memo": "", "weight": r["weight"], "date": r["date"], "labels": r.get("boxes") or 0, "direct": True, "name": r["name"]}
        out.append(dict(o, kind=daylist.kind(o)))
    return out


def table(month=True):
    """오프라인 판매만의 집계: (제목들, [기간, 종류마다 kg…, 박스, 합계 kg]) 최근 기간이 위"""
    import history
    rows, cut = orders(), 7 if month else 10
    kinds = [k for k, _ in daylist.by_kind(rows)]
    out = []
    for p in sorted({r["date"][:cut] for r in rows}, reverse=True):
        rs = [r for r in rows if r["date"][:cut] == p]
        out.append([p] + [float(history.kg([r for r in rs if r["kind"] == k])) for k in kinds] + [sum(r["labels"] for r in rs), float(history.kg(rs))])
    return ["기간"] + [f"{k} kg" for k in kinds] + ["박스", "합계 kg"], out


def add_sheet(wb, only=""):
    """엑셀에 [오프라인 판매] 장을 넣음"""
    from openpyxl.styles import Font, PatternFill
    rows = sorted((r for r in load() if r["date"].startswith(only)), key=lambda r: r["date"])
    if not rows:
        return
    ws = wb.create_sheet("오프라인 판매")
    ws.append(["날짜", "받는 곳", "토마토 종류", "박스", "무게(kg)", "적은 사람", "보낸 글"])
    for r in rows:
        ws.append([r["date"], r["name"], r["kind"], r.get("boxes") or "", daylist._float(r["weight"]) or "", r["who"], r["text"]])
        for c in ws[ws.max_row]:
            c.data_type = "s" if isinstance(c.value, str) and c.value else c.data_type
    for c, w in zip(ws[1], (13, 24, 14, 8, 11, 16, 44)):
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="ECEBE7")
        ws.column_dimensions[c.column_letter].width = w
    ws.freeze_panes = "A2"
    ws = wb.create_sheet("오프라인 월별 집계")
    heads, lines = table()
    ws.append(heads)
    for x in lines:
        if x[0].startswith(only):
            ws.append(x)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="ECEBE7")
        ws.column_dimensions[c.column_letter].width = 14
    ws.freeze_panes = "A2"
