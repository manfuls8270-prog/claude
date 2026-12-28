"""우체국 사이트에서 복사한 지안 택배 목록(소포주문번호·포장박스명·상품명·수취인명)을 생산량에 더합니다.

앱을 쓰기 전에 보낸 택배도 세기 위한 것입니다. 앱의 접수 기록에 이미 있는 택배는 두 번 세지 않습니다.
기록은 이 컴퓨터의 '우체국목록.json' 에만 남습니다.
"""
import json
import os
import re
from datetime import datetime
from pathlib import Path

import history

NOT_YET, PRINT_ONLY = "미출력", "미접수"  # 운송장을 안 뽑음, 뽑았지만 우체국이 접수하지 않음(두 번 뽑은 것 등)
NO_CHECK = "실제로 보냈는지는 확인하지 못했어요"
LISTED = "우체국 목록"  # 앱이 아니라 우체국 목록에서 온 택배
HERE = Path(__file__).resolve().parent
DATA = HERE / "우체국목록.json"
COLS = {"no": ("소포주문번호",), "box": ("포장박스명", "박스명"), "product": ("상품명",), "name": ("수취인명",),
        "who": ("주문접수처명", "주문접수처"), "printed": ("출력여부",), "shipped": ("우체국접수",), "content": ("대표내용품정보",), "delivery": ("배송진행상태",), "address": ("수취인주소",), "detail": ("수취인상세주소",),
        "phone": ("이동통신", "전화번호"), "tracking": ("등기번호",)}
DEFAULT = {"no": 0, "box": 1, "product": 3, "name": 4}  # 제목 줄 없이 복사했을 때


def load():
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _save(data):
    tmp = DATA.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATA)


def clear():
    DATA.unlink(missing_ok=True)


def parse(text, others=None):
    """복사한 표 → ({소포주문번호: 택배}, 뺀 수 {"2kg", "다른 곳"}, 못 읽은 줄들). others 를 주면 다른 판매처 택배를 거기에 담음.
    주문접수처를 모르는 2kg 은 다른 판매처 주문이라 뺌"""
    import personal
    from sellers import grade, weigh
    got, out, bad, at = {}, {"2kg": 0, "다른 곳": 0}, [], DEFAULT
    for line in (text or "").splitlines():
        cells = [c.strip().strip('"') for c in line.split("\t")]
        if not any(cells) or cells[0].startswith("#"):
            continue
        if any(c in COLS["no"] for c in cells):  # 제목 줄: 칸 순서가 달라도 이름으로 찾음
            at = {k: next((cells.index(n) for n in names if n in cells), None) for k, names in COLS.items()}
            continue
        cell = lambda k: cells[at[k]] if at.get(k) is not None and at[k] < len(cells) else ""
        no, box = cell("no"), re.match(r"(\d+(?:\.\d+)?)\s*kg", cell("box"), re.I)
        try:
            day = f"{datetime.strptime(no[:8], '%Y%m%d'):%Y-%m-%d}" if re.fullmatch(r"\d{18}", no) else ""
        except ValueError:
            day = ""
        who, printed = cell("who"), NOT_YET if cell("printed").startswith("미") else "출력" if cell("printed") else ""
        kg = weigh(float(box.group(1)), cell("content") or cell("product")) if box else 0
        if day and who and "지안" not in who:  # 주문접수처 칸이 있으면 오지안 것만
            out["다른 곳"] += 1
            if others is not None:
                others[no] = {"date": day, "who": personal.NAME if personal.marked(cell("content")) or personal.marked(cell("product")) else who, "weight": f"{kg:g}", "grade": grade(kg, cell("content") or cell("product")), "printed": printed, **{k: cell(k) for k in ("shipped", "delivery") if cell(k)}, **({"sure": True} if cell("content") else {})}
        elif not day or not box:
            bad.append(line.strip())
        elif float(box.group(1)) == 2 and not who:
            out["2kg"] += 1
        else:
            got[no] = {"date": day, "weight": f"{kg:g}", "product": cell("product"), "name": cell("name")}
            more = {"address": f"{cell('address')} {cell('detail')}".strip(), "phone": cell("phone"), "tracking": cell("tracking"),
                    "printed": printed}
            more.update(shipped=cell("shipped"), delivery=cell("delivery"))
            got[no].update({k: v for k, v in more.items() if v})
    return got, out, bad


