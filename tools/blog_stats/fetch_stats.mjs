// 블로그 통계 받기 — 계정 1개의 ego lite 프로필로 네이버 블로그 통계 JSON을 읽어 파일로 쓴다.
//
// 실행: tools/blog_stats/report.py가 JOB을 넣은 작은 스크립트를 만들어 `ego-browser nodejs < 그 스크립트`로 부른다.
// JOB = { space, profileId, blogId, dates: ["YYYY-MM-DD", ...], uvStarts: ["YYYY-MM-DD", ...], live: [글번호...], today, resultPath }
//   live: 지금까지 누적 조회·공감을 받을 글 (Step 10, 우리가 발행한 글)
//   dates: daily/cv·rank/like를 받을 날짜 / uvStarts: visit/uv를 부를 날짜(한 번에 그날부터 15일 전까지 옴)
// 결과: { status: "ok" | "login_required" | "error", blogId, days: { 날짜: { daily, like, posts, rank } }, uv: [응답...], relation: [응답...], error? }
// 규칙: 읽기만 한다. 로그인은 하지 않는다(풀려 있으면 login_required로 끝냄).
const JOB = globalThis.JOB;
if (!JOB) throw new Error("JOB 없음: report.py로 실행하세요");
const fs = await import("node:fs/promises");

const result = { status: "error", blogId: JOB.blogId, days: {}, uv: [], relation: [], live: {}, startedAt: new Date().toISOString() };
const save = async () => {
  result.endedAt = new Date().toISOString();
  await fs.writeFile(JOB.resultPath, JSON.stringify(result), "utf8");
};

const task = await createTaskSpace(JOB.space, { profileId: JOB.profileId });
try {
  const page = task.page("p1");
  await page.goto(`https://blog.stat.naver.com/blog/daily/daily/cv?blogId=${encodeURIComponent(JOB.blogId)}`);
  const getJson = async (path) => {
    const r = await page.fetch(path, { timeout: 20_000 });
    if (r.status === 401 || r.status === 403) throw Object.assign(new Error(`권한 없음 ${r.status}`), { login: true });
    if (!r.ok) throw new Error(`${path} → ${r.status}`);
    let j;
    try { j = JSON.parse(r.body); } catch { throw Object.assign(new Error(`JSON 아님: ${path}`), { login: /nid\.naver\.com|로그인/.test(r.body) }); }
    if (j.statusCode !== 200) throw new Error(`${path} → statusCode ${j.statusCode} ${j.message}`);
    return j.result?.statDataList ?? [];
  };
  if (/nid\.naver\.com/.test(page.url())) {
    result.status = "login_required";
  } else {
    for (const d of JOB.uvStarts) {
      result.uv.push(await getJson(`/api/blog/visit/uv?timeDimension=DATE&startDate=${d}`));
      // 이웃 증감: 새 이웃(add)·서로이웃(friend)·끊김(delete)을 나눠 줌. uv처럼 15일씩 온다
      result.relation.push(await getJson(`/api/blog/user/relationDelta?timeDimension=DATE&startDate=${d}`));
    }
    for (const d of JOB.dates) {
      const daily = await getJson(`/api/blog/daily/cv?timeDimension=DATE&startDate=${d}&exclude=`);
      const like = await getJson(`/api/blog/rank/like?timeDimension=DATE&startDate=${d}`);
      // 글 조회 순위: daily/cv의 rankCv는 상위 6편뿐이라 rank/cvContent(더 많이 줌)를 따로 받는다
      const rankList = await getJson(`/api/blog/rank/cvContent?timeDimension=DATE&startDate=${d}`);
      // 그날 조회가 있었던 글마다 유입경로·검색어 (Step 4)
      const rank = rankList.find((s) => s.dataId === "rankCv")?.data?.rows ?? {};
      const posts = {};
      (rank.uri ?? []).forEach((u, i) => { if ((rank.cv?.[i] ?? 0) > 0) posts[String(u).split("/").pop()] = null; });
      for (const no of Object.keys(posts)) {
        posts[no] = await getJson(`/api/blog/article/referer/total?timeDimension=DATE&startDate=${d}&contentId=${no}&exclude=articleInfo,dashboard,summary`);
      }
      result.days[d] = { daily, like, posts, rank: rankList };
    }
    // 글마다 지금까지 누적 (네이버 글 통계의 누적 조회수 = 모바일 "N읽음"). 지운 글 등은 건너뛴다
    for (const no of JOB.live ?? []) {
      try {
        const st = await getJson(`/api/blog/article/cv?timeDimension=DATE&startDate=${JOB.today}&contentId=${no}&exclude=`);
        const v = st.find((s) => s.dataId === "dashboard")?.data?.value;
        if (v) result.live[no] = { cv: v.cvTotal ?? 0, like: v.likeTotal ?? 0, comment: v.commentTotal ?? 0, utime: v.utime ?? null };
      } catch (e) {
        if (e.login) throw e;
      }
    }
    result.status = "ok";
  }
} catch (e) {
  result.status = e.login ? "login_required" : "error";
  result.error = String(e?.message ?? e);
} finally {
  await save();
  await task.finish({ keep: [] });
}
console.log(`[blog_stats] ${JOB.blogId}: ${result.status} (날짜 ${Object.keys(result.days).length}개)`);
