"""우체국 [운송장출력] 에서 주문접수처가 '오지안' 인 택배를 찾고, [우체국접수현황] 에서 실제로 출하됐는지 맞춥니다. (조회만, 인쇄·등록은 하지 않음)

오른쪽 위에도 인쇄용 [운송장출력] 단추가 있으므로, 메뉴는 화면 왼쪽 끝에 있는 것만 누릅니다.
"""
import csv
import io
import re
import time
from datetime import timedelta
from pathlib import Path

import epost_steps as st
from daylist import K_CODE

SCREEN = Path(__file__).resolve().parent / "우체국화면.txt"  # 못 찾았을 때 칸 이름만 적음 (고객 정보 없음)
MENU_RIGHT = 200  # 왼쪽 메뉴 글자는 이보다 왼쪽에서 시작

# 우체국 화면은 연 화면들이 같은 자리에 겹쳐 있고 뒤에 숨은 것도 크기가 있음(2026-12-26 화면 기록).
# 그래서 언제나 창 하나(win, 예: …_winSHIP_4_1_721_form) 안에서만 찾음. 아래 이름은 그 기록에서 확인한 것
START, END = "_Div00_ipbStartDate_calendaredit_input", "_Div00_ipbEndDate_calendaredit_input"
RECEIPT = "_Div00_cbbReceiptLoc_comboedit_input"
ROOT = """const box = win && document.getElementById(win);
    const inside = e => !!win && ((box && box.contains(e)) || ((e.closest('[id]') || {id: ''}).id + '_').startsWith(win + '_'));
    const leaf = t => [...document.querySelectorAll('div, span, a, button, label')]
        .filter(e => (t ? (e.textContent || '').trim() === t : (e.textContent || '').trim()) && ![...e.children].some(c => t ? (c.textContent || '').trim() === t : (c.textContent || '').trim()));
    const spot = e => { const r = e.getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;
        const top = r.width > 0 && r.height > 0 && document.elementFromPoint(x, y);
        return {x: r.left, r: r.right, w: r.width, h: r.height, cx: x, cy: y, t: (e.textContent || '').trim(), top: !!top && (e.contains(top) || top.contains(e))}; };
    const shown = r => r.w > 0 && r.h > 0;
"""
LEAF = "([t, win]) => { " + ROOT + " return leaf(t).filter(e => !win || inside(e)).map(spot).filter(shown); }"
FIELD = """([win, end]) => { """ + ROOT + """ const e = [...document.querySelectorAll('input[id$="' + end + '"]')].find(e => inside(e) && e.getBoundingClientRect().width > 0);
    return e ? {...spot(e), id: e.id, v: e.value} : null; }"""
TOTAL = "win => { " + ROOT + """ const all = leaf('').filter(inside).map(spot).filter(shown);
    const label = [...document.querySelectorAll('div, span, label')].filter(e => /^총\\s*건수\\s*[:：]?\\s*[\\d,]*\\s*건?$/.test((e.textContent || '').trim()) && inside(e));
    for (const s of label.map(spot).filter(shown).sort((a, b) => a.cy - b.cy)) {
        const own = s.t.match(/([\\d,]+)\\s*건?$/);
        const near = all.filter(o => /^[\\d,]+\\s*건?$/.test(o.t) && Math.abs(o.cy - s.cy) < 12 && o.cx > s.x && o.x < s.r + 120).sort((a, b) => a.x - b.x)[0];
        const m = own ? own[1] : near && near.t;
        if (m) return +m.replace(/[^\\d]/g, '');
    }
    return null; }"""
WHO = "주문접수처명"
MORE = ("대표내용품정보", "배송진행상태")  # [우체국접수현황] 에만 있는 칸. 진짜 무게(5kg·2.5kg)는 여기에 적힘
DATES = """() => [...document.querySelectorAll('input[id$="_calendaredit_input"]')].filter(e => e.id.includes('_form_')).map(e => { const r = e.getBoundingClientRect();
    return {win: e.id.slice(0, e.id.indexOf('_form_') + 5), end: e.id.slice(e.id.indexOf('_form_') + 5), x: r.left, cy: r.top + r.height / 2, w: r.width}; }).filter(e => e.w > 0)"""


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


def _field(page, win, end):
    """창 안에서 이름이 end 로 끝나는 칸"""
    got = page.evaluate(FIELD, [win, end])
    if not got:
        raise RuntimeError(f"화면에서 칸을 찾지 못했어요 ({end})")
    return got


