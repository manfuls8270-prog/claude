"""우체국 계약소포(biz.epost.go.kr) '개별등록' 화면에서 누를 칸과 버튼입니다.

사장님 녹화(2026-12-14, 2026-12-15)를 바탕으로 만들었습니다.
2026-12-15 녹화: 실중량(ipbRealWeight) 10 → 이름 → 우편번호검색('완산6길 29') → 상세주소 '(완산동, 궁전맨션) 102동 501호'
→ 전화 → 주문인 정보와 동일 → 상품명 'k1 초록색' → 내용물추가 → [등록](btnMultiReg2) → 목록 전체 선택 → [라벨인쇄].
화면 요소의 id 가운데 창 번호(예: winSHIP_1_1_0_953)는 열 때마다 바뀔 수 있어서,
id 의 '끝부분'으로 찾습니다.
"""
import re
import time

import personal
import place

READY = True

# ── 화면 요소 (id 끝부분) ───────────────────────────
LOGIN_ID = "divLogin_edtUserid_input"
LOGIN_PW = "divLogin_edtUserpw_input"
TOP_MENU = "divTop_btnTop1TextBoxElement"          # 위쪽 '계약소포' 메뉴
F = "safaf001k06_form_"                             # 개별등록 화면
CUST_NAME = F + "Div01_ipbCustName_input"           # 주문인 이름
CUST_ADDR = F + "Div01_ipbCustPostAddr_input"       # 주문인 주소
ZIP_BTN = F + "Div01_btnCusPostSrchTextBoxElement"  # 우편번호검색 버튼
CUST_PHONE = F + "Div01_ipbPhone_input"             # 주문인 전화
RECV_NAME = F + "Div02_ipbReceiverName_input"       # 받는 분 이름
AMT_CHECK = F + "grdMultiAddAmt_body_gridrow_0_cell_0_0_controlcheckbox_chkimg"
PRODUCT = F + "Div03_ipbProductName_input"          # 상품(내용물) 이름
WEIGHT = F + "Div00_ipbRealWeight_input"            # 실중량(kg)  — 녹화(2026-12-15)
RECEIPT_LOC = "Div00_cbbReceiptLoc"                 # 주문접수처 고르기 칸
CONT_ALL = F + "grdMultiAddCont_head_gridrow_-1_cell_-1_0_controlcheckbox_chkimg"
REG_BTN = F + "btnMultiReg"                         # 등록 버튼
Z = "retrieveCustInfoZipcd_form_"                   # 우편번호검색 창
ZIP_QUERY = Z + "divSrch_ipbSrchAddr_input"
ZIP_DETAIL = Z + "divRslt_ipbDetailAddr_input"

WAIT = 30_000  # 화면이 뜨기를 기다리는 최대 시간(1/1000초)


def el(page, suffix):
    return page.locator(f'[id$="{suffix}"]').first


def visible(page, suffix, timeout=0):
    try:
        if not timeout:
            return el(page, suffix).is_visible()
        el(page, suffix).wait_for(state="visible", timeout=timeout)
        return True
    except Exception:
        return False


def type_into(page, suffix, text):
    """칸을 눌러 비우고 글자를 넣은 뒤 Tab 으로 확정합니다."""
    box = el(page, suffix)
    box.wait_for(state="visible", timeout=WAIT)
    box.click()
    box.fill("")
    box.fill(str(text))
    box.press("Tab")


def _digits(t):
    return re.sub(r"\D", "", t or "")


def type_phone(page, box, phone):
    """전화번호 칸(000-0000-0000 모양 칸)에 사람이 치듯 한 글자씩 넣고, 들어갔는지 확인합니다."""
    want = _digits(phone)
    for text in (phone, want):  # '010-6523-3155' 로 안 되면 숫자만
        try:
            box.click(timeout=5000)
            box.press("Control+a")
            box.press("Delete")
            box.press_sequentially(text, delay=40)
            box.press("Tab")
            page.wait_for_timeout(200)
            if _digits(box.input_value(timeout=1500)) == want:
                return True
        except Exception:
            pass
    try:  # 마지막 방법: 값 바로 넣기
        box.fill(phone)
        box.press("Tab")
        return _digits(box.input_value(timeout=1500)) == want
    except Exception:
        return False


INQ_JS = """(word) => {
    // '문의처' 글자와 같은 줄(높이)에 있는 입력칸들의 id
    const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    const labels = [...document.querySelectorAll('div, span')].filter(e => vis(e) && (e.innerText || '').trim() === word);
    const out = [];
    for (const l of labels) {
        const a = l.getBoundingClientRect(), cy = (a.top + a.bottom) / 2;
        for (const i of document.querySelectorAll('input[id*="safaf001k06"]')) {
            if (!vis(i)) continue;
            const b = i.getBoundingClientRect();
            if (Math.abs((b.top + b.bottom) / 2 - cy) < 8 && b.left > a.left) out.push(i.id);
        }
    }
    return out;
}"""


def inquiry_ids(page):
    try:
        return set(page.evaluate(INQ_JS, "문의처"))
    except Exception:
        return set()


def clear_inquiry(page):
    """'문의처' 칸은 비워 둡니다 (사이트가 전화번호를 자동으로 복사해 넣어도)."""
    for i in inquiry_ids(page):
        try:
            b = page.locator(f'[id="{i}"]')
            if (b.input_value(timeout=1000) or "").strip() and b.is_editable():
                b.click()
                b.press("Control+a")
                b.press("Delete")
                b.press("Tab")
        except Exception:
            pass


def fill_phones(page, phone, who="Div01"):
    """주문인(Div01) 또는 수취인(Div02) 쪽의 전화번호·이동통신 칸에 번호를 넣습니다. 넣은 칸 수를 돌려줌."""
    if not phone:
        return 0
    mobile = _digits(phone).startswith("01")
    skip = inquiry_ids(page)  # 문의처 칸은 넣지 않음
    n = 0
    sel = f'[id*="safaf001k06_form_{who}_"][id$="_input"]'
    boxes = page.locator(sel)
    for k in range(boxes.count()):
        b = boxes.nth(k)
        try:
            bid = b.get_attribute("id") or ""
        except Exception:
            continue
        if bid in skip:
            continue
        name = bid.split("safaf001k06_form_")[-1]
        is_tel = re.search(r"Phone|Tel", name, re.I)
        is_mob = re.search(r"Hp|Mobile|Mbl|Cel|Hand", name, re.I)
        if not (is_tel or (is_mob and mobile)):
            continue
        try:
            if not b.is_visible() or not b.is_editable():
                continue
        except Exception:
            continue
        if type_phone(page, b, phone):
            n += 1
    return n


def watch_dialogs(page, log):
    """사이트가 띄우는 알림창은 '확인'을 누르고, 내용을 기록합니다."""
    if getattr(page, "_dlg_hooked", False):
        return

    def on_dialog(d):
        log.append(d.message)
        try:
            d.accept()
        except Exception:
            pass
    page.on("dialog", on_dialog)
    page._dlg_hooked = True


# ── 로그인 ───────────────────────────
def wait_loaded(page):
    """첫 화면(로그인 칸 또는 위쪽 메뉴)이 뜰 때까지 기다립니다."""
    end = time.time() + 40
    while time.time() < end:
        if visible(page, LOGIN_ID) or visible(page, TOP_MENU):
            return
        page.wait_for_timeout(500)


def is_logged_in(page):
    return visible(page, TOP_MENU) and not visible(page, LOGIN_ID)


