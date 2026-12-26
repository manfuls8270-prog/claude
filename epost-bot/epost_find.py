"""우체국 [운송장출력] 화면에서 주문접수처가 '오지안' 인 택배 목록을 찾아 내려받습니다. (조회만, 인쇄·등록은 하지 않음)

이 화면의 칸 이름(id)은 아직 본 적이 없어, 보이는 글자와 그 오른쪽 칸의 위치로 찾습니다.
오른쪽 위에도 인쇄용 [운송장출력] 단추가 있으므로, 메뉴는 화면 왼쪽 끝에 있는 것만 누릅니다.
"""
import csv
import io
import re
import time
from datetime import timedelta
from pathlib import Path

import epost_steps as st

SCREEN = Path(__file__).resolve().parent / "우체국화면.txt"  # 못 찾았을 때 칸 이름만 적음 (고객 정보 없음)
MENU_RIGHT = 200  # 왼쪽 메뉴 글자는 이보다 왼쪽에서 시작

LEAF = """(t) => [...document.querySelectorAll('div, span, a, button, label')]
    .filter(e => (e.innerText || '').trim() === t && ![...e.children].some(c => (c.innerText || '').trim() === t))
    .map(e => e.getBoundingClientRect()).filter(r => r.width > 0 && r.height > 0)
    .map(r => ({x: r.left, r: r.right, cx: r.left + r.width / 2, cy: r.top + r.height / 2}))"""
INPUTS = """() => [...document.querySelectorAll('input')].filter(e => !['radio', 'checkbox', 'hidden', 'button'].includes(e.type))
    .map(e => { const r = e.getBoundingClientRect(); return {id: e.id, v: e.value, w: r.width, x: r.left, cy: r.top + r.height / 2}; })
    .filter(e => e.w > 0 && e.id)"""
TOTAL = """() => { const m = (document.body.innerText || '').match(/총\\s*건수\\s*[:：]?\\s*([\\d,]+)/); return m ? +m[1].replace(/,/g, '') : null; }"""


def _wait(page, check, sec, what):
    end = time.time() + sec
    while time.time() < end:
        got = check()
        if got:
            return got
        page.wait_for_timeout(400)
    raise RuntimeError(what)


def _click(page, spot):
    page.mouse.click(spot["cx"], spot["cy"])


def _beside(page, label):
    """label 글자와 같은 줄, 오른쪽에 있는 입력 칸들 (왼쪽부터)"""
    for s in page.evaluate(LEAF, label):
        row = sorted((i for i in page.evaluate(INPUTS) if abs(i["cy"] - s["cy"]) < 14 and i["x"] >= s["r"] - 4), key=lambda i: i["x"])
        if row:
            return row
    return []


def _button(page, word):
    got = [s for s in page.evaluate(LEAF, word) if s["x"] > MENU_RIGHT]
    if not got:
        raise RuntimeError(f"[{word}] 단추를 찾지 못했어요")
    return got[0]


def open_screen(page):
    """왼쪽 메뉴 [운송장출력] → 검색 칸이 있는 화면"""
    ready = lambda: page.evaluate(LEAF, "출력일자") and _beside(page, "주문접수처") and len(_dates(page)) == 2
    if ready():
        return
    menu = lambda: [s for s in page.evaluate(LEAF, "운송장출력") if s["x"] < MENU_RIGHT]
    if not menu():
        st.el(page, st.TOP_MENU).get_by_text("계약소포").click(timeout=10000)
        try:
            _wait(page, menu, 10, "")
        except RuntimeError:
            st.clear_popups(page)
    _click(page, _wait(page, menu, 10, "왼쪽 메뉴에서 [운송장출력] 을 찾지 못했어요")[0])
    _wait(page, ready, 25, "[운송장출력] 화면의 검색 칸을 찾지 못했어요")


def _dates(page):
    return [i for i in _beside(page, "검색일자") if re.fullmatch(r"\d{4}\D?\d{2}\D?\d{2}", i["v"].strip())][:2]


def _focus(page, box):
    """칸을 사람처럼 위치로 누름. 우체국 화면은 칸 위를 다른 층이 덮고 있어 칸을 직접 누르면 멈춤(2026-12-26)"""
    page.mouse.click(box["x"] + min(box["w"] / 2, 30), box["cy"])
    page.wait_for_timeout(200)
    page.evaluate("id => { const e = document.getElementById(id); if (e && document.activeElement !== e) e.focus(); }", box["id"])


