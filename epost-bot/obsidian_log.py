"""송장 기록을 옵시디언 보관함(Vault)에 날짜별 노트로 남깁니다.

- 노트 위치: <보관함>/<노트 폴더, 기본 '송장'>/2026-12-15.md
- 주문이 들어오거나, 고치거나, 우체국 등록이 끝날 때마다 그날 노트를 새로 씁니다.
- 표에서 지운 주문도 기록은 남도록, 프로그램 폴더의 '옵시디언기록.json' 에 모아 둡니다.
"""
import json
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "옵시디언기록.json"
KEEP = ("name", "phone", "zip", "address", "item", "qty", "weight", "memo", "status", "source", "at", "tracking")


def _load():
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cell(v):
    return str(v or "").replace("|", "／").replace("\n", " ").strip()


def _note(day, recs):
    done = [r for r in recs if r.get("status") == "완료"]
    wait = [r for r in recs if r.get("status") != "완료"]
    lines = [
        "---",
        f"date: {day}",
        "tags: [송장]",
        f"주문: {len(recs)}",
        f"완료: {len(done)}",
        f"대기: {len(wait)}",
        "---",
        f"# 송장 기록 {day}",
        "",
        f"> 주문 **{len(recs)}건** · 우체국 등록 완료 **{len(done)}건** · 남은 것 **{len(wait)}건**",
        f"> (송장 자동 출력 프로그램이 자동으로 쓰는 노트예요. 마지막 갱신 {datetime.now():%H:%M})",
        "",
        "| 시각 | 상태 | 받는 분 | 전화 | 주소 | 우편번호 | 상품 | 수량 | 중량(kg) | 메모 | 등록 시각 | 들어온 곳 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in sorted(recs, key=lambda r: r.get("first", "")):
        lines.append("| " + " | ".join(_cell(x) for x in (
            r.get("first", "")[11:16], r.get("status"), r.get("name"), r.get("phone"), r.get("address"),
            r.get("zip"), r.get("item"), r.get("qty"), r.get("weight"), r.get("memo"),
            r.get("done_at", "")[11:16], r.get("source"))) + " |")
    lines.append("")
    return "\n".join(lines)


def sync(orders, vault, folder="송장"):
    """지금 표의 주문들을 기록에 반영하고, 바뀐 날짜의 노트를 다시 씁니다. 성공하면 쓴 노트 수."""
    if not vault:
        return 0
    vault = Path(vault)
    if not vault.is_dir():
        raise FileNotFoundError(f"옵시디언 보관함 폴더가 없어요: {vault}")
    data = _load()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    changed = set()
    for o in orders:
        oid = str(o.get("id") or "")
        if not oid:
            continue
        old = data.get(oid, {})
        rec = dict(old)
        rec.update({k: o.get(k, "") for k in KEEP})
        rec.setdefault("first", now)
        if rec.get("status") == "완료" and not rec.get("done_at"):
            rec["done_at"] = now
        if rec != old:
            data[oid] = rec
            changed.add(rec["first"][:10])
    if not changed:
        return 0
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    out = vault / (folder or "송장")
    out.mkdir(parents=True, exist_ok=True)
    for day in changed:
        recs = [r for r in data.values() if r.get("first", "")[:10] == day]
        (out / f"{day}.md").write_text(_note(day, recs), encoding="utf-8")
    return len(changed)


def today_note(vault, folder="송장"):
    return Path(vault) / (folder or "송장") / f"{datetime.now():%Y-%m-%d}.md"