def login(page, user_id, password):
    type_into(page, LOGIN_ID, user_id)
    box = el(page, LOGIN_PW)
    box.click()
    box.fill(password)
    box.press("Enter")
    try:
        el(page, TOP_MENU).wait_for(state="visible", timeout=8000)
        return
    except Exception:
        pass
    # Enter 로 안 되면 '로그인' 버튼을 눌러 봄
    try:
        page.get_by_text("로그인", exact=True).first.click(timeout=3000)
        el(page, TOP_MENU).wait_for(state="visible", timeout=WAIT)
    except Exception:
        pass


def wait_for_login(page, timeout_sec=300):
    end = time.time() + timeout_sec
    while time.time() < end:
        if is_logged_in(page):
            return
        page.wait_for_timeout(1000)
    raise RuntimeError("로그인을 기다리다 시간이 지났어요")


# ── 개별등록 화면 ───────────────────────────
def open_form(page):
    """개별등록 창을 엽니다. [등록] 하면 사이트가 창을 닫으므로, 다음 건마다 목록 위 빨간 [개별등록] 을 다시 누릅니다."""
    if visible(page, CUST_NAME, 1000):
        return
    page.wait_for_timeout(1500)  # 등록 뒤 알림·창 닫힘이 끝나기를 기다림
    if visible(page, CUST_NAME, 1000):
        return
    for attempt in range(3):
        clear_popups(page)  # 앞 주문에서 남은 알림창·검색창이 가리고 있으면 닫음
        if attempt == 2:  # 그래도 안 열리면 화면을 새로 고침
            log_step("개별등록 창이 안 열려 화면을 새로 고침")
            try:
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                el(page, TOP_MENU).get_by_text("계약소포").click(timeout=10000)
                page.wait_for_timeout(2500)
            except Exception:
                pass
        # ① 신청정보등록 목록 위의 [개별등록] 단추 (보이는 것)
        try:
            bs = page.get_by_text("개별등록", exact=True)
            for k in range(bs.count() - 1, -1, -1):
                b = bs.nth(k)
                if b.is_visible():
                    b.click(timeout=5000)
                    el(page, CUST_NAME).wait_for(state="visible", timeout=15000)
                    return
        except Exception:
            pass
        # ② 위 메뉴 '계약소포' → '개별등록'
        try:
            el(page, TOP_MENU).get_by_text("계약소포").click()
            page.wait_for_timeout(1500)
        except Exception:
            pass
    el(page, CUST_NAME).wait_for(state="visible", timeout=WAIT)


def clear_popups(page):
    """화면을 가리는 알림창(확인)·검색창을 닫습니다."""
    for _ in range(3):
        hit = False
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        for word in ("확인", "닫기"):
            try:
                bs = page.get_by_text(word, exact=True)
                for k in range(bs.count() - 1, -1, -1):
                    b = bs.nth(k)
                    if b.is_visible():
                        b.click(timeout=2000)
                        page.wait_for_timeout(500)
                        hit = True
                        break
            except Exception:
                pass
        if not hit:
            return


def plain_name(name):
    """우체국·라벨에 넣을 이름: 베트남어 성조 표시를 뺀 글자 (Nguyễn Thị → Nguyen Thi). 한글은 그대로."""
    import unicodedata
    n = (name or "").replace("Đ", "D").replace("đ", "d")
    n = "".join(c for c in unicodedata.normalize("NFD", n) if not unicodedata.combining(c))
    return unicodedata.normalize("NFC", n)


def split_address(addr):
    """'경북 영천시 화북면 자천6길 14 101동' → ('경북 영천시 화북면 자천6길 14', '101동')"""
    addr = re.sub(r"\s+", " ", addr).strip()
    got = place.moved(addr)
    if got:  # '가나길 행복타운 41 108동' → '가나길 41', '행복타운 108동'
        return got[0], got[2]
    m = re.match(r"(.*?(?:로|길|대로)\s*\d+(?:-\d+)?)(?![\d가-힣-])(?:\s*,?\s*(.*))?$", addr)
    if m:
        return m.group(1).strip(), (m.group(2) or "").strip()
    m = re.match(r"(.*?(?:로|길)\d+번?길)(?:\s+(.*))?$", addr)  # '가나로12번길 행복 빌딩' (건물번호 없음)
    if m:
        return m.group(1).strip(), (m.group(2) or "").strip()
    m = re.match(r"(.*?\d+(?:-\d+)?(?:번지)?)(?![\d가-힣])(?:\s*,?\s*(.*))?$", addr)  # 지번 주소
    if m:
        return m.group(1).strip(), (m.group(2) or "").strip()
    return addr, ""




def building_queries(base, detail):
    """도로명+번호로 안 나올 때 마지막으로: '가나길 행복타운', '가나길 행복' (사용자가 직접 찾은 방법). 번호가 같은 줄만 고르는 것은 그대로"""
    from address_fix import building_name
    road, name = [w for w in base.split() if re.search(r"(로|길)$", w)], building_name(detail)
    return list(dict.fromkeys(f"{road[-1]} {n}" for n in (name, place.core(name)))) if road and name else []


def search_queries(base, jibun="", detail=""):
    """우체국 우편번호 검색에 넣어 볼 글자들. 전체 주소를 넣으면 검색이 안 되므로 주소 뒷부분부터.
    우체국 검색 방법:  도로명+건물번호(원화로 123) / 읍·면·동·리+지번(어진동 307-19) / 사서함
    순서(기본은 도로명): '원화로 123' → '원화로123' → '향남읍 원화로 123' → 다른 표기(3.1만세로→삼일만세로 …)
          → 안 되면 지번(카카오맵으로 확인한 것: '향남읍 평리 32-1', '평리 32-1') → 지번 본번('평리 32') → 전체 주소
    건물 이름만으로는 우체국에서 주소가 잘 나오지 않아 검색하지 않고, 건물 이름은 상세주소 칸에만 넣음."""
    # '행복7동 123-4' 처럼 행정동(숫자 붙은 동)으로 적은 지번은 법정동 '행복동' 으로도 찾음
    if not jibun:
        m7 = re.search(r"(\S+?)\d+동(?=\s+(?:산)?\d)", base)
        if m7:
            jibun = re.sub(r"(\S+?)\d+동(?=\s+(?:산)?\d)", r"\1동", base)
    words = base.split()
    # '원화로123' 처럼 붙여 쓴 것은 나눔
    sp = []
    for w in words:
        m = re.match(r"^(\S+?(?:로|길))(\d[\d-]*)$", w)
        sp += [m.group(1), m.group(2)] if m else [w]
    words = sp
    road = [w for w in words if re.search(r"(로|길)$", w)]
    qs, later = [], []
    # ① 기본: 도로명 + 건물번호 (주소 뒷부분)
    if road:
        i = words.index(road[-1])
        tail = [w for w in words[i + 1:i + 2] if re.match(r"\d", w)]  # 건물번호
        area = [words[i - 1]] if i >= 1 and re.search(r"(읍|면|동|구|군|시)$", words[i - 1]) else []
        names = [road[-1]]
        try:  # '3.1만세로' → '3·1만세로', '31만세로', '삼일만세로'
            from address_fix import road_variants
            short = re.sub(r"^[\d.·]+", "", road[-1])  # '만세로' 만으로는 다른 동네가 나올 수 있어 뺌
            names += [v for v in road_variants(road[-1]) if v != short]
        except Exception:
            pass
        for k, n in enumerate(names):
            qs.append(" ".join([n] + tail))              # 원화로 123  (주소 뒷부분: 도로명+건물번호)
            if k == 0:
                qs.append("".join([n] + tail))           # 원화로123   (녹화 때 형태)
                if area:
                    qs.append(" ".join(area + [n] + tail))  # 향남읍 원화로 123 (같은 이름 도로가 여러 곳일 때 좁히기)
                town = [w for w in words[:i] if re.search(r"(시|군|구)$", w)][-1:]
                if town and town != area:
                    qs.append(" ".join(town + [n] + tail))  # 화성시 원화로 123
    # ② 도로명으로 안 되면 지번 (카카오맵으로 확인한 지번: '향남읍 평리 32-1' → '평리 32-1')
    for src in (jibun, base):
        ws = (src or "").split()
        if len(ws) >= 2 and ws[-2] == "산":  # '산 12' → '산12'
            ws = ws[:-2] + ["산" + ws[-1]]
        dong = [k for k, w in enumerate(ws) if re.search(r"(동|리|가)$", w) and k + 1 < len(ws) and re.match(r"(산)?\d", ws[k + 1])]
        if dong:
            k = dong[-1]
            if k >= 1 and re.search(r"(읍|면)$", ws[k - 1]):
                qs.append(" ".join(ws[k - 1:k + 2]))
            qs.append(" ".join(ws[k:k + 2]))
            town = [w for w in ws[:k] if re.search(r"(시|군|구)$", w)][-1:]
            if town:
                qs.append(" ".join(town + ws[k:k + 2]))  # 서구 행복동 123-4
            if "-" in ws[k + 1]:  # 그래도 안 되면 본번만 ('평리 32-1' → '평리 32')
                later.append(" ".join(ws[k:k + 1] + [ws[k + 1].split("-")[0]]))
    # 사서함
    m = re.search(r"(\S+사서함)\s*(\d+)", base)
    if m:
        qs.append(f"{m.group(1)} {m.group(2)}")
    qs += later
    qs.append(base)
    return list(dict.fromkeys(q.strip() for q in qs if q.strip()))