def _match(rows, listed, pairs=None):
    """앱 기록과 우체국 목록에서 같은 택배(같은 날·같은 이름)를 짝지음 → (목록에만 있는 번호들, 앱에만 있는 기록들)"""
    left = {}
    for r in rows:
        if r.get("personal"):  # 개인 택배는 오지안 목록과 짝짓지 않음
            continue
        left.setdefault(history._plain(r.get("name")), []).append(r)
    only = []
    for no in sorted(listed, key=lambda no: (listed[no].get("shipped") == PRINT_ONLY, listed[no].get("printed") == NOT_YET, no)):  # 실제로 보낸 것부터 짝지음
        x = listed[no]
        same = left.get(history._plain(x["name"]), [])
        day = datetime.strptime(x["date"], "%Y-%m-%d")

        def gap(r):
            return abs((datetime.strptime(r["date"], "%Y-%m-%d") - day).days)
        # 옛 기록은 등록한 날이 아니라 주문이 들어온 날로 적혀 있어 3일까지 같은 것으로 봄
        near = [r for r in same if gap(r) <= (3 if r.get("note") == history.OLD else 0)]
        if near:
            hit = min(near, key=gap)
            same.pop(next(i for i, r in enumerate(same) if r is hit))  # 똑같은 송장이 두 장이어도 바로 그 줄만
            if pairs is not None:
                pairs[id(hit)] = no
        else:
            only.append(no)
    return only, [r for rs in left.values() for r in rs]


def combined(rows, every=False):
    """앱의 접수 기록 + 우체국 목록에만 있는 택배 (접수 기록과 같은 모양, 송장 1장 = 1줄).
    printed(운송장 출력)·shipped(우체국 접수)·tracking(송장번호)은 우체국 목록에서. every=False 면 실제로 보낸 것만 (생산량)"""
    listed, pairs = load(), {}
    only, _ = _match(rows, listed, pairs)
    out = []
    for r in rows:
        x = listed.get(pairs.get(id(r)))
        # 목록과 짝이 맞은 앱 기록은 K번호가 없어도 지안 택배
        out.append(dict(r, receipt=r.get("receipt") or "오지안", printed=x.get("printed", ""), shipped=x.get("shipped", ""), delivery=x.get("delivery", ""),
                        tracking=x.get("tracking", "")) if x else r)
    for no in only:
        x = listed[no]
        out.append(dict({k: "" for k in history.KEEP}, id=no, name=x["name"], qty="1", weight=x["weight"], phone=x.get("phone", ""),
                        address=x.get("address", ""), tracking=x.get("tracking", ""), printed=x.get("printed", ""), shipped=x.get("shipped", ""),
                        delivery=x.get("delivery", ""), memo=re.sub(r"(?<!\S)토마토(?!\S)", "", x["product"]).strip(), source=LISTED, date=x["date"], time="",
                        receipt="오지안", note="우체국 목록에서 넣음"))
    return out if every else sent(out)


def one(r):
    """송장 한 장의 상태"""
    if r.get("shipped") == "접수":
        return "배달완료" if r.get("delivery") == "배달완료" else "보냄"
    if r.get("printed") == NOT_YET:
        return NOT_YET
    return "출력만" if r.get("shipped") == PRINT_ONLY else "출력" if r.get("printed") else "확인 전"


def sent(rows):
    """실제로 보낸 것만. 우체국에서 아직 확인하지 못한 것은 보낸 것으로 봄"""
    return [r for r in rows if one(r) not in (NOT_YET, "출력만")]


