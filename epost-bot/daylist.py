"""텔레그램으로 받은 오늘 주문을, 보낸 내용 그대로 번호를 붙인 표로 만듭니다.

상자(송장)로 나누기 전 무게와, 고치기 전 주소를 씁니다. 기록은 이 컴퓨터의 '주문목록.json' 에만 남습니다.
"""
import html
import json
import os
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "주문목록.json"
PER_IMAGE = 25  # 그림 한 장에 넣을 줄 수 (너무 길면 폰에서 글자가 작아짐)
SPLIT = re.compile(r"\s*\[(?:([\d.]+)kg 중 )?상자 \d+/\d+\]")


def today():
    return f"{datetime.now():%Y-%m-%d}"


ASK = re.compile(r"^/?(?P<a>{d})?(?:의|에)?(?:받은|들어온|요청한)?(?:주문|접수|송장|포장)?(?:목록|리스트|list|표|포장|것)(?P<b>{d})?(?:을|를|좀)*"
                 r"(?:보기|보여\S{{0,3}}|보내\S{{0,3}}|올려\S{{0,3}}|주세요|줘)?[.!?~]*$".format(
                     d=r"(?:오늘|어제|그제|그저께|(?:\d{4}[-./년])?\d{1,2}[-./월]\d{1,2}일?)"), re.I)


def asked_day(text, now=None):
    """'목록'·'리스트'·'어제 리스트'·'12/23 목록' 같은 말이면 그 날짜(YYYY-MM-DD), 아니면 None"""
    t = re.sub(r"\s", "", text or "")
    m = ASK.match(t)
    if not m or (re.search(r"것", t) and not (m.group("a") and re.search(r"요청|받은|들어온|주문", t))) or t in ("표", "것"):
        return None
    now = now or datetime.now()
    d = m.group("a") or m.group("b") or "오늘"
    back = {"오늘": 0, "어제": 1, "그제": 2, "그저께": 2}
    if d in back:
        return f"{now - timedelta(days=back[d]):%Y-%m-%d}"
    n = [int(x) for x in re.findall(r"\d+", d)]
    try:
        when = datetime(n[0] if len(n) == 3 else now.year, n[-2], n[-1])
    except ValueError:
        return None
    if len(n) == 2 and when > now:  # 1월에 '12/23' → 작년
        when = when.replace(year=now.year - 1)
    return f"{when:%Y-%m-%d}"


def load():
    """지금까지 받은 주문 전부 (지우지 않고 계속 쌓음). 파일이 깨졌으면 바로 앞 사본으로"""
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError:
        return json.loads(DATA.with_suffix(".bak").read_text(encoding="utf-8"))


def _save(data):
    data = {d: data[d] for d in sorted(data)}
    tmp = DATA.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATA)
    try:
        shutil.copyfile(DATA, DATA.with_suffix(".bak"))  # 똑같은 사본 하나 더
    except OSError:
        pass


def row(o, who="", text=None):
    """주문 1건 → 표 1줄. text(보낸 글)에 없는 상품은 프로그램이 채운 기본값이므로 뺍니다."""
    item = o.get("item") or ""
    if text is not None and item and not all(w in text for w in item.split()):
        item = ""
    qty = str(o.get("qty") or "1")
    return {"name": o.get("name") or "", "phone": o.get("phone") or "",
            "address": o.get("addr_sent") or o.get("addr_orig") or o.get("address") or "", "item": item,
            "qty": "" if qty == "1" else qty, "weight": str(o.get("weight") or ""), "memo": o.get("memo") or "", "who": who, **({"personal": True} if o.get("personal") else {})}


def add(cid, rows, day=None):
    data = load()
    data.setdefault(day or today(), {}).setdefault(str(cid), []).extend(rows)
    _save(data)


def get(cid, day=None):
    return load().get(day or today(), {}).get(str(cid), [])


JIAN = "지안 주문"
K_CODE = re.compile(r"(?<![A-Za-z0-9])[Kk]\s?\d{1,4}(?![\dA-Za-z])")  # K12, k17/, K4/0084


def is_jian(r):
    """지안 님이 베트남 손님에게 받은 주문인지: K번호가 있거나, 지안 님이 올렸거나, 우체국 주문접수처가 오지안인 것 (사용자 설명)"""
    if r.get("personal"):  # '개인 택배' 라고 적은 것은 누가 올렸든 지안 택배가 아님
        return False
    return bool(K_CODE.search(f"{r.get('memo') or ''} {r.get('item') or ''}")) or "지안" in f"{r.get('who') or ''} {r.get('source') or ''} {r.get('receipt') or ''}"