def result_count(page):
    """우편번호 검색 창의 '총건수 : N' 을 읽습니다. 못 읽으면 None."""
    try:  # 우편번호검색 창 전체(가장 바깥 칸)의 글자
        txt = page.evaluate("""() => {
            const els = [...document.querySelectorAll('[id*="retrieveCustInfoZipcd_form"]')];
            if (!els.length) return "";
            els.sort((a, b) => a.id.length - b.id.length);
            const root = els.find(e => e.innerText && e.innerText.includes("건수")) || els[0];
            return root.innerText || "";
        }""")
    except Exception:
        return None
    if "자료가 없습니다" in txt:
        return 0
    m = re.search(r"총\s*건수\s*:?\s*([\d,]+)", txt)
    return int(m.group(1).replace(",", "")) if m else None


def wait_result(page, timeout_ms=6000):
    """검색 결과를 기다려 건수를 돌려줍니다 (0 = 없음, None = 알 수 없음)."""
    end = time.time() + timeout_ms / 1000
    n = None
    start = time.time()
    while time.time() < end:
        page.wait_for_timeout(500)
        n = result_count(page)
        if n:
            return n
        if n == 0 and time.time() - start > 2.5:  # '자료가 없습니다' 가 계속 보이면 다음 검색으로
            return 0
    if n is None and visible(page, ZIP_DETAIL):  # 건수를 못 읽는 화면이면 예전 방식대로
        return None
    return n or 0


def addr_value(page):
    try:
        return el(page, CUST_ADDR).input_value(timeout=2000)
    except Exception:
        return ""


def fill_address(page, address, verified=()):
    """주소를 넣습니다. 보낸 주소(또는 카카오로 '같은 곳' 임을 확인한 도로명·지번 verified)와 시·구·이름·번호가
    모두 같은 검색 결과만 고르고, 없으면 등록하지 않습니다. 비슷한 주소로는 절대 보내지 않습니다."""
    base, detail = split_address(address)
    wants = [b for b in [base] + list(verified or ()) if b]
    strict = [b for b in wants if b in (verified or ()) or place.has_town(b)]  # 시·군·구가 없는 글만으로는 고르지 않음
    if not strict:
        raise RuntimeError(f"시·군·구가 없어 주소를 확인할 수 없어요: {base}")
    got = place.moved(re.sub(r"\s+", " ", address).strip())
    row = fill_address_popup(page, wants, strict, detail, got[1] if got else "")
    after = addr_value(page)
    if not value_ok(after, strict, row):
        raise RuntimeError(f"주소가 제대로 들어가지 않았어요: {base} (우체국 칸: {after or '비어 있음'})")


def value_ok(value, wants, row):
    """주소 칸에 들어간 글이 고른 줄과 같은 곳인지. 칸에는 도로명이나 지번 중 하나만 들어갈 수 있음"""
    if any(place.same_place(w, value) for w in wants):
        return True
    # 고른 줄 '대구광역시 서구 행복동 123-4 (중앙대로 56-7)' 의 괄호 속 도로명(또는 지번)
    town = [w for w in re.sub(r"\(.*", "", row).split() if re.search(r"(시|도|군|구|읍|면)$", w) and not re.search(r"\d", w)]
    alts = [" ".join(town + [n, x]) for n, x in re.findall(r"([가-힣0-9.·]+(?:로|길|동|리|가))\s*(\d+(?:-\d+)?)(?![\d~-])", row)]
    return any(place.same_place(a, value) for a in alts)


def find_row(page, wants):
    """검색 결과에서 wants 와 똑같은 곳인 줄: (누를 칸, 줄의 글). 없으면 (None, '').
    범위 줄('1825~1864')이나 다른 도시의 같은 동네는 고르지 않습니다."""
    win = page.locator('[id*="retrieveCustInfoZipcd_form"]')
    got = {}
    for want in wants:
        ws = place.words(want)  # '완산6길29' 처럼 붙여 쓴 것도 나눔
        if len(ws) < 2:
            continue
        num = re.escape(re.sub(r"번지$|^산", "", ws[-1]))
        hit = win.get_by_text(re.compile(r"(?<![\d~-])" + num + r"(?![\d~-])"))
        for k in range(min(hit.count(), 60)):
            h = hit.nth(k)
            try:
                if h.evaluate("e => e.tagName").lower() in ("input", "textarea") or not h.is_visible():
                    continue
                # 주소가 여러 칸으로 나뉘어 있을 수 있어 바깥 칸까지 (한 줄 길이를 넘으면 멈춤)
                # 여러 줄이 함께 든 상자까지 가면(우편번호가 둘, 또는 시·도 이름이 더 늘어남) 멈춤 → 옆 줄을 누르지 않게
                texts = h.evaluate("""e => { const out = []; let had = 0;
                    const sido = /(^|\\s)(서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충청[남북]|전라[남북]|전북|전남광주|경상[남북]|제주)(특별|광역|통합|도|시|\\s)/g;
                    for (let n = e, i = 0; n && i < 4; n = n.parentElement, i++) {
                    const t = (n.innerText || '').trim(); if (t.length > 120) break;
                    const zips = (t.match(/(?<![\\d-])\\d{5}(?![\\d-])/g) || []).length, areas = (t.match(sido) || []).length;
                    if (zips > 1 || (!zips && had && areas > had)) break;
                    had = Math.max(had, areas); out.push(t); } return out; }""")
            except Exception:
                continue
            for t in texts:
                if "~" not in t and place.same_place(want, t):
                    got.setdefault(" ".join(place.words(t)), (h, " ".join(t.split())))
                    break
        if got:
            break
    if not got:
        return None, ""
    # 같은 번지에 건물(도로명)이 여럿이면 확인된 도로명까지 맞는 줄로. 그래도 서로 다른 곳이 남으면 고르지 않음
    match = lambda t: sum(place.same_place(w, t) for w in wants)
    best = max(match(t) for _, t in got.values())
    top = [(h, t) for h, t in got.values() if match(t) == best]
    where = lambda t: (tuple(dict.fromkeys(w for w in place.words(t) if re.search(r"^(서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)$|[시군구읍면]$", w))),
                       tuple(sorted(set(re.findall(r"[가-힣0-9.·]+(?:로|길)\s*\d+(?:-\d+)?(?![\d-])", t)))))
    return top[0] if len({where(t) for _, t in top}) == 1 else (None, "")


