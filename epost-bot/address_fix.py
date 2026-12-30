"""주소 확인·오타 교정 (카카오 지도 주소 검색, 무료).

주문 주소를 인터넷에서 확인해서
  - 맞는 주소면 우편번호를 채우고,
  - 보낸 주소와 똑같은 곳(place.same_place)이 아니면 바꾸거나 보내지 않고 '주소 확인' 으로 남깁니다.
    비슷한 주소는 사람이 고를 수 있는 후보로만 보여 줍니다 (다른 곳으로 배송되지 않게).
config.ini 의 [address] kakao_rest_key 가 있어야 동작합니다(없으면 아무것도 안 함).
"""
import difflib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import place

API = "https://dapi.kakao.com/v2/local/search/"
SIDO = {"경북": "경상북도", "경남": "경상남도", "전북": "전북특별자치도", "전남": "전라남도", "충북": "충청북도",
        "충남": "충청남도", "강원": "강원특별자치도", "제주": "제주특별자치도", "서울": "서울특별시", "부산": "부산광역시",
        "대구": "대구광역시", "인천": "인천광역시", "광주": "광주광역시", "대전": "대전광역시", "울산": "울산광역시",
        "세종": "세종특별자치시", "경기": "경기도"}

# 새 이름 → 옛 이름 (지도·우체국이 한쪽만 알 때 서로 바꿔 찾음). 빈 글자 = 그 낱말을 빼고 찾기
OLD_NAMES = {"전남광주통합특별시": ["광주광역시", "전라남도"], "영종구": ["중구"], "검단구": ["서구"], "서해구": ["서구"],
             "만세구": [""], "동탄구": [""], "효행구": [""], "병점구": [""],
             "강원특별자치도": ["강원도"], "강원도": ["강원특별자치도"],
             "전북특별자치도": ["전라북도"], "전라북도": ["전북특별자치도"]}


def _get(kind, key, **params):
    url = API + kind + ".json?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "KakaoAK " + key})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8")).get("documents", [])


NAVER = ("", "")  # (Client ID, Client Secret) — 프로그램이 config.ini [address] 에서 넣어 줌
NAVER_MAP = "https://maps.apigw.ntruss.com/map-geocode/v2/geocode?"  # 네이버 클라우드 Maps 의 주소 검색(Geocoding)
_naver_old = set()  # 새 주소 검색에서 거절된 키 = 예전 개발자센터 키


def _naver_get(url, headers):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def _naver_map(q):
    """네이버 지도 주소 검색. 결과: [(도로명주소, 지번주소, 우편번호)]. 건물 이름은 떼고 번호까지만."""
    cid, sec = NAVER
    data = _naver_get(NAVER_MAP + urllib.parse.urlencode({"query": q}),
                      {"x-ncp-apigw-api-key-id": cid, "x-ncp-apigw-api-key": sec, "Accept": "application/json"})
    out = []
    for d in data.get("addresses") or []:
        zipc = next((e.get("longName", "") for e in d.get("addressElements") or [] if "POSTAL_CODE" in (e.get("types") or [])), "")
        road = split_base(d.get("roadAddress") or "")[0]
        if road:
            out.append((road, split_base(d.get("jibunAddress") or "")[0], zipc))
    return out


def _naver(q, display=5):
    """네이버 주소 검색 (카카오로 못 찾을 때 보조). 예전 개발자센터 키면 지역 검색으로."""
    cid, sec = NAVER
    if not (cid and sec):
        return []
    if cid not in _naver_old:
        try:
            return _naver_map(q)
        except urllib.error.HTTPError as e:
            if e.code not in (401, 403):
                raise
    items = _naver_get("https://openapi.naver.com/v1/search/local.json?" + urllib.parse.urlencode({"query": q, "display": display}),
                       {"X-Naver-Client-Id": cid, "X-Naver-Client-Secret": sec}).get("items", [])
    _naver_old.add(cid)  # 예전 키가 맞음 → 다음부터 바로
    return [(split_base(i["roadAddress"])[0], split_base(i.get("address") or "")[0], "") for i in items if i.get("roadAddress")]


JUSO = ""  # 정부 도로명주소(juso.go.kr) 검색API 승인키 — config.ini [address] juso_key
JUSO_API = "https://business.juso.go.kr/addrlink/addrLinkApi.do?"


def _juso(q, size=20):
    """정부 도로명주소 검색 (무료). 결과: [(도로명주소, 지번주소, 우편번호)]"""
    if not JUSO:
        return []
    q = re.sub(r"[%=><\[\]]", " ", q)
    data = _naver_get(JUSO_API + urllib.parse.urlencode(
        {"confmKey": JUSO, "currentPage": 1, "countPerPage": size, "keyword": q, "resultType": "json"}), {})
    res = data.get("results") or {}
    com = res.get("common") or {}
    if str(com.get("errorCode")) != "0":
        raise RuntimeError(com.get("errorMessage") or f"오류 {com.get('errorCode')}")
    out = []
    for d in res.get("juso") or []:
        road = split_base(d.get("roadAddrPart1") or "")[0]
        if road:
            out.append((road, split_base(d.get("jibunAddr") or "")[0], d.get("zipNo") or ""))
    return out


