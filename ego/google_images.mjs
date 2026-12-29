// Stage 06 — 구글 이미지 검색으로 후보 수집 (ego-browser nodejs 1라운드, 단순 방식)
// 실행: stages/stage06_images/search.py 가 이 파일 앞에 `const PLAN = "<plan.json 절대경로>";`를 붙여 stdin으로 넘긴다.
//
// plan.json: { space, out_dir, results, delay_ms, per_query, per_page,
//              queries: [{ slot, q }] }
// 흐름: 쿼리마다 구글 이미지(udm=2) 결과에서 출처 페이지(data-lpage) 상위 per_query개
//       → 출처 페이지를 열어 og:image + 본문 큰 사진(jpg/webp, 가로 500px 이상, 배너 비율 제외) per_page장 저장
// 결과: { queries: [{ slot, q, pages: [{ page_url, site, title, images: [{ file, src, width, height }] }], error }] }

const fs = await import("node:fs/promises");
const path = await import("node:path");
const plan = JSON.parse(await fs.readFile(PLAN, "utf-8"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const spaces = await listTaskSpaces();
const task = spaces.find((s) => s.name === plan.space) ? await useTaskSpace(plan.space) : await createTaskSpace(plan.space);
const page = task.page("p1");
await fs.mkdir(plan.out_dir, { recursive: true });

const seenPages = new Set();
const seenSrc = new Set();
const results = { queries: [] };
let n = 0;

for (const item of plan.queries) {
  const row = { slot: item.slot, q: item.q, pages: [], error: null };
  results.queries.push(row);
  try {
    await page.goto("https://www.google.com/search?udm=2&q=" + encodeURIComponent(item.q));
    await page.waitForFunction(() => document.querySelectorAll("div[data-lpage]").length > 0, undefined, { timeout: 10000 }).catch(() => {});
    const hits = await page.evaluate(() => [...document.querySelectorAll("div[data-lpage][data-docid]")]
      .map((d) => ({ url: d.getAttribute("data-lpage"), title: (d.innerText || "").split("\n").filter(Boolean).slice(-2).join(" · ").slice(0, 120) })));
    const pages = [];
    for (const h of hits) {
      const key = (h.url || "").split("#")[0];
      if (!key || seenPages.has(key)) continue;
      seenPages.add(key);
      pages.push(h);
      if (pages.length >= (plan.per_query || 5)) break;
    }
    for (const h of pages) {
      await sleep(plan.delay_ms || 1500);
      const rec = { page_url: h.url, site: new URL(h.url).hostname.replace(/^www\./, ""), title: h.title, images: [] };
      row.pages.push(rec);
      try {
        await page.goto(h.url);
        const found = await page.evaluate(() => {
          const og = document.querySelector("meta[property='og:image']")?.content || "";
          const imgs = [...document.querySelectorAll("img")]
            .filter((i) => i.naturalWidth >= 500 && i.naturalHeight / i.naturalWidth > 0.4 && !/\.(png|gif|svg)(\?|$)/i.test(i.src))
            .map((i) => ({ src: i.currentSrc || i.src, width: i.naturalWidth, height: i.naturalHeight }));
          const title = document.querySelector("meta[property='og:title']")?.content || document.title;
          return { og, imgs, title };
        });
        rec.title = (found.title || rec.title).slice(0, 120);
        const list = [];
        if (found.og) list.push({ src: found.og, width: null, height: null });
        list.push(...found.imgs);
        for (const im of list) {
          if (rec.images.length >= (plan.per_page || 3)) break;
          const base = im.src.split("?")[0];
          if (!/^https?:/.test(im.src) || seenSrc.has(base)) continue;
          seenSrc.add(base);
          const file = path.join(plan.out_dir, `g_${String(++n).padStart(3, "0")}.jpg`).replace(/\\/g, "/");
          try {
            const r = await fetch(im.src, { headers: { referer: h.url, "user-agent": "Mozilla/5.0" } });
            const buf = Buffer.from(await r.arrayBuffer());
            if (r.ok && buf.length > 8000) { await fs.writeFile(file, buf); rec.images.push({ file, src: im.src, width: im.width, height: im.height }); }
          } catch { /* 이미지 하나 실패는 건너뜀 */ }
        }
      } catch (e) {
        rec.error = String(e?.message || e).slice(0, 200);
      }
    }
  } catch (e) {
    row.error = String(e?.message || e).slice(0, 300);
  }
  await sleep(plan.delay_ms || 1500);
}

await fs.writeFile(plan.results, JSON.stringify(results, null, 1), "utf-8");
console.log(results.queries.map((q) => `[${q.slot}] ${q.q}: 페이지 ${q.pages.length}, 이미지 ${q.pages.reduce((a, p) => a + p.images.length, 0)}${q.error ? ", 오류 " + q.error : ""}`).join("\n"));
await task.finish({ keep: [] });