def _value(box):
    try:
        return box.input_value(timeout=1500) or ""
    except Exception:
        return ""


def detail_text(current, detail, hints=""):
    """상세주소 칸의 글. 사이트가 미리 넣어 준 '(완산동, 궁전맨션)' 은 살리고, 겹치지 않는 동·호수만 뒤에 붙임.
    예: ('(완산동, 궁전맨션)', '궁전맨션 102동 501호') → '(완산동, 궁전맨션) 102동 501호'"""
    current, detail = (current or "").strip(), (detail or "").strip()
    m = re.match(r"^\(.*?\)", current)
    if not m:
        return detail or " "
    paren = m.group(0)
    inside = re.sub(r"[(),\s]", " ", paren).split()
    like = lambda w, ws: any(w == x or min(len(w), len(x)) >= 3 and (w.startswith(x) or x.startswith(w)) for x in ws)  # 영남타운 = 영남타운아파트
    known = set((detail + " " + (hints or "")).replace(",", " ").replace("(", " ").replace(")", " ").split())
    if hints and not any(like(w, known) for w in inside):  # 이 주소와 상관없는 글(전에 남은 것)이면 버림
        return detail or " "
    rest = [w for w in re.sub(r"[()]", " ", detail).replace(",", " ").split() if not (w in inside or not re.search(r"\d", w) and like(w, inside))]
    return (paren + " " + " ".join(rest)).strip()


def fill_address_popup(page, bases, wants, detail, name=""):
    """주소 뒷부분을 짧게 나눠 차례로 검색하고, wants 와 똑같은 줄이 나오면 누릅니다. 누른 줄의 글을 돌려줍니다.
    name: 건물 이름이 번호 앞에 끼어 있던 주소면, 고른 곳의 건물 이름도 이것과 맞아야 함"""
    el(page, CUST_ADDR).click()
    el(page, ZIP_BTN).get_by_text("우편번호검색").click()
    q = el(page, ZIP_QUERY)
    q.wait_for(state="visible", timeout=WAIT)
    row = ""
    queries = list(dict.fromkeys([x for b in bases for x in search_queries(b, "", detail)] + building_queries(bases[0], detail)))
    for query in queries:
        q.click()
        q.fill(query)
        q.press("Enter")
        n = wait_result(page)
        if n == 0:
            continue
        for _ in range(4):  # 목록이 다 그려질 때까지 잠깐
            cell, row = find_row(page, wants)
            if row:
                break
            page.wait_for_timeout(400)
        if row:
            cell.click(timeout=3000)
            page.wait_for_timeout(500)
            log_step(f"우편번호검색 '{query}' → {row}")
            break
    if not row:
        log_step("우편번호검색에서 똑같은 주소 없음: " + " / ".join(queries))
        raise RuntimeError(f"우체국에서 똑같은 주소를 찾지 못해 등록하지 않았어요: {bases[0]}")
    d = el(page, ZIP_DETAIL)
    for _ in range(5):  # 사이트가 건물 이름을 상세주소 칸에 채울 때까지 잠깐
        if not name or place.same_building(name, row + " " + _value(d)):
            break
        page.wait_for_timeout(400)
    if name and not place.same_building(name, row + " " + _value(d)):
        raise RuntimeError(f"'{bases[0]}' 이(가) {name} 인지 우체국에서 확인되지 않아 등록하지 않았어요. 맞으면 두 번 눌러 주소를 '{bases[0].split()[-2]} {bases[0].split()[-1]} {name}' 순서로 고쳐 주세요")
    d.dblclick()
    d.fill(detail_text(_value(d), detail, " ".join(bases)))
    page.wait_for_timeout(300)
    # 우편번호검색 창 아래 [완료] 를 눌러 주소를 확정 (실제 화면 2026-12-18 캡처)
    win = page.locator('[id*="retrieveCustInfoZipcd_form"]')
    for word in ("완료", "확인", "적용", "선택"):
        try:
            b = win.get_by_text(word, exact=True)
            for k in range(b.count()):
                if b.nth(k).is_visible():
                    b.nth(k).click(timeout=3000)
                    break
            else:
                continue
            break
        except Exception:
            continue
    page.wait_for_timeout(1000)
    if visible(page, ZIP_DETAIL):  # 그래도 창이 남아 있으면 Enter
        try:
            d.press("Enter")
            page.wait_for_timeout(800)
        except Exception:
            pass
    return row


def set_combo(page, key, text):
    """넥사크로 고르기 칸(예: 주문접수처)에서 text 항목을 고릅니다. 이미 그 값이면 그대로 둡니다."""
    if not text:
        return True
    edit = page.locator(f'[id$="{key}_comboedit_input"]').first
    def now():
        try:
            return (edit.input_value(timeout=2000) or "").strip()
        except Exception:
            return ""
    if now() == text:
        return True
    for attempt in range(2):
        try:
            page.locator(f'[id$="{key}_dropbutton"]').first.click(timeout=5000)
            page.wait_for_timeout(700)
            # 펼쳐진 목록에서 글자가 정확히 같은 항목
            for scope in (page.locator(f'[id*="{key}"]'), page):
                items = scope.get_by_text(text, exact=True)
                for k in range(items.count() - 1, -1, -1):
                    it = items.nth(k)
                    if it.is_visible() and it.evaluate("e => e.tagName").lower() not in ("input", "textarea"):
                        it.click(timeout=3000)
                        page.wait_for_timeout(500)
                        if now() == text:
                            return True
                        break
        except Exception:
            pass
        try:  # 직접 글자로 넣어 보기
            edit.click(timeout=3000)
            edit.press("Control+a")
            edit.press_sequentially(text, delay=60)
            page.wait_for_timeout(400)
            edit.press("Enter")
            page.wait_for_timeout(500)
            if now() == text:
                return True
        except Exception:
            pass
    return now() == text


def fill_weight(page, kg):
    """실중량(kg) 칸에 무게를 넣습니다."""
    if not kg:
        return False
    want = str(kg).strip()
    try:
        b = el(page, WEIGHT)
        for attempt in range(3):
            b.click(timeout=5000)
            b.press("Control+a")
            b.press("Delete")
            b.press("Backspace")
            if attempt < 2:
                b.press_sequentially(want, delay=60)  # 사람이 치듯 한 글자씩
            else:
                b.fill(want)
            b.press("Tab")
            page.wait_for_timeout(300)
            got = (b.input_value(timeout=2000) or "").strip()
            if got.replace(",", "") in (want, want + ".0", want + ".00"):
                return True
        raise RuntimeError(f"포장박스 무게가 {want} 로 들어가지 않았어요 (지금 칸: {got})")
    except RuntimeError:
        raise
    except Exception:
        return False