def _button(page, win, word):
    got = [s for s in page.evaluate(LEAF, [word, win]) if s["x"] > MENU_RIGHT]
    if not got:
        raise RuntimeError(f"[{word}] 단추를 찾지 못했어요")
    return max(got, key=lambda s: s["top"])  # 다른 것에 가리지 않은 것 먼저


def _menu(page, word, folder=""):
    """왼쪽 메뉴의 word 를 누름. 안 보이면 folder(묶음)를 먼저 펼침"""
    seen = lambda w: [s for s in page.evaluate(LEAF, [w, ""]) if s["x"] < MENU_RIGHT]
    if not seen(folder or word):
        st.el(page, st.TOP_MENU).get_by_text("계약소포").click(timeout=10000)
        try:
            _wait(page, lambda: seen(folder or word), 10, "")
        except RuntimeError:
            st.clear_popups(page)
    for left in (0, 1):
        if seen(word) or not seen(folder or word):
            break
        f = seen(folder)[0]
        _click(page, {"cx": f["x"] - 12, "cy": f["cy"]} if left else f)  # 글자를 눌러 안 펼쳐지면 앞의 [+]
        page.wait_for_timeout(1500)
    _click(page, _wait(page, lambda: seen(word), 10, f"왼쪽 메뉴에서 [{word}] 을(를) 찾지 못했어요")[0])


def open_labels(page):
    """[운송장출력] 화면 → 창 이름"""
    def ready():
        for d in page.evaluate(DATES):
            if d["end"].endswith(START) and all(page.evaluate(FIELD, [d["win"], k]) for k in (END, RECEIPT)):
                return d["win"]
    if not ready():
        _menu(page, "운송장출력")
    return _wait(page, ready, 25, "[운송장출력] 화면의 검색 칸을 찾지 못했어요")


def open_accepted(page):
    """[소포현황] → [우체국접수현황] 화면 → (창 이름, 시작일 칸, 끝일 칸). 칸 이름을 몰라 새로 열린 창의 나란한 날짜 칸 두 개로 찾음"""
    before = {d["win"] for d in page.evaluate(DATES)}

    def ready():
        new = sorted((d for d in page.evaluate(DATES) if d["win"] not in before), key=lambda d: (round(d["cy"] / 8), d["x"]))
        if len(new) > 1 and abs(new[0]["cy"] - new[1]["cy"]) < 8 and new[0]["win"] == new[1]["win"]:
            return new[0]["win"], new[0]["end"], new[1]["end"]
    _menu(page, "우체국접수현황", "소포현황")
    return _wait(page, ready, 25, "[우체국접수현황] 화면의 날짜 칸을 찾지 못했어요")


def _focus(page, box):
    """칸을 사람처럼 위치로 누름. 다른 층이 덮고 있어도 멈추지 않게"""
    page.mouse.click(box["x"] + min(box["w"] / 2, 30), box["cy"])  # 오른쪽 끝의 달력 단추는 피함
    page.wait_for_timeout(200)
    page.evaluate("id => { const e = document.getElementById(id); if (e && document.activeElement !== e) e.focus(); }", box["id"])


def _pick(page, win, word):
    """주문접수처 칸 오른쪽 화살표를 눌러 펼친 목록에서 word 를 고름"""
    now = lambda: _field(page, win, RECEIPT)["v"].strip()
    for _ in range(2):
        if now() == word:
            return True
        box = _field(page, win, RECEIPT)
        spot = page.evaluate("""id => { const e = document.getElementById(id); const r = e && e.getBoundingClientRect();
            return r && r.width ? {cx: r.left + r.width / 2, cy: r.top + r.height / 2} : null; }""",
                             re.sub(r"_comboedit_input$", "_dropbutton", box["id"]))
        _click(page, spot or {"cx": box["x"] + box["w"] + 8, "cy": box["cy"]})
        page.wait_for_timeout(800)
        items = [s for s in page.evaluate(LEAF, [word, ""]) if box["x"] - 10 <= s["x"] <= box["x"] + box["w"] and abs(s["cy"] - box["cy"]) > 6]
        if items:  # 아래 표에도 같은 글자가 있을 수 있어 칸에서 가장 가까운 것
            _click(page, min(items, key=lambda s: (not s["top"], abs(s["cy"] - box["cy"]))))
            page.wait_for_timeout(600)
    return now() == word


