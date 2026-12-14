"""주소 확인·오타 교정 (카카오 지도 주소 검색, 무료).

주문 주소를 인터넷에서 확인해서
  - 맞는 주소면 우편번호를 채우고,
  - 오타가 있으면 가장 비슷한 실제 주소로 고치고,
  - 확실하지 않으면 '주소 확인 필요' 로 표시합니다.
config.ini 의 [address] kakao_rest_key 가 있어야 동작합니다(없으면 아무것도 안 함).
"""
import difflib
import json
import re
import urllib.parse
import urllib.request

API = "https://dapi.kakao.com/v2/local/search/"
SIDO = {"경북": "경상북도", "경남": "경상남도", "전북": "전북특별자치도", "전남": "전라남도", "충북": "충청북도",
        "충남": "충청남도", "강원": "강원특별자치도", "제주": "제주특별자치도", "서울": "서울특별시", "부산": "부산광역시",
        "대구": "대구광역시", "인천": "인천광역시", "광주": "광주광역시", "대전": "대전광역시", "울산": "울산광역시",
        "세종": "세종특별자치시", "경기": "경기도"}


def _get(kind, key, **params):
    url = API + kind + ".json?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "KakaoAK " + key})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8")).get("documents", [])


def _norm(s):
    s = re.sub(r"\(.*?\)", "", s or "")
    for short, full in SIDO.items():
        s = re.sub(rf"^{full}\b", short, s.strip())
    return re.sub(r"[\s,\-]", "", s)


def _sim(a, b):
    return difflib.SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def split_base(addr):
    """기본 주소(도로명+번호 또는 지번)와 상세주소(동·호·층 등)를 나눕니다."""
    addr = re.sub(r"\s+", " ", addr or "").strip()
    m = re.match(r"(.*?(?:로|길|대로)\s*\d+(?:-\d+)?)(?:\s*,?\s*(.*))?$", addr) or \
        re.match(r"(.*?\d+(?:-\d+)?(?:번지)?)(?:\s*,?\s*(.*))?$", addr)
    return (m.group(1).strip(), (m.group(2) or "").strip()) if m else (addr, "")


def _candidates(key, base):
    """검색 결과 후보 [(도로명주소, 지번주소, 우편번호)]"""
    out = []

    def add_docs(docs):
        for d in docs:
            road = d.get("road_address") or {}
            jibun = (d.get("address") or {}).get("address_name") or d.get("address_name", "")
            if road.get("address_name"):
                out.append((road["address_name"], jibun, road.get("zone_no", "")))
            elif d.get("road_address_name"):  # 키워드 검색 결과
                out.append((d["road_address_name"], d.get("address_name", ""), ""))

    add_docs(_get("address", key, query=base, analyze_type="similar", size=10))
    if not out:
        add_docs(_get("keyword", key, query=base, size=5))
    if not out:  # 뒤에서부터 한 낱말씩 줄여 가며 다시
        words = base.split()
        for n in range(len(words) - 1, 1, -1):
            add_docs(_get("address", key, query=" ".join(words[:n]), analyze_type="similar", size=10))
            if out:
                break
    # 우편번호가 없는 후보는 도로명주소로 다시 조회
    fixed = []
    for road, jibun, zipc in out:
        if not zipc:
            try:
                docs = _get("address", key, query=road, size=1)
                zipc = ((docs[0].get("road_address") or {}).get("zone_no", "")) if docs else ""
            except Exception:
                pass
        fixed.append((road, jibun, zipc))
    return fixed


def check(order, key):
    """주문 1건의 주소를 확인합니다. 결과 설명(문자열)을 돌려주고, order 를 고칩니다.

    order['addr_ok'] = True(확인됨) / False(확인 필요)
    """
    if not key or not order.get("address"):
        return ""
    base, detail = split_base(order["address"])
    try:
        cands = _candidates(key, base)
    except Exception as e:
        order["addr_ok"] = None  # 인터넷 문제 → 판단 보류
        return f"주소 확인을 못 했어요 (인터넷/키 확인): {e.__class__.__name__}"
    if not cands:
        order["addr_ok"] = False
        return f"⚠️ 주소를 찾지 못했어요: {base}"
    scored = sorted(((max(_sim(base, r), _sim(base, j)), r, j, z) for r, j, z in cands), reverse=True)
    best, road, jibun, zipc = scored[0]
    second = scored[1][0] if len(scored) > 1 and scored[1][1] != road else 0
    confident = best >= 0.75 or (best >= 0.6 and best - second >= 0.15)
    if not confident:
        order["addr_ok"] = False
        order["addr_hint"] = road
        return f"⚠️ 주소가 확실하지 않아요: {base}\n   혹시 → {road} ?"
    new_addr = (road + (" " + detail if detail else "")).strip()
    changed = _norm(base) != _norm(road) and _norm(base) != _norm(jibun)
    order["addr_ok"] = True
    if zipc:
        order["zip"] = zipc
    if changed:
        order["addr_orig"] = order["address"]
        order["address"] = new_addr
        return f"✏️ 주소를 고쳤어요: {base} → {road} ({zipc})"
    if road and _norm(base) == _norm(jibun):  # 지번 주소였으면 도로명으로 바꿔 둠(우체국 검색이 더 잘 됨)
        order["address"] = new_addr
    return ""


def check_all(orders, key):
    notes = []
    for i, o in enumerate(orders, 1):
        n = check(o, key)
        if n:
            notes.append(f"[{i}] {n}" if len(orders) > 1 else n)
    return notes
