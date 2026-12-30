# -*- coding: utf-8 -*-
"""네이버 블로그·쇼핑 검색 화면 읽기 (ego-browser).

네이버 검색은 일반 HTTP 요청을 막아서(403·418) 사용자의 ego lite 브라우저로 한 쪽씩 천천히 연다(쪽마다 2~3초).
화면 글자와 블로그 글 링크만 가져온다. 사진은 받지 않는다.
알림 허용 창이 뜨면 작업 공간이 사용자에게 넘어가므로, 열기 전에 알림·위치 권한을 '거부'로 두고 그래도 뜨면 멈춘다.
사용자에게 넘어간 공간은 되찾지 않는다(사용자가 창을 닫고 다시 실행).
"""
from __future__ import annotations

import json
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any, Callable

BLOG_SEARCH = "https://search.naver.com/search.naver?where=blog&query={q}"
SHOP_SEARCH = "https://search.shopping.naver.com/ns/search?query={q}"

TEMPLATE = r"""
const fs = await import("node:fs/promises");
const JOBS = __JOBS__;
const OUT = __OUT__;
const entry = (await listTaskSpaces()).find((s) => s.name === __SPACE__);
const task = !entry ? await createTaskSpace(__SPACE__)
  : entry.ownership === "user" ? await claimTaskSpace(__SPACE__)
  : entry.ownership === "agentDelegatedToUser" ? null
  : await useTaskSpace(__SPACE__);
if (!task) { console.log("user has control: stop"); await fs.writeFile(OUT, JSON.stringify([{ id: "_", ok: false, error: "permission prompt: user now controls the space" }]), "utf8"); process.exit(0); }
const page = task.page("p1");
const results = [];
const { targetInfo } = await page.cdp("Target.getTargetInfo");
const denyPrompts = async (url) => {
  for (const name of ["notifications", "geolocation"]) {
    try {
      await page.cdp("Browser.setPermission", { permission: { name }, setting: "denied", origin: new URL(url).origin, browserContextId: targetInfo.browserContextId });
    } catch (e) {}
  }
};
for (const job of JOBS) {
  try {
    await denyPrompts(job.url);
    await page.goto(job.url, { timeout: 30000 });
    await page.waitForTimeout(1800 + Math.floor(Math.random() * 1500));
    const r = await page.evaluate(() => {
      const text = (document.body.innerText || "").replace(/\n{2,}/g, "\n");
      const links = [...document.querySelectorAll("a")].map((a) => a.href).filter((h) => /blog\.naver\.com\/[\w-]+\/\d{9,}/.test(h));
      // 사진 단계용: 화면에 보이는 큰 이미지 주소 (쇼핑 상품컷). 파일은 Python이 받는다
      const imgs = [...document.images].filter((i) => i.naturalWidth >= 200 && i.naturalHeight >= 200)
        .map((i) => ({ src: i.currentSrc || i.src, alt: (i.alt || "").slice(0, 120), w: i.naturalWidth, h: i.naturalHeight }))
        .filter((i) => /^https?:/.test(i.src)).slice(0, 16);
      return { text: text.slice(0, 7000), links: [...new Set(links)].slice(0, 12), title: document.title, imgs };
    });
    results.push({ id: job.id, ok: true, ...r });
  } catch (e) {
    results.push({ id: job.id, ok: false, error: String(e).slice(0, 200) });
    if (/permission prompt|user now controls/i.test(String(e))) { await fs.writeFile(OUT, JSON.stringify(results), "utf8"); break; }
  }
  await fs.writeFile(OUT, JSON.stringify(results), "utf8");
}
console.log("done", results.length, results.filter((r) => r.ok).length);
"""


def blog_search_url(q: str) -> str:
    return BLOG_SEARCH.format(q=urllib.parse.quote(q))


def shop_search_url(q: str) -> str:
    return SHOP_SEARCH.format(q=urllib.parse.quote(q))


def _run_ego(script: str) -> str:
    p = subprocess.run(["ego-browser", "nodejs"], input=script.encode("utf-8"), capture_output=True, timeout=900)
    return (p.stdout or b"").decode("utf-8", "replace")


class Browser:
    """jobs [{id, url}] → {id: {ok, text, links}}. 받은 결과는 work/browser_{tag}.json에 남기고 다음엔 건너뛴다."""

    def __init__(self, work: Path, space: str, runner: Callable[[str], str] = _run_ego, chunk: int = 20,
                 log: Callable[[str], None] = print) -> None:
        # 절대 경로로: ego-browser nodejs는 다른 폴더에서 돌아서 상대 경로면 결과 파일을 못 찾는다
        self.work, self.space, self.runner, self.chunk, self.log = Path(work).resolve(), space, runner, chunk, log
        self.work.mkdir(parents=True, exist_ok=True)
        self.used = False

    def fetch(self, jobs: list[dict[str, Any]], tag: str) -> dict[str, dict[str, Any]]:
        # 캐시는 주소로 묶는다 (후보 번호 f01…은 실행마다 다른 후보를 가리킬 수 있음)
        cache_f = self.work / f"browser_{tag}_by_url.json"
        done: dict[str, dict[str, Any]] = json.loads(cache_f.read_text(encoding="utf-8")) if cache_f.exists() else {}
        todo = [{"id": j["url"], "url": j["url"]} for j in jobs if not (done.get(j["url"]) or {}).get("ok")]
        todo = list({j["url"]: j for j in todo}.values())
        for i in range(0, len(todo), self.chunk):
            part = todo[i:i + self.chunk]
            out = self.work / f"_ego_{tag}_{i}.json"
            out.unlink(missing_ok=True)
            script = (TEMPLATE.replace("__JOBS__", json.dumps(part, ensure_ascii=False))
                      .replace("__OUT__", json.dumps(out.as_posix())).replace("__SPACE__", json.dumps(self.space, ensure_ascii=False)))
            self.used = True
            msg = self.runner(script)
            self.log(f"  [브라우저 {tag}] {i + len(part)}/{len(todo)} {msg.strip()[-120:]}")
            if out.exists():
                for r in json.loads(out.read_text(encoding="utf-8")):
                    done[r["id"]] = r
                cache_f.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
            if any("permission prompt" in (r.get("error") or "") for r in done.values()):
                self.log("  브라우저 허용 창이 떠서 멈춤 — ego lite에서 창을 닫은 뒤 다시 실행")
                break
        return {j["id"]: done[j["url"]] for j in jobs if j["url"] in done}

    def finish(self) -> None:
        if self.used:
            self.runner(f"const t = await useTaskSpace({json.dumps(self.space, ensure_ascii=False)}); await t.finish({{ keep: [] }});")
