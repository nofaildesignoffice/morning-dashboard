// 2단계: 에고라이트(로그인된 브라우저)로 레딧 인기글 · X 리더 게시물 수집.
// 실행: ego-browser nodejs -e "await import('file:///C:/.../pipeline/social.mjs')"
// 계정 보호: 하루 1회, sources.json에 등록된 계정만 읽기. 클릭·좋아요·팔로우 등 쓰기 행동 없음.
const fs = await import("node:fs/promises");
const ROOT = new URL("..", import.meta.url);
const SRC = JSON.parse(await fs.readFile(new URL("sources.json", ROOT), "utf8"));
const kst = new Date(Date.now() + 9 * 3600e3);
const TODAY = kst.toISOString().slice(0, 10);
const WORK = new URL(`work/${TODAY}/`, ROOT);
await fs.mkdir(WORK, { recursive: true });
const LOOKBACK_MS = (SRC.lookback_hours || 36) * 3600e3;
const out = { date: TODAY, reddit: [], x: [], coverage: {} };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const NAME = `newsletter social ${TODAY}`;
const existing = (await listTaskSpaces()).find((s) => s.name === NAME);
const task = existing ? await useTaskSpace(NAME) : await createTaskSpace(NAME);
const page = task.page("p1");

try {
  // ---------- Reddit (로그인 없이 일반 화면 DOM) ----------
  for (const r of SRC.reddit || []) {
    try {
      await page.goto(`https://www.reddit.com/r/${r.sub}/top/?t=day`);
      await page.waitForFunction(() => document.querySelectorAll("shreddit-post").length > 0, undefined, { timeout: 15000 });
      const posts = await page.evaluate(() => [...document.querySelectorAll("shreddit-post")].map((p) => ({
        title: p.getAttribute("post-title"), score: +p.getAttribute("score"), comments: +p.getAttribute("comment-count"),
        ts: p.getAttribute("created-timestamp"), permalink: p.getAttribute("permalink"), href: p.getAttribute("content-href"),
        promoted: p.hasAttribute("is-promoted") || p.getAttribute("post-type") === "promoted",
        text: (p.querySelector('[slot="text-body"]')?.innerText || "").slice(0, 500),
      })));
      const keep = posts.filter((p) => p.title && p.score >= r.min_score && !p.promoted && Date.now() - Date.parse(p.ts) <= LOOKBACK_MS);
      for (const p of keep) {
        out.reddit.push({ section: r.section, sub: r.sub, why_source: r.why, title: p.title,
          url: `https://www.reddit.com${p.permalink}`, link: p.href && !p.href.includes("redd.it") && !p.href.includes("reddit.com") ? p.href : null,
          score: p.score, comments: p.comments, published: new Date(Date.parse(p.ts)).toISOString(), snippet: p.text });
      }
      out.coverage[`r/${r.sub}`] = `ok(${keep.length})`;
    } catch (e) { out.coverage[`r/${r.sub}`] = `failed(${String(e.message).slice(0, 60)})`; }
    await sleep(2000);
  }

  // ---------- X (게시물 ID로 작성 시각 계산: snowflake) ----------
  for (const a of SRC.x_accounts || []) {
    try {
      await page.goto(`https://x.com/${a.handle}`);
      const ok = await page.waitForFunction(() => document.querySelectorAll('a[id$="-time"]').length > 1, undefined, { timeout: 20000 }).catch(() => false);
      if (!ok) { out.coverage[`@${a.handle}`] = "failed(no posts loaded)"; continue; }
      const posts = await page.evaluate(() => [...document.querySelectorAll("article")]
        .filter((ar) => !ar.parentElement.closest("article"))
        .slice(0, 12).map((ar) => {
          const t = [...ar.querySelectorAll('a[id$="-time"]')].find((x) => !x.closest("article article"));
          const txt = [...ar.querySelectorAll('span[id$="-text"]')].find((x) => !x.closest("article article"));
          const quoted = ar.querySelector("article article span[id$='-text']")?.innerText || "";
          return { href: t?.getAttribute("href") || "", text: txt?.innerText || "", quoted, pinned: /고정됨|Pinned/.test(ar.innerText.slice(0, 80)) };
        }));
      const fresh = [];
      for (const p of posts) {
        const m = p.href.match(/^\/([^/]+)\/status\/(\d+)/);
        if (!m || !p.text || p.pinned) continue;
        if (m[1].toLowerCase() !== a.handle.toLowerCase()) continue; // 리포스트 제외
        const ms = Number((BigInt(m[2]) >> 22n) + 1288834974657n);
        if (Date.now() - ms > LOOKBACK_MS) continue;
        fresh.push({ section: a.section, handle: a.handle, person: a.name, role: a.role, text: p.text,
          quoted: p.quoted || null, url: `https://x.com${p.href}`, published: new Date(ms).toISOString() });
      }
      out.x.push(...fresh);
      out.coverage[`@${a.handle}`] = `ok(${fresh.length})`;
    } catch (e) { out.coverage[`@${a.handle}`] = `failed(${String(e.message).slice(0, 60)})`; }
    await sleep(2500 + Math.random() * 2500);
  }
} finally {
  await task.finish({ keep: [] }).catch(() => {});
  await fs.writeFile(new URL("social.json", WORK), JSON.stringify(out, null, 1), "utf8");
  console.log(`[social] reddit=${out.reddit.length} x=${out.x.length}`);
  console.log("[social] coverage", JSON.stringify(out.coverage));
}
