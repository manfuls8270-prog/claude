"""두 주소가 '같은 곳' 인지 엄격하게 견줍니다. 비슷한 것은 같은 것이 아닙니다 (다른 곳으로 배송되지 않게).

같은 곳 = 시·도, 시·군·구, 읍·면, 도로(또는 동·리) 이름, 번호가 모두 같음.
표기만 다른 것(부산시=부산광역시, 행복7동=행복동, 3.1만세로=3·1만세로, 새 행정구역 이름)은 같게 봅니다.
"""
import json
import os
import re
from pathlib import Path

CONFIRMED = Path(__file__).resolve().parent / "확인한주소.json"  # 사장님이 직접 고른 주소를 기억 (이 컴퓨터에만)
NUM = re.compile(r"(산)?(\d+)(?:-(\d+))?(?:번지)?")
TOWN = re.compile(r"[가-힣]{1,8}(?:시|군|구)")


def _word(w):
    """한 낱말의 표기를 하나로"""
    from address_fix import SIDO
    for short, full in SIDO.items():
        if w in (short, full, short + "시", short + "도", short + "특별시", short + "광역시") or (w, short) in (
                ("강원도", "강원"), ("전라북도", "전북"), ("제주도", "제주")):
            return short
    w = re.sub(r"^([가-힣]+?)제?\d+동$", r"\1동", w)  # 행복7동 → 행복동
    return re.sub(r"[.·]", "", w)


def words(text):
    t = re.sub(r"[()\[\],]", " ", text or "")
    t = re.sub(r"(?<!\S)산\s+(?=\d)", "산", t)
    out = []
    for w in t.split():
        m = re.match(r"^(\S*?(?:로|길))(\d+(?:-\d+)?)$", w)  # '중앙대로56-7'
        out += [_word(m.group(1)), m.group(2)] if m and len(m.group(1)) > 1 else [_word(w)]
    return out


def _num(w):
    m = NUM.fullmatch(w or "")
    return (bool(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


def _forms(name):
    from address_fix import road_variants
    short = re.sub(r"^\d+", "", name)
    return {name} | {_word(v) for v in road_variants(name) if v != short}


def _parse(addr):
    """기본 주소 → (앞 지역 낱말들, 도로/동 이름, 번호). 번호가 없으면 None"""
    ws = words(addr)
    if len(ws) < 2 or _num(ws[-1]) is None or not re.search(r"(로|길|동|리|가)$", ws[-2]):
        return None
    return ws[:-2], ws[-2], _num(ws[-1])


def _areas(area):
    """지역 이름의 새 이름·옛 이름 조합들"""
    from address_fix import OLD_NAMES
    from itertools import product
    opts = []
    for w in area:
        alt = [w] + [_word(x) if x else "" for k, v in OLD_NAMES.items() if _word(k) == w for x in v]
        opts.append(list(dict.fromkeys(alt)))
    return [[x for x in p if x] for p in list(product(*opts))[:40]]


def same_place(base, text):
    """text 안에 base 와 똑같은 곳이 적혀 있으면 True"""
    p = _parse(base)
    if not p:
        return False
    area, street, num = p
    ws = words(text)
    forms = _forms(street)
    if not any(forms & _forms(ws[i]) and _num(ws[i + 1]) == num for i in range(len(ws) - 1)):
        return False
    if re.search(r"(로|길)$", street):  # 도로명+번호는 시·군·구 안에서 하나뿐이라 동·리 이름은 견주지 않음
        area = [w for w in area if not re.search(r"(동|리|가)$", w)]
    # 새 행정구역(만세구 등)은 한쪽에만 적혀 있을 수 있어 옛 이름으로도 견줌
    return any(all(w in ws for w in a) for a in _areas(area))


def has_town(base):
    """시·군·구가 적혀 있는지 (없으면 다른 도시와 헷갈릴 수 있음)"""
    p = _parse(base)
    return bool(p) and any((TOWN.fullmatch(w) and w != "대구") or w == "세종" for w in p[0])


def _key(addr):
    return re.sub(r"[\s,.()·]", "", addr or "")


def remembered(addr):
    """전에 사장님이 직접 고른 주소: [주소, 우편번호] 또는 None"""
    try:
        return json.loads(CONFIRMED.read_text(encoding="utf-8")).get(_key(addr))
    except Exception:
        return None


def remember(sent, address, zipc=""):
    """보낸 글(sent)이 그대로 다시 오면 사장님이 고른 address 를 쓰도록 기억"""
    if not _key(sent) or not address:
        return
    try:
        data = json.loads(CONFIRMED.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data[_key(sent)] = [address, zipc or ""]
    tmp = CONFIRMED.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, CONFIRMED)
