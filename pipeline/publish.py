"""4단계: 검증된 draft를 발행본으로 옮기고 기억(seen)·목록(index)을 갱신한다. git push는 run.sh가 한다.
사용: python pipeline/publish.py [YYYY-MM-DD]
"""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KST = timezone(timedelta(hours=9))
DATE = sys.argv[1] if len(sys.argv) > 1 else datetime.now(KST).strftime("%Y-%m-%d")
WORK = ROOT / "work" / DATE
NEWS = ROOT / "news"
KEEP_DAYS, SEEN_DAYS = 90, 14

draft = json.loads((WORK / "draft.json").read_text(encoding="utf-8"))
cand = json.loads((WORK / "candidates.json").read_text(encoding="utf-8"))
social_p = WORK / "social.json"
social = json.loads(social_p.read_text(encoding="utf-8")) if social_p.exists() else {}
draft["coverage"] = {**cand.get("coverage", {}), **social.get("coverage", {})}
for s in draft["sections"]:
    for it in s["items"]:
        it.pop("cid", None)
(NEWS / f"{DATE}.json").write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")

# index + 90일 정리
cutoff = (datetime.strptime(DATE, "%Y-%m-%d") - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
idx_p = NEWS / "index.json"
dates = set(json.loads(idx_p.read_text(encoding="utf-8")).get("dates", [])) if idx_p.exists() else set()
dates.add(DATE)
for d in [d for d in dates if d < cutoff]:
    dates.discard(d)
    (NEWS / f"{d}.json").unlink(missing_ok=True)
idx_p.write_text(json.dumps({"dates": sorted(dates, reverse=True)}, ensure_ascii=False), encoding="utf-8")

# 14일 기억
seen_p = ROOT / "state" / "seen.json"
seen_p.parent.mkdir(exist_ok=True)
seen = json.loads(seen_p.read_text(encoding="utf-8")) if seen_p.exists() else {"urls": {}, "slugs": {}}
for s in draft["sections"]:
    for it in s["items"]:
        seen["urls"][it["url"]] = DATE
        seen["slugs"][it["slug"]] = {"date": DATE, "title": it["title"]}
for v in draft.get("voices", []):
    seen["urls"][v["url"]] = DATE
old = (datetime.strptime(DATE, "%Y-%m-%d") - timedelta(days=SEEN_DAYS)).strftime("%Y-%m-%d")
seen["urls"] = {u: d for u, d in seen["urls"].items() if d >= old}
seen["slugs"] = {k: v for k, v in seen["slugs"].items() if v["date"] >= old}
seen_p.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"[publish] news/{DATE}.json 작성, index {len(dates)}개 호, seen {len(seen['urls'])} URL")