def juso_test():
    """점검하기용: (되는지, 설명)"""
    if not JUSO:
        return None, "도로명주소 승인키가 없어요 (선택이라 없어도 돼요)"
    try:
        got = _juso("세종대로 110")
    except RuntimeError as e:
        return False, f"도로명주소 답: {e}"
    except Exception as e:
        return False, f"도로명주소에 연결하지 못했어요 ({e.__class__.__name__})"
    return bool(got), (f"도로명주소 검색이 돼요: {got[0][0]} ({got[0][2]})" if got else "도로명주소가 답했지만 주소가 없어요")


def naver_test():
    """점검하기용: (되는지, 설명)"""
    if not all(NAVER):
        return None, "네이버 키가 없어요 (선택이라 없어도 돼요)"
    try:
        got = _naver("경기도 성남시 분당구 불정로 6")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, f"네이버 키가 맞지 않거나 Maps 의 Geocoding 을 고르지 않았어요 (오류 {e.code})"
        return False, "이번 달 네이버 사용량을 넘었어요" if e.code == 429 else f"네이버 오류 {e.code}"
    except Exception as e:
        return False, f"네이버에 연결하지 못했어요 ({e.__class__.__name__})"
    return bool(got), (f"네이버 주소 검색이 돼요: {got[0][0]} ({got[0][2] or '우편번호 없음'})" if got else "네이버가 답했지만 주소가 없어요")


def _norm(s):
    s = re.sub(r"\(.*?\)", "", s or "")
    for short, full in SIDO.items():
        s = re.sub(rf"^({full}|{short}시|{short}도)(?=\s|$)", short, s.strip())  # 부산광역시·부산시 → 부산
    return re.sub(r"[\s,\-]", "", s)


CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
JONG = " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"


