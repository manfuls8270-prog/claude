"""오지안을 뺀 다른 판매처(쿠팡·네이버·사방넷 등) 택배의 보낸 실적. 우체국에서 찾아온 목록으로 날짜별·매월 집계합니다.

손님 이름·전화·주소는 저장하지 않습니다 (날짜, 판매처, 무게, 출력·접수 여부만).
"""
import calendar
import json
import os
import re
from datetime import datetime

import direct
import epost_auto
import epost_list

GRADES = ("로얄과", "못난이", "소과", "대과", "중소과", "2.5kg 로얄과")  # 사용자가 정한 분류
NONE = "종류 안 적힘"
REST, JIAN, BOTH, ALL = "소계 (오지안 제외)", "오지안 택배", "오지안 택배 + 오프라인", "전체 합계"
OWN = (JIAN, direct.NAME)


def _path():
    return epost_list.DATA.with_name("판매처실적.json")


def load():
    try:
        got = json.loads(_path().read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def weigh(box, product):
    """우체국의 2kg 은 할인 때문에 적은 것이고 실제는 5kg (내용품에 2.5kg 이라고 적힌 것은 2.5kg).
    예: '당일수확 토마토 5kg, 1개, 5kg 대과//1개 5kg 대과' → 5, '완숙 토마토 2.5KG / 로얄과//2.5kg 로얄과' → 2.5. // 뒤가 손님이 고른 것"""
    if box != 2:
        return box
    for part in reversed((product or "").split("//")):
        got = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|키로|킬로)", part, re.I)
        if got:
            return 5.0 if float(got.group(1)) == 2 else float(got.group(1))
    return 5.0


def grade(kg, product):
    """내용품정보 → 토마토 종류. 손님이 고른 것(// 뒤)을 먼저 봄. '중소과' 는 '소과' 보다 먼저 찾음"""
    for part in reversed((product or "").split("//")):
        part = re.sub(r"\s", "", part).replace("로열", "로얄")
        for word, name in (("못난이", "못난이"), ("중소과", "중소과"), ("소과", "소과"), ("대과", "대과"), ("로얄", "로얄과")):
            if word in part:
                return f"2.5kg {name}" if kg == 2.5 else name
    return NONE


def add(others, whole=None):
    """{소포주문번호: 택배} 를 저장 (같은 것을 다시 넣어도 한 번). whole: 우체국에서 찾아온 목록의 첫날"""
    if not others:
        return
    data = load()
    if whole:  # 우체국에서 지운 미출력 건은 여기서도 지움
        for no in [no for no, x in data.items() if x.get("printed") == epost_list.NOT_YET and no not in others and x["date"] >= f"{whole}"]:
            del data[no]
    for no, x in others.items():
        if data.get(no, {}).get("shipped") == "접수":
            x = dict(x, shipped="접수")
        if data.get(no, {}).get("sure") and not x.get("sure"):  # 전에 내용품을 보고 정한 무게가 더 정확함
            x = dict(x, weight=data[no]["weight"], grade=data[no].get("grade", NONE))
        data[no] = {**data.get(no, {}), **x}
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _path())


def table(jian, month=True):
    """(제목들, [([기간, 판매처, 종류마다 박스 수…, 박스 합계, kg], 줄 종류)]) 최근 기간이 위.
    jian: 보낸 지안 택배 기록(송장 1장 = 1줄). 지안 것은 분류가 달라(4번·5번·초록) 합계만. 오프라인 판매도 함께 더함"""
    cut, got, rows = 7 if month else 10, {}, epost_list.sent(load().values())
    more = {r.get("grade", NONE) for r in rows} - {*GRADES, NONE}
    kinds = [*GRADES, *sorted(more)] + ([NONE] if any(r.get("grade", NONE) == NONE for r in rows) else [])
    for who, r in [(x["who"], x) for x in rows] + [(JIAN, r) for r in jian] + [(direct.NAME, r) for r in direct.good()]:
        try:
            kg = float(r.get("weight") or 0)
        except ValueError:
            kg = 0.0
        n = got.setdefault(r["date"][:cut], {}).setdefault(who, [0] * (len(kinds) + 2))
        if who not in OWN:
            n[kinds.index(r.get("grade", NONE))] += 1
        n[-2] += r.get("boxes") or 0 if who == direct.NAME else 1  # 오프라인은 적은 박스 수 (무게만 적었으면 0)
        n[-1] += kg
    out = []
    plus = lambda ns: [sum(c) for c in zip([0] * (len(kinds) + 2), *ns)]
    for p in sorted(got, reverse=True):
        rest = {w: n for w, n in got[p].items() if w not in OWN}
        out += [([p, w, *n], "") for w, n in sorted(rest.items(), key=lambda x: (-x[1][-1], x[0]))]
        out.append(([p, REST, *plus(rest.values())], "sum"))
        own = [w for w in OWN if w in got[p]]
        out += [([p, w, *got[p][w]], "") for w in own]
        if direct.NAME in own:
            out.append(([p, BOTH, *plus(got[p][w] for w in own)], "sum"))
        out.append(([p, ALL, *plus(got[p].values())], "all"))
    return ["기간", "판매처", *kinds, "박스 합계", "무게(kg)"], out


def save_excel(jian, path, only=""):
    """[월별 집계]·[날짜별] 두 장. only: 그 달(2026-12)만"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    path.parent.mkdir(exist_ok=True)
    wb = Workbook()
    for i, (name, month) in enumerate((("월별 집계", True), ("날짜별", False))):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = name
        heads, lines = table(jian, month)
        ws.append(heads)
        for vals, kind in lines:
            if vals[0].startswith(only):
                ws.append(vals)
                for c in ws[ws.max_row]:
                    c.data_type = "s" if isinstance(c.value, str) else c.data_type
                    if kind:
                        c.font = Font(bold=True)
                        c.fill = PatternFill("solid", fgColor="E3EFE6" if kind == "sum" else "D3E6D9")
        for i, c in enumerate(ws[1]):
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="ECEBE7")
            ws.column_dimensions[c.column_letter].width = 24 if i == 1 else 14
        ws.freeze_panes = "A2"
    direct.add_sheet(wb, only)
    wb.save(path)
    return path


def close_months(jian, folder, now=None):
    """월말 저녁부터: 끝난 달의 집계를 엑셀로 저장 → 저장한 달들. 늦게 접수된 택배로 숫자가 바뀌면 다시 저장"""
    now, saved, new = now or datetime.now(), dict(epost_auto.load().get("closed") or {}), []
    lines = [x for x, _ in table(jian)[1]]
    for m in sorted({x[0] for x in lines}):
        y, mon = map(int, m.split("-"))
        if now < datetime(y, mon, calendar.monthrange(y, mon)[1], epost_auto.HOUR):
            continue
        now_is = [x for x in lines if x[0] == m]
        path = folder / f"월별집계_{m}.xlsx"
        if saved.get(m) == now_is and path.exists():
            continue
        try:
            save_excel(jian, path, m)
        except OSError:  # 엑셀에서 열어 둔 때: 다음에 찾아올 때 다시
            continue
        saved[m] = now_is
        new.append(m)
    if new:
        epost_auto.save(closed=saved)
    return new
