"""우체국 계약소포(biz.epost.go.kr) '개별등록' 화면에서 누를 칸과 버튼입니다.

사장님 녹화(2026-12-14)를 바탕으로 만들었습니다.
화면 요소의 id 가운데 창 번호(예: winSHIP_1_1_0_953)는 열 때마다 바뀔 수 있어서,
id 의 '끝부분'으로 찾습니다.
"""
import re
import time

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
CONT_ALL = F + "grdMultiAddCont_head_gridrow_-1_cell_-1_0_controlcheckbox_chkimg"
REG_BTN = F + "btnMultiReg"                         # 등록 버튼
Z = "retrieveCustInfoZipcd_form_"                   # 우편번호검색 창
ZIP_QUERY = Z + "divSrch_ipbSrchAddr_input"
ZIP_DETAIL = Z + "divRslt_ipbDetailAddr_input"
ZIP_RESULT = Z + "divRslt_Static00"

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
    if visible(page, CUST_NAME, 1000):
        return
    el(page, TOP_MENU).get_by_text("계약소포").click()
    page.get_by_text("개별등록").first.click()
    el(page, CUST_NAME).wait_for(state="visible", timeout=WAIT)


def split_address(addr):
    """'경북 영천시 화북면 자천6길 14 101동' → ('경북 영천시 화북면 자천6길 14', '101동')"""
    addr = re.sub(r"\s+", " ", addr).strip()
    m = re.match(r"(.*?(?:로|길|대로)\s*\d+(?:-\d+)?)(?:\s*,?\s*(.*))?$", addr)
    if m:
        return m.group(1).strip(), (m.group(2) or "").strip()
    m = re.match(r"(.*?\d+(?:-\d+)?(?:번지)?)(?:\s*,?\s*(.*))?$", addr)  # 지번 주소
    if m:
        return m.group(1).strip(), (m.group(2) or "").strip()
    return addr, ""


def search_queries(base):
    """주소 검색에 넣어 볼 글자들 (정확한 것부터)."""
    words = base.split()
    qs = [base]
    road = [w for w in words if re.search(r"(로|길|대로)$", w) or re.search(r"(로|길)\d", w)]
    if road:  # '자천6길 14' 처럼 도로명+번호
        i = words.index(road[-1])
        qs.append(" ".join(words[i:]))
        qs.append("".join(words[i:]))  # 녹화 때처럼 붙여 쓴 형태 '자천6길14'
        try:  # '3.1만세로' → '3·1만세로', '삼일만세로' 같은 다른 표기
            from address_fix import road_variants
            short = re.sub(r"^[\d.·]+", "", road[-1])  # '만세로' 만으로는 다른 동네가 나올 수 있어 뺌
            for v in road_variants(road[-1]):
                if v != short:
                    qs.append(" ".join(words[:i] + [v] + words[i + 1:]))
                    qs.append(" ".join([v] + words[i + 1:]))
        except Exception:
            pass
    return list(dict.fromkeys(q for q in qs if q))


def addr_value(page):
    try:
        return el(page, CUST_ADDR).input_value(timeout=2000)
    except Exception:
        return ""


def key_word(base):
    """주소가 제대로 들어갔는지 확인할 때 쓰는 낱말 (예: '자천6길')."""
    words = base.split()
    road = [w for w in words if re.search(r"(로|길|대로)$", w) or re.search(r"(로|길)\d", w)]
    if road:
        return re.sub(r"\d+$", "", road[-1]) if re.search(r"(로|길)\d+$", road[-1]) else road[-1]
    dong = [w for w in words if re.search(r"(리|동|가)$", w)]
    return dong[-1] if dong else ""


def fill_address(page, address, alts=()):
    """주소를 넣습니다. 우체국 검색에서 안 나오면 카카오가 찾아 둔 다른 후보 주소(alts)로도 검색해 봅니다."""
    base, detail = split_address(address)
    bases = [base]
    for a in alts or ():
        b, _ = split_address(a)
        if b and b not in bases:
            bases.append(b)
    before = addr_value(page)
    base = fill_address_popup(page, bases, detail)
    after = addr_value(page)
    key = key_word(base)
    def has_key(text):
        if not key:
            return True
        t = re.sub(r"[\s.·]", "", text)
        try:
            from address_fix import road_variants
            keys = [key] + road_variants(key)
        except Exception:
            keys = [key]
        return any(re.sub(r"[.·]", "", k) in t for k in keys)
    if not after or (after == before and before) or not has_key(after):
        raise RuntimeError(f"주소가 제대로 들어가지 않았어요: {base}")


