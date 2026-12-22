"""3단계: 결정적 검증. draft.json이 규칙을 어기면 발행을 막는다.
사용: python pipeline/validate.py [YYYY-MM-DD]   (종료코드 0 = 통과)
"""
import json, re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KST = timezone(timedelta(hours=9))
DATE = sys.argv[1] if len(sys.argv) > 1 else datetime.now(KST).strftime("%Y-%m-%d")
WORK = ROOT / "work" / DATE
ORDER = ["kr", "global", "ai", "china", "physical", "musk"]
TYPES = {"official", "news", "community", "video", "person"}
errs = []


def err(msg):
    errs.append(msg)


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


try:
    draft = json.loads((WORK / "draft.json").read_text(encoding="utf-8"))
except Exception as e:
    print(f"[validate] draft.json을 읽을 수 없음: {e}")
    sys.exit(1)

cand = json.loads((WORK / "candidates.json").read_text(encoding="utf-8"))
social_p = WORK / "social.json"
social = json.loads(social_p.read_text(encoding="utf-8")) if social_p.exists() else {"reddit": [], "x": []}
src = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))

allowed = set()
for items in cand["sections"].values():
    for c in items:
        allowed.add(c["url"])
        for a in c.get("also_reported_by", []):
            allowed.add(a["url"])
        if c.get("discussion"):
            allowed.add(c["discussion"])
for r in social.get("reddit", []):
    allowed.add(r["url"])
    if r.get("link"):
        allowed.add(r["link"])
x_text = {x["url"]: norm(x["text"]) + " " + norm(x.get("quoted")) for x in social.get("x", [])}
allowed |= set(x_text)

if draft.get("date") != DATE:
    err(f"date가 {DATE}가 아님: {draft.get('date')}")
brief = draft.get("brief")
if not (isinstance(brief, list) and len(brief) == 3 and all(isinstance(b, str) and b.strip() for b in brief)):
    err("brief는 비어 있지 않은 문장 3개여야 함")

secs = draft.get("sections", [])
if [s.get("key") for s in secs] != ORDER:
    err(f"sections 순서/구성이 {ORDER}와 다름: {[s.get('key') for s in secs]}")

seen_urls, seen_slugs, total = set(), set(), 0
for s in secs:
    key = s.get("key")
    cap = src["sections"].get(key, {}).get("cap", 6)
    items = s.get("items", [])
    total += len(items)
    if len(items) > cap:
        err(f"[{key}] {len(items)}건 > cap {cap}")
    for i, it in enumerate(items):
        tag = f"[{key}#{i + 1}]"
        for f in ("title", "summary", "why", "source", "url", "slug", "type"):
            if not str(it.get(f, "")).strip():
                err(f"{tag} '{f}' 비어 있음")
        if it.get("type") not in TYPES:
            err(f"{tag} type 잘못됨: {it.get('type')}")
        if not isinstance(it.get("score"), (int, float)) or it["score"] < 6:
            err(f"{tag} score는 6 이상 숫자여야 함")
        if it.get("url") not in allowed:
            err(f"{tag} 수집되지 않은 URL(지어냈거나 변형됨): {it.get('url')}")
        if it.get("url") in seen_urls:
            err(f"{tag} 같은 URL 중복")
        if it.get("slug") in seen_slugs:
            err(f"{tag} 같은 사건(slug) 중복: {it.get('slug')}")
        seen_urls.add(it.get("url"))
        seen_slugs.add(it.get("slug"))
        if "[예시]" in json.dumps(it, ensure_ascii=False):
            err(f"{tag} 예시 데이터가 섞임")

if total < 6:
    err(f"전체 뉴스가 {total}건뿐임(최소 6건)")

for i, v in enumerate(draft.get("voices", [])):
    tag = f"[voice#{i + 1}]"
    for f in ("person", "role", "quote", "original", "url"):
        if not str(v.get(f, "")).strip():
            err(f"{tag} '{f}' 비어 있음")
    if v.get("url") not in allowed:
        err(f"{tag} 수집되지 않은 URL: {v.get('url')}")
    elif v["url"] in x_text:
        o = norm(v.get("original")).rstrip(".…")
        if o and o not in x_text[v["url"]]:
            err(f"{tag} original이 X 원문과 글자 그대로 일치하지 않음 (발언 조작 금지)")

if errs:
    print(f"[validate] 실패 {len(errs)}건")
    for e in errs:
        print(" -", e)
    sys.exit(1)
print(f"[validate] 통과: 뉴스 {total}건, 발언 {len(draft.get('voices', []))}건")