def days(who=None):
    """[(날짜, 그날 받은 주문들)] 최근 날짜부터. who = 그 사람이 올린 것만 (시험으로 보낸 것 등을 빼고 보려고)"""
    out = [(d, [r for rows in rooms.values() for r in rows
                if who is None or (is_jian(r) if who == JIAN else (r.get("who") or "") == who)])
           for d, rooms in sorted(load().items(), reverse=True)]
    return [(d, rows) for d, rows in out if rows]


def people():
    """주문을 올린 사람들 (많이 올린 순)"""
    n = {}
    for _, rows in days():
        for r in rows:
            n[r.get("who") or ""] = n.get(r.get("who") or "", 0) + 1
    return sorted(n, key=lambda w: -n[w])


def save_excel(folder, who=None):
    """지금까지 텔레그램으로 받은 주문을 모두(who 를 주면 그 사람 것만) 엑셀로. 첫 장은 날짜·올린 사람별 합계, 둘째 장은 주문 목록"""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    folder.mkdir(exist_ok=True)
    wb = Workbook()
    ws, wl = wb.active, wb.create_sheet("주문 기록")
    ws.title = "날짜별 합계"
    ws.append(["날짜", "올린 사람", "주문", "무게 합계(kg)"])
    wl.append(["날짜", "번호", "올린 사람", "받는 분", "전화번호", "주소 (보낸 그대로)", "토마토 종류", "무게(kg)", "메모"])
    total = []
    for d, rows in sorted(days(who)):
        total += rows
        for w in dict.fromkeys(r.get("who") or "" for r in rows):
            mine = [r for r in rows if (r.get("who") or "") == w]
            ws.append([d, w, len(mine), float(_kg(mine))])
        for i, r in enumerate(rows, 1):
            wl.append([d, i, r.get("who") or "", r["name"], r["phone"], r["address"], kind(r), _float(r["weight"]) or "", _extra(r)])
            for c in wl[wl.max_row]:
                if isinstance(c.value, str):
                    c.data_type = "s"  # '=' 로 시작하는 글도 수식이 아니라 글자로
    ws.append(["합계", "", len(total), float(_kg(total))])
    for sh, widths in ((ws, (14, 16, 8, 16)), (wl, (12, 6, 14, 16, 16, 52, 16, 10, 28))):
        for c, w in zip(sh[1], widths):
            c.font = Font(bold=True)
            sh.column_dimensions[c.column_letter].width = w
        sh.freeze_panes = "A2"
    wl.auto_filter.ref = wl.dimensions
    tag = re.sub(r'[\\/:*?"<>|\s]', "", who or "")
    path = folder / f"텔레그램주문_{tag + '_' if tag else ''}{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    wb.save(path)
    return path


def import_today(orders, cid):
    """이 기능이 생기기 전에 오늘 텔레그램으로 받은 주문을 처음 한 번 옮깁니다 (나눠진 상자는 다시 한 건으로)."""
    if DATA.exists() or not cid:
        return
    rows, seen = [], set()
    for o in orders:
        if not (o.get("source") or "").startswith("텔레그램") or not (o.get("at") or "").startswith(f"{datetime.now():%m/%d} "):
            continue
        r = row(o, (o["source"].split("·", 1) + [""])[1])
        m = SPLIT.search(r["memo"])
        if m and m.group(1):  # [20kg 중 상자 1/2] → 원래 20kg 한 건
            root = o["id"].rsplit("_", 1)[0]
            if root in seen:
                continue
            seen.add(root)
            r["weight"] = m.group(1)
        r["memo"] = SPLIT.sub("", r["memo"]).strip()
        rows.append(r)
    _save({today(): {str(cid): rows}} if rows else {})


def _kg(rows):
    total = 0.0
    for r in rows:
        try:
            total += float(r["weight"])  # 적힌 무게를 전체 무게로 봄 (송장 무게와 같은 기준)
        except ValueError:
            pass
    return f"{total:g}"


def _float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def from_labels(recs):
    """접수(송장) 기록 → 표 줄. 상자마다 나뉜 송장은 다시 주문 한 건으로 합칩니다 (10kg 송장 2장 → 20kg)."""
    rows, at = [], {}
    for o in recs:
        r = row(o, (str(o.get("source") or "").split("·", 1) + [""])[1])
        m = SPLIT.search(r["memo"])
        r["memo"] = SPLIT.sub("", r["memo"]).strip()
        r.update(labels=1, rec=o, recs=[o])  # 송장 수, 원래 기록, 송장마다의 기록
        root = str(o.get("id") or "").rsplit("_", 1)[0]
        if m and m.group(1) and root:
            if root in at:
                first = at[root]
                first["labels"] += 1
                first["recs"].append(o)
                first["weight"] = f"{_float(first['weight']) + _float(r['weight']):g}"
                continue
            at[root] = r
        rows.append(r)
    return rows


