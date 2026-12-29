// Stage 06 Step 3 — 공식 계정 게시물에서 이미지 후보 수집 (ego-browser nodejs 1라운드)
// 설계: docs/DESIGN.md §5 Stage 6 · 실행: stages/stage06_images/run.py 가 이 파일 앞에 `const PLAN = "<plan.json 절대경로>";`를 붙여 stdin으로 넘긴다.
//
// plan.json: { space, out_dir, results, delay_ms,
//              targets: [{ issue_id, name, platform:"instagram", handle, keywords:[], since:ISO, max_scan, max_keep, recent_fallback }] }
// 결과(results): { targets: [{ issue_id, name, handle, scanned, posts:[{ post_url, shortcode, time, caption, match, images:[{file, src, width, height}] }], error }] }
//
// 지키는 것: 게시물 간 delay_ms 간격, 계정당 max_scan개만 열어봄, 로그인 화면이면 중단(로그인은 사용자가 직접).

const fs = await import("node:fs/promises");
const path = await import("node:path");
const plan = JSON.parse(await fs.readFile(PLAN, "utf-8"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const norm = (s) => String(s || "").replace(/\s+/g, "").toLowerCase();

const spaces = await listTaskSpaces();
const task = spaces.find((s) => s.name === plan.space) ? await useTaskSpace(plan.space) : await createTaskSpace(plan.space);
const page = task.page("p1");
await fs.mkdir(plan.out_dir, { recursive: true });

function isLoginWall(url) {
  return /\/accounts\/login|\/challenge\//.test(url);
}

async function readPost() {
  return page.evaluate(() => {
    const meta = (p) => document.querySelector(`meta[property='${p}']`)?.content || "";
    const t = document.querySelector("time[datetime]")?.getAttribute("datetime") || "";
    const imgs = [...document.querySelectorAll("article img, main img")]
      .filter((i) => i.naturalWidth >= 600 && !/profile|s150x150/.test(i.src))
      .map((i) => ({ src: i.currentSrc || i.src, width: i.naturalWidth, height: i.naturalHeight }));
    return { time: t, caption: meta("og:title") + " " + meta("og:description"), og: meta("og:image"), imgs };
  });
}

async function collectCarousel(maxSlides = 5) {
  const seen = new Map();
  for (let k = 0; k < maxSlides; k++) {
    const { imgs } = await readPost();
    imgs.forEach((i) => seen.set(i.src.split("?")[0], i));
    const next = await page.evaluate(() => {
      const b = document.querySelector("button[aria-label='다음'], button[aria-label='Next']");
      if (!b) return false;
      b.click();
      return true;
    });
    if (!next) break;
    await sleep(800);
  }
  return [...seen.values()];
}

const results = { targets: [] };
let stopped = null;
for (const t of plan.targets) {
  const row = { issue_id: t.issue_id, name: t.name, handle: t.handle, scanned: 0, posts: [], error: null };
  results.targets.push(row);
  if (stopped) { row.error = stopped; continue; }
  try {
    await page.goto(`https://www.instagram.com/${t.handle}/`);
    if (isLoginWall(await page.url())) { stopped = row.error = "login_required"; continue; }
    await page.waitForFunction(() => document.querySelectorAll("a[href*='/p/'], a[href*='/reel/']").length > 0, undefined, { timeout: 15000 }).catch(() => {});
    const grab = () => page.evaluate((h) => [...new Set([...document.querySelectorAll("a[href*='/p/'], a[href*='/reel/']")]
      .map((a) => a.href).filter((u) => u.includes(`/${h}/`)))], t.handle);
    let links = await grab();
    for (let k = 0; k < 4 && links.length < (t.max_scan || 12); k++) { // 프로필 격자는 12개씩 로드 → 스크롤로 더 불러옴
      const before = links.length;
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await page.waitForFunction((n) => document.querySelectorAll("a[href*='/p/'], a[href*='/reel/']").length > n, before, { timeout: 6000 }).catch(() => {});
      links = [...new Set([...links, ...(await grab())])];
      if (links.length === before) break;
    }
    // 로그인 없이는 프로필 격자가 12개까지만 보인다 → Google에서 이 계정의 이슈 게시물을 직접 찾아 앞에 붙인다
    if (t.google_query) {
      await sleep(plan.delay_ms || 2500);
      await page.goto("https://www.google.com/search?q=" + encodeURIComponent(t.google_query));
      const found = await page.evaluate((h) => [...document.querySelectorAll("a")].map((a) => a.href)
        .filter((u) => /instagram\.com\/(?:[^/]+\/)?(?:p|reel)\//.test(u)), t.handle);
      const canon = found.map((u) => u.split("?")[0]).map((u) => u.includes(`/${t.handle}/`) ? u
        : u.replace("instagram.com/", `instagram.com/${t.handle}/`)); // /p/ID/ 형태는 열어서 계정을 다시 확인
      links = [...new Set([...canon, ...links])];
    }
    const keys = (t.keywords || []).map(norm).filter(Boolean);
    const since = t.since ? Date.parse(t.since) : 0;
    let old = 0;
    const recent = [];
    for (const url of links.slice(0, t.max_scan || 12)) {
      if (row.posts.filter((p) => p.match).length >= (t.max_keep || 4)) break;
      await sleep(plan.delay_ms || 2500);
      await page.goto(url);
      if (isLoginWall(await page.url())) { stopped = row.error = "login_required"; break; }
      await page.waitForFunction(() => document.querySelector("time[datetime]"), undefined, { timeout: 10000 }).catch(() => {});
      row.scanned++;
      const owner = await page.evaluate(() => (document.querySelector("meta[property='og:url']")?.content || location.href));
      if (!owner.includes(`/${t.handle}/`)) continue; // 다른 계정 게시물이면 버림
      const info = await readPost();
      const ts = Date.parse(info.time || "");
      if (!recent.length && !/\/reel\//.test(url)) recent.push({ url, info }); // 이슈 게시물이 없을 때 쓸 최근 사진 게시물
      if (since && ts && ts < since) { if (++old >= 3) break; continue; } // 고정 게시물 대비 3개 연속 오래되면 중단
      old = 0;
      const match = keys.length > 0 && keys.some((k) => norm(info.caption).includes(k));
      if (!match) continue;
      row.posts.push({ url, info, match: true });
    }
    if (!row.posts.length && t.recent_fallback && recent.length) {
      row.posts.push({ ...recent[0], match: false }); // 이슈 게시물이 없으면 최근 게시물 1개(대표 이미지 후보)
    }
    // 이미지 저장
    for (const p of row.posts) {
      await page.goto(p.url);
      await page.waitForFunction(() => document.querySelector("time[datetime]"), undefined, { timeout: 10000 }).catch(() => {});
      let imgs = /\/reel\//.test(p.url) ? [] : await collectCarousel();
      if (!imgs.length && p.info.og) imgs = [{ src: p.info.og, width: null, height: null }];
      const code = p.url.split("/").filter(Boolean).pop();
      const saved = [];
      for (const [n, im] of imgs.slice(0, 5).entries()) {
        const file = path.join(plan.out_dir, `${t.handle}_${code}_${n + 1}.jpg`).replace(/\\/g, "/");
        let ok = false;
        try { ok = (await page.fetch(im.src, { saveAs: file, timeout: 20000 })).ok; } catch { ok = false; }
        if (!ok) { // CDN이 페이지 fetch를 막으면 Node fetch로 (서명된 공개 URL)
          try {
            const r = await fetch(im.src);
            if (r.ok) { await fs.writeFile(file, Buffer.from(await r.arrayBuffer())); ok = true; }
          } catch { ok = false; }
        }
        if (ok) saved.push({ file, src: im.src, width: im.width, height: im.height });
      }
      Object.assign(p, { post_url: p.url, shortcode: code, time: p.info.time, caption: p.info.caption.slice(0, 500), images: saved });
      delete p.url; delete p.info;
      await sleep(plan.delay_ms || 2500);
    }
  } catch (e) {
    row.error = String(e?.message || e).slice(0, 300);
  }
}

await fs.writeFile(plan.results, JSON.stringify(results, null, 1), "utf-8");
const summary = results.targets.map((r) => `${r.handle}: 열람 ${r.scanned}, 게시물 ${r.posts.length}, 이미지 ${r.posts.reduce((a, p) => a + (p.images?.length || 0), 0)}${r.error ? ", 오류 " + r.error : ""}`);
console.log(summary.join("\n"));
if (stopped === "login_required") {
  await task.handOff();
  console.log("LOGIN_REQUIRED");
} else {
  await task.finish({ keep: [] });
}
