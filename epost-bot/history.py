"""우체국에 실제로 접수(등록)된 주문을 날짜별로 기록하고 엑셀로 저장합니다.

기록은 이 컴퓨터의 '접수기록.json' 에만 남습니다. 표에서 [완료 정리] 를 해도 지워지지 않습니다.
"""
import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "접수기록.json"
KEEP = ("id", "name", "phone", "zip", "address", "addr_orig", "addr_sent", "item", "qty", "weight", "memo", "source", "personal")
DIRECT = "\0직접"  # production 의 종류 칸에 함께 담는 오프라인 판매 무게의 이름
OLD = "예전 주문 (주문 들어온 날짜)"
COLS = (("date", "접수일", 12), ("time", "시각", 8), ("receipt", "주문접수처", 12), ("name", "받는 분", 16),
        ("phone", "전화번호", 16), ("address", "주소 (보낸 그대로)", 52),
        ("kind", "토마토 종류", 16), ("weight", "주문 무게(kg)", 14), ("labels", "송장 수", 9), ("memo", "메모", 28),
        ("zip", "우편번호", 10), ("sent_to", "송장에 들어간 주소", 52), ("source", "들어온 곳", 14), ("note", "비고", 26))


def load():
    if not DATA.exists():
        return []
    return json.loads(DATA.read_text(encoding="utf-8"))


def _save(rows):
    tmp = DATA.with_suffix(".tmp")  # 다 쓴 뒤 바꿔치기 → 쓰다가 꺼져도 기록이 깨지지 않음
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATA)


def _row(o, when, receipt, note=""):
    r = {k: o.get(k, "") for k in KEEP}
    r.update(date=f"{when:%Y-%m-%d}", time="" if note else f"{when:%H:%M}", receipt=receipt, note=note)
    return r


def add(orders, receipt, now=None):
    """방금 우체국에 등록된 주문들을 오늘 날짜로 적습니다 (송장 1장 = 1줄)."""
    if orders:
        now = now or datetime.now()
        _save(load() + [_row(o, now, receipt) for o in orders])


def import_old(orders, now=None):
    """이 기능이 생기기 전에 완료된 주문을 처음 한 번만 옮깁니다. 등록한 날을 몰라 주문이 들어온 날짜로 적습니다."""
    if DATA.exists():
        return
    now = now or datetime.now()
    rows = []
    for o in orders:
        if o.get("status") != "완료":
            continue
        try:
            when = datetime.strptime(f"{now.year}/{o.get('at', '')}", "%Y/%m/%d %H:%M")
            if when > now:
                when = when.replace(year=now.year - 1)
        except ValueError:
            continue
        rows.append(_row(o, when, "", OLD))
    _save(rows)


def by_day(rows):
    """[(날짜, 그날 주문들)] 최근 날짜부터"""
    days = {}
    for r in rows:
        days.setdefault(r["date"], []).append(r)
    return sorted(days.items(), reverse=True)


def _plain(text):
    """견주기 쉽게: 띄어쓰기·줄표·대소문자·베트남어 성조를 무시"""
    t = unicodedata.normalize("NFD", (text or "").replace("Đ", "D").replace("đ", "d"))
    t = unicodedata.normalize("NFC", "".join(c for c in t if not unicodedata.combining(c)))
    return re.sub(r"[\s\-.,()]", "", t).lower()


def find(rows, query):
    """이름·전화번호·주소로 찾기. 전화번호는 뒤 4자리처럼 일부만 적어도 되고, 여러 낱말은 모두 맞는 것만"""
    query = (query or "").strip()
    if re.fullmatch(r"[\d\s()+.\-]+", query) and len(re.sub(r"\D", "", query)) >= 7:  # '010 1234 5678', '+82 10-…'
        words = [re.sub(r"^820?", "0", re.sub(r"\D", "", query))]
    else:
        words = [w for w in map(_plain, query.split()) if w]
    if not words:
        return []

    def hit(r):
        tel = re.sub(r"\D", "", r.get("phone") or "")
        text = [_plain(r.get(k)) for k in ("name", "address", "addr_sent", "addr_orig")]
        code = [_plain(w) for w in re.findall(r"[A-Za-z]{1,2}\d{1,4}", f"{r.get('memo') or ''} {r.get('item') or ''}")]  # K12
        return all((w.isdigit() and len(w) >= 3 and w in tel) or any(w in t for t in text) or w in code for w in words)
    return [r for r in rows if hit(r)]


def orders_of(rows):
    """송장 줄들 → 주문한 그대로 한 건씩 (10kg 송장 2장 → 20kg 주문 1건). 날짜별로 묶음"""
    import daylist
    out = []
    for d, rs in sorted(by_day(rows)):
        for r in daylist.from_labels(sorted(rs, key=lambda r: r["time"])):
            rec = r["rec"]
            out.append(dict(r, date=d, time=rec["time"], receipt=rec["receipt"], zip=rec.get("zip", ""), kind=daylist.kind(r),
                            sent_to=rec["address"], source=rec.get("source", ""), note=rec.get("note", "")))
    return out


