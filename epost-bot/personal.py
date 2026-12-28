"""개인 택배: 지안 택배가 아니라 회사에서 개인적으로 보내는 택배. 글에 '개인 택배' 라고 적으면 우체국에 다른 주문접수처로 등록합니다.

우체국과의 배송비 약속 때문에 5kg 은 2kg 으로 입력하고, 앱의 기록과 판매 물량에는 실제 무게(5kg)로 셉니다.
"""
import re

import direct
from daylist import K_CODE

NAME = "개인 택배"
KIND = r"(?:택배|발송|배송|주문)"
START = re.compile(r"^[^\w가-힣\n]*개인(?:\s*" + KIND + r"(?![가-힣A-Za-z0-9])|(?=[ \t]*(?:\n|$|[/:,])))[\s:/,.\-·)\]]*")
LINE = re.compile(r"^[^\w가-힣\n]*개인\s*" + KIND + r"[^\w가-힣\n]*$", re.M)
WAIT = 600  # 제목만 먼저 보낸 뒤 내용을 기다리는 시간(초)


def split(text):
    """보낸 글 → (다른 글, 개인 택배 주문 글). '개인 택배' 로 시작한 덩어리부터 끝까지가 개인 택배 (오프라인 판매가 나오면 거기까지).
    주문 가운데나 끝에 한 줄로 적은 것은 그 주문만"""
    rest, mine, on = [], [], False
    for block in re.split(r"\n[ \t]*\n", (text or "").strip()):
        if direct.START.match(block):
            on = False
        elif START.match(block):
            on, block = True, START.sub("", block, count=1)
            if not block and len(rest) and not mine and _one(rest):  # 한 주문을 다 적고 맨 끝에 '개인 택배'
                rest, mine = [], rest
        elif LINE.search(block):
            mine.append(LINE.sub("", block))
            continue
        (mine if on else rest).append(block)
    join = lambda bs: "\n\n".join(b.strip("\n") for b in bs if b.strip())
    return join(rest), join(mine)


def _one(blocks):
    text = "\n".join(blocks)
    return len(direct.PHONE.findall(text)) == 1 and not K_CODE.search(text) and not any(direct.START.match(b) for b in blocks)


def title_only(text):
    """'개인 택배' 만 적고 내용은 다음 글로 보내려는 것인지"""
    return bool(START.match(text)) and not START.sub("", text, count=1).strip()


def follows(text):
    """제목 다음에 따로 보낸 주문인지. K번호가 있으면 지안 택배"""
    return bool(direct.PHONE.search(text)) and not K_CODE.search(text) and not direct.START.match(text)


def parse(text, products, default_item):
    """글 → 주문들 (개인 택배에는 personal 표시)"""
    import order_parser
    rest, mine = split(text)
    out = order_parser.parse(rest, products, default_item) if rest else []
    return out + ([dict(o, personal=True) for o in order_parser.parse(mine, products, default_item)] if mine else [])


def _kg(text):
    try:
        return float(re.sub(r"(?i)\s*kg\s*$", "", str(text or "").strip()))
    except ValueError:
        return 0


def boxes(o):
    """개인 택배 '5kg 2박스' → 2 (한 박스가 송장 1장). 그 밖에는 1"""
    n = str(o.get("qty") or "1")
    return int(n) if o.get("personal") and _kg(o.get("weight")) == 5 and n.isdigit() and 1 < int(n) <= 50 else 1


def post_kg(o, kg):
    """우체국에 입력할 무게: 개인 택배 5kg 은 2kg"""
    return "2" if o.get("personal") and _kg(kg) == 5 else kg


def marked(product):
    """우체국 목록의 내용품이 앱에서 등록한 개인 택배인지 ('개인 5번 토마토')"""
    return any(re.match(r"\s*개인(?:\s|$)", p) for p in (product or "").split("//"))
