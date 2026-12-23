"""텔레그램으로 받은 오늘 주문을, 보낸 내용 그대로 번호를 붙인 표로 만듭니다.

상자(송장)로 나누기 전 무게와, 고치기 전 주소를 씁니다. 기록은 이 컴퓨터의 '주문목록.json' 에만 남습니다.
"""
import html
import json
import os
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "주문목록.json"
KEEP_DAYS = 31
PER_IMAGE = 25  # 그림 한 장에 넣을 줄 수 (너무 길면 폰에서 글자가 작아짐)
SPLIT = re.compile(r"\s*\[(?:([\d.]+)kg 중 )?상자 \d+/\d+\]")


def today():
    return f"{datetime.now():%Y-%m-%d}"


def load():
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _save(data):
    data = {d: data[d] for d in sorted(data)[-KEEP_DAYS:]}
    tmp = DATA.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATA)


def row(o, who="", text=None):
    """주문 1건 → 표 1줄. text(보낸 글)에 없는 상품은 프로그램이 채운 기본값이므로 뺍니다."""
    item = o.get("item") or ""
    if text is not None and item and not all(w in text for w in item.split()):
        item = ""
    qty = str(o.get("qty") or "1")
    return {"name": o.get("name") or "", "phone": o.get("phone") or "",
            "address": o.get("addr_orig") or o.get("address") or "", "item": item,
            "qty": "" if qty == "1" else qty, "weight": str(o.get("weight") or ""), "memo": o.get("memo") or "", "who": who}


def add(cid, rows, day=None):
    data = load()
    data.setdefault(day or today(), {}).setdefault(str(cid), []).extend(rows)
    _save(data)


def get(cid, day=None):
    return load().get(day or today(), {}).get(str(cid), [])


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
            total += float(r["weight"]) * float(r["qty"] or 1)
        except ValueError:
            pass
    return f"{total:g}"


def title(rows, day):
    d = datetime.strptime(day, "%Y-%m-%d")
    kg = _kg(rows)
    return f"{d.month}월 {d.day}일 주문 목록 · {len(rows)}건" + (f" · {kg}kg" if kg != "0" else "")


def _goods(r):
    return " ".join(x for x in (r["item"], f"{r['weight']}kg" if r["weight"] else "", f"{r['qty']}박스" if r["qty"] else "") if x)


def _repeat(rows, i):
    """같은 주문(이름·전화·주소·무게)이 앞에도 있으면 그 번호"""
    key = lambda r: (r["name"], re.sub(r"\D", "", r["phone"]), re.sub(r"\s", "", r["address"]), r["weight"])
    return next((j + 1 for j in range(i) if key(rows[j]) == key(rows[i])), 0)


def as_text(rows, day):
    """그림을 못 만들 때 보내는 글"""
    out = [f"📋 {title(rows, day)}"]
    for i, r in enumerate(rows):
        out.append(f"{i + 1}. {r['name'] or '이름 없음'} · {r['phone'] or '전화번호 없음'}\n    {r['address'] or '주소 없음'}\n    "
                   + (" · ".join(x for x in (_goods(r), r["memo"]) if x) or "무게 없음")
                   + (f"\n    (위 {_repeat(rows, i)}번과 같은 주문)" if _repeat(rows, i) else ""))
    return "\n".join(out)


CSS = """*{box-sizing:border-box}body{margin:0;background:#fff;color:#1b1b1d;font-family:'Malgun Gothic','맑은 고딕','Noto Sans KR',sans-serif}
#t{width:760px;padding:22px 20px}h1{font-size:25px;margin:0 0 14px}table{width:100%;border-collapse:collapse;font-size:18px;line-height:1.4}
th{background:#176b3a;color:#fff;text-align:left;padding:9px 10px;font-size:16px;white-space:nowrap}
td{padding:10px;border-bottom:1px solid #d9d7d0;vertical-align:top;overflow-wrap:anywhere;word-break:keep-all}
td.n{font-weight:700;text-align:center;font-size:20px}td.w{font-weight:700}small{display:block;color:#5d5b55;font-size:15px;font-weight:400}
tr.new td{background:#e6f4ea}.no{color:#c0281c;font-weight:700}p{margin:12px 0 0;font-size:15px;color:#5d5b55}"""


def as_html(rows, day, start=0, stop=None, new_from=None):
    e, no = html.escape, lambda t: f'<span class="no">{t}</span>'
    many = len({r["who"] for r in rows}) > 1  # 보낸 사람이 여럿일 때만 이름을 함께
    body = ""
    for i in range(start, min(stop or len(rows), len(rows))):
        r = rows[i]
        notes = [e(r["memo"])] if r["memo"] else []
        if many and r["who"]:
            notes.append("보낸 사람: " + e(r["who"]))
        if _repeat(rows, i):
            notes.append(no(f"{_repeat(rows, i)}번과 같은 주문"))
        body += (f'<tr class="{"new" if new_from is not None and i >= new_from else ""}"><td class="n">{i + 1}</td>'
                 f'<td><b>{e(r["name"]) or no("이름 없음")}</b><small>{e(r["phone"]) or no("전화번호 없음")}</small></td>'
                 f'<td>{e(r["address"]) or no("주소 없음")}{"".join(f"<small>{n}</small>" for n in notes)}</td>'
                 f'<td class="w">{(e(r["weight"]) + "kg") if r["weight"] else no("없음")}'
                 f'<small>{e(" ".join(x for x in (r["item"], r["qty"] + "박스" if r["qty"] else "") if x))}</small></td></tr>')
    foot = "<p>초록색 줄이 방금 들어온 주문이에요.</p>" if new_from else ""
    return (f'<!doctype html><meta charset="utf-8"><style>{CSS}</style><div id="t"><h1>{e(title(rows, day))}</h1><table>'
            f'<colgroup><col style="width:58px"><col style="width:185px"><col><col style="width:118px"></colgroup>'
            f'<tr><th>번호</th><th>받는 분</th><th>주소</th><th>주문 무게</th></tr>{body}</table>{foot}</div>')


def as_images(rows, day, new_from=None):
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
                pg.set_content(as_html(rows, day, s, s + PER_IMAGE, new_from))
                out.append(pg.locator("#t").screenshot())
        finally:
            b.close()
    return out