def _set_date(page, win, end, day):
    want = f"{day:%Y%m%d}"
    now = lambda: re.sub(r"\D", "", _field(page, win, end)["v"])
    for text, keys in ((want, ["Control+a"]), (want, ["Home"]), (f"{day:%Y-%m-%d}", ["Control+a", "Delete"]), (want, ["Control+a", "Delete", "Home"])):
        if now() == want:
            return
        _focus(page, _field(page, win, end))
        for k in keys:
            page.keyboard.press(k)
        page.keyboard.type(text, delay=60)
        page.keyboard.press("Tab")
        page.wait_for_timeout(500)
    if now() != want:
        raise RuntimeError(f"날짜 칸에 {day:%Y-%m-%d} 을 넣지 못했어요 (지금 {_field(page, win, end)['v']})")


def _search(page, win, ends, start, end, receipt, msgs):
    """기간(과 주문접수처)을 맞추고 [조회] → 총건수"""
    order = [(ends[0], start), (ends[1], end)]
    if f"{start:%Y%m%d}" > re.sub(r"\D", "", _field(page, win, ends[1])["v"]):
        order.reverse()  # 시작일이 끝일보다 늦어지는 순간이 없게
    for k, d in order:
        _set_date(page, win, k, d)
    if receipt and not _pick(page, win, receipt):
        raise RuntimeError(f"주문접수처에서 '{receipt}' 을(를) 고르지 못했어요")
    for k, d in zip(ends, (start, end)):
        _set_date(page, win, k, d)  # 사이트가 날짜를 되돌렸으면 다시
    msgs.clear()  # 여기부터는 [조회] 에 대한 알림만
    _click(page, _button(page, win, "조회"))
    page.wait_for_timeout(2000)
    last, same, since = None, 0, time.time()
    while time.time() - since < 60:  # 느릴 수 있음: 숫자가 세 번 같을 때까지, 0 이면 8초까지 더 기다림
        n = page.evaluate(TOTAL, win)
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


def _download(page, win, total):
    """[CSV] 가 안 되면 [엑셀]. 줄 수가 화면의 총건수와 같을 때만 믿음"""
    why = ""
    for word in ("CSV", "엑셀"):
        try:
            with page.expect_download(timeout=30000) as d:
                _click(page, _button(page, win, word))
                page.wait_for_timeout(2500)
                ask = [s for s in page.evaluate(LEAF, ["확인", ""]) if s["top"]]  # '내려받을까요?' 같은 안내창이 있으면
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


def _collect(page, win, ends, start, end, receipt, msgs, tell):
    """기간을 달마다 나눠 조회·내려받음 → 표들. 앞 달 결과가 그대로 남은 것은 받지 않음"""
    out, last = [], None
    for a, b in months(start, end):
        tell(a, b)
        n = _search(page, win, ends, a, b, receipt, msgs)
        no = [m for m in msgs if "소포기업간연계" not in m and not re.search(r"(자료|데이터|내역|결과|건).{0,8}없", m)]
        if no and (not n or st.rejected(no)):  # '0건' 이 아니라 조회가 거절된 것
            raise RuntimeError("우체국이 조회를 받지 않았어요")
        if n:
            table = _download(page, win, n)
            k = table[0].index("소포주문번호")
            nos = {r[k] for r in table[1:] if len(r) > k}
            if nos == last:
                raise RuntimeError("조회한 기간과 다른 목록이 왔어요")
            out, last = out + [table], nos
    return out


def _failed(page, e, msgs):
    try:
        note_screen(page, str(e))
    except Exception:
        pass
    return str(e).splitlines()[0][:150] + (f" / 우체국 알림: {msgs[-1].splitlines()[0][:100]}" if msgs else "")


