// Stage 06 — 구글 이미지 검색으로 후보 수집 (ego-browser nodejs 1라운드)
// 실행: stages/stage06_images/search.py·extract.py 가 이 파일 앞에 `const PLAN = "<plan.json 절대경로>";`를 붙여 stdin으로 넘긴다.
//
// plan.json: { space, out_dir, results, delay_ms, per_query, queries: [{ slot, q }] }
// 흐름 (2026-12-29 변경, 사용자 결정): 검색 결과에 보이는 그 이미지만 쓴다.
//   쿼리마다 구글 이미지(udm=2) 결과를 하나씩 눌러 → 오른쪽 미리보기 창에 뜨는 원본 크기 이미지(img.sFlh5c) 주소를 받아 저장.
//   출처 기사 페이지는 열지 않는다 (예전 방식: 기사를 열고 사진 여러 장을 받아 썸네일과 비교 → 느리고, 썸네일을 못 받으면 버려졌다)
//   미리보기 이미지를 못 받으면 결과 썸네일(작음)로 대신하고 Python이 크기 기준으로 거른다.
// 결과: { queries: [{ slot, q, pages: [{ page_url, site, title, direct: true, images: [{ file, src, width, height, caption }] }], error }] }

const fs = await import("node:fs/promises");
const path = await import("node:path");
const plan = JSON.parse(await fs.readFile(PLAN, "utf-8"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const spaces = await listTaskSpaces();
const task = spaces.find((s) => s.name === plan.space) ? await useTaskSpace(plan.space) : await createTaskSpace(plan.space);
// 검색어를 탭 여러 개에서 동시에 돈다 (2026-12-29 속도 개선: 한 탭 순서대로 → 편당 브라우저 약 3분이었다)
const TABS = Math.max(1, Math.min(plan.tabs || 3, plan.queries.length));
await fs.mkdir(plan.out_dir, { recursive: true });

const seenPages = new Set();
const seenSrc = new Set();
const results = { queries: [] };
let n = 0;

async function save(src, referer, file) {
  const dataUri = /^data:image\/[a-z]+;base64,(.+)$/.exec(src || "");
  try {
    const buf = dataUri ? Buffer.from(dataUri[1], "base64")
      : Buffer.from(await (await fetch(src, { headers: { referer, "user-agent": "Mozilla/5.0" } })).arrayBuffer());
    if (buf.length > 3000) { await fs.writeFile(file, buf); return true; }
  } catch { /* 실패는 건너뜀 */ }
  return false;
}

results.queries = plan.queries.map((item) => ({ slot: item.slot, q: item.q, pages: [], error: null }));

async function runQuery(page, tab, k0) {
  const item = plan.queries[k0];
  const row = results.queries[k0];
  try {
    await page.goto("https://www.google.com/search?udm=2&q=" + encodeURIComponent(item.q));
    await page.waitForFunction(() => document.querySelectorAll("div[data-lpage]").length > 0, undefined, { timeout: 10000 }).catch(() => {});
    const total = await page.evaluate(() => document.querySelectorAll("div[data-lpage][data-docid]").length);
    let taken = 0;
    for (let k = 0; k < total && taken < (plan.per_query || 5); k++) {
      const hit = await page.evaluate((k) => {
        const d = document.querySelectorAll("div[data-lpage][data-docid]")[k];
        if (!d) return null;
        d.scrollIntoView({ block: "center" });
        const img = d.querySelector("img");
        return { url: d.getAttribute("data-lpage"), thumb: img?.currentSrc || img?.src || "",
          title: (d.innerText || "").split("\n").filter(Boolean).slice(-2).join(" · ").slice(0, 120) };
      }, k);
      const key = (hit?.url || "").split("#")[0];
      if (!key || seenPages.has(key)) continue;
      seenPages.add(key);
      // 결과를 눌러 미리보기 창을 연다 (같은 화면 오른쪽. 창 안의 '방문' 링크는 누르지 않음 → 새 탭 안 열림)
      const isInsta = /(^|\.)instagram\.com$/.test(new URL(hit.url).hostname);
      const prev = await page.evaluate(() => document.querySelector("img.sFlh5c[jsname='kn3ccd']")?.src || "");
      await page.evaluate((k) => document.querySelectorAll("div[data-lpage][data-docid]")[k]?.querySelector("img")?.click(), k);
      let big = null;
      for (let t = 0; t < (isInsta ? 0 : 20) && !big; t++) {  // 미리보기 원본이 뜰 때까지 최대 약 6초 (인스타는 안 뜨므로 건너뜀)
        await sleep(300);
        big = await page.evaluate((prev) => {
          const im = [...document.querySelectorAll("img.sFlh5c")].find((i) => /^https?:/.test(i.src) && !i.src.includes("encrypted-tbn")
            && i.src !== prev && i.naturalWidth > 0);
          return im ? { src: im.src, width: im.naturalWidth, height: im.naturalHeight, alt: im.alt || "" } : null;
        }, prev);
      }
      // 인스타그램은 구글 미리보기 창에 원본이 안 뜬다(구글 축소본 387px만) → 게시물을 열어 첫 큰 사진(원본 1440px)을 쓴다 (2026-12-29)
      // 게시물 하나 = 사진 주인 한 명이라 기사 페이지와 달리 다른 인물 사진이 섞일 걱정이 적다
      let instaError = null;
      if (!big && isInsta) {
        try {
          tab.postPage = tab.postPage || await task.newPage();
          const postPage = tab.postPage;
          await postPage.goto(hit.url);
          for (let t = 0; t < 10 && !big; t++) {
            await sleep(400);
            big = await postPage.evaluate(() => {
              const im = [...document.querySelectorAll("img")].find((i) => i.naturalWidth >= 500 && /cdninstagram|fbcdn/.test(i.src));
              const cap = (document.querySelector("meta[property='og:title']")?.content || "").replace(/\s+/g, " ").slice(0, 300);
              return im ? { src: im.currentSrc || im.src, width: im.naturalWidth, height: im.naturalHeight, alt: cap || im.alt || "" } : null;
            });
          }
        } catch (e) { instaError = String(e?.message || e).slice(0, 200); }  // 못 열면 썸네일로 대신
      }
      const id = String(++n).padStart(3, "0");
      const rec = { page_url: hit.url, site: new URL(hit.url).hostname.replace(/^www\./, ""), title: big?.alt || hit.title,
        direct: true, images: [], ...(instaError ? { error: instaError } : {}) };
      const src = big?.src || hit.thumb;
      const base = (src || "").split("?")[0];
      if (src && !seenSrc.has(base)) {
        seenSrc.add(base);
        const file = path.join(plan.out_dir, `g_${id}.jpg`).replace(/\\/g, "/");
        if (await save(src, hit.url, file)) {
          rec.images.push({ file, src: src.startsWith("data:") ? "data:thumbnail" : src, width: big?.width || null,
            height: big?.height || null, caption: big?.alt || hit.title, preview: !!big });
        }
      }
      row.pages.push(rec);
      taken++;
      await sleep(plan.delay_ms || 300);
    }
  } catch (e) {
    row.error = String(e?.message || e).slice(0, 300);
  }
}

let next = 0;
async function worker(page) {
  const tab = { postPage: null };  // 인스타 게시물용 탭 (검색 결과 화면은 그대로 둔다). 처음 필요할 때 만든다
  while (next < plan.queries.length) {
    const k0 = next++;
    await runQuery(page, tab, k0);
    await sleep(plan.delay_ms || 300);
  }
}
const pages = [task.page("p1")];
for (let t = 1; t < TABS; t++) pages.push(await task.newPage());
await Promise.all(pages.map((p) => worker(p)));

await fs.writeFile(plan.results, JSON.stringify(results, null, 1), "utf-8");
console.log(results.queries.map((q) => `[${q.slot}] ${q.q}: 결과 ${q.pages.length}, 이미지 ${q.pages.reduce((a, p) => a + p.images.length, 0)}${q.error ? ", 오류 " + q.error : ""}`).join("\n"));
await task.finish({ keep: [] });
