"""텔레그램으로 받은 글에서 주문 정보(이름, 전화, 주소, 상품, 수량)를 찾아냅니다.

AI를 쓰지 않고 정해진 규칙으로만 찾기 때문에 비용이 들지 않습니다.
"""
import re

import spacing

PHONE = re.compile(r"(?:\+?82[\s.\-]*\(?0?\)?|(?<![\d]))(0?1[016789]|0\d{1,2})[\s.\-)]*(\d{3,4})[\s.\-]*(\d{4})(?!\d)")
# 가게·건물 이름 끝말 (주소 뒤의 '아시아마트', '행복상회' 같은 것은 상세주소)
PLACE = ("아파트|빌라|맨션|오피스텔|빌딩|타워|하이츠|캐슬|타운|주택|상가|프라자|플라자|센터|마을|아이파크|자이|푸르지오|"
         "힐스테이트|래미안|더샵|e편한세상|롯데캐슬|스위첸|팰리스|마트|슈퍼|상회|상사|식당|농장|농원|약국|병원|의원|한의원|"
         "학교|교회|회사|공장|사무실|매장|본점|지점|편의점|카페|은행|부동산|미용실|호텔|펜션|원룸|경비실|관리실|기숙사|"
         r"상점|식품|세대|주인|안채|별채|옥탑|반지하|지하|현관|문앞|가든|시장|공판장|청과|유통|물류|창고|하우스|기업|산업|㈜|\(주\)")
# 흔한 성씨 (이름 고를 때 우선)
SURNAME = set("김이박최정강조윤장임한오서신권황안송류유홍전고문양손배백허남심노하곽성차주우구민나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉사부가복태목형피두감음빈동온호범좌")
ZIP = re.compile(r"\(?\b(\d{5})\b\)?")
QTY = re.compile(r"(\d+)\s*(박스|상자|box|BOX|개|건|봉|팩)")
REGION = re.compile(
    r"(서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|충청|전북|전남|전라|"
    r"경북|경남|경상|제주)\S*"
)
# 도/광역시 없이 '화성시 향남읍 …', '포항시 북구 …' 처럼 시·군부터 쓴 주소
CITY = re.compile(r"(?:(?<=\s)|^)[가-힣]{1,4}(?:시|군)\s+[가-힣0-9.]+(?:구|읍|면|동|가|로|길)(?:\d[\d-]*)?(?=\s|$)")
# 시·도·시군 이름이 전혀 없어도 '완산6길29', '중앙로 10', '평리 32-1' 처럼 도로명/지번이 보이면 주소로 봄
ROADONLY = re.compile(r"(?:(?<=\s)|^)(?:[가-힣]{1,5}(?:구|읍|면|동)\s+)?[가-힣0-9.·]{1,12}(?:로|길)\s*\d+(?:-\d+)?(?=\s|$|,)"
                      r"|(?:(?<=\s)|^)(?:[가-힣]{1,5}(?:읍|면)\s+)?[가-힣]{1,5}(?:동|리)\s+(?:산\s?)?\d+(?:-\d+)?(?=\s|$|,)")
LABELS = {
    "name": ["받는분", "받는사람", "받는 분", "받는 사람", "수취인", "이름", "성함", "고객"],
    "phone": ["전화번호", "전화", "연락처", "휴대폰", "핸드폰", "번호"],
    "address": ["주소", "배송지", "받는곳", "받는 곳"],
    "item": ["상품명", "상품", "품목", "물품", "내용물"],
    "qty": ["수량", "박스수", "개수"],
    "memo": ["메모", "요청사항", "배송메모", "배송메세지", "배송메시지", "요청"],
}
ALL_LABELS = "|".join(sorted({re.escape(w) for ws in LABELS.values() for w in ws if len(w) >= 2 and w not in ("고객", "번호", "상품", "요청")}, key=len, reverse=True))
LABELED_LINE = re.compile(r"\s*(?:[^:：]{1,10}\s*[:：]|(?:" + ALL_LABELS + r")\s+\S)")
LAT = "A-Za-zÀ-ỹĐđ"  # 영어·베트남어 글자 (Nguyễn, Phạm …)
NAME = re.compile(r"^[가-힣]{2,5}$|^[" + LAT + r"][" + LAT + r" ]{1,30}$")


def fmt_phone(m):
    a = m.group(1)
    if not a.startswith("0"):  # '10-1234-5678', '+82 10…' → 010
        a = "0" + a
    return f"{a}-{m.group(2)}-{m.group(3)}"