def find(page, start, end, receipt, tell):
    """① [운송장출력] 에서 기간 안의 모든 판매처 택배를 찾고 (주문접수처 칸으로 receipt 와 나머지를 나눔) ② [우체국접수현황] (실제로 출하된 것)과 소포주문번호로 맞춤.
    → 붙여넣기와 같은 모양의 글 (탭으로 나눈 표, 맨 뒤에 '우체국접수' 칸). ②만 안 되면 그 칸 없이 '#접수확인' 줄에 까닭"""
    msgs = []
    st.watch_dialogs(page, msgs)
    try:
        win = open_labels(page)
        page.wait_for_timeout(1500)
        st.clear_popups(page)  # 화면을 가리는 안내창이 있으면 닫음
        tables = _collect(page, win, (START, END), start, end, "전체", msgs, lambda a, b: tell(f"{a:%m/%d}~{b:%m/%d} 운송장을 찾는 중이에요…"))
        if any(WHO not in t[0] for t in tables):
            raise RuntimeError(f"내려받은 목록에 '{WHO}' 칸이 없어요")
    except Exception as e:
        raise RuntimeError(_failed(page, e, msgs)) from e
    if not tables:
        return ""
    why, went, lost = "", {}, []  # went: 번호 → (대표내용품정보, 배송진행상태)
    whose = {r[t[0].index("소포주문번호")]: r[t[0].index(WHO)] for t in tables for r in t[1:] if len(r) > max(t[0].index("소포주문번호"), t[0].index(WHO))}
    try:
        msgs.clear()
        win, *ends = open_accepted(page)
        page.wait_for_timeout(1500)
        for t in _collect(page, win, ends, start, end, "", msgs, lambda a, b: tell(f"{a:%m/%d}~{b:%m/%d} 실제로 출하된 것과 맞춰 보는 중이에요…")):
            k = t[0].index("소포주문번호")
            more = [next((i for i, h in enumerate(t[0]) if h.startswith(w)), None) for w in MORE]
            went.update({r[k]: [r[i] if i is not None and i < len(r) else "" for i in more] for r in t[1:] if len(r) > k})
            at = [t[0].index(w) if w in t[0] else None for w in ("상품명", "수취인명")]
            if at[0] is not None:  # 접수처를 다른 곳으로 잘못 고른 지안 택배: K번호로 알아봄
                lost += [f"{r[k][4:6]}/{r[k][6:8]} {r[at[1]] if at[1] is not None else ''}".strip() for r in t[1:] if len(r) > max(k, at[0], at[1] or 0)
                         and K_CODE.search(r[at[0]]) and receipt not in whose.get(r[k], "") and r[k][:8] >= f"{start:%Y%m%d}"]
        old = [no for no in whose if no[:8] < f"{end - timedelta(days=3):%Y%m%d}"]
        if len(old) > 2 and not went.keys() & set(old):  # 며칠 지난 것이 하나도 안 맞으면 번호가 다른 것 → 모두 '안 보냄' 으로 만들지 않음
            raise RuntimeError("두 목록의 소포주문번호가 하나도 맞지 않아요")
    except Exception as e:
        why = _failed(page, e, msgs)
    out = [f"#접수확인\t{why}"] if why else []
    if lost:
        out.append(f"#다른접수처\t{len(lost)}건: " + ", ".join(lost[:5]) + (" …" if len(lost) > 5 else ""))
    for t in tables:
        k = t[0].index("소포주문번호")
        for i, row in enumerate(t):
            row = row + [""] * (len(t[0]) - len(row))
            out.append("\t".join(row + ([] if why else ["우체국접수", *MORE] if i == 0 else ["접수", *went[row[k]]] if row[k] in went else ["미접수", "", ""])))
    return "\n".join(out)


def note_screen(page, why):
    """다음에 고칠 수 있게 칸·단추의 이름과 위치만 적음. 표(고객 정보)와 이름·번호 칸에 든 값은 적지 않음"""
    rows = page.evaluate("() => { const win = ''; " + ROOT + """
        const grid = e => /grd|grid/i.test(e.id) || e.closest('[id*="grd"], [id*="Grd"], [id*="grid"], [id*="Grid"]');
        const line = (e, t) => { const s = spot(e); return [s.top ? '앞' : '뒤', Math.round(s.x), Math.round(s.cy), t, (e.closest('[id]') || {id: ''}).id].join(' | '); };
        return [...document.querySelectorAll('input')].filter(e => !grid(e) && shown(spot(e)))
            .map(e => line(e, /Date|cbb|cbo/.test(e.id) ? e.value : '칸'))
            .concat(leaf('').filter(e => !grid(e) && shown(spot(e))).map(e => line(e, (e.textContent || '').trim().slice(0, 40)))).slice(0, 500); }""")
    rows = [re.sub(r"(?<![\w-])(?!20\d\d-\d\d-\d\d)\d[\d-]{7,}", "#", r) for r in rows]  # 긴 번호는 가림
    SCREEN.write_text(f"{time.strftime('%Y-%m-%d %H:%M')} 문제: {why.splitlines()[0]}\n" + "\n".join(rows), encoding="utf-8")
