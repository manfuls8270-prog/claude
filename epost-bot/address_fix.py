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
    """기본 주소(… 도로명 건물번호 / … 리·동 번지)와 상세주소(동·호·층 등)를 나눕니다.
    도로명에 오타가 있어도 되도록 '세 번째 낱말 이후 처음 나오는 숫자 낱말' 을 건물번호로 봅니다."""
    addr = re.sub(r"\s+", " ", addr or "").strip()
    words = addr.split(" ")
    for i, w in enumerate(words):
        if i >= 2 and re.fullmatch(r"(산\s?)?\d+(-\d+)?(번지)?,?", w):
            return " ".join(words[:i + 1]).rstrip(","), " ".join(words[i + 1:]).strip(" ,")
    m = re.match(r"(.*?(?:로|길|대로)\s*\d+(?:-\d+)?)(?:\s*,?\s*(.*))?$", addr)
    return (m.group(1).strip(), (m.group(2) or "").strip()) if m else (addr, "")


def _num(a):
    """주소 끝의 건물번호/번지 (예: '14', '10-2')"""
    m = re.search(r"(\d+(?:-\d+)?)(?:번지)?\s*$", (a or "").strip())
    return m.group(1) if m else ""


def _street(a):
    """건물번호를 뺀 앞부분"""
    return re.sub(r"(산\s?)?\d+(?:-\d+)?(?:번지)?\s*$", "", (a or "").strip())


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
        code = getattr(e, "code", None)
        if code in (401, 403):
            why = "카카오 키가 틀렸거나 '카카오맵' 사용 설정이 꺼져 있어요"
        elif code:
            why = f"카카오 오류 {code}"
        else:
            why = f"인터넷 연결 문제 ({e.__class__.__name__})"
        order["addr_err"] = why
        return f"⚠️ 주소 확인 실패: {why}"
    if not cands:
        order["addr_ok"] = False
        order["addr_cands"] = []
        return f"⚠️ 주소를 찾지 못했어요: {base}"
    num = _num(base)

    def score(r, j):
        # 건물번호가 같은지 + 앞부분이 얼마나 비슷한지
        best = 0
        for c in (r, j):
            same = 1 if (num and _num(c) == num) else 0
            best = max(best, same + _sim(_street(base), _street(c)))
        return best
    scored = sorted(((score(r, j), r, j, z) for r, j, z in cands), key=lambda x: -x[0])
    uniq = []
    for sc, r, j, z in scored:  # 같은 주소 중복 제거, 최대 6개
        if r not in [u[0] for u in uniq]:
            uniq.append((r, z))
    order["addr_cands"] = [[(r + (" " + detail if detail else "")).strip(), z] for r, z in uniq[:6]]
    best, road, jibun, zipc = scored[0]
    second = next((sc for sc, r, j, z in scored[1:] if r != road), 0)
    same_num = bool(num) and num in (_num(road), _num(jibun))
    # 건물번호가 정확히 같고, 도로명(또는 동네 이름)이 충분히 비슷할 때만 자동으로 고침
    confident = same_num and (best - 1) >= 0.7 and (best - second >= 0.05 or second < 1)
    if not confident:
        order["addr_ok"] = False
        return f"⚠️ 주소가 확실하지 않아요: {base} → 후보 중에서 골라 주세요"
    order.pop("addr_cands", None)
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


def pick(order, idx):
    """후보 중 하나를 고릅니다."""
    cands = order.get("addr_cands") or []
    if not (0 <= idx < len(cands)):
        return False
    addr, zipc = cands[idx]
    order.setdefault("addr_orig", order.get("address", ""))
    order["address"], order["zip"], order["addr_ok"] = addr, zipc, True
    order.pop("addr_cands", None)
    return True
