// 로그인된 ego lite 프로필로 모바일 네이버 홈피드(추천 탭) 한 세션을 끝까지 넘겨 원본 JSON을 저장한다.
// collect.py가 __OUT__, __PAGES__, __SPACE__ 자리를 채워 `ego-browser nodejs`의 stdin으로 넘긴다.
// - 공개 페이지(m.naver.com)만 연다. 로그인·인증 화면이 나오면 아무것도 입력하지 않고 멈춘다.
// - 쿠키·토큰은 파일이나 로그에 남기지 않는다. 저장하는 것은 피드 응답 본문뿐이다.
const fs = await import("node:fs/promises");
const OUT = "__OUT__";
const MAX_PAGES = Number("__PAGES__");
const SPACE = "__SPACE__";
const UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1";

const entry = (await listTaskSpaces()).find((s) => s.name === SPACE);
const task = !entry
  ? await createTaskSpace(SPACE)
  : entry.ownership === "user"
    ? await claimTaskSpace(SPACE)
    : await useTaskSpace(SPACE);
const page = task.page("p1");
await page.cdp("Emulation.setUserAgentOverride", { userAgent: UA });
await page.cdp("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
await page.goto("https://m.naver.com/");
const loggedIn = await page.evaluate(() => /로그아웃/.test(document.body.innerText));

const pages = [];
let params = "page=1&pullToRefresh=0";
let error = null;
for (let i = 0; i < MAX_PAGES; i++) {
  const r = await page.fetch(`/nvhaproxy_craft/v1/homefeed/mainHomefeed/1/feeds?${params}`, { timeout: 15000 });
  if (!r.ok) { error = `HTTP ${r.status}`; break; }
  let d;
  try { d = JSON.parse(r.body); } catch (e) { error = "JSON 아님"; break; }
  pages.push(d);
  const pi = d.pageInfo || {};
  if (!pi.hasNext) break;
  const sid = (d.feedInfo || {}).sessionId;
  params = new URLSearchParams({
    sessionId: sid, page: String(pi.page + 1), pullToRefresh: "0", nextCursor: String(pi.nextCursor),
    adAfterCardsCount: String(pi.adAfterCardsCount ?? 0), adNextSeq: String(pi.adNextSeq ?? 0),
  }).toString();
  await new Promise((res) => setTimeout(res, 1500 + Math.random() * 1000)); // 사이트 부담을 줄이는 간격
}
await fs.writeFile(OUT, JSON.stringify({ logged_in: loggedIn, error, pages }), "utf8");
console.log(JSON.stringify({ ok: !error, logged_in: loggedIn, pages: pages.length, error }));
await task.finish({ keep: [] });
