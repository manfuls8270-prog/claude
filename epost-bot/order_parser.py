"""텔레그램으로 받은 글에서 주문 정보(이름, 전화, 주소, 상품, 수량)를 찾아냅니다.

AI를 쓰지 않고 정해진 규칙으로만 찾기 때문에 비용이 들지 않습니다.
"""
import re

PHONE = re.compile(r"(0\d{1,2})[\s.\-)]*(\d{3,4})[\s.\-]*(\d{4})")
ZIP = re.compile(r"\(?\b(\d{5})\b\)?")
QTY = re.compile(r"(\d+)\s*(박스|상자|box|BOX|개|건|봉|팩)")
REGION = re.compile(
    r"(서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|충청|전북|전남|전라|"
    r"경북|경남|경상|제주)\S*"
)
# 도/광역시 없이 '화성시 향남읍 …', '포항시 북구 …' 처럼 시·군부터 쓴 주소
CITY = re.compile(r"(?:(?<=\s)|^)[가-힣]{1,4}(?:시|군)\s+[가-힣0-9.]+(?:구|읍|면|동|가|로|길)(?:\d[\d-]*)?(?=\s|$)")
LABELS = {
    "name": ["받는분", "받는사람", "받는 분", "받는 사람", "수취인", "이름", "성함", "고객"],
    "phone": ["전화번호", "전화", "연락처", "휴대폰", "핸드폰", "번호"],
    "address": ["주소", "배송지", "받는곳", "받는 곳"],
    "item": ["상품명", "상품", "품목", "물품", "내용물"],
    "qty": ["수량", "박스수", "개수"],
    "memo": ["메모", "요청사항", "배송메모", "배송메세지", "배송메시지", "요청"],
}
NAME = re.compile(r"^[가-힣]{2,5}$|^[A-Za-z][A-Za-z ]{1,30}$")


def fmt_phone(m):
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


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
        if not m:
            continue
        key, val = m.group(1).strip(), m.group(2).strip()
        for field, words in LABELS.items():
            if key.replace(" ", "") in [w.replace(" ", "") for w in words]:
                out[field] = val
    return out


def parse_one(text, products=()):
    order = {"name": "", "phone": "", "address": "", "zip": "", "item": "", "qty": "1", "memo": ""}
    lab = parse_labeled(text)
    order.update({k: v for k, v in lab.items() if v})

    rest = text
    if lab:  # 제목이 붙은 줄은 지우고 남은 글만 더 살펴봅니다
        rest = "\n".join(l for l in text.splitlines() if not re.match(r"\s*[^:：]{1,10}\s*[:：]", strip_lead(l)))

    # 전화번호
    if order["phone"]:
        m = PHONE.search(order["phone"])
        if m:
            order["phone"] = fmt_phone(m)
    else:
        m = PHONE.search(rest)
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
            m = REGION.search(line) or CITY.search(line)
            if m:
                addr = line[m.start():].strip()
                # 다음 줄이 상세주소(동/호/층)처럼 보이면 붙입니다
                if i + 1 < len(lines) and re.search(r"\d+\s*(동|호|층)|아파트|빌라|타워|상가", lines[i + 1]) \
                        and not NAME.match(lines[i + 1]):
                    addr += " " + lines[i + 1]
                    lines[i + 1] = ""
                order["address"] = addr
                before = line[:m.start()].strip()
                lines[i] = before
                break
        rest = "\n".join(lines)

    # 우편번호
    m = ZIP.search(order["address"])
    if m:
        order["zip"] = m.group(1)
        order["address"] = (order["address"][:m.start()] + order["address"][m.end():]).strip(" ,")

    # 이름: 남은 글에서 2~5글자 한글 단어
    if not order["name"]:
        for tok in re.split(r"[\s,/]+", rest):
            tok = tok.strip("()[]님")
            if NAME.match(tok) and tok not in ("고객", "주문", "배송", "택배"):
                order["name"] = tok
                rest = rest.replace(tok, " ", 1)
                break

    # 남은 글은 메모로
    if not order["memo"]:
        left = re.sub(r"\s+", " ", rest).strip(" ,-/")
        if left and len(left) <= 60:
            order["memo"] = left

    order["address"] = re.sub(r"\s+", " ", order["address"]).strip()
    return order


def missing(order):
    need = {"name": "받는 분", "phone": "전화번호", "address": "주소"}
    out = [label for k, label in need.items() if not order.get(k)]
    if order.get("address") and order.get("addr_ok") is False:
        out.append("주소 확인")
    return out


def clean(text):
    """텔레그램·카톡에서 복사할 때 섞여 들어오는 특수 공백과 보이지 않는 글자를 정리합니다."""
    text = re.sub(r"[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]", " ", text)
    return re.sub(r"[\u200b-\u200d\u2060\ufeff]", "", text)


def parse(text, products=(), default_item=""):
    text = clean(text)
    orders = []
    for chunk in split_orders(text):
        o = parse_one(chunk, products)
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
    if o["memo"]:
        lines.append(f"메모: {o['memo']}")
    return "\n".join(lines)