def fill_original(rows, orders):
    """예전 기록에 '보낸 그대로의 주소' 가 없으면 표에 남은 주문에서 채웁니다."""
    byid = {o.get("id"): o.get("addr_orig") for o in orders}
    for r in rows:
        if not r.get("addr_orig") and byid.get(r["id"]):
            r["addr_orig"] = byid[r["id"]]
    return rows


def kg(rows):
    total = 0.0
    for r in rows:
        try:
            total += float(r.get("weight") or 0)
        except ValueError:
            pass
    return f"{total:g}"


def production(orders):
    """우체국에 접수한 주문들(orders_of) → 날짜별·종류별 생산량. (종류들, 줄들), 달마다 합계 줄이 붙음. 손님 정보는 넣지 않음
    줄 = (이름, {종류: kg}, 합계 kg, 박스 수, 주문 수, 합계 줄인지). 송장 1장 = 1박스.
    오프라인 판매(direct.orders)가 있으면 {DIRECT: 그 kg} 도 들어감. 종류·박스·주문 수는 택배만 (우체국에 없는 물량이라 섞지 않음), 합계 kg 만 둘을 더함"""
    import daylist
    kinds = [k for k, _ in daylist.by_kind([r for r in orders if not r.get("direct")])]

    def line(name, rs, total=False):
        each = {}
        post = [r for r in rs if not r.get("direct")]
        for r in post:
            each[r["kind"]] = each.get(r["kind"], 0) + daylist._float(r["weight"])
        off = sum(daylist._float(r["weight"]) for r in rs if r.get("direct"))
        both = sum(each.values()) + off
        if off:
            each[DIRECT] = off
        return name, each, both, sum(r["labels"] for r in post), len(post), total
    out = []
    for m in sorted({r["date"][:7] for r in orders}):
        month = [r for r in orders if r["date"][:7] == m]
        out += [line(d, [r for r in month if r["date"] == d]) for d in sorted({r["date"] for r in month})]
        out.append(line(f"{m[:4]}년 {int(m[5:])}월 합계", month, True))
    return kinds, out


def add_production(wb, orders):
    """엑셀 맨 앞에 [생산량] 장을 넣음"""
    from openpyxl.styles import Alignment, Font, PatternFill
    ws = wb.create_sheet("생산량", 0)
    kinds, lines = production(orders)
    split = any(DIRECT in x[1] for x in lines)
    ws.append(["접수일"] + [f"{k} (kg)" for k in kinds] + (["택배 (kg)", "오프라인 판매 (kg)"] if split else []) + ["합계 (kg)", "박스", "주문"])
    for name, each, total, boxes, n, is_sum in lines:
        ws.append([name] + [each.get(k, 0) for k in kinds] + ([total - each.get(DIRECT, 0), each.get(DIRECT, 0)] if split else []) + [total, boxes, n])
        if is_sum:
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor="E3EFE6")
    for i, c in enumerate(ws[1]):
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="ECEBE7")
        c.alignment = Alignment(horizontal="center")
        ws.column_dimensions[c.column_letter].width = 20 if i == 0 else 18
    ws.freeze_panes = "B2"
    wb.active = 0


def save_excel(rows, folder, tag, direct=None):
    """direct: 오프라인 판매(direct.orders)도 생산량에 더함. 첫 장은 날짜별·종류별 생산량, 둘째 장은 날짜별 합계, 셋째 장은 주문 목록 (주문한 그대로 한 줄, 송장 수는 따로)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    folder.mkdir(exist_ok=True)
    wb = Workbook()
    ws, wl = wb.active, wb.create_sheet("접수 목록")
    ws.title = "날짜별 합계"
    ws.append(["접수일", "주문", "송장 수", "무게 합계(kg)"])
    orders = orders_of(rows)
    for d, rs in by_day(rows):
        ws.append([d, sum(o["date"] == d for o in orders), len(rs), float(kg(rs))])
    ws.append(["합계", len(orders), len(rows), float(kg(rows))])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    wl.append([c[1] for c in COLS])
    for r in orders:
        vals = [r.get(c[0], "") for c in COLS]
        for i, c in enumerate(COLS):
            if c[0] == "weight":
                try:
                    vals[i] = float(vals[i])
                except (TypeError, ValueError):
                    pass
        wl.append(vals)
        for c in wl[wl.max_row]:
            if isinstance(c.value, str):
                c.data_type = "s"  # '=' 로 시작하는 메모도 수식이 아니라 글자로
    for sh, widths in ((ws, (14, 8, 10, 16)), (wl, [c[2] for c in COLS])):
        for c, w in zip(sh[1], widths):
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="ECEBE7")
            c.alignment = Alignment(horizontal="center")
            sh.column_dimensions[c.column_letter].width = w
        sh.freeze_panes = "A2"
    wl.auto_filter.ref = wl.dimensions
    add_production(wb, orders + (direct or []))
    if direct:
        import direct as d
        d.add_sheet(wb)
    path = folder / f"접수목록_{tag}_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    wb.save(path)
    return path
