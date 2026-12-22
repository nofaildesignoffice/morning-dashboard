"""편집 단계 보조: 후보 기사 본문을 PC에서 직접 읽어온다 (WebFetch가 막히는 국내 언론·Google News 대응).
사용: python pipeline/read.py <date> c001 c014 ...   또는   python pipeline/read.py <date> https://...
출력: 후보별 {id, url, resolved_url, ok, published_meta, text(최대 3500자)} JSON
"""
import json, re, sys, html
from pathlib import Path
import requests

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept-Language": "ko,en;q=0.8"}


def gnews_resolve(url):
    if "news.google.com" not in url:
        return url
    try:
        sys.argv = sys.argv[:1] + ["1900-01-01"]  # fetch 모듈 import 시 부작용 방지용 날짜
        import fetch  # noqa
        return fetch._gnews_decode(url) or url
    except Exception:
        return url


def meta(page, *names):
    for n in names:
        m = re.search(r'<meta[^>]+(?:property|name|itemprop)=["\']' + re.escape(n) + r'["\'][^>]*content=["\']([^"\']+)', page, re.I) \
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name|itemprop)=["\']' + re.escape(n) + r'["\']', page, re.I)
        if m:
            return html.unescape(m.group(1)).strip()
    return None


def extract(page):
    page = re.sub(r"(?is)<(script|style|noscript|nav|footer|header|aside|form)[^>]*>.*?</\1>", " ", page)
    body = None
    for pat in (r'(?is)<article[^>]*>(.*?)</article>', r'(?is)<div[^>]+(?:id|class)=["\'][^"\']*(?:article|news_body|newsct|story|content-body|art_txt|article-body)[^"\']*["\'][^>]*>(.*)'):
        m = re.search(pat, page)
        if m:
            body = m.group(1)
            break
    body = body or page
    paras = [html.unescape(re.sub(r"<[^>]+>", " ", p)) for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", body)]
    paras = [re.sub(r"\s+", " ", p).strip() for p in paras]
    text = "\n".join(p for p in paras if len(p) > 25)
    if len(text) < 200:  # <p>가 없는 기사(국내 일부 언론: <br> 본문)
        t = re.sub(r"(?is)<br\s*/?>", "\n", body)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
        lines = [re.sub(r"[ \t]+", " ", l).strip() for l in t.splitlines()]
        text = "\n".join(l for l in lines if len(l) > 25)
    return text


def read(url):
    real = gnews_resolve(url)
    out = {"url": url, "resolved_url": real, "ok": False}
    try:
        r = requests.get(real, headers=UA, timeout=20, allow_redirects=True)
        r.encoding = r.apparent_encoding if (not r.encoding or r.encoding.lower() == "iso-8859-1") else r.encoding
        page = r.text
        out.update({
            "status": r.status_code, "final_url": r.url,
            "title_meta": meta(page, "og:title", "twitter:title"),
            "published_meta": meta(page, "article:published_time", "og:article:published_time", "datePublished", "pubdate", "publish-date", "date"),
            "description": meta(page, "og:description", "description"),
        })
        text = extract(page)
        out["text"] = text[:3500]
        out["ok"] = r.status_code == 200 and len(text) > 150
    except Exception as e:
        out["error"] = str(e)[:200]
    return out


def main():
    date, keys = sys.argv[1], sys.argv[2:]
    cands = {}
    p = ROOT / "work" / date / "candidates.json"
    if p.exists():
        for items in json.loads(p.read_text(encoding="utf-8"))["sections"].values():
            for c in items:
                cands[c["id"]] = c
    res = []
    for k in keys:
        url = cands[k]["url"] if k in cands else k
        r = read(url)
        r["id"] = k
        res.append(r)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