def _pick(page, word):
    """주문접수처 칸 오른쪽 화살표를 눌러 펼친 목록에서 word 를 고름"""
    now = lambda: (_beside(page, "주문접수처") + [{"v": ""}])[0]["v"].strip()
    for _ in range(2):
        if now() == word:
            return True
        box = _beside(page, "주문접수처")[0]
        spot = page.evaluate("""id => { const e = document.getElementById(id); const r = e && e.getBoundingClientRect();
            return r && r.width ? {cx: r.left + r.width / 2, cy: r.top + r.height / 2} : null; }""",
                             re.sub(r"_comboedit_input$", "_dropbutton", box["id"]))
        _click(page, spot or {"cx": box["x"] + box["w"] + 8, "cy": box["cy"]})
        page.wait_for_timeout(800)
        items = [s for s in page.evaluate(LEAF, word) if box["x"] - 10 <= s["x"] <= box["x"] + box["w"] and abs(s["cy"] - box["cy"]) > 6]
        if items:  # 아래 표에도 같은 글자가 있을 수 있어 칸에서 가장 가까운 것
            _click(page, min(items, key=lambda s: abs(s["cy"] - box["cy"])))
            page.wait_for_timeout(600)
    return now() == word


def _set_date(page, k, day):
    want = f"{day:%Y%m%d}"
    now = lambda: re.sub(r"\D", "", (_dates(page) + [{"v": ""}] * 2)[k]["v"])
    for text in (want, f"{day:%Y-%m-%d}", want):
        if now() == want:
            return
        box = _dates(page)[k]
        _focus(page, box)
        page.keyboard.press("Control+a")
        page.keyboard.type(text, delay=40)
        page.keyboard.press("Tab")
        page.wait_for_timeout(500)
    if now() != want:
        raise RuntimeError(f"날짜 칸에 {day:%Y-%m-%d} 을 넣지 못했어요")


def _search(page, start, end, receipt, msgs):
    """기간·주문접수처를 맞추고 [조회] → 총건수"""
    order = [(0, start), (1, end)]
    if f"{start:%Y%m%d}" > re.sub(r"\D", "", _dates(page)[1]["v"]):
        order.reverse()  # 시작일이 끝일보다 늦어지는 순간이 없게
    for k, d in order:
        _set_date(page, k, d)
    if not _pick(page, receipt):
        raise RuntimeError(f"주문접수처에서 '{receipt}' 을(를) 고르지 못했어요")
    for k, d in ((0, start), (1, end)):
        _set_date(page, k, d)  # 사이트가 날짜를 되돌렸으면 다시
    msgs.clear()  # 여기부터는 [조회] 에 대한 알림만
    _click(page, _button(page, "조회"))
    page.wait_for_timeout(2000)
    last, same, since = None, 0, time.time()
    while time.time() - since < 60:  # 느릴 수 있음: 숫자가 세 번 같을 때까지, 0 이면 8초까지 더 기다림
        n = page.evaluate(TOTAL)
        same = same + 1 if n is not None and n == last else 0
        last = n
        if same >= 2 and (n or time.time() - since > 8):
            return n
        page.wait_for_timeout(700)
    raise RuntimeError("조회 결과의 총건수를 읽지 못했어요")