def find_phone(text):
    """휴대폰(010 등)을 먼저, 없으면 일반 전화번호를 찾습니다."""
    best = None
    for m in PHONE.finditer(text):
        a = m.group(1).lstrip("0")
        if re.fullmatch(r"1[016789]", a) and len(m.group(2)) in (3, 4):
            return m
        if m.group(1).startswith("0") and best is None:
            best = m
    return best


# 텔레그램 PC 에서 여러 메시지를 복사하면 붙는 머리줄. 예) "홍길동, [14.12.26 10:01]" / "[오전 10:01] 홍길동:"
TG_HEADER = re.compile(
    r"^\s*(?:.{1,40},\s*\[[^\]]*\d{1,2}:\d{2}[^\]]*\]\s*|\[[^\]]*\d{1,2}:\d{2}[^\]]*\]\s*[^:]{0,40}:?\s*)$"
)


def split_orders(text):
    """텔레그램 머리줄, 빈 줄, --- 로 구분된 여러 주문을 나눕니다."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [("\n\n" if TG_HEADER.match(l) else l) for l in text.split("\n")]
    text = "\n".join(lines)
    parts = re.split(r"\n\s*(?:-{3,}|={3,})?\s*\n", text.strip())
    return [p.strip() for p in parts if p.strip()]


# 줄 앞의 번호·기호 ([1], 1., -, ·, •, ▶, 이모지 등)
LEAD = re.compile(r"^\s*(?:\[\d+\]|\(\d+\)|\d+[.)]|[-*·•▶▷►✔✅📦⚠️❗❓]+)\s*")


def strip_lead(line):
    prev = None
    while prev != line:
        prev, line = line, LEAD.sub("", line, count=1)
    return line


def parse_labeled(text):
    """'이름: 홍길동' 처럼 제목이 붙은 형식을 읽습니다."""
    out = {}
    for line in text.splitlines():
        line = strip_lead(line)
        m = re.match(r"\s*([^:：]{1,10})\s*[:：]\s*(.+)", line)
        if not m:  # '받는분 홍길동', '연락처 010-…' 처럼 콜론 없이 제목을 쓴 줄
            m = re.match(r"\s*(" + ALL_LABELS + r")\s+(.+)", line)
        if not m:
            continue
        key, val = m.group(1).strip(), m.group(2).strip()
        for field, words in LABELS.items():
            if key.replace(" ", "") in [w.replace(" ", "") for w in words]:
                out[field] = val
    return out


def parse_one(text, products=()):
    order = {"name": "", "phone": "", "address": "", "zip": "", "item": "", "qty": "1", "weight": "", "memo": ""}
    lab = parse_labeled(text)
    order.update({k: v for k, v in lab.items() if v})

    rest = text
    if lab:  # 제목이 붙은 줄은 지우고 남은 글만 더 살펴봅니다
        rest = "\n".join(l for l in text.splitlines() if not LABELED_LINE.match(strip_lead(l)))

    # 전화번호
    if order["phone"]:
        m = find_phone(order["phone"])
        if m:
            order["phone"] = fmt_phone(m)
    else:
        m = find_phone(rest)
        if m:
            order["phone"] = fmt_phone(m)
            rest = rest.replace(m.group(0), " ")

    # 수량
    q = QTY.search(order["qty"]) if lab.get("qty") else None
    if q:
        order["qty"] = q.group(1)
    elif lab.get("qty") and re.search(r"\d+", order["qty"]):
        order["qty"] = re.search(r"\d+", order["qty"]).group(0)
    else:
        m = QTY.search(rest)
        if m:
            order["qty"] = m.group(1)
            rest = rest.replace(m.group(0), " ")

    # 상품 (설정에 적어 둔 상품 이름을 먼저 찾습니다. 긴 이름부터)
    if not order["item"]:
        for p in sorted(products, key=len, reverse=True):
            if p and p in rest:
                # '로얄토마토' 처럼 더 긴 낱말 안에 들어 있으면 그 낱말 전체를 상품명으로
                m = re.search(r"[가-힣A-Za-z]*" + re.escape(p) + r"[가-힣A-Za-z]*", rest)
                word = m.group(0) if m else p
                order["item"] = word
                rest = rest.replace(word, " ", 1)
                break

    # 주소
    if not order["address"]:
        lines = [l.strip() for l in rest.splitlines() if l.strip()]
        for i, line in enumerate(lines):
            m = REGION.search(line) or CITY.search(line) or ROADONLY.search(line)
            if m:
                addr = line[m.start():].strip()
                # 다음 줄이 상세주소(동/호/층)처럼 보이면 붙입니다
                if i + 1 < len(lines) and re.search(r"\d+\s*(동|호|층)|" + PLACE, lines[i + 1]) \
                        and not NAME.match(lines[i + 1]):
                    addr += " " + lines[i + 1]
                    lines[i + 1] = ""
                order["address"] = addr
                before = line[:m.start()].strip()
                lines[i] = before
                break
        rest = "\n".join(lines)

    # '토마토 2박스' 처럼 상품 칸에 수량이 같이 있으면 나눔
    m = re.search(r"\s*(\d+)\s*(박스|상자|개|BOX|box|Box)\s*$", order["item"] or "")
    if m:
        order["item"] = order["item"][:m.start()].strip()
        if order["qty"] in ("", "1"):
            order["qty"] = m.group(1)
    # 주소 끝에 붙은 다른 내용(상품 코드·무게·상품 이름 등)은 떼어 메모로:
    # 마지막 '주소다운 낱말'(건물번호, 102동, 501호, 2층, OO맨션 …) 뒤는 주소가 아님
    ws = order["address"].split()
    addr_like = re.compile(r"^(\(.*\)|.*\d+(-\d+)?(동|호|층|호실|번지|관|가|단지|블록|차)?,?|.*(" + PLACE + r")\S*|"
                           r".*(시|군|구|읍|면|동|리|로|길|대로|도))$")
    code = re.compile(r"^([A-Za-z]{1,3}\d{1,4}|\d+(\.\d+)?(kg|KG|Kg|키로|킬로|박스|상자|개|BOX|box))$")
    # 건물번호/번지(처음 나오는 숫자 낱말) 뒤에서는 숫자가 든 낱말·건물 이름·괄호만 주소로 봄
    #  ('홍길동' 처럼 '동'으로 끝나는 이름이 주소에 붙지 않도록)
    after = re.compile(r"^(\(.*\)?|.*\)|.*\d.*|.*(" + PLACE + r")\S*)$")
    num_i = next((k for k, w in enumerate(ws) if re.search(r"\d", w) and not code.match(w)), None)
    last = -1
    for k, w in enumerate(ws):
        if code.match(w):
            break
        road_next = re.search(r"(로|길)$", w) and k + 1 < len(ws) and re.match(r"\d", ws[k + 1])  # 지번 뒤 '가나길12'
        road_next = road_next or (k + 1 < len(ws) and re.fullmatch(PLACE, ws[k + 1]))  # '행복 빌딩' 처럼 띄어 쓴 건물 이름
        if (after if num_i is not None and k > num_i else addr_like).match(w) or road_next:
            last = k
        elif num_i is not None and k > num_i:
            break
    # '금촌 동 48호' 처럼 띄어 쓴 상세주소: 3낱말 안에 '48호·102동·3층' 이 오면 그 사이 낱말도 주소로
    if num_i is not None and last >= num_i:
        for k in range(last + 1, min(last + 4, len(ws))):
            if code.match(ws[k]):
                break
            if re.fullmatch(r"\(?(제)?\d+(-\d+)?(동|호|층|호실)\)?,?", ws[k]):
                last = k
    if 0 <= last < len(ws) - 1:
        order["address"] = " ".join(ws[:last + 1])
        rest = rest + " " + " ".join(ws[last + 1:])
    # 우편번호
    m = ZIP.search(order["address"])
    if m:
        order["zip"] = m.group(1)
        order["address"] = (order["address"][:m.start()] + order["address"][m.end():]).strip(" ,")

    # 이름: 남은 글에서 2~5글자 한글 단어
    if not order["name"]:
        skip = {"고객", "주문", "배송", "택배", "주소", "연락처", "전화", "받는분", "보내는분", "메모", "부탁", "감사", "문의"}
        cands = []
        toks = re.split(r"[\s,/]+", rest)
        for k, raw in enumerate(toks):
            tok = re.sub(r"(고객님|님|씨|앞)$", "", raw.strip("()[]<>"))
            if not NAME.match(tok) or tok in skip or re.search(PLACE, tok):
                continue
            score = 0
            if re.fullmatch(r"[가-힣]{2,4}", tok):
                score += 2
                if tok[0] in SURNAME:
                    score += 2
                if len(tok) == 3:
                    score += 1
            cands.append((-score, k, tok, raw))
        if cands:
            cands.sort()
            _, k, tok, raw = cands[0]
            # 영어·베트남 이름은 'Le Thi Bich Ngoc' 처럼 앞뒤로 이어진 낱말까지 (모두 5낱말까지)
            if re.fullmatch(r"[" + LAT + r"]+", tok):
                latin = lambda t: re.fullmatch(r"[" + LAT + r"]+", t.strip("()[]<>")) and not re.fullmatch(r"(?i)kg|box|ok|[A-Z]", t.strip("()[]<>"))
                i0 = i1 = k
                while i0 > 0 and latin(toks[i0 - 1]) and i1 - i0 < 4:
                    i0 -= 1
                while i1 + 1 < len(toks) and latin(toks[i1 + 1]) and i1 - i0 < 4:
                    i1 += 1
                tok = " ".join(t.strip("()[]<>") for t in toks[i0:i1 + 1])
                for t in toks[i0:i1 + 1]:
                    if t is not raw:
                        rest = rest.replace(t, " ", 1)
            order["name"] = tok
            rest = rest.replace(raw, " ", 1)

    # 중량 ('10kg', '5 키로') → 중량 칸
    m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:kg|KG|Kg|키로|킬로)(?![A-Za-z가-힣])", rest)
    if m:
        order["weight"] = m.group(1)
        rest = rest[:m.start()] + " " + rest[m.end():]
    # 남은 글은 메모로
    if not order["memo"]:
        left = re.sub(r"(?<!\S)[()\[\]<>]+(?!\S)", " ", rest)  # 혼자 남은 괄호는 지움
        left = re.sub(r"\s+", " ", left).strip(" ,-/")
        if left and len(left) <= 60:
            order["memo"] = left

    order["address"] = space_address(re.sub(r"\s+", " ", order["address"]).strip())
    fill_name(order)
    return order


NO_NAME = "."  # 받는 분 이름이 없는 주문은 점을 찍어 등록 (사장님 지시)


def fill_name(order):
    """주소와 전화번호는 있는데 이름만 없으면 '.' 을 이름으로"""
    if not (order.get("name") or "").strip() and order.get("address") and order.get("phone"):
        order["name"] = NO_NAME


PROV = r"(?:전남광주|서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)(?:통합특별시|특별시|광역시|특별자치시|특별자치도|도)?"

def space_address(addr):
    """붙여 쓴 주소를 띄어 씁니다 (spacing.py)."""
    return spacing.space(addr)


def missing(order):
    need = {"name": "받는 분", "phone": "전화번호", "address": "주소"}
    out = [label for k, label in need.items() if not order.get(k)]
    if order.get("address") and order.get("addr_ok") is False:
        out.append("주소 확인")
    if order.get("mixed"):
        out.append("여러 주문이 섞임")
    if order.get("maybe"):
        out.append("이미 등록됐는지 우체국 목록 확인")
    return out


def clean(text):
    """텔레그램·카톡에서 복사할 때 섞여 들어오는 특수 공백과 보이지 않는 글자를 정리합니다."""
    text = re.sub(r"[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]", " ", text)
    return re.sub(r"[\u200b-\u200d\u2060\ufeff]", "", text)


CODE_LINE = re.compile(r"^\s*[A-Za-z]{1,2}\d{1,4}\s*(?:/\s*\d*)?\s*$")  # 'K5/', 'K4/0084' 만 적힌 줄 = 주문의 머리


def _kind(line):
    """줄의 종류: 주소 a, 전화 p, 둘 다 ap, 그 밖 ''"""
    a = bool(REGION.search(line) or CITY.search(line) or ROADONLY.search(line))
    return ("a" if a else "") + ("p" if find_phone(line) else "")


def _is_name(line):
    return bool(NAME.match(line.strip())) and not re.search(PLACE + r"|토마토|\d", line) and not _kind(line)


def split_repeat(chunk):
    """빈 줄 없이 이어 붙인 여러 주문을 주소·전화가 되풀이되는 자리에서 나눕니다. (나눈 것들, 확실한지)
    모든 조각에 주소와 전화가 하나씩 있을 때만 나누고, 어디서 나눌지 모르면 그대로 두고 False."""
    lines = [l for l in chunk.splitlines() if l.strip()]
    tels = {re.sub(r"\D", "", find_phone(l).group(0)) for l in lines if find_phone(l)}
    n_addr = sum("a" in _kind(l) for l in lines)
    if len(tels) < 2 or n_addr < 2:
        return [chunk], True
    head = _kind(lines[0]) or ("n" if _is_name(lines[0]) else "")
    parts = [[]]
    for i, l in enumerate(lines):
        k = _kind(l) or ("n" if _is_name(l) else "")
        have = "".join(_kind(x) for x in parts[-1])
        if head and k == head and "a" in have and "p" in have:
            parts.append([])
        parts[-1].append(l)
    whole = lambda p: sum("a" in _kind(x) for x in p) == 1 and sum("p" in _kind(x) for x in p) == 1
    if len(parts) > 1 and all(whole(p) for p in parts):
        return ["\n".join(p) for p in parts], True
    return [chunk], False


def split_by_code(text):
    """'K5/' 처럼 주문 번호만 적힌 줄이 주문마다 맨 위에 있으면 그 줄부터 새 주문으로 나눕니다."""
    lines = text.splitlines()
    full = [l for l in lines if l.strip()]
    first = next((i for i, l in enumerate(full) if CODE_LINE.match(l)), None)
    if first is None:
        return [text]
    last = max(i for i, l in enumerate(full) if CODE_LINE.match(l))
    tail = "".join(_kind(l) for l in full[last:])
    if any(_kind(l) for l in full[:first]) and not ("a" in tail and "p" in tail):  # 번호를 주문 가운데·끝에 적은 글
        return [text]
    parts = [[]]
    for l in lines:
        if CODE_LINE.match(l) and find_phone("\n".join(parts[-1])):
            parts.append([])
        parts[-1].append(l)
    if len(parts) > 1 and not find_phone("\n".join(parts[-1])):
        parts[-2:] = [parts[-2] + parts[-1]]
    return ["\n".join(p) for p in parts]


def parse(text, products=(), default_item=""):
    text = clean(text)
    parts = split_by_code(text)
    if len(parts) > 1:
        return [o for p in parts for o in parse(p, products, default_item)]
    orders = []
    chunks = []
    for chunk in split_orders(text):
        # 빈 줄 뒤에 '20kg 5번~등' 처럼 이름·전화·주소 없이 덧붙인 줄은 바로 앞 주문에 붙임
        if chunks and not find_phone(chunk) and not (REGION.search(chunk) or CITY.search(chunk) or ROADONLY.search(chunk)):
            chunks[-1] += "\n" + chunk
        else:
            chunks.append(chunk)
    if len(chunks) > 1 and not find_phone(chunks[0]) and not (
            REGION.search(chunks[0]) or CITY.search(chunks[0]) or ROADONLY.search(chunks[0])):
        chunks[1] = chunks[0] + "\n" + chunks[1]  # 맨 앞에 덧붙인 줄은 다음 주문에
        chunks.pop(0)
    # 한 메시지 = 한 주문이 기본. 주소와 전화번호가 둘 이상씩 있을 때만 여러 주문으로 나눔
    #  (순서가 뒤섞이거나 빈 줄이 있어도 주소·이름·전화·무게·상품을 한 건으로 묶음)
    if len(chunks) > 1:
        n_addr = sum(1 for c in chunks if REGION.search(c) or CITY.search(c) or ROADONLY.search(c))
        n_phone = sum(1 for c in chunks if find_phone(c))  # 같은 주문을 두 번 적은 것(상자 2개)도 2건으로
        if n_addr < 2 or n_phone < 2:
            chunks = ["\n".join(chunks)]
    # 빈 줄 때문에 '주소만 있는 덩어리'와 '전화만 있는 덩어리'로 갈라진 한 주문은 다시 합침
    #  (예: 'K1/ ⏎⏎ 부산 사상구 삼락동 356-6 풍년식품 ⏎⏎ 01034429405 shin ⏎⏎ 10kg')
    has_addr = lambda c: bool(REGION.search(c) or CITY.search(c) or ROADONLY.search(c))
    merged = []
    for c in chunks:
        if merged:
            p = merged[-1]
            if (has_addr(p) and not find_phone(p) and find_phone(c) and not has_addr(c)) or \
               (find_phone(p) and not has_addr(p) and has_addr(c) and not find_phone(c)):
                merged[-1] = p + "\n" + c
                continue
        merged.append(c)
    chunks = [(c, sure) for m in merged for cs, sure in [split_repeat(m)] for c in cs]
    for chunk, sure in chunks:
        o = parse_one(chunk, products)
        if not sure:  # 여러 주문이 섞였는데 나누지 못함 → 빨간 줄로 두고 사람이 봄
            o["mixed"] = True
        if not o["item"]:
            o["item"] = default_item
        orders.append(o)
    return orders


def describe(o, n=None):
    head = f"[{n}] " if n else ""
    lines = [
        f"{head}받는 분: {o['name'] or '❓없음'}",
        f"전화: {o['phone'] or '❓없음'}",
        f"주소: {('(' + o['zip'] + ') ') if o['zip'] else ''}{o['address'] or '❓없음'}",
        f"상품: {o['item'] or '-'} × {o['qty']}",
    ]
    if o.get("weight"):
        lines.append(f"중량: {o['weight']}kg")
    if o["memo"]:
        lines.append(f"메모: {o['memo']}")
    return "\n".join(lines)
