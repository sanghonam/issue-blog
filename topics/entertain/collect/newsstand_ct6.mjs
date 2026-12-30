// Stage 01 Step 3 (연예 수집기): 뉴스스탠드 스포츠/연예(ct6) 수집 (ego-browser 스크립트)
//
// 실행:
//   ego-browser nodejs -e "await import('file:///C:/Users/biosi/OneDrive/바탕 화면/issue_blog/topics/entertain/collect/newsstand_ct6.mjs')"
//
// 하는 일:
//   1. https://newsstand.naver.com/?list=ct6 열기 (언론사 패널 3곳이 iframe으로 렌더됨)
//   2. 각 패널의 iframe에서 언론사명 + 기사 링크/제목 추출
//   3. page.reload()로 다른 언론사 세트를 ROUNDS회 순회, URL 기준 중복 제거
//   4. data/cache/entertain/news/{KST 오늘}/newsstand_ct6.json 저장
//      { collected_at, date, rounds, items: [{title, press, url}] }
//   - 이미지/썸네일은 저장하지 않음(제목·언론사·링크만)
//   - news.py의 collect_news()가 settings.news.newsstand_ct6=true 일 때 이 파일을 읽어 병합

import { fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs/promises";

const ROUNDS = 2; // sources.yaml settings.news.newsstand_rounds 기본값
const URL = "https://newsstand.naver.com/?list=ct6";

const here = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(here, "..", "..", ".."); // topics/entertain/collect → 프로젝트 루트 (2026-12-30 옮김)
const nowKst = new Date(Date.now() + 9 * 60 * 60 * 1000);
const date = nowKst.toISOString().slice(0, 10); // YYYY-MM-DD (KST)
const outDir = path.join(projectRoot, "data", "cache", "entertain", "news", date); // 주제별 캐시 (DESIGN §9.7)
const outFile = path.join(outDir, "newsstand_ct6.json");

function kstIso() {
  return new Date(Date.now() + 9 * 60 * 60 * 1000).toISOString().replace(/\.\d+Z$/, "+09:00");
}

function waitForPanels(page) {
  return page.waitForFunction(
    () => {
      const frames = [...document.querySelectorAll("iframe.ifr_arc")];
      if (frames.length === 0) return false;
      return frames.every((f) => {
        try {
          const doc = f.contentDocument;
          return (
            !!doc &&
            doc.readyState === "complete" &&
            !!doc.body &&
            doc.body.querySelectorAll("a[href]").length > 0
          );
        } catch (e) {
          return false;
        }
      });
    },
    undefined,
    { timeout: 25000 },
  );
}

function extractItems(page) {
  return page.evaluate(() => {
    const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
    const SKIP_TEXT =
      /^(구독하기|구독|사이트 바로가기|이용자 한마디|소셜보내기|기사제보|광고|로그인|회원가입|더보기|전체보기)$/;
    const SKIP_HOST = /(facebook\.com|twitter\.com|band\.us|cafe\.naver\.com)/i;
    const items = [];

    for (const panel of document.querySelectorAll(".panel")) {
      const iframe = panel.querySelector("iframe.ifr_arc");
      if (!iframe) continue;
      let doc = null;
      try {
        doc = iframe.contentDocument;
      } catch (e) {
        continue;
      }
      if (!doc) continue;

      // 언론사명: 패널 h3 로고 링크의 onclick 인자('SBS연예뉴스') 또는 로고 img alt
      const logo = panel.querySelector("h3 a");
      let press = "";
      const onclick = (logo && logo.getAttribute("onclick")) || "";
      const m = onclick.match(/onClickLogo\([^,]+,\s*[^,]+,\s*'([^']+)'\)/);
      if (m) press = m[1];
      if (!press && logo) {
        const img = logo.querySelector("img");
        press = img ? clean(img.getAttribute("alt")) : "";
      }
      const logoHref = logo ? logo.href : "";

      // 같은 URL이 여러 번 나오면(이미지 링크+제목 링크) 가장 긴 텍스트를 제목으로
      const best = new Map();
      for (const a of doc.querySelectorAll("a[href]")) {
        const href = a.href;
        if (!/^https?:\/\//i.test(href)) continue;
        if (/newsstand\.naver\.com/i.test(href)) continue;
        if (SKIP_HOST.test(href)) continue;
        if (href === logoHref) continue;
        // 기사 ID(4자리 이상 숫자)가 없는 사이트 루트·섹션·언어 전환 링크 제외
        try {
          const u = new URL(href);
          if (u.pathname === "/" || u.pathname === "") continue;
          if (!/\d{4,}/.test(u.pathname + u.search)) continue;
        } catch (e) {
          continue;
        }
        let text = clean(a.textContent);
        if (text.length < 2) {
          const img = a.querySelector("img");
          text = img ? clean(img.getAttribute("alt")) : "";
        }
        if (text.length < 4) continue;
        if (SKIP_TEXT.test(text)) continue;
        text = text.replace(/\s*[…\.]{1,3}$/, "").trim(); // 화면에서 잘린 말줄임 제거
        if (text.length < 4) continue;
        const prev = best.get(href);
        if (!prev || text.length > prev.length) best.set(href, text);
      }
      for (const [url, title] of best) items.push({ title, press, url });
    }
    return items;
  });
}

const spaceName = "newsstand-ct6-" + Date.now();
const task = await createTaskSpace(spaceName);
const page = task.page("p1");
const seen = new Map();

await page.goto(URL);
for (let round = 0; round < ROUNDS; round++) {
  if (round > 0) await page.reload();
  await waitForPanels(page);
  const roundItems = await extractItems(page);
  let added = 0;
  for (const it of roundItems) {
    if (!seen.has(it.url)) {
      seen.set(it.url, it);
      added++;
    }
  }
  console.log(`round ${round + 1}/${ROUNDS}: ${roundItems.length} items, +${added} new (total ${seen.size})`);
}

const payload = {
  collected_at: kstIso(),
  date,
  rounds: ROUNDS,
  items: [...seen.values()],
};
await fs.mkdir(outDir, { recursive: true });
await fs.writeFile(outFile, JSON.stringify(payload, null, 2), "utf8");
console.log(`saved ${payload.items.length} items -> ${outFile}`);

await task.finish({ keep: [] });