def title(rows, day, name="주문 목록"):
    d = datetime.strptime(day, "%Y-%m-%d")
    kg = _kg(rows)
    return f"{d.month}월 {d.day}일 {name} · {len(rows)}건" + (f" · {kg}kg" if kg != "0" else "")


def _repeat(rows, i):
    """같은 주문(이름·전화·주소·무게)이 앞에도 있으면 그 번호"""
    key = lambda r: (r["name"], re.sub(r"\D", "", r["phone"]), re.sub(r"\s", "", r["address"]), r["weight"])
    return next((j + 1 for j in range(i) if key(rows[j]) == key(rows[i])), 0)


def _sums(rows):
    return " · ".join(f"{k} {kg}kg" for k, kg in by_kind(rows))


def notes_of(rows, i):
    """주소 아래에 작게 보일 글: [(글, 빨간색인지)]"""
    r = rows[i]
    out = [(_extra(r), False), (_check(r), True), (f"{_repeat(rows, i)}번과 같은 주문" if _repeat(rows, i) else "", True)]
    return [x for x in out if x[0]]


def as_text(rows, day, name="주문 목록"):
    """그림을 못 만들 때 보내는 글"""
    out = [f"📋 {title(rows, day, name)}", _sums(rows)]
    for i, r in enumerate(rows):
        notes = [x for x in (_extra(r), _check(r), f"{_repeat(rows, i)}번과 같은 주문" if _repeat(rows, i) else "") if x]
        out.append(f"{i + 1}. {kind(r)} · {r['weight'] + 'kg' if r['weight'] else '무게 없음'}\n"
                   f"    {r['name'] or '이름 없음'} · {r['phone'] or '전화번호 없음'}\n    {r['address'] or '주소 없음'}"
                   + (f"\n    ({' · '.join(notes)})" if notes else ""))
    return "\n".join(out)


CSS = """*{box-sizing:border-box}body{margin:0;background:#fff;color:#1b1b1d;font-family:'Malgun Gothic','맑은 고딕','Noto Sans KR',sans-serif}
#t{width:760px;padding:22px 20px}h1{font-size:25px;margin:0 0 14px}table{width:100%;border-collapse:collapse;font-size:18px;line-height:1.4}
th{background:#176b3a;color:#fff;text-align:left;padding:9px 10px;font-size:16px;white-space:nowrap}
td{padding:10px;border-bottom:1px solid #d9d7d0;vertical-align:top;overflow-wrap:anywhere;word-break:keep-all}
td.n{font-weight:700;text-align:center;font-size:20px}td.w,td.k{font-weight:700;font-size:20px}td.k{color:#a8321f}p.s{margin:-6px 0 14px;font-size:18px;color:#1b1b1d}small{display:block;color:#5d5b55;font-size:15px;font-weight:400}
tr.new td{background:#e6f4ea}.no{color:#c0281c;font-weight:700}p{margin:12px 0 0;font-size:15px;color:#5d5b55}"""


def as_html(rows, day, start=0, stop=None, new_from=None, name="주문 목록"):
    e, no = html.escape, lambda t: f'<span class="no">{t}</span>'
    many = len({r["who"] for r in rows}) > 1  # 보낸 사람이 여럿일 때만 이름을 함께
    body = ""
    for i in range(start, min(stop or len(rows), len(rows))):
        r = rows[i]
        notes = [e(_extra(r))] if _extra(r) else []
        if many and r["who"]:
            notes.append("보낸 사람: " + e(r["who"]))
        if _check(r):
            notes.append(no(_check(r)))
        if _repeat(rows, i):
            notes.append(no(f"{_repeat(rows, i)}번과 같은 주문"))
        addr = re.sub(r"\d+-\d+\S*", r'<span style="white-space:nowrap">\g<0></span>', e(r["address"]))  # '17-12' 가 두 줄로 잘리지 않게
        body += (f'<tr class="{"new" if new_from is not None and i >= new_from else ""}"><td class="n">{i + 1}</td>'
                 f'<td><b>{e(r["name"]) or no("이름 없음")}</b><small>{e(r["phone"]) or no("전화번호 없음")}</small></td>'
                 f'<td>{addr or no("주소 없음")}{"".join(f"<small>{n}</small>" for n in notes)}</td>'
                 f'<td class="k">{no(NO_KIND) if kind(r) == NO_KIND else e(kind(r))}</td>'
                 f'<td class="w">{(e(r["weight"]) + "kg") if r["weight"] else no("없음")}</td></tr>')
    foot = "<p>초록색 줄이 방금 들어온 주문이에요.</p>" if new_from else ""
    return (f'<!doctype html><meta charset="utf-8"><style>{CSS}</style><div id="t"><h1>{e(title(rows, day, name))}</h1><p class="s">{e(_sums(rows))}</p><table>'
            f'<colgroup><col style="width:58px"><col style="width:175px"><col><col style="width:128px"><col style="width:84px"></colgroup>'
            f'<tr><th>번호</th><th>받는 분</th><th>주소</th><th>토마토 종류</th><th>무게</th></tr>{body}</table>{foot}</div>')