def product_text(o):
    """상품명 칸에 넣을 글: 메모의 코드(k10 등) + 상품 이름 (+ 수량). 예: 'k10 로얄토마토', 'K4 5번 토마토', 'k3 토마토 2박스'
    토마토 종류(4번·초록·상 …)도 넣어, 나중에 우체국 목록만 보고도 종류별로 셀 수 있게 합니다. 맨 뒤 낱말은 늘 상품 이름"""
    import daylist
    mine = ["개인"] if o.get("personal") else []  # 우체국 목록에서 개인 택배를 알아보는 표시
    codes = re.findall(r"(?<![A-Za-z])[A-Za-z]{1,3}\d{1,4}(?!\d)", o.get("memo") or "")
    item = o.get("item") or ""
    qty = str(o.get("qty") or "1")
    if qty not in ("", "1"):
        item = f"{item} {qty}박스".strip()
    k = daylist.kind({"item": "", "memo": daylist.SPLIT.sub(" ", o.get("memo") or "")})
    kinds = [] if k == daylist.NO_KIND else [w for w in re.sub(r"[~+,]", " ", k).split() if w not in item]
    return " ".join(mine + codes + kinds + [item]).strip()


def log_step(text):
    """진행 단계를 '입력점검.txt' 에 한 줄씩 적습니다 (어디서 멈췄는지 알기 위해)."""
    try:
        from pathlib import Path
        p = Path(__file__).resolve().parent / "입력점검.txt"
        old = p.read_text(encoding="utf-8") if p.exists() else ""
        p.write_text((old + f"[{time.strftime('%H:%M:%S')}] {text}\n")[-60000:], encoding="utf-8")
    except Exception:
        pass


def dump_form(page, title=""):
    """개별등록 화면의 모든 입력칸 이름과 값을 '입력점검.txt' 에 적습니다 (안 들어간 칸을 찾기 위해)."""
    try:
        rows = page.evaluate("""() => [...document.querySelectorAll('input, textarea')]
            .filter(e => (e.id || '').includes('safaf001k06'))
            .map(e => {
              const r = e.getBoundingClientRect();
              return [e.id.split('safaf001k06_')[1] || e.id, e.value || '', (r.width > 0 && r.height > 0) ? '보임' : '숨김'];
            })""")
        from pathlib import Path
        p = Path(__file__).resolve().parent / "입력점검.txt"
        old = p.read_text(encoding="utf-8") if p.exists() else ""
        text = f"===== {time.strftime('%Y-%m-%d %H:%M:%S')} {title} =====\n" + "\n".join(
            f"{n:<60} [{v}] {vis}" for n, v, vis in rows if vis == "보임" or v) + "\n"
        try:  # 위쪽 체크 칸 모양 (켜짐/꺼짐 구분용)
            for t, look, i in page.evaluate(CHECKBOX_JS):
                text += f"체크칸 {t[:20]:<20} {i.split('safaf001k06_')[-1]:<45} {look[:160]}\n"
        except Exception:
            pass
        try:  # 아래 목록 체크 칸 상태
            for rid, aria, look in page.evaluate(ROW_CHECK_JS):
                text += f"체크칸 {rid.split('safaf001k06_')[-1]:<60} [{aria}] {look[:120]}\n"
        except Exception:
            pass
        p.write_text((old + text)[-60000:], encoding="utf-8")
    except Exception:
        pass


def fill_one(page, o, default_kg="", receipt=""):
    """주문 1건을 개별등록 화면에 입력합니다 (등록 버튼 전까지). 녹화(2026-12-15) 순서."""
    log_step(f"--- {o.get('name','')} 시작: 개별등록 열기")
    open_form(page)
    log_step("주문접수처")
    if receipt and not set_combo(page, RECEIPT_LOC, receipt):
        raise RuntimeError(f"주문접수처를 '{receipt}' 로 고르지 못했어요")
    log_step("포장박스 무게")
    fill_weight(page, personal.post_kg(o, o.get("weight") or default_kg))
    log_step("주문인 이름")
    type_into(page, CUST_NAME, plain_name(o["name"]))
    log_step("주소 (우편번호검색)")
    fill_address(page, o["address"], o.get("verified") or [])  # 보내 준 주소 먼저, 안 되면 '같은 곳' 으로 확인된 도로명·지번
    log_step("주문인 전화")
    if not fill_phones(page, o["phone"], "Div01"):  # 주문인 전화번호(+이동통신)
        if not type_phone(page, el(page, CUST_PHONE), o["phone"]):
            raise RuntimeError(f"전화번호가 들어가지 않았어요: {o['phone']}")
    log_step("주문인 정보와 동일")
    same_as_orderer(page, plain_name(o["name"]))   # ① '주문인 정보와 동일' 체크 (수취인 칸이 채워짐)
    fill_phones(page, o["phone"], "Div02")  # 수취인 전화번호(+이동통신)
    clear_inquiry(page)
    dump_form(page, o.get("name", "") + " (추가 전)")
    log_step("주문인·수취인 추가")
    ensure_receiver_row(page, o)       # ② [소포정보, 주문인·수취인 추가] → 아래 왼쪽 목록에 줄
    log_step("상품명 → 내용물추가")
    add_contents(page, product_text(o))  # ③ 상품명 → [내용물추가] → 아래 오른쪽 목록에 줄
    log_step("아래 목록 체크")
    try:
        check_list_rows(page)
    except RuntimeError:
        pass
    log_step("입력 끝 → 등록 차례")  # 체크 칸이 없어도 [등록] 은 됨 (사장님 화면 2026-12-18)
    dump_form(page, o.get("name", ""))


CHECKBOX_JS = """() => {
    // 개별등록 화면의 체크 칸들: [글자, 모양] — 켜진 칸('도로명')과 꺼진 칸('…유지', '초소형소포')의 모양을 견줘 상태를 압니다
    const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    return [...document.querySelectorAll('[id*="safaf001k06_form"][id$="chkimg"]')]
        .filter(e => !e.id.includes('_grd') && vis(e))
        .map(e => {
            const box = e.parentElement;
            const look = [getComputedStyle(e).backgroundImage, getComputedStyle(e).backgroundPosition, e.className,
                          e.getAttribute('status') || '', e.getAttribute('userstatus') || '',
                          box.getAttribute('status') || '', box.getAttribute('userstatus') || '',
                          box.getAttribute('aria-checked') || '', (e.innerHTML || '').slice(0, 60)].join('|');
            return [(box.innerText || '').trim(), look, e.id];
        });
}"""


def equal_checked(page):
    """'주문인 정보와 동일' 이 켜져 있으면 True, 꺼져 있으면 False, 모르면 None."""
    try:
        boxes = page.evaluate(CHECKBOX_JS)
    except Exception:
        return None
    eq = [l for t, l, i in boxes if "주문인 정보와 동일" in t or "Equal" in i]
    on = [l for t, l, i in boxes if t == "도로명"]          # 보통 켜져 있음
    off = [l for t, l, i in boxes if "입력내용 유지" in t or "초소형" in t or "안심소포" in t]  # 보통 꺼져 있음
    if not eq:
        return None
    look = eq[0]
    if "true" in look.lower().split("|") or "checked" in look.lower().split("|"):
        return True
    if on and look == on[0] and not (off and look == off[0]):
        return True
    if off and look == off[0] and not (on and look == on[0]):
        return False
    return None


def same_as_orderer(page, name):
    """'주문인 정보와 동일' 을 켭니다. 켜졌는지 직접 보고 꺼져 있을 때만 누릅니다 (켜진 칸을 끄지 않음)."""
    def recv():
        try:
            return (el(page, RECV_NAME).input_value(timeout=2000) or "").strip()
        except Exception:
            return ""
    box = page.get_by_text("주문인 정보와 동일", exact=True).first
    state = equal_checked(page)
    log_step(f"주문인 정보와 동일: 처음 상태 {state}")
    if state is None:
        # 상태를 모르면: 수취인 이름이 이미 같으면 켜진 것으로 보고 그대로, 아니면 한 번 누름
        if recv() != name.strip():
            box.click()
            page.wait_for_timeout(800)
    else:
        for attempt in range(3):
            if equal_checked(page):
                break
            box.click()
            page.wait_for_timeout(800)
    log_step(f"주문인 정보와 동일: 나중 상태 {equal_checked(page)}")
    if recv() == name.strip():
        return True
    type_into(page, RECV_NAME, name)  # 마지막 방법: 수취인 이름을 직접
    return False


