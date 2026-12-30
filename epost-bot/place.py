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
    if w in ("제주시", "광주시"):  # 도 안의 '시' 이름이기도 함 (제주시≠서귀포시, 경기 광주시). 광주광역시는 words() 에서 구별
        return w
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
    for i, w in enumerate(out[:-1]):  # '광주시 북구' 는 광주광역시
        if w == "광주시" and out[i + 1] in ("동구", "서구", "남구", "북구", "광산구") and "경기" not in out[:i]:
            out[i] = "광주"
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


INCHEON = {"서구": ("서해구", "검단구"), "중구": ("영종구", "제물포구"), "동구": ("제물포구",)}  # 2026-07 인천 옛 구 → 새 구


# '가나길 행복타운 41 108동 603호' : 도로 이름과 건물번호 사이에 건물 이름을 적은 것. 뒤에 동·호·층이 이어질 때만 (아니면 41 이 호수일 수 있음)
MOVED = re.compile(r"^(?P<road>.*\S(?:로|길))\s+(?P<name>[가-힣A-Za-z]{2,}(?:\s[가-힣A-Za-z]{2,})?)\s*(?P<num>\d+(?:-\d+)?)[\s,]+(?P<rest>(?:\d+|[가-하A-Za-z])\s*동(?![가-힣])|\d+\s*[호층](?![가-힣]))(?P<more>.*)$")
KIND = re.compile(r"(?:아파트|타운|빌라|맨션|빌딩|빌리지|오피스텔|주택|상가|APT|apt)+$")


def moved(addr):
    """건물 이름이 번호 앞에 끼어 있으면 (기본 주소, 건물 이름, 상세주소), 아니면 None.
    '가나아파트 3 108동' 의 3 은 3차일 수도 있어, 우체국에 등록할 때 그 번호의 건물 이름이 맞는지 꼭 견줍니다 (same_building)"""
    m = MOVED.match(re.sub(r"\s+", " ", addr or "").strip())
    if not m or any(re.search(r"(?:[시군구읍면동리로길]|(?<!상)가)$", w) for w in m.group("name").split()):
        return None
    return f"{m.group('road')} {m.group('num')}", m.group("name"), f"{m.group('name')} {m.group('rest')}{m.group('more')}".strip()


def core(name):
    """'영남타운' → '영남' 처럼 아파트·타운 같은 말을 뺀 건물 이름 (너무 짧아지면 그대로)"""
    name = re.sub(r"\s", "", name or "")
    short = KIND.sub("", name)
    return short if len(short) >= 2 else name


def same_building(name, text):
    return core(name) in re.sub(r"\s", "", text or "")


def _areas(area):
    """지역 이름의 새 이름·옛 이름 조합들 (어느 쪽이 옛 이름이든). 하나라도 text 에 모두 있으면 같은 지역"""
    from address_fix import OLD_NAMES
    from itertools import product
    opts = []
    for i, w in enumerate(area):
        alt = [w] + [_word(x) if x else "" for k, v in OLD_NAMES.items() if _word(k) == w for x in v]
        if w in ("전남", "광주") and "경기" not in area:
            alt.append(_word("전남광주통합특별시"))
        if "인천" in area:
            alt += INCHEON.get(w, ())
        if re.fullmatch(r"[가-힣]{2,}[읍면]", w):  # 면이 읍으로 바뀐 곳 (이름과 시·군이 같으면 같은 곳)
            alt.append(w[:-1] + ("읍" if w[-1] == "면" else "면"))
        # '경남 밀양 …' 처럼 시·군·구 글자를 뺀 것
        if re.fullmatch(r"[가-힣]{2,4}", w) and not re.search(r"[시군구읍면]$", w) and (
                i > 0 and w not in ("제주", "광주") or w == "광주" and "경기" in area[:i] or w == "제주" and "제주" in area[:i]):
            alt += [w + x for x in "시군구"]
        opts.append(list(dict.fromkeys(alt)))
    return [[x for x in p if x] for p in list(product(*opts))[:120]]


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
        area = [w for w in area if not re.search(r"(동|리|가)$", w) or w in ("하동", "안동", "성동", "강동", "구리")]
    # 새 행정구역(만세구 등)은 한쪽에만 적혀 있을 수 있어 옛 이름으로도 견줌
    return any(all(w in ws for w in a) for a in _areas(area))


def has_town(base):
    """시·군·구가 적혀 있는지 (없으면 다른 도시와 헷갈릴 수 있음)"""
    p = _parse(base)
    return bool(p) and any((TOWN.fullmatch(w) and w != "대구" and not (w == "광주시" and "경기" not in p[0])) or w == "세종" for w in p[0])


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