# ── 토마토 종류 (포장하는 분들이 무엇을 담을지) ──
NUMBER = re.compile(r"\d{1,2}(?:\s*번)?(?:\s*[~,]\s*\d{1,2})?\s*번(?!길|지|출구)(?:\s*~\s*(?:특상|특|상|중|하|등외|등)(?![가-힣])|\s+(?:특상|특|상|중|하|등외)(?![가-힣]))?")
VARIETY = re.compile(r"(대추방울|방울|완숙|로얄|대저|짭짤이|찰|흑)(?:\s*(?:토마토|과))?")
GRADE = re.compile(r"(?<![가-힣~])(초록색?|초|비품|특상|특|상)(?:\s*토마토)?(?![가-힣])")  # 번호 없이 적는 종류
NO_KIND = "종류 안 적힘"


def _grade(memo, alone):
    """번호 말고 적힌 종류. '초록 k7'·'k15 초' → 초록, 'k16 비품' → 비품. '상' 은 다른 종류가 없을 때(alone)만"""
    m = GRADE.search(NUMBER.sub(" ", SPLIT.sub(" ", memo)))
    g = m and m.group(1)
    return "초록" if g and g[0] == "초" else g if g and (alone or g == "비품") else ""


def kind(r):
    """주문 1건의 토마토 종류. 예: '4번~상', '로얄토마토', '완숙토마토 5번'. 보낸 글에 없으면 NO_KIND"""
    text = f"{r['item']} {r['memo']}"
    v = VARIETY.search(text)
    names = [(v.group(1) + ("" if v.group(1) == "짭짤이" else "토마토")) if v else ""]
    if not v and r["item"] and r["item"] != "토마토":
        names = [r["item"]]  # 처음 보는 상품 이름은 적힌 그대로
    nums = list(dict.fromkeys(re.sub(r"\s*~\s*", "~", re.sub(r"(\d)\s+번", r"\1번", m.group(0))).strip() for m in NUMBER.finditer(r["memo"])))
    return " ".join(x for x in (names[0], " + ".join(nums), _grade(r["memo"], not (names[0] or nums))) if x) or NO_KIND


def by_kind(rows):
    """[(종류, 무게 합계)] 종류 이름 순, 안 적힌 것은 맨 뒤"""
    g = {}
    for r in rows:
        g.setdefault(kind(r), []).append(r)
    key = lambda k: (k == NO_KIND, [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.findall(r"\d+|\D+", k)])
    return [(k, _kg(g[k])) for k in sorted(g, key=key)]


def _extra(r):
    """종류 말고 메모에 더 적힌 말 (포장할 때 놓치면 안 되므로 그대로 보여 줌)"""
    t = VARIETY.sub(" ", NUMBER.sub(" ", r["memo"]))
    if _grade(r["memo"], False) or _grade(r["memo"], True) == kind(r):  # 종류로 보인 말은 빼고
        t = GRADE.sub(" ", t, count=1)
    words = [w for w in t.split() if re.search(r"[가-힣A-Za-z0-9]", w)]
    return " ".join(([r["qty"] + "박스"] if r["qty"] else []) + words)


def _check(r):
    """한 주문에 무게가 두 번 적혀 있으면(4번 10kg 5번 10kg) 합계가 틀릴 수 있어 확인하라고 알림"""
    return "무게 확인!" if re.search(r"\d\s*(?:kg|키로|킬로)", r["memo"], re.I) else ""


def as_images(rows, day, new_from=None, name="주문 목록"):
    """표 그림(PNG)들. 우체국용 크롬과 따로, 보이지 않는 크롬을 잠깐 켜서 그립니다."""
    from playwright.sync_api import sync_playwright
    first = 0
    if new_from is not None and len(rows) > PER_IMAGE:  # 많은 날에는 새 주문이 든 장부터만
        first = new_from // PER_IMAGE * PER_IMAGE
    out = []
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            b = p.chromium.launch(headless=True)
        try:
            pg = b.new_page(viewport={"width": 760, "height": 600}, device_scale_factor=2)
            pg.set_default_timeout(15000)
            for s in range(first, len(rows), PER_IMAGE):
                pg.set_content(as_html(rows, day, s, s + PER_IMAGE, new_from, name))
                out.append(pg.locator("#t").screenshot())
        finally:
            b.close()
    return out