def product_search_open(page):
    try:
        t = page.get_by_text(re.compile("정보 조회를 마치셨으면"))
        return any(t.nth(k).is_visible() for k in range(t.count()))
    except Exception:
        return False


def close_product_search(page):
    """'상품검색'·'상품등록' 창이 열렸으면 닫습니다 (필요 없는 창)."""
    for _ in range(4):
        if not product_search_open(page):
            return True
        # 맨 위 창의 오른쪽 위 X 또는 창 안의 [취소] — 화면에서 가장 위(나중에 뜬) 창부터
        try:
            closed = page.evaluate("""() => {
                const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
                const title = [...document.querySelectorAll('div, span')].filter(e => vis(e) &&
                    ['상품등록', '상품검색'].includes((e.innerText || '').trim()));
                if (!title.length) return false;
                const t = title[title.length - 1].getBoundingClientRect();
                // 제목과 같은 줄 오른쪽 끝의 닫기(X) 단추
                const xs = [...document.querySelectorAll('[id*="btnClose"], [id*="Close"], [id*="close"]')].filter(e => vis(e))
                    .filter(e => { const r = e.getBoundingClientRect(); return Math.abs((r.top + r.bottom) / 2 - (t.top + t.bottom) / 2) < 20 && r.left > t.left; });
                if (xs.length) { xs[xs.length - 1].click(); return true; }
                return false;
            }""")
        except Exception:
            closed = False
        if not closed:
            page.keyboard.press("Escape")
        page.wait_for_timeout(600)
    if product_search_open(page):
        raise RuntimeError("'상품검색' 창이 열려 멈췄어요. 그 창의 [취소] 를 눌러 닫아 주세요")
    return True


def add_contents(page, text):
    """상품명을 넣고 [내용물추가] 를 눌러, 아래 오른쪽 '내용물정보' 목록에 줄이 생기게 합니다 (녹화: 상품명 Enter → 내용물추가)."""
    for attempt in range(3):
        box = el(page, PRODUCT)
        box.wait_for(state="visible", timeout=WAIT)
        box.click()
        box.press("Control+a")
        box.press("Delete")
        box.press_sequentially(str(text), delay=30)
        box.press("Tab")  # Enter 를 누르면 '상품검색' 창이 열려 막힘 → Tab 으로 확정
        page.wait_for_timeout(400)
        close_product_search(page)
        btns = page.get_by_text("내용물추가", exact=True)
        for k in range(btns.count()):
            if btns.nth(k).is_visible():
                btns.nth(k).click(timeout=5000)
                break
        else:
            page.get_by_text("내용물추가").first.click(timeout=5000)
        page.wait_for_timeout(1000)
        rows = grid_texts(page, "grdMultiAddCont")
        if any(text.split()[-1] in t for t in rows):
            return True
        if not any(t.strip() for t in grid_texts(page)):
            log_step("내용물 목록을 읽지 못함 (단추는 누름) → 계속 진행")
            return True  # 목록을 못 읽으면 같은 줄을 또 넣지 않도록 다시 누르지 않음
    raise RuntimeError(f"아래 오른쪽 '내용물정보' 목록에 '{text}' 줄이 생기지 않았어요. [내용물추가] 를 눌러 주세요")


ROW_CHECK_JS = """() => [...document.querySelectorAll('[id*="safaf001k06_form_grd"][id$="_controlcheckbox_chkimg"]')]
    .filter(e => /_body_gridrow_\\d+_cell_/.test(e.id))
    .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; })
    .map(e => {
        const box = e.closest('[id$="_controlcheckbox"]') || e.parentElement;
        const aria = (box && (box.getAttribute('aria-checked') || box.getAttribute('userstatus') || box.getAttribute('status'))) || '';
        const look = getComputedStyle(e).backgroundImage + '|' + (e.getAttribute('src') || '') + '|' + e.className + '|' + (e.innerHTML || '').slice(0, 80);
        return [e.id, aria, look];
    })"""


def check_list_rows(page):
    """아래 '수취인정보'·'내용물정보' 목록의 줄마다 체크 칸을 켭니다 (체크돼야 [등록] 이 됨).
    새로 생긴 줄은 꺼져 있으므로 한 번 누르고, 모양이 바뀌었는지 확인합니다."""
    try:
        rows = page.evaluate(ROW_CHECK_JS)
    except Exception:
        rows = []
    done = 0
    for rid, aria, look in rows:
        if aria.lower() in ("true", "checked", "check", "selected"):
            done += 1
            continue
        try:
            page.locator(f'[id="{rid}"]').click(timeout=3000)
            page.wait_for_timeout(300)
            after = {r[0]: r for r in page.evaluate(ROW_CHECK_JS)}.get(rid)
            if after and after[1] == aria and after[2] == look:  # 모양이 그대로면 감싼 칸을 눌러 봄
                page.locator(f'[id="{rid}"]').locator("xpath=..").click(timeout=3000)
                page.wait_for_timeout(300)
            done += 1
        except Exception:
            pass
    if not done:
        raise RuntimeError("아래 '수취인정보'·'내용물정보' 목록의 체크 칸을 찾지 못했어요. 직접 체크하고 [등록] 을 눌러 주세요")
    return done


def grid_texts(page, grid="safaf001k06_form_grd"):
    """개별등록 아래 목록(수취인정보·내용물정보)에 보이는 줄들의 글자."""
    try:
        return page.evaluate("""(g) => [...document.querySelectorAll('[id*="' + g + '"][id*="_body_gridrow_"]')]
            .filter(e => /_body_gridrow_\\d+$/.test(e.id) || /_body_gridrow_\\d+_cell_/.test(e.id))
            .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; })
            .map(e => e.innerText || '')""", grid)
    except Exception:
        return []


def ensure_receiver_row(page, o):
    """아래 '수취인정보' 목록에 받는 분 줄이 떠야 [등록] 이 됩니다. 없으면 '주문인·수취인 추가' 를 누릅니다."""
    name = plain_name(o.get("name")).strip()  # 칸에 넣은 글자(성조 뺀 것) 그대로 찾아야 함
    if name == ".":  # 이름 없는 주문: 점은 다른 글에도 들어 있으므로 칸이 딱 '.' 이거나 전화번호가 있는 줄을 찾음
        tel = re.sub(r"\D", "", o.get("phone") or "")
        found = lambda ts: any("." in t.split() or (tel and tel in re.sub(r"\D", "", t)) for t in ts)
    else:
        found = lambda ts: any(name in t for t in ts)
    if not name or found(grid_texts(page)):
        return True
    clicked = False
    for pat in (r"주문인.{0,3}수취인\s*추가", r"수취인\s*추가"):
        try:
            bs = page.get_by_text(re.compile(pat))
            for k in range(bs.count()):
                if bs.nth(k).is_visible():
                    bs.nth(k).click(timeout=5000)
                    clicked = True
                    break
        except Exception:
            pass
        if clicked:
            break
    page.wait_for_timeout(1200)
    rows = grid_texts(page)
    if found(rows):
        return True
    if clicked and not any(t.strip() for t in rows):
        log_step("수취인 목록을 읽지 못함 (단추는 누름) → 계속 진행")
        return True  # 목록 모양을 못 읽는 것뿐일 수 있음 → 계속
    if not clicked:
        raise RuntimeError("[소포정보, 주문인·수취인 추가] 단추를 찾지 못했어요. 직접 눌러 주세요")
    raise RuntimeError(f"아래 '수취인정보' 목록에 {name} 줄이 생기지 않았어요. [소포정보, 주문인·수취인 추가] 를 눌러 주세요")