def fill_address_popup(page, bases, detail):
    """bases: 검색해 볼 기본 주소들(정확한 것부터). 찾은 기본 주소를 돌려줍니다."""
    if isinstance(bases, str):
        bases = [bases]
    el(page, CUST_ADDR).click()
    el(page, ZIP_BTN).get_by_text("우편번호검색").click()
    q = el(page, ZIP_QUERY)
    q.wait_for(state="visible", timeout=WAIT)
    found = None
    for base in bases:
        for query in search_queries(base):
            q.click()
            q.fill(query)
            q.press("Enter")
            try:
                el(page, ZIP_DETAIL).wait_for(state="visible", timeout=6000)
                found = base
                break
            except Exception:
                continue
        if found:
            break
    if not found:
        raise RuntimeError(f"주소를 찾지 못했어요: {bases[0]}")
    base = found
    try:
        el(page, ZIP_RESULT).click(timeout=3000)
    except Exception:
        pass
    d = el(page, ZIP_DETAIL)
    d.click()
    d.fill(detail or " ")
    d.press("Enter")
    page.wait_for_timeout(800)
    # 우편번호검색 창이 아직 떠 있으면 '확인/적용/선택' 버튼을 찾아 누릅니다
    if visible(page, ZIP_DETAIL):
        win = page.locator(f'[id*="retrieveCustInfoZipcd_form"]')
        for word in ("확인", "적용", "선택", "입력"):
            b = win.get_by_text(word, exact=True)
            if b.count():
                b.first.click()
                break
        page.wait_for_timeout(800)
    return base


def fill_one(page, o):
    """주문 1건을 개별등록 화면에 입력합니다 (등록 버튼 전까지)."""
    open_form(page)
    type_into(page, CUST_NAME, o["name"])
    alts = [c[0] for c in (o.get("addr_cands") or []) if c and c[0]]
    fill_address(page, o["address"], alts)
    type_into(page, CUST_PHONE, o["phone"])
    page.get_by_text("주문인 정보와 동일").first.click()
    page.wait_for_timeout(500)
    try:
        el(page, AMT_CHECK).click(timeout=5000)
    except Exception:
        pass
    item = o.get("item") or ""
    qty = str(o.get("qty") or "1")
    if qty not in ("", "1"):
        item = f"{item} {qty}박스".strip()
    type_into(page, PRODUCT, item)
    page.get_by_text("내용물추가").first.click()
    page.wait_for_timeout(500)
    try:
        el(page, CONT_ALL).click(timeout=5000)
    except Exception:
        pass


HOOK_JS = """(suffix) => {
  const b = document.querySelector('[id$="' + suffix + '"]');
  if (!b) return false;
  if (!b.__claudeHook) {
    b.__claudeHook = 1;
    b.addEventListener('mousedown', () => { window.__regClicks = (window.__regClicks || 0) + 1; }, true);
  }
  return true;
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
PRINT_WORDS = ("운송장출력", "송장출력", "라벨출력", "운송장 출력", "송장 출력", "라벨 출력", "출력")


def select_all_and_print(page, notify, confirm=True):
    """등록된 목록을 모두 선택하고 라벨 인쇄로 넘어갑니다."""
    try:
        el(page, MAIN_ALL).click(timeout=8000)
    except Exception:
        notify("ℹ️ 목록 '전체 선택' 칸을 찾지 못했어요. 크롬에서 직접 선택해 주세요.")
    if confirm:
        notify("🖨 모두 등록했어요. 크롬에서 목록을 확인하고 [라벨 인쇄] 를 눌러 주세요.")
        return
    for w in PRINT_WORDS:
        b = page.get_by_text(w, exact=True)
        if b.count():
            b.first.click()
            notify(f"🖨 [{w}] 버튼을 눌렀어요. 인쇄 창을 확인해 주세요.")
            return
    notify("🖨 인쇄 버튼을 찾지 못했어요. 크롬에서 [라벨 인쇄] 를 직접 눌러 주세요.")


def register_all(page, orders, sender, notify, confirm=True):
    """주문들을 한 건씩 입력·등록한 뒤, 마지막에 한 번에 라벨 인쇄로 넘어갑니다.
    결과: 주문마다 '' (등록) 또는 None (못 함)"""
    results = _register_each(page, orders, notify, confirm)
    if any(r is not None for r in results):
        select_all_and_print(page, notify, confirm)
    return results


def _register_each(page, orders, notify, confirm):
    log = []
    watch_dialogs(page, log)
    results = []
    for i, o in enumerate(orders, 1):
        tag = f"[{i}/{len(orders)}] {o['name']}"
        try:
            log.clear()
            fill_one(page, o)
            if confirm:
                notify(f"✍️ {tag} 입력했어요. 크롬 화면을 확인하고 [등록] 을 눌러 주세요. (15분 기다려요)")
                if not wait_user_register(page):
                    notify(f"⏸ {tag} 등록을 기다리다 멈췄어요. 남은 주문은 다시 대기로 돌려요.")
                    results += [None] * (len(orders) - len(results))
                    break
            else:
                el(page, REG_BTN).click()
                page.wait_for_timeout(2500)
            msg = (" / 알림: " + " | ".join(log)) if log else ""
            notify(f"✅ {tag} 등록{msg}")
            results.append("")
        except Exception as e:
            notify(f"❌ {tag} 입력 중 문제: {e}")
            results.append(None)
            try:
                page.keyboard.press("Escape")  # 열려 있는 검색 창 닫기
            except Exception:
                pass
    return results
