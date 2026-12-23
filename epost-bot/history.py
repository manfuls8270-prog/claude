"""우체국에 실제로 접수(등록)된 주문을 날짜별로 기록하고 엑셀로 저장합니다.

기록은 이 컴퓨터의 '접수기록.json' 에만 남습니다. 표에서 [완료 정리] 를 해도 지워지지 않습니다.
"""
import json
import os
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "접수기록.json"
KEEP = ("id", "name", "phone", "zip", "address", "item", "qty", "weight", "memo", "source")
OLD = "예전 주문 (주문 들어온 날짜)"
COLS = (("date", "접수일", 12), ("time", "시각", 8), ("receipt", "주문접수처", 12), ("name", "받는 분", 16),
        ("phone", "전화번호", 16), ("zip", "우편번호", 10), ("address", "주소", 52), ("item", "상품", 18),
        ("qty", "수량", 7), ("weight", "무게(kg)", 9), ("memo", "메모", 28), ("source", "들어온 곳", 14), ("note", "비고", 26))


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


def kg(rows):
    total = 0.0
    for r in rows:
        try:
            total += float(r.get("weight") or 0)
        except ValueError:
            pass
    return f"{total:g}"


def save_excel(rows, folder, tag):
    """첫 장은 날짜별 합계, 둘째 장은 접수 목록."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    folder.mkdir(exist_ok=True)
    wb = Workbook()
    ws, wl = wb.active, wb.create_sheet("접수 목록")
    ws.title = "날짜별 합계"
    ws.append(["접수일", "송장 수", "무게 합계(kg)"])
    for d, rs in by_day(rows):
        ws.append([d, len(rs), float(kg(rs))])
    ws.append(["합계", len(rows), float(kg(rows))])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    wl.append([c[1] for c in COLS])
    for r in sorted(rows, key=lambda r: (r["date"], r["time"])):
        vals = [r.get(c[0], "") for c in COLS]
        for i, c in enumerate(COLS):
            if c[0] in ("qty", "weight"):
                try:
                    vals[i] = float(vals[i])
                except (TypeError, ValueError):
                    pass
        wl.append(vals)
        for c in wl[wl.max_row]:
            if isinstance(c.value, str):
                c.data_type = "s"  # '=' 로 시작하는 메모도 수식이 아니라 글자로
    for sh, widths in ((ws, (14, 10, 16)), (wl, [c[2] for c in COLS])):
        for c, w in zip(sh[1], widths):
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="ECEBE7")
            c.alignment = Alignment(horizontal="center")
            sh.column_dimensions[c.column_letter].width = w
        sh.freeze_panes = "A2"
    wl.auto_filter.ref = wl.dimensions
    path = folder / f"접수목록_{tag}_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    wb.save(path)
    return path
