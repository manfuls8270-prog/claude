"""붙여 쓴 주소를 띄어 씁니다. '경남밀양시북성로25행복마트102동501호' → '경남 밀양시 북성로 25 행복마트 102동 501호'

앞에서부터 시·도 → 실제 시·군·구 이름(아래 목록) → 읍·면 → 도로(동·리) → 번호 → 건물·동·호 차례로 떼어 냅니다.
'로1232층' 처럼 번호와 층·동·호의 경계를 알 수 없는 글은 나누지 않습니다 (짐작하면 다른 집으로 갈 수 있음).
"""
import re

SIDO = r"(?:전남광주|서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주|충청북|충청남|전라북|전라남|경상북|경상남)"
SIDO_RE = re.compile(r"^" + SIDO + r"(?:통합특별시|특별자치시|특별자치도|특별시|광역시|시|도)?")
CITIES = """
수원시 성남시 의정부시 안양시 부천시 광명시 평택시 동두천시 안산시 고양시 과천시 구리시 남양주시 오산시 시흥시 군포시 의왕시 하남시 용인시 파주시 이천시 안성시 김포시 화성시 광주시 양주시 포천시 여주시 연천군 가평군 양평군
춘천시 원주시 강릉시 동해시 태백시 속초시 삼척시 홍천군 횡성군 영월군 평창군 정선군 철원군 화천군 양구군 인제군 고성군 양양군
청주시 충주시 제천시 보은군 옥천군 영동군 증평군 진천군 괴산군 음성군 단양군
천안시 공주시 보령시 아산시 서산시 논산시 계룡시 당진시 금산군 부여군 서천군 청양군 홍성군 예산군 태안군
전주시 군산시 익산시 정읍시 남원시 김제시 완주군 진안군 무주군 장수군 임실군 순창군 고창군 부안군
목포시 여수시 순천시 나주시 광양시 담양군 곡성군 구례군 고흥군 보성군 화순군 장흥군 강진군 해남군 영암군 무안군 함평군 영광군 장성군 완도군 진도군 신안군
포항시 경주시 김천시 안동시 구미시 영주시 영천시 상주시 문경시 경산시 의성군 청송군 영양군 영덕군 청도군 고령군 성주군 칠곡군 예천군 봉화군 울진군 울릉군 군위군
창원시 진주시 통영시 사천시 김해시 밀양시 거제시 양산시 의령군 함안군 창녕군 남해군 하동군 산청군 함양군 거창군 합천군
제주시 서귀포시 세종시 기장군 달성군 강화군 옹진군 울주군""".split()
GU = """
종로구 중구 용산구 성동구 광진구 동대문구 중랑구 성북구 강북구 도봉구 노원구 은평구 서대문구 마포구 양천구 강서구 구로구 금천구 영등포구 동작구 관악구 서초구 강남구 송파구 강동구
서구 동구 영도구 부산진구 동래구 남구 북구 해운대구 사하구 금정구 연제구 수영구 사상구 수성구 달서구
미추홀구 연수구 남동구 부평구 계양구 제물포구 영종구 검단구 서해구 광산구 유성구 대덕구
장안구 권선구 팔달구 영통구 수정구 중원구 분당구 만안구 동안구 원미구 소사구 오정구 상록구 단원구 덕양구 일산동구 일산서구 처인구 기흥구 수지구 만세구 효행구 병점구 동탄구
상당구 서원구 흥덕구 청원구 동남구 서북구 완산구 덕진구 의창구 성산구 마산합포구 마산회원구 진해구""".split()
CITY_RE = re.compile("^(?:" + "|".join(sorted(CITIES, key=len, reverse=True)) + ")")
GU_RE = re.compile("^(?:" + "|".join(sorted(GU, key=len, reverse=True)) + ")")
NOT_AREA = re.compile(r"^(?:(?:로|길|대로)(?=\s|\d|$)|청\S*(?:로|길)|역\S*(?:로|길))")  # '밀양시청로', '중구청길', '동구로' 는 도로 이름