def reg_button(page):
    """[등록] 버튼 (화면에 따라 btnMultiReg / btnMultiReg2)."""
    b = page.locator('[id*="safaf001k06_form_btnMultiReg"]').get_by_text("등록", exact=True)
    for k in range(b.count()):
        if b.nth(k).is_visible():
            return b.nth(k)
    return el(page, REG_BTN)


HOOK_JS = """(suffix) => {
  const bs = document.querySelectorAll('[id*="safaf001k06_form_btnMultiReg"]');
  for (const b of bs) {
    if (!b.__claudeHook) {
      b.__claudeHook = 1;
      b.addEventListener('mousedown', () => { window.__regClicks = (window.__regClicks || 0) + 1; }, true);
    }
  }
  return bs.length > 0;
}"""


def wait_user_register(page, timeout_sec=900):
    """사장님이 화면을 확인하고 [등록] 을 직접 누를 때까지 기다립니다."""
    page.evaluate(HOOK_JS, REG_BTN)
    start = page.evaluate("() => window.__regClicks || 0")
    end = time.time() + timeout_sec
    while time.time() < end:
        try:
            n = page.evaluate("() => window.__regClicks || 0")
        except Exception:
            n = start
        if n > start:
            page.wait_for_timeout(2500)  # 등록 처리와 알림창을 기다림
            return True
        page.wait_for_timeout(700)
    return False


MAIN_ALL = "_form_div_contents_div_work_grdMain_head_gridrow_-1_cell_-1_0GridCellContainerElement"
PRINTED = "🖨 라벨 인쇄를 마쳤어요."  # 이 글로 시작하는 소식이 오면 app.py 가 텔레그램에 완료를 알림
PRINT_WORDS = ("라벨인쇄", "라벨 인쇄", "운송장출력", "라벨출력")


def close_form(page):
    """등록이 다 끝나면 개별등록 창을 닫습니다 (등록한 건은 이미 저장돼 있음)."""
    try:
        win = page.locator('[id*="safaf001k06_form"]')
        b = win.get_by_text("취소", exact=True)
        for k in range(b.count()):
            if b.nth(k).is_visible():
                b.nth(k).click(timeout=3000)
                page.wait_for_timeout(1200)
                break
    except Exception:
        pass


def refresh_list(page, receipt="", sure=False):
    """신청정보등록 목록: 주문접수처를 맞추고 [조회] 를 눌러 방금 등록한 건이 보이게 합니다. sure: 맞추지 못하면 오류"""
    ok = False
    try:
        ids = page.evaluate("""() => [...document.querySelectorAll('input[id$="cbbReceiptLoc_comboedit_input"]')]
            .filter(e => !e.id.includes('safaf001k06'))
            .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; })
            .map(e => e.id)""")
        if receipt and ids:
            ok = set_combo(page, ids[0][:-len("_comboedit_input")], receipt)
    except Exception:
        pass
    if sure and not ok:
        raise RuntimeError(f"목록의 주문접수처를 '{receipt}' 로 맞추지 못했어요")
    try:
        btns = page.get_by_text("조회", exact=True)
        for k in range(btns.count()):
            b = btns.nth(k)
            if b.is_visible() and "safaf001k06" not in (b.evaluate("e => (e.closest('[id]')||{}).id || ''") or ""):
                b.click(timeout=5000)
                page.wait_for_timeout(2500)
                return True
    except Exception:
        pass
    return False


def shown_count(page):
    """목록 위의 '총건수 : 3' 에서 3. 못 읽으면 None"""
    try:
        return page.evaluate(r"""() => {
            const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
            const leaf = [...document.querySelectorAll('div, span')].filter(e => vis(e) && !e.querySelector('div, span') && !e.closest('[id*="safaf001k06"]'));
            for (const e of leaf) {
                const m = (e.innerText || '').trim().match(/^총\s*건수\s*:?\s*([\d,]*)\s*건?$/);
                if (!m) continue;
                if (m[1]) return parseInt(m[1].replace(/,/g, ''));
                const a = e.getBoundingClientRect();
                const n = leaf.filter(x => /^[\d,]+$/.test((x.innerText || '').trim())).map(x => [x.getBoundingClientRect(), x])
                    .filter(([r]) => Math.abs((r.top + r.bottom - a.top - a.bottom) / 2) < 12 && r.left >= a.left && r.left < a.right + 120)
                    .sort((p, q) => p[0].left - q[0].left);
                if (n.length) return parseInt(n[0][1].innerText.replace(/,/g, ''));
            }
            return null;
        }""")
    except Exception:
        return None


def click_print_popup(page, wait_ms=15000):
    """'운송장출력(팝업)' 창 오른쪽 위의 빨간 [인쇄] 를 누릅니다 (목록 화면의 초록 [인쇄] 와 구분)."""
    js = """() => {
        const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
        const titles = [...document.querySelectorAll('div, span')].filter(e => vis(e) && /^운송장출력/.test((e.innerText || '').trim())
                        && (e.innerText || '').trim().length < 20);
        if (!titles.length) return null;
        const t = titles[titles.length - 1].getBoundingClientRect();
        const btns = [...document.querySelectorAll('div, span')].filter(e => vis(e) && (e.innerText || '').trim() === '인쇄'
                        && !e.querySelector('div, span'))
            .map(e => e.getBoundingClientRect())
            .filter(r => r.top > t.top && r.top < t.bottom + 140 && r.left > t.left);
        if (!btns.length) return null;
        const r = btns[0];
        return [r.left + r.width / 2, r.top + r.height / 2];
    }"""
    end = time.time() + wait_ms / 1000
    while time.time() < end:
        try:
            xy = page.evaluate(js)
        except Exception:
            xy = None
        if xy:
            page.wait_for_timeout(800)  # 창이 다 그려질 때까지
            page.mouse.click(xy[0], xy[1])
            page.wait_for_timeout(1500)
            return True
        page.wait_for_timeout(500)
    return False


def select_all_and_print(page, notify, confirm=True, receipt="", auto_print=False, only=0):
    """등록된 목록을 [조회] 로 새로 불러 모두 선택하고 [라벨인쇄] 를 누릅니다.
    only: 이만큼보다 많이 보이면 다른 사람이 등록한 것이 섞인 것이라 누르지 않음 (개인 택배)"""
    close_form(page)
    refresh_list(page, receipt, sure=bool(only))  # 새로 불러오면 체크가 모두 꺼진 상태 → 한 번 눌러 전체 선택
    n = shown_count(page) if only else None
    if n and n > only:
        notify(f"⚠️ 개인 택배 {only}건은 등록했어요. 그런데 '{receipt}' 목록에 {n}건이 있어서 [라벨인쇄] 는 누르지 않았어요. 크롬에서 방금 등록한 것만 골라 [라벨인쇄] 를 눌러 주세요.")
        return
    try:
        el(page, MAIN_ALL).click(timeout=8000)
    except Exception:
        notify("ℹ️ 목록 '전체 선택' 칸을 찾지 못했어요. 크롬에서 직접 선택해 주세요.")
    if confirm:
        notify("🖨 모두 등록했어요. 크롬에서 목록이 모두 선택됐는지 확인하고 [라벨인쇄] 를 눌러 주세요.")
        return
    for w in PRINT_WORDS:
        b = page.get_by_text(w, exact=True)
        if b.count():
            b.first.click()  # 라벨인쇄 → '운송장출력(팝업)' 창
            if auto_print:
                if click_print_popup(page):
                    notify(PRINTED + f" ([{w}] → 운송장출력 창의 [인쇄] 까지 눌렀어요)")
                else:
                    notify(f"🖨 [{w}] 를 눌렀는데 운송장출력 창의 [인쇄] 를 찾지 못했어요. 직접 눌러 주세요.")
            else:
                notify(f"🖨 [{w}] 버튼을 눌렀어요. 운송장출력 창에서 [인쇄] 를 눌러 주세요.")
            return
    notify("🖨 인쇄 버튼을 찾지 못했어요. 크롬에서 [라벨 인쇄] 를 직접 눌러 주세요.")


