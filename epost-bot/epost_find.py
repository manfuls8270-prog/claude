"""우체국 [운송장출력] 화면에서 주문접수처가 '오지안' 인 택배 목록을 찾아 내려받습니다. (조회만, 인쇄·등록은 하지 않음)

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

# 우체국 화면은 연 화면들이 같은 자리에 겹쳐 있고 뒤에 숨은 것도 크기가 있음(2026-12-26 화면 기록).
# 그래서 [운송장출력] 창(winSHIP_4_1_…) 안에서만 찾음. 이름은 그 기록에서 확인한 것
START, END = "_Div00_ipbStartDate_calendaredit_input", "_Div00_ipbEndDate_calendaredit_input"
RECEIPT = "_Div00_cbbReceiptLoc_comboedit_input"
ROOT = """const start = [...document.querySelectorAll('input[id$="%s"]')].find(e => e.getBoundingClientRect().width > 0);
    const root = start && document.querySelector('[id="' + start.id.slice(0, start.id.indexOf('_form_')) + '_form"]') || (start && start.closest('[id$="_form"]'));
    const inside = e => start && ((root && root.contains(e)) || (e.closest('[id]') || {id: ''}).id.startsWith(start.id.slice(0, start.id.indexOf('_form_')) + '_'));
    const leaf = t => [...document.querySelectorAll('div, span, a, button, label')]
        .filter(e => (t ? (e.textContent || '').trim() === t : (e.textContent || '').trim()) && ![...e.children].some(c => t ? (c.textContent || '').trim() === t : (c.textContent || '').trim()));
    const spot = e => { const r = e.getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;
        const top = r.width > 0 && r.height > 0 && document.elementFromPoint(x, y);
        return {x: r.left, r: r.right, w: r.width, h: r.height, cx: x, cy: y, t: (e.textContent || '').trim(), top: !!top && (e.contains(top) || top.contains(e))}; };
    const shown = r => r.w > 0 && r.h > 0;