def state(recs):
    """주문 한 건의 송장들 → 상태. 송장마다 다르면 '1장 출력만' 처럼 덜 된 것을 보임"""
    got = [one(r) for r in recs]
    worst = min(got, key=(NOT_YET, "출력만", "확인 전", "출력", "보냄", "배달완료").index)
    return worst if len(set(got)) == 1 else f"{got.count(worst)}장 {worst}"


def add(text, rows, whole=None):
    """붙여넣은 목록을 저장하고 결과를 글로 (같은 목록을 다시 넣어도 두 번 더하지 않음). whole: 우체국에서 찾아온 목록의 첫날"""
    import daylist
    import sellers
    others = {}
    got, skip, bad = parse(text, others)
    sellers.add(others, whole)
    apart = f"다른 판매처 택배 {len(others)}건은 [판매처별 실적] 에 따로 모았어요."
    why = re.search(r"^#접수확인\t(.*)", text or "", re.M)
    if not got and any(skip.values()):
        return ("지안 택배가 없는 목록이에요. " + (apart if others else "(다른 판매처 택배예요)")) + (f"\n⚠️ {NO_CHECK}: {why.group(1)}" if why else "")
    if not got:
        return "넣을 택배를 찾지 못했어요. 엑셀에서 소포주문번호·포장박스명·초소형구분·상품명·수취인명 칸을 제목까지 복사해 주세요."
    data = load()
    if whole and got:  # 찾아온 기간 전체 목록: 우체국에서 지운 미출력 건은 여기서도 지움
        for no in [no for no, x in data.items() if x.get("printed") == NOT_YET and no not in got and x["date"] >= f"{whole}"]:
            del data[no]
    new = sum(no not in data for no in got)
    for no, x in got.items():
        if data.get(no, {}).get("shipped") == "접수":
            x["shipped"] = "접수"
        data[no] = {**data.get(no, {}), **x}  # 먼저 넣은 주소·전화번호는 남김
    _save(data)
    only, extra = _match(rows, data)
    out = [f"{len(got)}건을 읽었어요 (새로 넣은 것 {new}건)."]
    dup = sum(no not in only for no in got)
    if dup:
        out.append(f"{dup}건은 앱에도 있는 택배라 한 번만 세요.")
    if skip["2kg"]:
        out.append(f"2kg {skip['2kg']}건은 다른 판매처 주문이라 뺐어요.")
    if skip["다른 곳"]:
        out.append(apart)
    yet = sum(x.get("printed") == NOT_YET for x in got.values())
    if yet:
        out.append(f"아직 운송장을 출력하지 않은 {yet}건은 목록에 '미출력' 으로 보이고, 생산량에는 세지 않아요.")
    went, only_printed = (sum(x.get("shipped") == k for x in got.values()) for k in ("접수", PRINT_ONLY))
    if went or only_printed:
        out.append(f"우체국 접수현황과 맞춰 보니 실제로 보낸 것 {went}건" + (f", 운송장만 출력한 것 {only_printed}건이에요 (생산량에는 세지 않아요)." if only_printed else "이에요."))
    if why:
        out.append(f"⚠️ {NO_CHECK}: {why.group(1)}")
    lost = re.search(r"^#다른접수처\t(.*)", text, re.M)
    if lost:
        out.append(f"⚠️ K번호가 있는데 주문접수처가 오지안이 아닌 택배가 있어요. {lost.group(1)}. 지안 택배가 맞는지 확인해 주세요 (생산량에는 안 들어 있어요).")
    if bad:
        out.append(f"⚠️ 읽지 못한 줄 {len(bad)}개: {bad[0][:40]}")
    days = {x["date"] for x in got.values()}
    extra = [r for r in extra if r["date"] in days and daylist.is_jian(r)]
    if extra:
        when = ", ".join(sorted({r["date"][5:] for r in extra}))
        out.append(f"⚠️ 앱에는 있는데 이 목록에 없는 송장이 {len(extra)}장 있어요 ({when}). 우체국에서 지운 것인지 확인해 주세요. 생산량에는 들어 있어요.")
    return "\n".join(out)