def read_file(data):
    """내려받은 CSV·엑셀(xlsx) → 줄들. 못 읽는 모양이면 None"""
    if data[:2] == b"PK":
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(data), data_only=True).worksheets[0]
        return [["" if c is None else str(c) for c in r] for r in ws.iter_rows(values_only=True)]
    if data[:4] == b"\xd0\xcf\x11\xe0":  # 옛 엑셀(xls)
        return None
    for enc in ("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "cp949"):
        try:
            text = data.decode(enc)
            break
        except UnicodeError:
            continue
    else:
        return None
    first = next((ln for ln in text.splitlines() if "소포주문번호" in ln), "")
    return list(csv.reader(io.StringIO(text), delimiter="\t" if "\t" in first else ","))


def _table(rows):
    """제목 줄부터의 줄들 (제목이 없으면 빈 목록)"""
    clean = [[re.sub(r"\s+", " ", re.sub(r'^="?(.*?)"?$', r"\1", c.strip())).strip().lstrip("'") for c in r] for r in rows or []]
    at = next((i for i, r in enumerate(clean) if "소포주문번호" in r), None)
    return [] if at is None else clean[at:]


def _download(page, total):
    """[CSV] 가 안 되면 [엑셀]. 줄 수가 화면의 총건수와 같을 때만 믿음"""
    why = ""
    for word in ("CSV", "엑셀"):
        try:
            with page.expect_download(timeout=30000) as d:
                _click(page, _button(page, word))
            path = d.value.path()
            data = Path(path).read_bytes()
            d.value.delete()  # 고객 정보가 든 파일을 남기지 않음
        except Exception as e:
            why = f"[{word}] 파일을 받지 못했어요 ({str(e).splitlines()[0][:80]})"
            continue
        table = _table(read_file(data))
        n = sum(bool(re.fullmatch(r"\d{18}", r[table[0].index("소포주문번호")])) for r in table[1:] if len(r) > table[0].index("소포주문번호")) if table else 0
        if n == total:
            return table
        why = f"[{word}] 파일의 {n}건이 화면의 총건수 {total}건과 달라요"
    raise RuntimeError(why)


def months(start, end):
    """한 번에 한 달 안쪽으로 나눔 (긴 기간은 사이트가 막을 수 있음)"""
    while start <= end:
        stop = min(end, (start.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1))
        yield start, stop
        start = stop + timedelta(days=1)


def find(page, start, end, receipt, tell):
    """기간 안의 receipt 택배 → 붙여넣기와 같은 모양의 글 (탭으로 나눈 표)"""
    msgs = []
    st.watch_dialogs(page, msgs)
    try:
        open_screen(page)
        page.wait_for_timeout(1500)
        st.clear_popups(page)  # 화면을 가리는 안내창이 있으면 닫음
        out = []
        for a, b in months(start, end):
            tell(f"{a:%m/%d}~{b:%m/%d} {receipt} 택배를 찾는 중이에요…")
            n = _search(page, a, b, receipt, msgs)
            no = [m for m in msgs if "소포기업간연계" not in m and not re.search(r"(자료|데이터|내역|결과|건).{0,8}없", m)]
            if no and (not n or st.rejected(no)):  # '0건' 이 아니라 조회가 거절된 것
                raise RuntimeError("우체국이 조회를 받지 않았어요")
            if n:
                table = _download(page, n)
                k = table[0].index("소포주문번호")
                if not any(f"{a:%Y%m%d}" <= r[k][:8] <= f"{b:%Y%m%d}" for r in table[1:] if len(r) > k):
                    raise RuntimeError("조회한 기간과 다른 목록이 왔어요")  # 앞 달 결과가 그대로 남은 것
                out += ["\t".join(r) for r in table]
        return "\n".join(out)
    except Exception as e:
        try:
            note_screen(page, str(e))
        except Exception:
            pass
        raise RuntimeError(str(e).splitlines()[0][:150] + (f" / 우체국 알림: {msgs[-1].splitlines()[0][:100]}" if msgs else "")) from e


def note_screen(page, why):
    """다음에 고칠 수 있게 칸·단추의 이름과 위치만 적음. 목록(고객 정보)과 칸에 든 값은 적지 않음"""
    rows = page.evaluate("""() => [...document.querySelectorAll('[id]')]
        .filter(e => !/grd|grid/i.test(e.id) && !e.closest('[id*="grd"], [id*="Grd"], [id*="grid"], [id*="Grid"]'))
        .map(e => { const r = e.getBoundingClientRect(); const t = e.children.length ? '' : (e.innerText || '').trim();
                    return [r.width > 0 && r.height > 0 && (e.tagName === 'INPUT' || t), e.id, Math.round(r.left), Math.round(r.top), t]; })
        .filter(a => a[0]).slice(0, 600).map(a => a.slice(1).join(' | '))""")
    rows = [re.sub(r"(?<= \| )[^|]*\d[\d-]{7,}[^|]*$", "#", r) for r in rows]  # 글에 긴 번호가 있으면 가림
    tops = page.evaluate("""list => list.map(([n, x, y]) => { const e = document.elementFromPoint(x, y); return n + ' 위: ' + (e ? e.tagName + ' ' + e.id : '없음'); })""",
                         [[i["id"], i["x"] + 20, i["cy"]] for i in _dates(page) + _beside(page, "주문접수처")[:1]])
    rows = tops + rows
    SCREEN.write_text(f"{time.strftime('%Y-%m-%d %H:%M')} 문제: {why.splitlines()[0]}\n" + "\n".join(rows), encoding="utf-8")