# 도로·동 이름 + 번호. 번호 뒤에 '길·로·가' 가 오면 아직 이름의 일부 ('장터1길', '중앙로12번길', '성수동1가')
NAME = r"(?P<r>(?=[^\s\d]|\d[\d.·]*[가-힣])[가-힣0-9.·]*?[가-힣]\d*(?:로\d+[가-하]?번길|로\d+[가-하]?길(?=\s*산?\d|\s|$)|(?:로|동)\d+가(?=\s*산?\d)|로|길|동|리|가))"
STREET = re.compile(r"(?<!\S)" + NAME + r"(?P<gap>\s*)(?P<n>산?\s?\d+(?:-\d+)?)(?!\d|-\d|번?길|로(?!얄)|가(?!\S*(?:동|호|층))\s?\d|가길)(?P<rest>.*)$")
NO_NUM = re.compile(r"(?<!\S)([가-힣0-9.·]+?로\d+번길)(?=[가-힣]{2})")
UNSURE = re.compile(r"^(?:층|호(?!반)|동(?![가-힣])|차|세대|단지|블럭|블록|BL|bl)")  # 번호가 어디서 끝나는지 알 수 없음
TYPO = re.compile(r"^([가-힣][가-힣0-9]{1,11}?)(\d+(?:-\d+)?)$")


def _area(addr):
    """앞의 시·도, 시·군·구, 읍·면을 떼어 냄 → (떼어 낸 낱말들, 나머지)"""
    out, s, got = [], addr.strip(), set()
    while s:
        for kind, rx in (("도", SIDO_RE), ("시", CITY_RE), ("구", GU_RE)):
            if kind in got or (kind == "도" and got) or (kind == "시" and "구" in got):
                continue
            m = rx.match(s)
            if not m:
                continue
            rest = s[m.end():]
            if kind == "도" and re.match(r"^광주시", s) and "경기" in out:
                continue
            if rest and not rest[0].isspace() and (NOT_AREA.match(rest) or len(rest.split()[0]) < 2):
                continue
            if kind == "도" and rest and not rest[0].isspace() and not (
                    CITY_RE.match(rest) or GU_RE.match(rest) or re.match(r"[가-힣0-9.·]{2,}", rest)):
                continue
            out.append(m.group(0))
            got.add(kind)
            s = rest.strip()
            break
        else:
            break
    if got:
        m = re.match(r"^([가-힣]{1,4}?[읍면])(?=\s|[가-힣0-9.·]{1,}?(?:로|길|리)\s?산?\d|[가-힣0-9]{2,}리[가-힣])", s)
        if m and not re.match(r"^\S*?[읍면](?:로|길)", s[:m.end() + 1]):
            out.append(m.group(1))
            s = s[m.end():].strip()
            m = re.match(r"^([가-힣]{1,4}?\d?리)(?=[가-힣][가-힣0-9]*?(?:로|길)\s?\d)", s)  # '평리만세로12'
            if m:
                out.append(m.group(1))
                s = s[m.end():].strip()
    return out, s


def _detail(d):
    """'행복맨션102동501호' → '행복맨션 102동 501호'"""
    d = re.sub(r"(?<=[가-힣])(?<!제)(?<!지하)(?=\d+(?:동|호|층)(?![가-힣]{0,1}\d*[로길]))", " ", d)
    return re.sub(r"(?<=\d[호층])(?=[가-힣]{2})(?!실|점|선|텔)", " ", d).strip()


def space(addr):
    addr = re.sub(r"\s+", " ", addr or "").strip()
    area, s = _area(addr)
    m = STREET.search(s)
    n = NO_NUM.search(s)
    if m and not (n and n.start() <= m.start()):
        rest = re.sub(r"^번지", "", m.group("rest"))
        if not UNSURE.match(rest):
            s = " ".join(x for x in (s[:m.start()].strip(), m.group("r"), re.sub(r"\s", "", m.group("n")), _detail(rest)) if x)
    elif n:
        s = NO_NUM.sub(r"\1 ", s, count=1)
    elif area and s:
        w = s.split(" ", 1)
        t = TYPO.match(w[0])  # 도로 이름 끝 글자까지 틀린 경우 ('북성료25')
        if t:
            s = " ".join([t.group(1), t.group(2)] + w[1:])
    return " ".join(area + [s]).strip()