""" % START
LEAF = "([t, all]) => { " + ROOT + " return leaf(t).filter(e => all || inside(e)).map(spot).filter(shown); }"
FIELD = """end => { """ + ROOT + """ const e = [...document.querySelectorAll('input[id$="' + end + '"]')].find(e => inside(e) && e.getBoundingClientRect().width > 0);
    return e ? {...spot(e), id: e.id, v: e.value} : null; }"""
TOTAL = "() => { " + ROOT + """ const all = leaf('').filter(inside).map(spot).filter(shown);
    const label = [...document.querySelectorAll('div, span, label')].filter(e => /^총\\s*건수\\s*[:：]?\\s*[\\d,]*\\s*건?$/.test((e.textContent || '').trim()) && inside(e));
    for (const s of label.map(spot).filter(shown)) {
        const own = s.t.match(/([\\d,]+)\\s*건?$/);
        const near = all.filter(o => /^[\\d,]+\\s*건?$/.test(o.t) && Math.abs(o.cy - s.cy) < 12 && o.cx > s.x && o.x < s.r + 120).sort((a, b) => a.x - b.x)[0];
        const m = own ? own[1] : near && near.t;
        if (m) return +m.replace(/[^\\d]/g, '');
    }
    return null; }"""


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


def _field(page, end):
    """[운송장출력] 창 안에서 이름이 end 로 끝나는 칸"""
    got = page.evaluate(FIELD, end)
    if not got:
        raise RuntimeError(f"[운송장출력] 화면에서 칸을 찾지 못했어요 ({end.split('_')[2]})")
    return got


def _button(page, word):
    got = [s for s in page.evaluate(LEAF, [word, False]) if s["x"] > MENU_RIGHT]
    if not got:
        raise RuntimeError(f"[{word}] 단추를 찾지 못했어요")
    return max(got, key=lambda s: s["top"])  # 다른 것에 가리지 않은 것 먼저


def open_screen(page):
    """왼쪽 메뉴 [운송장출력] → 검색 칸이 있는 화면"""
    ready = lambda: all(page.evaluate(FIELD, k) for k in (START, END, RECEIPT))
    if ready():
        return
    menu = lambda: [s for s in page.evaluate(LEAF, ["운송장출력", True]) if s["x"] < MENU_RIGHT]
    if not menu():
        st.el(page, st.TOP_MENU).get_by_text("계약소포").click(timeout=10000)
        try:
            _wait(page, menu, 10, "")
        except RuntimeError:
            st.clear_popups(page)
    _click(page, _wait(page, menu, 10, "왼쪽 메뉴에서 [운송장출력] 을 찾지 못했어요")[0])
    _wait(page, ready, 25, "[운송장출력] 화면의 검색 칸을 찾지 못했어요")


def _focus(page, box):
    """칸을 사람처럼 위치로 누름. 다른 층이 덮고 있어도 멈추지 않게"""
    page.mouse.click(box["x"] + min(box["w"] / 2, 30), box["cy"])  # 오른쪽 끝의 달력 단추는 피함
    page.wait_for_timeout(200)
    page.evaluate("id => { const e = document.getElementById(id); if (e && document.activeElement !== e) e.focus(); }", box["id"])


def _pick(page, word):
    """주문접수처 칸 오른쪽 화살표를 눌러 펼친 목록에서 word 를 고름"""
    now = lambda: _field(page, RECEIPT)["v"].strip()
    for _ in range(2):
        if now() == word:
            return True
        box = _field(page, RECEIPT)
        spot = page.evaluate("""id => { const e = document.getElementById(id); const r = e && e.getBoundingClientRect();
            return r && r.width ? {cx: r.left + r.width / 2, cy: r.top + r.height / 2} : null; }""",
                             re.sub(r"_comboedit_input$", "_dropbutton", box["id"]))
        _click(page, spot or {"cx": box["x"] + box["w"] + 8, "cy": box["cy"]})
        page.wait_for_timeout(800)
        items = [s for s in page.evaluate(LEAF, [word, True]) if box["x"] - 10 <= s["x"] <= box["x"] + box["w"] and abs(s["cy"] - box["cy"]) > 6]
        if items:  # 아래 표에도 같은 글자가 있을 수 있어 칸에서 가장 가까운 것
            _click(page, min(items, key=lambda s: (not s["top"], abs(s["cy"] - box["cy"]))))
            page.wait_for_timeout(600)
    return now() == word


def _set_date(page, end, day):
    want = f"{day:%Y%m%d}"
    now = lambda: re.sub(r"\D", "", _field(page, end)["v"])
    for text, keys in ((want, ["Control+a"]), (want, ["Home"]), (f"{day:%Y-%m-%d}", ["Control+a", "Delete"]), (want, ["Control+a", "Delete", "Home"])):
        if now() == want:
            return
        _focus(page, _field(page, end))
        for k in keys:
            page.keyboard.press(k)
        page.keyboard.type(text, delay=60)
        page.keyboard.press("Tab")
        page.wait_for_timeout(500)
    if now() != want:
        raise RuntimeError(f"날짜 칸에 {day:%Y-%m-%d} 을 넣지 못했어요 (지금 {_field(page, end)['v']})")


def _search(page, start, end, receipt, msgs):
    """기간·주문접수처를 맞추고 [조회] → 총건수"""
    order = [(START, start), (END, end)]
    if f"{start:%Y%m%d}" > re.sub(r"\D", "", _field(page, END)["v"]):
        order.reverse()  # 시작일이 끝일보다 늦어지는 순간이 없게
    for k, d in order:
        _set_date(page, k, d)
    if not _pick(page, receipt):
        raise RuntimeError(f"주문접수처에서 '{receipt}' 을(를) 고르지 못했어요")
    for k, d in ((START, start), (END, end)):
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
                page.wait_for_timeout(2500)
                ask = [s for s in page.evaluate(LEAF, ["확인", True]) if s["top"]]  # '내려받을까요?' 같은 안내창이 있으면
                if ask:
                    _click(page, ask[-1])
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
    """다음에 고칠 수 있게 칸·단추의 이름과 위치만 적음. 표(고객 정보)와 이름·번호 칸에 든 값은 적지 않음"""
    rows = page.evaluate("() => { " + ROOT + """
        const grid = e => /grd|grid/i.test(e.id) || e.closest('[id*="grd"], [id*="Grd"], [id*="grid"], [id*="Grid"]');
        const line = (e, t) => { const s = spot(e); return [s.top ? '앞' : '뒤', Math.round(s.x), Math.round(s.cy), t, (e.closest('[id]') || {id: ''}).id].join(' | '); };
        return [...document.querySelectorAll('input')].filter(e => !grid(e) && shown(spot(e)))
            .map(e => line(e, /Date|cbb|cbo/.test(e.id) ? e.value : '칸'))
            .concat(leaf('').filter(e => !grid(e) && shown(spot(e))).map(e => line(e, (e.textContent || '').trim().slice(0, 40)))).slice(0, 500); }""")
    rows = [re.sub(r"(?<![\w-])(?!20\d\d-\d\d-\d\d)\d[\d-]{7,}", "#", r) for r in rows]  # 긴 번호는 가림
    SCREEN.write_text(f"{time.strftime('%Y-%m-%d %H:%M')} 문제: {why.splitlines()[0]}\n" + "\n".join(rows), encoding="utf-8")