def _jamo(s):
    """한글을 자모로 풀어 씁니다 (북성료 → ㅂㅜㄱㅅㅓㅇㄹㅛ). 오타 한 글자를 '조금 다름' 으로 보기 위해."""
    out = []
    for ch in s:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172:
            out.append(CHO[c // 588] + JUNG[(c % 588) // 28] + JONG[c % 28].strip())
        else:
            out.append(ch)
    return "".join(out)


def _sim(a, b):
    """두 주소가 얼마나 비슷한지 (0~1). 글자 단위와 자모 단위 중 높은 쪽."""
    na, nb = _norm(a), _norm(b)
    syl = difflib.SequenceMatcher(None, na, nb).ratio()
    jam = difflib.SequenceMatcher(None, _jamo(na), _jamo(nb)).ratio()
    return max(syl, jam)


def split_base(addr):
    """기본 주소(… 도로명 건물번호 / … 리·동 번지)와 상세주소(동·호·층 등)를 나눕니다.
    도로명에 오타가 있어도 되도록 '세 번째 낱말 이후 처음 나오는 숫자 낱말' 을 건물번호로 봅니다."""
    addr = re.sub(r"\s+", " ", addr or "").strip()
    got = place.moved(addr)
    if got:  # '가나길 행복타운 41 108동' → '가나길 41', '행복타운 108동'
        return got[0], got[2]
    words = addr.split(" ")
    for i, w in enumerate(words):
        if i >= 2 and re.fullmatch(r"(산\s?)?\d+(-\d+)?(번지)?,?", w):
            return " ".join(words[:i + 1]).rstrip(","), " ".join(words[i + 1:]).strip(" ,")
    m = re.match(r"(.*?(?:로|길|대로)\s*\d+(?:-\d+)?)(?![\d가-힣-])(?:\s*,?\s*(.*))?$", addr)
    if m:
        return m.group(1).strip(), (m.group(2) or "").strip()
    # 건물번호가 없으면 도로 이름(…로/…길/…번길)까지를 기본 주소로: '가나로12번길 행복 빌딩' → 상세 '행복 빌딩'
    for i in range(len(words) - 1, 1, -1):
        if re.search(r"(로|길)$", words[i]):
            return " ".join(words[:i + 1]), " ".join(words[i + 1:])
    return addr, ""


def _num(a):
    """주소 끝의 건물번호/번지 (예: '14', '10-2')"""
    m = re.search(r"(\d+(?:-\d+)?)(?:번지)?\s*$", (a or "").strip())
    return m.group(1) if m else ""


def _street(a):
    """건물번호를 뺀 앞부분"""
    return re.sub(r"(산\s?)?\d+(?:-\d+)?(?:번지)?\s*$", "", (a or "").strip()).strip()


KNUM = "영일이삼사오육칠팔구"


def road_variants(w):
    """숫자·점이 들어간 도로 이름의 다른 표기 (예: 3.1만세로 → 3·1만세로, 31만세로, 삼일만세로, 만세로)."""
    if not w or not re.search(r"\d", w):
        return []
    out = [w.replace(".", "·"), w.replace("·", "."), re.sub(r"[.·]", "", w),
           re.sub(r"\d", lambda m: KNUM[int(m.group())], re.sub(r"[.·]", "", w)),
           re.sub(r"^[\d.·]+", "", w)]
    return [v for v in dict.fromkeys(out) if v and v != w and len(v) >= 2]


def _road_of(a):
    """주소에서 도로(또는 동·리) 이름만: '울산 울주군 언양읍 장터1길 17-12' → '장터1길'"""
    w = _street(a).split()
    return w[-1] if w else ""


def _area_of(a):
    w = _street(a).split()
    return " ".join(w[:-1])


# 사람이 자주 틀리는 자모 (모음·받침·비슷한 자음)
_V = ["ㅏㅑ", "ㅓㅕ", "ㅗㅛ", "ㅜㅠ", "ㅐㅔㅒㅖ", "ㅚㅙㅞ", "ㅡㅢ", "ㅣㅟ"]
_C = ["ㄱㄲㅋ", "ㄷㄸㅌ", "ㅂㅃㅍ", "ㅅㅆ", "ㅈㅉㅊ", "ㄴㅇㅁ", "ㄹㄴ"]
_F = ["ㄴㅇㅁ", "ㄱㅋㄲ", "ㄷㅅㅆㅈㅊㅌㅎ", "ㅂㅍ", "ㄹ"]
SUFFIX_FIX = {"료": "로", "뢰": "로", "러": "로", "루": "로", "르": "로", "노": "로", "ㄹ": "로",
              "김": "길", "긴": "길", "깃": "길", "킬": "길", "기": "길", "걸": "길", "릴": "길"}


def _compose(c, v, f):
    return chr(0xAC00 + CHO.index(c) * 588 + JUNG.index(v) * 28 + (JONG.index(f) if f else 0))


def _alts(ch, groups):
    return [x for g in groups if ch in g for x in g if x != ch]


def typo_variants(word, limit=12):
    """오타를 고친 후보 글자들. 끝 글자(로·길) 오타 먼저, 그다음 한 글자씩 모음·받침·자음을 바꿔 봄.
    예) 북성료 → 북성로, 잔터1길 → 장터1길, 밀앙시 → 밀양시"""
    out = []
    if word and word[-1] in SUFFIX_FIX:
        out.append(word[:-1] + SUFFIX_FIX[word[-1]])
    keep_end = 1 if re.search(r"(로|길|시|군|구|읍|면|동|리)$", word or "") else 0
    parts = []
    for i, ch in enumerate(word or ""):
        k = ord(ch) - 0xAC00
        if i >= len(word) - keep_end or not (0 <= k < 11172):
            continue
        parts.append((i, CHO[k // 588], JUNG[(k % 588) // 28], JONG[k % 28].strip()))
    # 모음 → 받침 → 첫 자음 순서로, 모든 글자에 대해 (사람이 가장 자주 틀리는 순서)
    for i, c, v, f in parts:
        for v2 in _alts(v, _V):
            out.append(word[:i] + _compose(c, v2, f) + word[i + 1:])
    for i, c, v, f in parts:
        for f2 in _alts(f, _F) + ([""] if f else ["ㅇ", "ㄴ"]):
            out.append(word[:i] + _compose(c, v, f2) + word[i + 1:])
    for i, c, v, f in parts:
        for c2 in _alts(c, _C):
            out.append(word[:i] + _compose(c2, v, f) + word[i + 1:])
    seen = []
    for w in out:
        if w != word and w not in seen:
            seen.append(w)
    return seen[:limit]


def addr_sim(a, b):
    """두 주소의 비슷한 정도: 도로 이름끼리(0.65) + 동네 이름끼리(0.35) 따로 견줌.
    (동네가 같다고 다른 도로를 비슷하다고 보지 않도록)"""
    ra, rb = _road_of(a), _road_of(b)
    aa, ab = _area_of(a), _area_of(b)
    area = _sim(aa, ab) if (aa and ab) else 0.7
    return 0.65 * _sim(ra, rb) + 0.35 * area


def _numval(a):
    m = re.match(r"(\d+)", _num(a) or "")
    return int(m.group(1)) if m else None


def _log(line):
    """주소 확인 과정을 '주소확인기록.txt' 에 남깁니다 (문제 생길 때 원인 찾기용, 최근 300줄)."""
    try:
        from pathlib import Path
        p = Path(__file__).resolve().parent / "주소확인기록.txt"
        old = p.read_text(encoding="utf-8").splitlines()[-300:] if p.exists() else []
        p.write_text("\n".join(old + [line]) + "\n", encoding="utf-8")
    except Exception:
        pass


def building_name(detail):
    """상세주소에서 건물·가게 이름 (궁전맨션, 아시아마트 …). 102동·501호·2층 같은 것은 뺌."""
    for w in re.sub(r"[(),]", " ", detail or "").split():
        if re.search(r"\d", w) or len(w) < 2 or re.fullmatch(r"[가-힣]{1,3}(동|호|층|리)", w):
            continue
        if re.fullmatch(r"[가-힣A-Za-z]{2,15}", w):
            return w
    return ""


MAX_SEC = 20  # 주소 한 건을 카카오에서 찾는 데 쓰는 시간 (오타 주소에서 오래 기다리지 않게)


def _candidates(key, base, max_calls=60, detail=""):
    """여러 방법으로 검색해서 후보 [(도로명주소, 지번주소, 우편번호)] 를 모읍니다.
    1) 그대로  2) 장소(키워드) 검색  3) 도로 이름을 한 글자씩 줄여 검색
    4) 주변에서 찾은 도로 이름 + 건물번호로 다시 검색  5) 뒤 낱말을 줄여 검색"""
    out, seen_q, calls, down, until = [], set(), [0], [], time.time() + MAX_SEC
    by_building = set()  # 건물 이름으로 찾은 주소
    jibun_only = []
    num = _num(base)
    words = base.split()
    road_i = len(words) - 2 if num and len(words) >= 3 else len(words) - 1
    area, road_w = words[:road_i], words[road_i] if road_i >= 0 else ""

    def add_docs(docs, kind):
        for d in docs:
            road = d.get("road_address") or {}
            jibun = (d.get("address") or {}).get("address_name") or d.get("address_name", "")
            if road.get("address_name"):
                out.append((road["address_name"], jibun, road.get("zone_no", "")))
            elif kind == "address" and _num(jibun):  # 도로명이 없는 땅(농지 등)
                jibun_only.append(jibun)
            elif d.get("road_address_name"):  # 키워드 검색 결과
                out.append((d["road_address_name"], d.get("address_name", ""), ""))

    def ask(kind, q, **kw):
        if not q or (kind, q) in seen_q or calls[0] >= max_calls or down or time.time() > until:
            return
        seen_q.add((kind, q))
        calls[0] += 1
        try:
            docs = _get(kind, key, query=q, **kw)
        except Exception as e:
            if calls[0] == 1:
                if not (JUSO or NAVER[0]):
                    raise  # 첫 질문부터 실패 = 키/인터넷 문제
                down.append(e)  # 카카오가 안 되면 정부 도로명주소·네이버로 이어서 찾음
            docs = []
            _log(f"  ! {kind} '{q}' 실패: {e}")
        _log(f"  {kind:7} '{q}' → {len(docs)}건")
        add_docs(docs, kind)

    def good():
        # 건물번호가 같고 도로 이름이 충분히 비슷한 후보가 있으면 그만 찾음
        return any(num and (place.same_place(base, r) or place.same_place(base, j)) for r, j, z in out) or \
            any(place.same_place(base, j) for j in jibun_only)

    _log(f"[확인] {base}" + (f" / {detail}" if detail else ""))
    # '가나로12번길' 처럼 건물번호에 '번길'을 잘못 붙인 경우 → '가나로 12' 을 먼저
    mb = re.match(r"^(.+?(?:로|길))(\d+)번?길$", road_w or "")
    if mb and not num:
        ask("address", " ".join(area + [mb.group(1), mb.group(2)]), size=5)
    ask("address", base, analyze_type="similar", size=10)
    # 행정동(행복7동·화정2동)으로 적은 지번은 법정동(행복동)으로도
    if not good() and re.search(r"\S+?\d+동(?=\s+(?:산)?\d)", base):
        ask("address", re.sub(r"(\S+?)\d+동(?=\s+(?:산)?\d)", r"\1동", base), size=10)
    # 건물·가게 이름이 있으면 '영천시 궁전맨션' 처럼 찾아 봄 (도로명·번호를 틀려도 건물로 맞는 주소를 앎)
    bld = building_name(detail)
    if bld and not good():
        towns = [w for w in area if re.search(r"(시|군|구|읍|면|동)$", w)] or area[-1:]
        for t in reversed(towns):
            before = len(out)
            ask("keyword", f"{t} {bld}", size=10)
            town = re.sub(r"(시|군|구|읍|면|동)$", "", t)
            for r, j, z in out[before:]:
                if town and town in r + " " + j:  # 같은 동네의 그 건물만
                    by_building.add(r)
            if len(out) > before:
                break
    if not good():
        ask("keyword", base, size=10)
    # 새로 바뀐 행정구역 이름을 지도가 아직 모를 수 있어 옛 이름으로도 (또는 그 반대로)
    if not good():
        for new, olds in OLD_NAMES.items():
            if new in base.split():
                for old in olds:
                    ask("address", re.sub(r"\s+", " ", base.replace(new, old)).strip(), analyze_type="similar", size=10)
                    if good():
                        break
        moved = {"전남": "전남광주통합특별시", "광주": "전남광주통합특별시"}.get(place._word(words[0]))
        if moved and words[0] not in ("광주시", moved):
            ask("address", " ".join([moved] + words[1:]), analyze_type="similar", size=10)
    # 도·시 이름을 잘못 썼을 수 있으니 (경북 밀양시 → 경남) 앞 낱말을 빼고 '시·군 + 도로 + 번호', '도로 + 번호' 로도
    if not good() and road_w and num:
        for k in range(1, len(area) + 1):
            ask("address", " ".join(area[k:] + [road_w, num]).strip(), analyze_type="similar", size=10)
            if good():
                break
    # 도로 이름에 숫자·점이 있으면 다른 표기로도 검색 (3.1만세로 → 삼일만세로 등)
    if not good():
        for v in road_variants(road_w):
            ask("address", " ".join(area + [v, num]).strip(), analyze_type="similar", size=10)
            if good():
                break
            ask("keyword", " ".join(area + [v]).strip(), size=15)
            if good():
                break
    # 오타 고친 도로 이름으로 (북성료 → 북성로, 잔터1길 → 장터1길) — 받침·모음·비슷한 자음 한 글자씩
    if not good() and road_w and num:
        for v in typo_variants(road_w, 14):
            ask("address", " ".join(area + [v, num]).strip(), size=5)
            if good():
                break
    # 동네 이름 오타 (밀앙시 → 밀양시)
    if not good() and road_w and num:
        for i, w in enumerate(area):
            for v in typo_variants(w, 10):
                fixed_road = [road_w] + typo_variants(road_w, 2)
                for rw in fixed_road[:2]:
                    ask("address", " ".join(area[:i] + [v] + area[i + 1:] + [rw, num]).strip(), size=5)
                if good():
                    break
            if good():
                break
    # 도로 이름을 뒤에서 한 글자씩 줄여 검색 (동대고로 → 동대고 → 동대)
    if not good() and road_w and len(road_w) >= 3:
        stems = [road_w[:k] for k in range(len(road_w) - 1, 1, -1) if not re.search(r"[\d.·]$", road_w[:k])]
        if len(road_w) >= 4:
            stems.append(road_w[1:])  # 앞 글자에 오타가 있을 때 (예: 공펑로 → 펑로)
        for stem in stems:
            ask("address", " ".join(area + [stem, num]).strip(), analyze_type="similar", size=10)
            if good():
                break
            ask("keyword", " ".join(area + [stem]).strip(), size=15)
            if good():
                break
            # 찾은 결과에서 도로 이름만 뽑아 '도로 이름 + 건물번호' 로 정확히 다시 검색
            roads = []
            for r, j, z in list(out):
                st = _street(r)
                if st and st not in roads and _sim(road_w, st.split()[-1]) >= 0.55:
                    roads.append(st)
            for st in sorted(roads, key=lambda x: -addr_sim(base, x + " 0"))[:3]:
                if num:
                    ask("address", f"{st} {num}", size=5)
            if good():
                break
    # '북성 25' 처럼 로·길을 빠뜨렸으면 붙여서
    if not good() and road_w and not re.search(r"(로|길|동|리|가)$", road_w) and num:
        for suf in ("로", "길"):
            ask("address", " ".join(area + [road_w + suf, num]).strip(), analyze_type="similar", size=10)
            if good():
                break
    # 같은 동네(읍·면·동/시·군·구)의 실제 도로 이름들을 모아 오타 난 도로 이름과 자모까지 견줘 가장 비슷한 것으로
    if not good() and road_w and num:
        roads = {}
        for k in range(len(area), 0, -1):
            here = " ".join(area[:k])
            for q in (f"{here} {road_w[:1]}", f"{here} {re.sub(r'[0-9.·]+', '', road_w)[-2:]}", here):
                ask("keyword", q.strip(), size=15)
            for r, j, z in list(out):
                st = _street(r)
                if st:
                    roads[st] = _sim(road_w, st.split()[-1])
            if roads and max(roads.values()) >= 0.6:
                break
        for st, sc in sorted(roads.items(), key=lambda x: -x[1])[:3]:
            if sc >= 0.55:
                ask("address", f"{st} {num}", size=5)
                if good():
                    break
    # 그래도 같은 번호가 없으면, 찾은 비슷한 도로에서 번호가 가장 가까운 건물 주소를 모아 둠
    if not good() and num:
        roads = []
        for r, j, z in list(out):
            st = _street(r)
            if st and st not in roads and _sim(road_w, st.split()[-1]) >= 0.45:
                roads.append(st)
        for st in sorted(roads, key=lambda x: -addr_sim(base, x + " 0"))[:2]:
            ask("address", f"{st} {num}", size=5)
            ask("keyword", st, size=15)
    if not out:  # 읍·면·동 + 도로 이름 끝부분(예: 만세로)으로 장소 검색
        tail = re.sub(r"^[\d.·]+", "", road_w)
        if tail and len(tail) >= 2:
            ask("keyword", " ".join(area + [tail]).strip(), size=15)
    # 카카오로 못 찾으면 정부 도로명주소에서 (무료, 설정에 승인키가 있을 때)
    if not good() and JUSO and num:
        for q in list(dict.fromkeys([base] + [" ".join(area + [v, num]) for v in road_variants(road_w)] + [f"{road_w} {num}"])):
            try:
                got = _juso(q)
            except Exception as e:
                _log(f"  ! 도로명주소 '{q}' 실패: {e.__class__.__name__} {e if isinstance(e, RuntimeError) else ''}")
                break
            _log(f"  도로명주소 '{q}' → {len(got)}건")
            out += got
            if good():
                break
    # 카카오로 못 찾으면 네이버 주소 검색으로도 찾아 봄 (설정에 네이버 키가 있을 때)
    if not good() and NAVER[0]:
        qs = [base]
        for v in [road_w] + road_variants(road_w):  # '31만세로1127' 처럼 짧게 붙여 써도 네이버는 잘 찾음
            qs += [f"{v}{num}" if num else v, " ".join(area + [v, num]).strip()]
        for q in list(dict.fromkeys(q for q in qs if q)):
            if calls[0] >= max_calls + 4:
                break
            calls[0] += 1
            try:
                got = _naver(q)
            except Exception as e:
                got = []
                _log(f"  ! naver '{q}' 실패: {e}")
            _log(f"  naver   '{q}' → {len(got)}건")
            for r, j, z in got:
                if num and _num(r) != num:  # 네이버로 찾은 도로 이름 + 원래 건물번호로 카카오에서 정확히 다시
                    st = _street(r)
                    if st:
                        ask("address", f"{st} {num}", size=5)
                out.append((r, j, z))
            if good():
                break
    if down and not good():
        raise down[0]
    if not out:  # 뒤에서부터 한 낱말씩 줄여 가며 다시
        for n in range(len(words) - 1, 1, -1):
            ask("address", " ".join(words[:n]), analyze_type="similar", size=10)
            if out:
                break
    # 우편번호가 없는 후보는 도로명주소로 다시 조회
    fixed, done = [], set()
    for road, jibun, zipc in out:
        if road in done:
            continue
        done.add(road)
        if not zipc and calls[0] < max_calls + 6 and not down:
            try:
                calls[0] += 1
                docs = _get("address", key, query=road, size=1)
                zipc = ((docs[0].get("road_address") or {}).get("zone_no", "")) if docs else ""
            except Exception:
                pass
        fixed.append((road, jibun, zipc))
    _log(f"  → 후보 {len(fixed)}개: " + " | ".join(r for r, j, z in fixed[:5]))
    _candidates.by_building = by_building
    _candidates.jibun_only = list(dict.fromkeys(jibun_only))
    return fixed


def tidy(addr):
    """사람이 잘못 찍은 점·기호를 정리. 예) '. 경남, 밀양시..북성로.25' → '경남 밀양시 북성로 25'
    (3.1만세로 처럼 숫자 사이 점, 17-12 의 '-' 는 그대로)"""
    a = addr or ""
    a = re.sub(r"^\s*(주소|받는\s*곳|배송지)\s*[:：]?\s*", "", a)
    a = re.sub(r"(?<!\d)[.。·,，~`'\"]+|[.。·,，~`'\"]+(?!\d)", " ", a)
    a = re.sub(r"\s*-\s*(?=\d)", "-", a)          # '17 - 12' → '17-12'
    a = re.sub(r"(로|길)\s*(\d+)\s*번\s*길", r"\1\2번길", a)
    a = re.sub(r"[()\[\]{}<>]", " ", a)
    return re.sub(r"\s+", " ", a).strip()


def _not_a_side_road(base, cands, key):
    """건물번호에 '번길' 을 잘못 붙인 주소면 바른 주소('가나로 12')를, 아니면 ''.
    같은 시·군·구에 '가나로 12' 가 실제로 있고 '가나로12번길' 이라는 길은 없을 때만 (있으면 어느 쪽인지 알 수 없음)."""
    m = re.match(r"^(.*\S\s+)(\S+?(?:로|길))(\d+)번?길$", base)
    if not m:
        return ""
    fixed, side = f"{m.group(1)}{m.group(2)} {m.group(3)}", re.compile(re.escape(m.group(2)) + r"\s*" + m.group(3) + r"번?길")
    if not place.has_town(fixed) or not any(place.same_place(fixed, r) for r, j, z in cands):
        return ""
    try:
        docs = _get("address", key, query=base, size=10) + _get("address", key, query=base + " 1", analyze_type="similar", size=10) \
            + _get("keyword", key, query=base, size=15)
    except Exception:
        return ""
    names = [r for r, j, z in cands]
    for d in docs:
        names += [(d.get("road_address") or {}).get("address_name", ""), d.get("road_address_name", ""), d.get("address_name", "")]
    return "" if any(side.search(n or "") for n in names) else fixed


def check(order, key):
    """주문 1건의 주소를 확인합니다. 결과 설명(문자열)을 돌려주고, order 를 고칩니다.

    order['addr_ok'] = True(확인됨) / False(확인 필요)
    """
    if not key or not order.get("address"):
        return ""
    raw = order["address"]
    try:  # '가나1길12-3', '경남밀양시북성로25' 처럼 붙여 쓴 주소는 띄어 씀
        import order_parser
        order.setdefault("addr_sent", order["address"])  # 보낸 그대로의 주소 (목록 표에 보여 줌)
        order["address"] = order_parser.space_address(tidy(order["address"]))
    except Exception:
        pass
    for k in ("addr_guess", "jibun", "road", "verified", "addr_err"):
        order.pop(k, None)
    known = place.remembered(raw) or place.remembered(order["address"])
    if known:  # 전에 사장님이 직접 고른 주소와 똑같은 글 → 그때 고른 주소로
        order.setdefault("addr_orig", order["address"])
        order["address"], order["zip"] = known[0], known[1] or order.get("zip", "")
        order["addr_ok"], order["addr_known"] = True, True
        order.pop("addr_cands", None)
        base = split_base(known[0])[0]
        order["verified"] = [base] if place.has_town(base) else []  # 시·군·구 없는 글로는 아무 도시나 고르게 되므로 뺌
        new = dict(address=known[0])
        if not place.remembered(known[0]):  # 고르신 주소의 도로명·지번·우편번호도 채워 우체국에서 잘 찾게 함
            check(new, key)
        if new.get("addr_ok"):
            order["verified"] = new.get("verified") or order["verified"]
            order["zip"] = new.get("zip") or order["zip"]
            order["jibun"] = new.get("jibun", "")
        return f"✏️ 전에 확인하신 주소로 넣었어요: {known[0]}"
    base, detail = split_base(order["address"])
    # '다라동 34-5 가나길12' 처럼 지번 뒤에 도로명 주소를 또 적은 경우: 뒤의 도로명은 상세주소가 아님
    detail = re.sub(r"^\(\s*([^()\s]*(?:로|길)\s*\d+(?:-\d+)?)\s*\)", r"\1", detail or "")  # '(가나길12)' 처럼 괄호로 적은 것도
    m = re.match(r"^(\S*(?:로|길)\s*\d+(?:-\d+)?)(?![\d가-힣-])\s*(.*)$", detail or "")
    sent_road = ""
    if m:
        town = [w for w in base.split() if re.search(r"(시|군|구|읍|면)$", w) or w in SIDO or w in SIDO.values()]
        sent_road = " ".join(town + [re.sub(r"(로|길)(?=\d+(-\d+)?$)", r"\1 ", m.group(1))])  # 보낸 글에 함께 적힌 도로명
        detail = m.group(2).strip()
        order["address"] = (base + (" " + detail if detail else "")).strip()
    try:
        hint = detail
        if not building_name(detail):  # 가게 이름을 주소 밖(메모)에 적은 경우: 'K5/ 행복청과'
            import order_parser
            hint = next((w for w in (order.get("memo") or "").split() if re.search(order_parser.PLACE, w)), "") or detail
        cands = _candidates(key, base, detail=hint)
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
    tail = " " + detail if detail else ""

    def block(why):
        """등록하지 않고 사람이 보게 남김. 비슷한 주소는 후보로만 보여 줌"""
        num, by_bld = _num(base), getattr(_candidates, "by_building", set())
        mb = re.match(r"^(.+?(?:로|길))(\d+)번?길$", base.split()[-1] if base.split() else "")  # '가나로12번길' → '가나로 12'

        def score(r, j):
            s = max(addr_sim(base, r), addr_sim(base, j) if j else 0)
            s += 1 if num and num in (_num(r), _num(j)) else 0
            s += 1 if r in by_bld else 0
            return s + (1.5 if mb and _road_of(r) == mb.group(1) and _num(r) == mb.group(2) else 0)
        uniq = {}
        for r, j, z in sorted((c for c in cands if _num(c[0])), key=lambda c: -score(c[0], c[1])):
            uniq.setdefault(r, z)
        order["addr_ok"] = False
        order["addr_cands"] = [[r + tail, z] for r, z in list(uniq.items())[:6]]
        more = " — 두 번 눌러 맞는 주소를 골라 주세요" if uniq else ""
        return f"⚠️ {why}: {base}{more}"

    if not _num(base):
        new = _not_a_side_road(base, cands, key)
        if new:  # '가나로12번길 행복빌딩' = '가나로 12 행복빌딩' (그런 번길은 없고 12번 건물은 있음)
            order["address"] = new + tail
            return check(order, key)
        return block("건물번호가 없어요" if re.search(r"(로|길)$", base) else "주소를 찾지 못했어요")
    hits, zips = {}, {}  # 지번(없으면 도로명) → 그곳의 도로명들
    for r, j, z in cands:
        if place.same_place(base, r) or place.same_place(base, j):
            # 법정동에 번호가 있는 곳(상도1동)은 상도동과 다른 곳이므로 원래 글도 함께 견줌
            hits.setdefault(" ".join(place.words(j or r) + re.findall(r"\S+\d동(?=\s)", j or r)), {})[r] = j
            zips[r] = z or zips.get(r, "")
    if len(hits) > 1:  # 도로명 하나에 지번이 여러 개인 것은 같은 곳, 도로명까지 다르면 다른 곳
        roads = {" ".join(place.words(r)) for h in hits.values() for r in h}
        if len(roads) > 1:
            return block("같은 주소가 여러 곳에 있어요")
    if not hits:
        lots = [j for j in getattr(_candidates, "jibun_only", []) if place.same_place(base, j)]
        if len(lots) == 1:
            order.update(addr_ok=True, jibun=lots[0], verified=[lots[0]])
            order.pop("addr_cands", None)
            return ""
        return block("똑같은 주소를 찾지 못했어요")
    found = {r: j for h in hits.values() for r, j in h.items()}
    if sent_road:  # 지번과 도로명을 함께 적었는데 서로 다른 곳이면 보내지 않음
        both = {r: j for r, j in found.items() if place.same_place(sent_road, r)}
        if not both:
            return block(f"적힌 도로명({m.group(1)})과 지번이 서로 다른 곳이에요")
        found = both
    road, jibun = next(iter(found.items()))
    order["addr_ok"] = True
    order.pop("addr_cands", None)
    order.pop("addr_known", None)
    if zips.get(road):
        order["zip"] = zips[road]
    if jibun:
        order["jibun"] = jibun
    # 보낸 주소를 그대로 둠. 우체국 검색이 안 될 때는 '같은 곳' 으로 확인된 도로명·지번으로만 찾음
    order["verified"] = [x for x in dict.fromkeys(list(found) + [jibun]) if x]
    if len(found) == 1 and not place.same_place(base, road):
        order["road"] = road + tail
    return ""


def check_all(orders, key):
    notes = []
    for i, o in enumerate(orders, 1):
        try:
            n = check(o, key)
        except Exception as e:  # 한 건의 문제로 다른 주문까지 못 받는 일이 없게
            o["addr_ok"], o["addr_err"] = None, f"주소 확인 중 오류 ({e.__class__.__name__})"
            n = f"⚠️ 주소 확인 실패: {o['addr_err']}"
            _log(f"  ! 확인 중 오류: {e!r}")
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
    order.pop("addr_guess", None)
    for k in ("jibun", "road", "verified"):  # 주소가 바뀌었으니 다시 찾음
        order.pop(k, None)
    order["addr_confirmed"] = True
    place.remember(order.get("addr_sent"), addr, zipc)
    return True


def lookup_jibun(address, key):
    """도로명 주소의 지번 주소를 카카오맵에서 찾습니다 (우체국 검색용). 못 찾으면 ''."""
    if not key or not address:
        return ""
    base, _ = split_base(address)
    num = _num(base)
    if not place.has_town(base):
        return ""
    try:
        got = {}
        for q in [base]:
            docs = _get("address", key, query=q, size=10)
            for d in docs:
                road = (d.get("road_address") or {}).get("address_name", "")
                jib = (d.get("address") or {}).get("address_name", "")
                if jib and num and (place.same_place(base, road) or place.same_place(base, jib)):  # 똑같은 곳만
                    got[jib] = road
        if len(got) == 1:
            _log(f"[지번] {base} → {next(iter(got))}")
            return next(iter(got))
    except Exception as e:
        _log(f"[지번] {base} 실패: {e}")
    return ""