def save_downloads(page, notify):
    """[라벨인쇄] 때 내려받는 라벨 파일을 프로그램 폴더의 '라벨파일' 에 저장합니다 (크롬을 닫아도 남도록)."""
    if getattr(page, "_claude_dl", False):
        return
    page._claude_dl = True
    from pathlib import Path
    folder = Path(__file__).resolve().parent / "라벨파일"

    def on_dl(d):
        try:
            folder.mkdir(exist_ok=True)
            name = time.strftime("%Y%m%d_%H%M%S_") + (d.suggested_filename or "label")
            d.save_as(str(folder / name))
            notify(f"📄 라벨 파일을 저장했어요: 라벨파일\\{name}")
        except Exception:
            pass
    page.on("download", on_dl)


def rejected(msgs):
    """[등록] 뒤 알림창 글이 '거절'이면 그 글을 돌려줍니다 (등록됐다는 글이 함께 있으면 거절 아님)."""
    if any(re.search(r"(등록|접수|저장|처리).{0,6}(되었|됐|완료|하였|했)", m) and not re.search(r"않|못|실패", m) for m in msgs):
        return ""
    for m in msgs:
        if re.search(r"필수|없습니다|않습니다|않았|못했|실패|오류|에러|초과|잘못|입력\s*(해|하)|선택\s*(해|하)|확인\s*(해|하세|하시기|바랍)", m):
            return m
    return ""


def register_all(page, orders, sender, notify, confirm=True):
    """주문들을 한 건씩 입력·등록한 뒤, 마지막에 한 번에 라벨 인쇄로 넘어갑니다.
    결과: 주문마다 '' (등록) 또는 None (못 함)"""
    save_downloads(page, notify)
    results = _register_each(page, orders, notify, confirm, (sender or {}).get("weight_kg", ""),
                             (sender or {}).get("receipt", ""), (sender or {}).get("tell"))
    failed = [o["name"] for o, r in zip(orders, results) if r is None]
    if failed:
        notify(f"⚠️ {len(orders)}건 중 {len(failed)}건({', '.join(failed[:5])})이 등록되지 않아 [라벨인쇄] 는 하지 않았어요. "
               "고친 뒤 다시 [우체국 등록 시작] 을 누르면, 이미 등록된 건과 함께 인쇄돼요.")
    elif any(r is not None for r in results):
        try:
            select_all_and_print(page, notify, confirm, (sender or {}).get("receipt", ""),
                                 bool((sender or {}).get("auto_print")),
                                 len(orders) if any(o.get("personal") for o in orders) else 0)
        except Exception as e:  # 등록은 끝났으므로 '완료'로 두어야 함 (대기로 돌리면 두 번 접수됨)
            log_step(f"❌ 라벨인쇄 문제: {str(e)[:300]}")
            notify("⚠️ 등록은 모두 됐는데 [라벨인쇄] 를 누르지 못했어요. 우체국 화면에서 직접 [라벨인쇄] 를 눌러 주세요.")
    return results


def _register_each(page, orders, notify, confirm, default_kg="", receipt="", tell=None):
    tell = tell or (lambda what, o: None)  # 한 건씩 바로 저장하라고 app.py 에 알림
    log = []
    watch_dialogs(page, log)
    results = []
    for i, o in enumerate(orders, 1):
        tag = f"[{i}/{len(orders)}] {o['name']}"
        try:
            log.clear()
            clicked = False
            try:
                fill_one(page, o, default_kg, receipt)
            except Exception as e:  # 사이트가 느려 못 넣은 것이면 창을 닫고 한 번만 다시 (아직 [등록] 전이라 두 번 접수되지 않음)
                if "Timeout" not in str(e) or page.is_closed():
                    raise
                log_step(f"느려서 다시 해 봄: {str(e)[:200]}")
                clear_popups(page)
                close_form(page)
                clear_popups(page)
                log.clear()
                fill_one(page, o, default_kg, receipt)
            log.clear()  # 여기부터는 [등록] 에 대한 알림만
            tell("clicking", o)  # 여기서 꺼지면 등록됐는지 알 수 없음 → 다시 켤 때 확인하라고 표시
            if confirm:
                notify(f"✍️ {tag} 입력했어요. 크롬 화면을 확인하고 [등록] 을 눌러 주세요. (15분 기다려요)")
                ok = wait_user_register(page)
                while ok and rejected(log):  # 우체국이 거절함 → 고쳐서 다시 누를 때까지
                    notify(f"⚠️ {tag} 우체국이 등록을 받지 않았어요: {rejected(log)} — 고친 뒤 [등록] 을 다시 눌러 주세요.")
                    log.clear()
                    ok = wait_user_register(page)
                if not ok:
                    tell("refused", o)  # 아무도 [등록] 을 누르지 않음
                    notify(f"⏸ {tag} 등록을 기다리다 멈췄어요. 남은 주문은 다시 대기로 돌려요.")
                    results += [None] * (len(orders) - len(results))
                    break
            else:
                clicked = True
                reg_button(page).click()
                page.wait_for_timeout(2500)
                if rejected(log):
                    tell("refused", o)
                    raise RuntimeError(f"우체국이 등록을 받지 않았어요: {rejected(log)}")
            if log:
                log_step("등록 알림: " + " | ".join(log))
            msg = (" / 알림: " + " | ".join(log)) if log else ""
            notify(f"✅ {tag} 등록{msg}")
            results.append("")
            tell("registered", o)
        except Exception as e:
            log_step(f"❌ 멈춤: {str(e)[:300]}")
            try:
                dump_form(page, f"{o.get('name', '')} (문제: {e})")
            except Exception:
                pass
            notify(f"❌ {tag} 입력 중 문제: {e}")
            results.append(None)
            if page.is_closed():  # 크롬이 닫힘 → 남은 주문은 대기로 (다음에 누르면 새 창으로 이어서)
                left = len(orders) - len(results)
                notify("⏸ 크롬 창이 닫혀서 멈췄어요."
                       + (f" {o['name']} 은(는) 우체국 목록에 이미 있는지 먼저 봐 주세요." if clicked or confirm else "")
                       + (f" 남은 {left}건도 대기로 두었어요." if left else ""))
                results += [None] * left
                break
            # 반쯤 입력된 창을 닫고 다음 주문은 새 창에서 (남은 내용이 섞이지 않게)
            try:
                clear_popups(page)
                close_form(page)
                clear_popups(page)
            except Exception as e2:  # 크롬이 꼬임 → 이미 등록된 결과를 잃지 않게 여기서 마침
                notify(f"⏸ 우체국 화면이 멈춰서 남은 {len(orders) - len(results)}건은 대기로 두었어요: {str(e2)[:80]}")
                results += [None] * (len(orders) - len(results))
                break
    return results
