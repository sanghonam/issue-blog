// Stage 7 — 네이버 블로그 글쓰기에 초안 1편을 사람처럼 한 글자씩 입력한다.
//
// 실행: stages/stage07_publish/run.py가 작업 내용을 globalThis.JOB에 넣은 작은 스크립트를 만들어
//       `ego-browser nodejs < 그 스크립트`로 이 파일을 불러온다. (ego 스크립트는 환경변수를 못 읽음)
// JOB = { space, profileId, mode: "now" | "schedule" | "save", actions: [...], tags: [...],
//         leadMinutes, minuteStep, topic?, category?, loadDraft?, resultPath, shotDir }
//   topic: 네이버 주제(예: "스타·연예인", settings.publish.topic) / category: 블로그 카테고리 이름(계정별, 없으면 기본값)
//   mode는 sources.yaml settings.publish.mode (2026-12-29 사용자 결정: 설정 한 줄로 즉시·예약 전환)
//   loadDraft: 입력 대신 이 제목 조각의 임시저장 글을 불러와 발행 (시험용)
//   noConfirm: 발행 창을 다 채우고 확정 버튼은 누르지 않음 (시험용, status=layer_ok)
// 규칙:
// - 붙여넣기(클립보드) 쓰지 않음. 한 글자씩 keyboard.type + 글자 사이 무작위 간격
// - 로그인이 안 돼 있으면 멈추고 사용자에게 넘김(handOff). 자격증명은 다루지 않음
// - mode=save: 임시저장까지만. 발행 창은 열지 않음
// - mode=now: 발행 창 → 태그 → 현재 → 발행 / mode=schedule: 입력을 마친 시각 + leadMinutes 뒤 첫 minuteStep 분으로 예약
// 셀렉터 근거: ego/naver_editor_notes.md
const JOB = globalThis.JOB;
if (!JOB) throw new Error("JOB 없음: run.py로 실행하세요");
const fs = await import("node:fs/promises");

const SEL = {
  frame: "iframe#mainFrame",
  title: "css:.se-documentTitle .se-text-paragraph",
  body: "css:.se-component.se-text .se-text-paragraph",
  imageBtn: "css:button[data-name=image]",
  quoteBtn: 'role:button[name="인용구 추가"]',
  quoteMenu: "css:button[data-name=quotation].se-document-toolbar-select-option-button",  // 인용구 모양 목록 (2027-01-01 확인)
  // 목록 안의 모양 버튼만. 한 번 넣은 뒤에는 위 "인용구 추가" 버튼도 같은 data-value를 가져서 둘이 잡힌다 (2027-01-01 시험)
  quoteStyle: (v) => `css:button.se-toolbar-option-icon-button[data-name=quotation][data-value=${v}]`,  // default·quotation_line(버티컬 라인)·bubble·underline·postit·corner
  saveBtn: "css:button[class^=save_btn]",
  saveCount: "button[class^=save_count_btn]",
  alignBtn: "css:.se-toolbar button[data-name=align-drop-down-with-justify]",
  alignCenter: "css:button[data-name=align-drop-down-with-justify][data-value=center]",
  formatBtn: "css:.se-toolbar button[data-name=text-format]",
  formatTitle: "css:button[data-name=text-format][data-value=sectionTitle]",
  boldBtn: "css:.se-toolbar button[data-name=bold] >> nth=0",  // 본문 칸에서는 굵게 버튼이 2개 보임 (2026-12-30 임시저장 시험)
  bgBtn: "css:.se-toolbar button[data-name=background-color]",
  colorBtn: "css:.se-toolbar button[data-name=font-color]",
  colorBlack: 'css:button.se-color-palette[data-color="#000000"] >> nth=0',  // 2026-12-30 사용자: 기본색(짙은 회색) 대신 검정
  sizeBtn: "css:.se-toolbar button[data-name=font-size] >> nth=0",
  sizeOpt: (fs) => `css:button[data-name=font-size][data-value=${fs}] >> nth=0`,
  bgYellow: 'css:button.se-color-palette[data-color="#fff8b2"] >> nth=0',  // 연노랑 (2026-12-30: 다른 연예 글에서 가장 흔한 형광펜 색)
  bgYellowOld: 'css:button.se-color-palette[data-color="#fff593"] >> nth=0',
  bgNone: "css:button.se-color-palette-no-color >> nth=0",
  dividerBtn: 'role:button[name="구분선 추가"]',
  stickerBtn: "css:.se-toolbar button[data-name=sticker]",
  stickerTab: 'css:.se-sidebar-container-sticker .se-tab-button:has-text("motion2d_01")',
  stickerItem: (i) => `css:.se-sidebar-container-sticker .se-sidebar-element-sticker[data-index="${i}"]`,
  stickerClose: "css:.se-sidebar-container-sticker .se-sidebar-close-button",
  compAlignCenter: "css:button[data-name=align][data-value=center]",
  linkBtn: "css:.se-toolbar button[data-name=oglink]",
  linkInput: "css:.se-popup-oglink-input",
  linkSearch: "css:.se-popup-oglink-button",
  linkOk: 'css:.se-popup-oglink button:has-text("확인")',
  publishBtn: "css:button[class^=publish_btn]",
  tagInput: "css:input[class^=tag_input]",
  timeNow: "css:label[for=radio_time1]",
  timeReserve: "css:label[for=radio_time2]",
  dateInput: "css:input[class^=input_date]",
  calNext: "css:.ui-datepicker .ui-datepicker-next",
  calDay: (d) => `css:.ui-datepicker td:not(.ui-state-disabled) button:text-is("${d}")`,
  confirmBtn: "css:button[class^=confirm_btn]",
  topicOpen: "css:span[class^=theme]",
  topicItem: (t) => `css:label[for^="${t}_"]`,
  topicOk: "css:button[class^=ok_btn]",
  categoryBtn: "css:button[class^=selectbox_button]",
  draftItem: (t) => `css:div[class^=popup_content] button[class^=article_button]:has-text(${JSON.stringify(t)}) >> nth=0`,
};
// 분위기 → 기본 스티커 묶음 motion2d_01의 번호(data-index, 0부터). 같은 분위기 안에서는 무작위로 번갈아 씀 (2026-12-29 화면 보고 고름)
const STICKERS = { 감동: [5, 3], 웃음: [4, 15], 놀람: [2, 12, 20], 응원: [1, 8], 설렘: [6, 9] };
const TYPE_DELAY = [40, 160];     // 글자 사이 ms
const SPACE_DELAY = [80, 240];    // 띄어쓰기 뒤 ms
const LINE_PAUSE = [300, 900];    // 줄 끝 Enter 뒤 ms
const BLOCK_PAUSE = [800, 2000];  // 블록(사진·인용구) 사이 ms

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rnd = ([a, b]) => a + Math.random() * (b - a);
const result = { status: "error", mode: JOB.mode, steps: 0, chars: 0, images: 0, startedAt: new Date().toISOString() };
const save = async () => {
  result.endedAt = new Date().toISOString();
  await fs.writeFile(JOB.resultPath, JSON.stringify(result, null, 1), "utf8");
};

const task = await createTaskSpace(JOB.space, { profileId: JOB.profileId });
const page = task.page("p1");
const inFrame = (fn, arg) => (arg === undefined ? page.evaluate(fn) : page.evaluate(fn, arg));

async function typeHuman(text) {
  for (const ch of text) {
    await page.keyboard.type(ch);
    result.chars += 1;
    await sleep(rnd(ch === " " ? SPACE_DELAY : TYPE_DELAY));
  }
}
async function enter() {
  await page.keyboard.press("Enter");
  await sleep(rnd(LINE_PAUSE));
}
// 본문 맨 끝(마지막 칸 아래 빈 곳)을 눌러 커서를 옮긴다. 인용구·사진 설명에서 빠져나올 때도 씀
async function goEnd() {
  const pos = await inFrame(() => {
    const f = document.querySelector("iframe#mainFrame");
    const fr = f.getBoundingClientRect();
    const last = [...f.contentDocument.querySelectorAll(".se-component")].pop();
    last.scrollIntoView({ block: "center" });
    const r = last.getBoundingClientRect();
    return { x: fr.left + r.left + r.width / 2, y: fr.top + r.bottom + 30 };
  });
  await page.mouse.click(pos.x, pos.y, { label: "본문 끝 누르기" });
  await sleep(400);
}
// 커서가 있는 줄이 가운데 정렬이 아니면 정렬 메뉴에서 가운데를 누른다 (Enter로 생긴 줄은 정렬을 물려받음)
async function ensureCenter() {
  const ok = await inFrame(() => {
    const d = document.querySelector("iframe#mainFrame").contentDocument;
    const a = d.getSelection()?.anchorNode;
    const p = a && (a.nodeType === 3 ? a.parentElement : a).closest(".se-text-paragraph");
    return !p || p.className.includes("align-center");
  });
  if (ok) return;
  await page.click(SEL.alignBtn, { label: "정렬 열기" });
  await page.click(SEL.alignCenter, { label: "가운데 정렬" });
  await sleep(200);
}
// 형광펜: 입력 중 켜고 끄면 줄 끝에서 꺼지지 않고 다음 줄로 번진다(2026-12-29 시험).
// 스크립트로 잡은 선택은 에디터가 인식하지 않는다. 그래서 줄을 다 치고 Enter 뒤,
// 윗줄로 올라가 Shift+화살표로 구절을 고르고 칠한 다음 아랫줄로 돌아온다.
async function highlightPrevLine(after, h) {
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("End");
  for (let i = 0; i < after.length; i++) await page.keyboard.press("ArrowLeft");
  for (let i = 0; i < h.length; i++) await page.keyboard.press("Shift+ArrowLeft");
  await page.click(SEL.bgBtn, { label: "형광펜 열기" });
  await page.click(SEL.bgYellow, { label: "연노랑 형광펜" }).catch(() => page.click(SEL.bgYellowOld, { label: "노란 형광펜(대체)" }));
  await sleep(300);
  await page.keyboard.press("ArrowDown");
  await sleep(200);
  // 도구 막대에 노란색이 남아 있으면 구분선·사진 뒤 새 칸이 통째로 칠해짐(2026-12-29 시험) → 빈 줄에서 '색상 없음'으로 되돌림
  await page.click(SEL.bgBtn, { label: "형광펜 열기" });
  await page.click(SEL.bgNone, { label: "형광펜 끄기" });
  await sleep(200);
  result.highlights = (result.highlights || 0) + 1;
}
// 굵게: 형광펜과 같은 방식. 줄을 다 치고 Enter 뒤 윗줄로 올라가 구절을 고르고 굵게 버튼(고른 곳만 바뀜)을 누른 뒤 돌아온다 (2026-12-30)
async function boldPrevLine(after, h) {
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("End");
  for (let i = 0; i < after.length; i++) await page.keyboard.press("ArrowLeft");
  for (let i = 0; i < h.length; i++) await page.keyboard.press("Shift+ArrowLeft");
  await page.click(SEL.boldBtn, { label: "구절 굵게" });
  await sleep(300);
  await page.keyboard.press("ArrowDown");
  await sleep(200);
  result.bolds = (result.bolds || 0) + 1;
}
// 본문 글자 크기 = 그 블로그의 글쓰기 기본값. 글꼴·크기·줄 간격은 네이버 블로그 관리의 글쓰기 기본 설정에서 정하고,
// 여기서는 글을 쓰기 시작할 때 도구 막대에 보이는 크기를 읽어 그 값으로 되돌리기만 한다
// (2027-01-01 사용자: 15는 가독성이 안 좋아 관리 페이지에서 글꼴·크기·줄 간격을 바꿈. 전에는 15로 박혀 있었음)
let baseSize = "15";
async function readBaseSize() {
  const shown = await inFrame(() => {
    const z = document.querySelector("iframe#mainFrame").contentDocument.querySelector(".se-toolbar button[data-name=font-size]");
    return z ? z.innerText.trim().split("\n")[0] : "";
  });
  if (/^\d+$/.test(shown) && shown !== "19") baseSize = shown;
  result.baseSize = baseSize;
}
// 글자 크기: 소제목만 19로 키우고 다시 본문 크기로 (2026-12-30: 다른 블로그 큰 소제목은 19가 가장 많음).
// 편집기에서 처음 쓰는 버튼이라, 못 누르면 굵게만 하고 넘어간다(result.sizeFail에 기록)
async function setSize(fs) {
  try {
    await page.click(SEL.sizeBtn, { label: "글자 크기 열기" });
    await page.click(SEL.sizeOpt(fs), { label: `글자 크기 ${fs}` });
    await sleep(200);
    const shown = await inFrame(() => {
      const d = document.querySelector("iframe#mainFrame").contentDocument;
      return [...d.querySelectorAll(".se-toolbar button[data-name=font-size]")].map((b) => b.innerText.trim() + "|" + b.className);
    });
    result.sizeShown = (result.sizeShown || []).concat(fs + " → " + JSON.stringify(shown).slice(0, 200));
    return true;
  } catch (e) {
    result.sizeFail = (result.sizeFail || []).concat(fs + ": " + String(e.message || e).slice(0, 120));
    await page.keyboard.press("Escape").catch(() => {});
    return false;
  }
}
// 새 본문 칸은 앞에서 쓴 굵게·19를 물려받는다(2026-12-30 최종 시험: 소제목 뒤 사진 다음 본문이 통째로 굵고 큼).
// 본문을 치기 전에 툴바를 보고 켜져 있으면 끈다. 진단용으로 본 상태를 result.plainFix에 남긴다
async function ensurePlain() {
  const st = await inFrame(() => {
    const d = document.querySelector("iframe#mainFrame").contentDocument;
    const b = d.querySelector(".se-toolbar button[data-name=bold]");
    const z = d.querySelector(".se-toolbar button[data-name=font-size]");
    return { bold: b ? b.className : "", size: z ? z.innerText.trim().split("\n")[0] : "" };
  });
  const boldOn = /se-is-selected|is-selected|active|se-is-on/.test(st.bold);
  if (st.size && st.size !== baseSize) await setSize("fs" + baseSize);
  if (boldOn) await page.click(SEL.boldBtn, { label: "굵게 끄기(물려받은 것)" });
  if (boldOn || (st.size && st.size !== baseSize)) result.plainFix = (result.plainFix || []).concat(JSON.stringify(st).slice(0, 160));
  else result.plainSeen = (result.plainSeen || []).concat(JSON.stringify(st).slice(0, 160)).slice(-3);
}
// 방금 친 줄(커서는 그 아랫줄)을 골라 굵게 + 19. 본문 소제목과 '같이 보면 좋은 글'이 같이 씀 (2026-12-30)
async function styleHeadingAbove() {
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("End");
  await page.keyboard.press("Shift+Home");
  await page.click(SEL.boldBtn, { label: "소제목 굵게" });
  await setSize("fs19");
  await page.keyboard.press("ArrowDown");
  await sleep(200);
  await ensurePlain();
}
// 본문 글자색을 검정으로 (2026-12-30 사용자: 기본색이 회색으로 흐려 보임. 잘 뜨는 연예 글 절반이 #000000 지정).
// 빈 줄에서 켜 두면 Enter로 생긴 다음 줄도 검정을 물려받는다(임시 시험 확인). 새 칸마다 치기 전에 다시 켠다
async function ensureBlack() {
  try {
    await page.click(SEL.colorBtn, { label: "글자색 열기" });
    await page.click(SEL.colorBlack, { label: "글자색 검정" });
    await sleep(200);
  } catch (e) {
    result.colorFail = (result.colorFail || []).concat(String(e.message || e).slice(0, 120)).slice(-3);
    await page.keyboard.press("Escape").catch(() => {});
  }
}
async function clearBg() {
  await page.click(SEL.bgBtn, { label: "형광펜 열기" });
  await page.click(SEL.bgNone, { label: "형광펜 끄기" });
  await sleep(200);
}
// 다 친 뒤: 칠하면 안 되는 줄에 형광펜이 있으면 그 줄을 키보드로 골라 색을 지운다
async function cleanupHighlights(expected) {
  result.cleaned = [];
  for (let round = 0; round < 30; round++) {
    const pos = await inFrame((exp) => {
      const f = document.querySelector("iframe#mainFrame");
      const d = f.contentDocument;
      const bad = [...d.querySelectorAll(".se-component.se-text .se-text-paragraph")].find((p) =>
        p.querySelector(".se-highlight") && p.innerText.trim() &&
        [...p.querySelectorAll(".se-highlight")].some((h) => !exp.includes(h.innerText.trim())));
      if (!bad) return null;
      bad.scrollIntoView({ block: "center" });
      const fr = f.getBoundingClientRect(), r = bad.getBoundingClientRect();
      return { x: fr.left + r.left + r.width / 2, y: fr.top + r.top + r.height / 2, text: Array.from(bad.innerText.trim()).slice(0, 30).join("") };
    }, expected);
    if (!pos) break;
    await page.mouse.click(pos.x, pos.y, { label: "잘못 칠해진 줄 누르기" });
    await page.keyboard.press("End");
    await page.keyboard.press("Shift+Home");
    await clearBg();
    result.cleaned.push(pos.text);
  }
}
// 링크 버튼 → 주소 입력 → 검색 → 미리보기가 '이번 글'로 바뀐 뒤 확인 (앞 글 미리보기가 남아 같은 글이 두 번 들어간 일, 2026-12-29)
const cardTitles = () => inFrame(() => [...document.querySelector("iframe#mainFrame").contentDocument
  .querySelectorAll(".se-component.se-oglink .se-oglink-title")].map((e) => e.innerText.trim()));
const sameTitle = (a, b) => !!a && !!b && a.replace(/\s+/g, "") === b.replace(/\s+/g, "");
// 링크 창은 열릴 때 클립보드를 읽어 주소를 미리 채우려 한다. 그 프로필에 클립보드 허락이 없으면
// 브라우저 권한 창이 떠서 작업이 사람에게 넘어간다(2026-12-30 03:56 test1 김연경 글).
// 주소는 어차피 직접 치므로, 이 페이지에서만 클립보드 읽기를 빈 값으로 바꿔 권한 창이 뜨지 않게 한다.
async function muteClipboardRead() {
  await inFrame(() => {
    const wins = [window, document.querySelector("iframe#mainFrame")?.contentWindow].filter(Boolean);
    for (const w of wins) {
      const cb = w.navigator.clipboard;
      if (!cb || cb.__muted) continue;
      try {
        Object.defineProperty(cb, "readText", { value: async () => "", configurable: true });
        Object.defineProperty(cb, "read", { value: async () => [], configurable: true });
        cb.__muted = true;
      } catch { /* 못 바꾸면 그대로 */ }
    }
  });
}
async function addLinkCard(url, want) {
  const n = await countOglink();
  await muteClipboardRead();
  await page.click(SEL.linkBtn, { label: "링크 버튼 열기" });
  await page.waitForSelector(SEL.linkInput, { timeout: 10000 });
  await sleep(500);
  const prev = await inFrame(() => document.querySelector("iframe#mainFrame").contentDocument
    .querySelector(".se-popup-oglink-preview .se-oglink-title")?.innerText.trim() || "");
  await page.click(SEL.linkInput, { label: "링크 주소 칸 누르기" });
  await page.keyboard.press("Control+A");
  await page.keyboard.press("Delete");  // 복사해 둔 주소가 자동으로 들어가 있을 수 있음
  await typeHuman(url);
  await page.click(SEL.linkSearch, { label: "링크 검색" });
  await page.waitForFunction((arg) => {
    const t = document.querySelector("iframe#mainFrame").contentDocument.querySelector(".se-popup-oglink-preview .se-oglink-title")?.innerText.trim();
    if (!t) return false;
    return arg.want ? t.replace(/\s+/g, "") === arg.want.replace(/\s+/g, "") : t !== arg.prev;
  }, { prev, want }, { timeout: 15000 });
  await sleep(500);
  await page.click(SEL.linkOk, { label: "링크 카드 넣기" });
  await page.waitForFunction((k) => document.querySelector("iframe#mainFrame").contentDocument
    .querySelectorAll(".se-component.se-oglink").length > k, n, { timeout: 10000 });
  await sleep(800);
  await goEnd();
  await ensureCenter();
}
// 다 넣은 뒤: 같은 글 카드가 두 번 있으면 뒤의 것을 지우고, 넣으려던 글과 실제 카드를 대조
async function checkLinkCards(urls, wants) {
  let removed = 0;
  for (let round = 0; round < 5; round++) {
    const titles = await cardTitles();
    const dup = titles.findIndex((t, k) => titles.indexOf(t) !== k);
    if (dup < 0) break;
    const pos = await inFrame((idx) => {
      const f = document.querySelector("iframe#mainFrame"); const fr = f.getBoundingClientRect();
      const c = f.contentDocument.querySelectorAll(".se-component.se-oglink")[idx]; c.scrollIntoView({ block: "center" });
      const r = c.querySelector(".se-module-oglink").getBoundingClientRect();
      return { x: fr.left + r.left + 40, y: fr.top + r.top + 20 };
    }, dup);
    await page.mouse.click(pos.x, pos.y, { label: "중복 링크 카드 누르기" });
    await sleep(400);
    await page.keyboard.press("Delete");
    await sleep(800);
    removed++;
  }
  const titles = await cardTitles();
  const missing = wants.filter((w) => w && !titles.some((t) => sameTitle(t, w)));
  await goEnd();
  return { cards: titles.length, titles, urls, duplicatesRemoved: removed, missing,
           ok: titles.length === new Set(titles).size && missing.length === 0 && titles.length >= urls.length };
}
const countOglink = () => inFrame(() => document.querySelector("iframe#mainFrame").contentDocument.querySelectorAll(".se-component.se-oglink").length);
const lastKind = () => inFrame(() => {
  const c = [...document.querySelector("iframe#mainFrame").contentDocument.querySelectorAll(".se-component")].pop();
  return c ? (c.className.match(/se-(text|image|quotation|documentTitle)\b/) || [])[1] : null;
});

// 예약 시각: 지금 + leadMinutes 뒤 첫 minuteStep 분 (schedule.publish_at과 같은 규칙)
function reserveAt(now = new Date()) {
  const step = JOB.minuteStep || 10;
  const want = new Date(now.getTime() + (JOB.leadMinutes ?? 20) * 60000);
  const t = new Date(want); t.setMinutes(0, 0, 0);
  while (t < want) t.setMinutes(t.getMinutes() + step);
  return t;
}
const pad = (n) => String(n).padStart(2, "0");
const layerState = () => inFrame(() => {
  const d = document.querySelector("iframe#mainFrame").contentDocument;
  return { now: !!d.querySelector("#radio_time1")?.checked, reserve: !!d.querySelector("#radio_time2")?.checked,
    date: d.querySelector("input[class^=input_date]")?.value || "", hour: d.querySelector("select[class^=hour_option]")?.value,
    minute: d.querySelector("select[class^=minute_option]")?.value, open: !!d.querySelector("#open_public")?.checked,
    category: d.querySelector("button[class^=selectbox_button]")?.innerText.trim(), topic: d.querySelector("span[class^=theme]")?.innerText.trim() };
});
async function setSelect(prefix, val) {
  return inFrame(({ prefix, val }) => {
    const s = document.querySelector("iframe#mainFrame").contentDocument.querySelector(`select[class^=${prefix}]`);
    const o = s && [...s.options].find((x) => Number(x.value) === val);
    if (!o) return null;
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(s, o.value);
    s.dispatchEvent(new Event("input", { bubbles: true }));
    s.dispatchEvent(new Event("change", { bubbles: true }));
    return s.value;
  }, { prefix, val });
}
async function publish() {
  await page.click(SEL.publishBtn, { label: "발행 창 열기" });
  await sleep(1200);
  if (JOB.category) {
    const cur = await inFrame(() => document.querySelector("iframe#mainFrame").contentDocument.querySelector("button[class^=selectbox_button]")?.innerText.trim());
    if (cur !== JOB.category) {
      await page.click(SEL.categoryBtn, { label: "카테고리 목록 열기" });
      await sleep(600);
      await page.click(`text="${JOB.category}"`, { label: `카테고리 ${JOB.category}` });
      await sleep(500);
    }
  }
  if (JOB.topic) {
    await page.click(SEL.topicOpen, { label: "주제 고르기 열기" });
    await sleep(900);
    await page.click(SEL.topicItem(JOB.topic), { label: `주제 ${JOB.topic}` });
    await sleep(300);
    await page.click(SEL.topicOk, { label: "주제 확인" });
    await sleep(600);
  }
  if (JOB.tags?.length) {
    await page.click(SEL.tagInput, { label: "태그 칸 누르기" });
    for (const t of JOB.tags) { await typeHuman(String(t).replace(/^#/, "")); await page.keyboard.press("Enter"); await sleep(rnd(LINE_PAUSE)); }
  }
  let at = null;
  if (JOB.mode === "schedule") {
    at = reserveAt();
    await page.click(SEL.timeReserve, { label: "예약 고르기" });
    await sleep(600);
    await page.click(SEL.dateInput, { label: "날짜 칸 누르기" });
    await sleep(600);
    const shown = await layerState();
    const [y, m] = shown.date.split(".").map((x) => Number(x.trim()));
    if (y && (at.getFullYear() * 12 + at.getMonth()) > (y * 12 + m - 1)) { await page.click(SEL.calNext, { label: "다음 달" }); await sleep(400); }
    await page.click(SEL.calDay(at.getDate()), { label: `${at.getDate()}일 고르기` });
    await sleep(500);
    await setSelect("hour_option", at.getHours());
    await setSelect("minute_option", at.getMinutes());
    await sleep(400);
  } else {
    await page.click(SEL.timeNow, { label: "현재 발행 고르기" });
    await sleep(400);
  }
  const st = await layerState();
  result.layer = st;
  const want = at && `${at.getFullYear()}. ${pad(at.getMonth() + 1)}. ${pad(at.getDate())}`;
  if (JOB.topic && st.topic !== JOB.topic) throw new Error(`주제가 ${JOB.topic}로 안 바뀜: ${st.topic}`);
  if (JOB.category && st.category !== JOB.category) throw new Error(`카테고리가 ${JOB.category}로 안 바뀜: ${st.category}`);
  const ok = at ? st.reserve && st.date === want && Number(st.hour) === at.getHours() && Number(st.minute) === at.getMinutes() : st.now;
  if (!ok) throw new Error("발행 창 값이 맞지 않아 발행하지 않음: " + JSON.stringify(st));
  await page.screenshot({ path: `${JOB.shotDir}/publish_layer.png` });
  result.publishAt = at ? `${want} ${pad(at.getHours())}:${pad(at.getMinutes())}` : null;
  if (JOB.noConfirm) { result.status = "layer_ok"; return; }
  const rec = await page.click(SEL.confirmBtn, { label: at ? `예약 발행 확정 (${want} ${pad(at.getHours())}:${pad(at.getMinutes())})` : "발행 확정" });
  if (rec?.dialog) { result.dialog = rec.dialog.message; await page.acceptDialog(); }
  // 확정을 눌렀으면 바로 기록 (뒤 단계에서 멈춰도 발행 여부를 알 수 있게, 2026-12-29)
  result.status = at ? "scheduled" : "published";
  result.confirmedAt = new Date().toISOString();
  await save();
  await page.waitForFunction(() => !location.href.includes("Redirect=Write") && !location.href.includes("GoBlogWrite") && !document.querySelector("iframe#mainFrame")?.contentDocument?.querySelector(".se-documentTitle"),
    undefined, { timeout: 30000 }).catch(() => {});
  await sleep(1500);
  result.postUrl = await page.url();
  result.status = at ? "scheduled" : "published";
}

try {
  await page.goto("https://blog.naver.com/GoBlogWrite.naver");
  // 클립보드 읽기는 이 작업에 필요 없음(주소는 직접 침) → 이번 실행 동안만 '거부'로 미리 정해 권한 창이 안 뜨게 (ego 가이드 방식)
  try {
    const { targetInfo } = await page.cdp("Target.getTargetInfo");
    for (const name of ["clipboard-read", "clipboard-write"]) {
      await page.cdp("Browser.setPermission", { permission: { name }, setting: "denied",
        origin: "https://blog.naver.com", browserContextId: targetInfo.browserContextId });
    }
    result.clipboardDenied = true;
  } catch (e) { result.clipboardDenied = String(e).slice(0, 120); }
  const url = await page.url();
  if (/nid\.naver\.com|login/i.test(url)) {
    result.status = "login_required";
    result.url = url;
    await save();
    await task.handOff();
    console.log("LOGIN_REQUIRED");
  } else {
    result.blogUrl = url.split("?")[0];
    await page.waitForFunction(() => !!document.querySelector("iframe#mainFrame")?.contentDocument?.querySelector(".se-documentTitle"),
      undefined, { timeout: 30000 });
    // "작성 중인 글이 있습니다" 팝업 → 이어쓰지 않음(취소)
    await sleep(1500);
    result.popup = await inFrame(() => {
      const d = document.querySelector("iframe#mainFrame").contentDocument;
      const p = [...d.querySelectorAll(".se-popup")].find((e) => e.getBoundingClientRect().height > 0);
      if (!p) return null;
      const text = p.innerText.trim().slice(0, 80);
      const btn = p.querySelector(".se-popup-button-cancel") || [...p.querySelectorAll("button")].find((b) => /취소|아니|닫기/.test(b.innerText));
      btn?.click();
      return { text, closed: !!btn };
    });
    if (result.popup) await sleep(800);
    result.saveCountBefore = await inFrame((s) => document.querySelector("iframe#mainFrame").contentDocument.querySelector(s)?.innerText.trim(), SEL.saveCount);

    if (JOB.loadDraft) {
      await page.click("css:" + SEL.saveCount, { label: "임시저장 목록 열기" });
      await sleep(1500);
      await page.click(SEL.draftItem(JOB.loadDraft), { label: "임시저장 글 불러오기" });
      await sleep(3000);
    }
    for (const a of JOB.loadDraft ? [] : JOB.actions) {
      if (a.op === "title") {
        await page.click(SEL.title, { label: "제목 칸 누르기" });
        await typeHuman(a.text);
        await page.click(SEL.body, { label: "본문 칸 누르기" });
        await readBaseSize();
        await ensureCenter();
      } else if (a.op === "heading" && a.style === "quote_line") {
        // 소제목(패션·연예) = 인용구 '버티컬 라인'(왼쪽 세로 막대) 한 줄 (2027-01-01 사용자 "왼쪽 세로 막대 적용해").
        // 근거: 홈판에 뜬 연예인 패션 글 인용구의 66%가 이 모양, 정렬은 기본(왼쪽). 출처 칸은 비워 둔다
        // 연예 글도 같은 날 같은 모양으로 (사용자 "이슈도 패션처럼 소제목 왼쪽에 바", stage07 run.py HEADING_STYLE)
        if ((await lastKind()) !== "text") await goEnd();
        await page.click(SEL.quoteMenu, { label: "인용구 모양 목록 열기" });
        await sleep(600);
        await page.click(SEL.quoteStyle("quotation_line"), { label: "세로 막대 인용구 넣기" });
        await sleep(800);
        await typeHuman(a.text);
        await goEnd();
        await ensureCenter();
        result.quoteHeadings = (result.quoteHeadings || 0) + 1;
      } else if (a.op === "heading") {
        // 모양 설정이 없을 때의 소제목 = 앞 줄을 비운 '굵은 한 줄' (2026-12-30 사용자 승인, 홈판 분석 제안 7: 잘 뜨는 글은 에디터 소제목 서식을 6~13%만 씀)
        // 글 끝 '같이 보면 좋은 글' 줄은 아래 related에서 따로 넣는다
        // 굵게·크기를 켜고 치면, 바로 뒤에 사진이 올 때 그 설정이 사진 뒤 본문까지 이어졌다(2026-12-30 최종 시험).
        // 그래서 평범하게 치고 Enter 한 뒤, 윗줄로 올라가 그 줄만 골라 굵게·19를 입히고 아랫줄로 돌아온다(형광펜과 같은 방식)
        if ((await lastKind()) !== "text") await goEnd();
        await ensureCenter();
        await ensureBlack();
        await typeHuman(a.text);
        await enter();
        await styleHeadingAbove();
        if (a.blank_after) await enter();
        await ensureCenter();
      } else if (a.op === "sticker") {
        const pool = STICKERS[a.mood];
        if (pool) {
          if ((await lastKind()) !== "text") await goEnd();
          await page.click(SEL.stickerBtn, { label: "스티커 창 열기" });
          await page.waitForSelector(SEL.stickerItem(0), { timeout: 10000 }).catch(() => {});
          await page.click(SEL.stickerTab, { label: "기본 스티커 묶음" }).catch(() => {});
          await sleep(500);
          const idx = pool[Math.floor(Math.random() * pool.length)];
          await page.click(SEL.stickerItem(idx), { label: "스티커 고르기" });
          await sleep(1200);
          await page.click(SEL.stickerClose, { label: "스티커 창 닫기" });
          await page.click("css:.se-component.se-sticker img >> nth=-1", { label: "넣은 스티커 누르기" }).catch(() => {});
          await page.click(SEL.compAlignCenter, { label: "스티커 가운데" }).catch(() => {});
          result.sticker = { mood: a.mood, index: idx };
          await goEnd();
          await ensureCenter();
        }
      } else if (a.op === "divider") {
        await page.click(SEL.dividerBtn, { label: "구분선 넣기" });
        await sleep(600);
        await goEnd();
        await ensureCenter();
      } else if (a.op === "text") {
        if ((await lastKind()) !== "text") await goEnd();
        await ensureCenter();
        if (result.highlights) await clearBg();  // 새 칸이 앞의 노란색을 물려받지 않게
        await ensurePlain();  // 새 칸이 앞의 굵게·19를 물려받지 않게
        await ensureBlack();
        for (const segs of a.lines) {
          const line = segs.map(([t]) => t).join("");
          const hasUrl = /https?:\/\//.test(line);
          const cards = hasUrl ? await countOglink() : 0;
          for (const [t] of segs) await typeHuman(t);
          await enter();
          // 칠할 구절: 뒤쪽부터 (앞 구절 위치가 안 바뀌게)
          for (let k = segs.length - 1; k >= 0; k--) {
            if (!segs[k][1]) continue;
            const after = segs.slice(k + 1).map(([t]) => t).join("");
            if (segs[k][1] === "b") await boldPrevLine(after, segs[k][0]);  // 굵게
            else await highlightPrevLine(after, segs[k][0]);              // 형광펜(true)
          }
          if (hasUrl) {
            // 네이버가 주소를 링크 카드로 바꾸는 동안 기다렸다가 맨 끝으로 (안 기다리면 다음 줄이 카드 앞뒤로 쪼개짐)
            await page.waitForFunction((n) => document.querySelector("iframe#mainFrame").contentDocument
              .querySelectorAll(".se-component.se-oglink").length > n, cards, { timeout: 10000 }).catch(() => {});
            await sleep(1000);
            await goEnd();
            await ensureCenter();
          }
        }
      } else if (a.op === "related") {
        // 글 끝 "같이 보면 좋은 글 👀": 본문 소제목과 같은 서식(굵게·19·가운데) + 에디터 링크 버튼으로 카드 (2026-12-29·30 사용자)
        if ((await lastKind()) !== "text") await goEnd();
        // 앞 글과 붙지 않게 빈 줄 하나 (2026-12-30 사용자). 그냥 빈 줄은 소제목으로 바꿀 때 에디터가 지워서(시험 확인)
        // 공백 한 칸 줄을 만든 뒤 다음 줄을 소제목으로
        const curEmpty = await inFrame(() => {
          const d = document.querySelector("iframe#mainFrame").contentDocument;
          const n = d.getSelection()?.anchorNode;
          const p = n && (n.nodeType === 3 ? n.parentElement : n).closest(".se-text-paragraph");
          return !p || !p.innerText.trim();
        });
        // 2026-12-30 사용자: 에디터 소제목 서식이라 혼자 튐 → 본문 소제목과 같은 '굵게 + 19 한 줄'로
        if (!curEmpty) await enter();
        await enter();  // 앞 글과 사이 빈 줄 1개
        await ensureCenter();
        await ensureBlack();
        await typeHuman(a.title);
        await enter();
        await styleHeadingAbove();
        for (let k = 0; k < a.urls.length; k++) await addLinkCard(a.urls[k], (a.titles || [])[k]);
        result.related = await checkLinkCards(a.urls, a.titles || []);
      } else if (a.op === "quote") {
        await page.click(SEL.quoteBtn, { label: "인용구 넣기" });
        await sleep(800);
        await typeHuman(a.text);
        await goEnd();
        await ensureCenter();
      } else if (a.op === "image") {
        const chooserP = page.waitForFileChooser({ timeout: 15000 });
        await page.click(SEL.imageBtn, { label: "사진 추가 누르기" });
        const chooser = await chooserP;
        const before = await inFrame(() => document.querySelector("iframe#mainFrame").contentDocument.querySelectorAll(".se-component.se-image").length);
        await chooser.setFiles(a.file);
        await page.waitForFunction((n) => {
          const imgs = document.querySelector("iframe#mainFrame").contentDocument.querySelectorAll(".se-component.se-image img");
          return imgs.length > n && [...imgs].every((i) => i.complete && i.naturalWidth > 0);
        }, before, { timeout: 60000 });
        result.images += 1;
        if (a.caption) {
          await page.click("css:.se-component.se-image img >> nth=-1", { label: "올린 사진 누르기" });
          await page.waitForFunction(() => {
            const caps = document.querySelector("iframe#mainFrame").contentDocument.querySelectorAll(".se-component.se-image .se-caption");
            const c = caps[caps.length - 1];
            return c && c.getBoundingClientRect().height > 0;
          }, undefined, { timeout: 5000 });
          await page.click("css:.se-component.se-image .se-caption .se-text-paragraph >> nth=-1", { label: "사진 설명 칸 누르기" });
          await typeHuman(a.caption);
        }
        await goEnd();
        await ensureCenter();
      }
      result.steps += 1;
      await sleep(rnd(BLOCK_PAUSE));
    }

    const expected = (JOB.loadDraft ? [] : JOB.actions).filter((x) => x.op === "text").flatMap((x) => x.lines.flatMap((l) => l.filter(([, h]) => h === true).map(([t]) => t.trim())));
    if (expected.length) await cleanupHighlights(expected);
    result.check = await inFrame(() => {
      const d = document.querySelector("iframe#mainFrame").contentDocument;
      const comps = [...d.querySelectorAll(".se-component")];
      return {
        title: d.querySelector(".se-documentTitle")?.innerText.trim(),
        kinds: comps.slice(1).map((c) => (c.className.match(/se-(text|image|quotation|oglink|sectionTitle|horizontalLine|sticker)\b/) || [])[1] || "?"),
        notCenter: [...d.querySelectorAll(".se-component.se-text .se-text-paragraph, .se-component.se-sectionTitle .se-text-paragraph")]
          .filter((p) => p.innerText.trim() && !p.className.includes("align-center")).map((p) => Array.from(p.innerText.trim()).slice(0, 20).join("")),
        marks: [...d.querySelectorAll(".se-highlight")].map((e) => e.innerText.trim()),
        notBlack: [...d.querySelectorAll(".se-component.se-text .se-text-paragraph span")]
          .filter((e) => e.innerText.trim() && !e.querySelector("span") && getComputedStyle(e).color !== "rgb(0, 0, 0)")
          .map((e) => Array.from(e.innerText.trim()).slice(0, 20).join("")),
        headings: [...d.querySelectorAll(".se-component.se-sectionTitle")].map((e) => ({ text: e.innerText.trim(), bold: !!e.querySelector("b") })),
        relatedLine: (() => {
          const ps = [...d.querySelectorAll(".se-text-paragraph")].filter((x) => x.innerText.includes("같이 보면 좋은 글"));
          const x = ps.pop();
          if (!x) return null;
          const prev = x.previousElementSibling;
          return { comp: (x.closest(".se-component")?.className.match(/se-(text|sectionTitle)\b/) || [])[1], big: !!x.querySelector("[class*='fs19']"),
                   bold: !!x.querySelector("b"), center: x.className.includes("align-center"), blankBefore: !!prev && !prev.innerText.trim() };
        })(),
        bigText: [...d.querySelectorAll(".se-component.se-text [class*='fs19'], .se-component.se-text [style*='19px']")].map((e) => e.innerText.trim()),
        sizeClasses: [...new Set([...d.querySelectorAll(".se-component.se-text span")].flatMap((e) => [...e.classList].filter((c) => /fs|size/i.test(c))))],
        boldBody: [...d.querySelectorAll(".se-component.se-text b")].map((e) => Array.from(e.innerText.trim()).slice(0, 20).join("")),
        stickers: [...d.querySelectorAll(".se-component.se-sticker")].map((c) => c.innerHTML.match(/se-section-align-(\w+)|align-(\w+)/)?.[0] || "?"),
        captions: [...d.querySelectorAll(".se-component.se-image .se-caption")].map((c) => c.innerText.trim()),
        // '같이 보면 좋은 글' 앞 빈 줄 확인: 마지막 소제목 안·바로 앞 칸의 문단(빈 문단은 "")
        relatedGap: (() => {
          const st = [...d.querySelectorAll(".se-component.se-sectionTitle")].pop();
          if (!st) return null;
          const paras = (c) => c ? [...c.querySelectorAll(".se-text-paragraph")].map((p) => p.innerText.trim()) : null;
          const prev = st.previousElementSibling;
          return { inside: paras(st), prevKind: prev && ((prev.className.match(/se-(text|sticker|image|horizontalLine|oglink)\b/) || [])[1] || "?"),
                   prevParas: paras(prev)?.slice(-3) };
        })(),
      };
    });

    if (result.check) Object.assign(result.check, { sizeFail: result.sizeFail, sizeShown: (result.sizeShown || []).slice(0, 4), colorFail: result.colorFail, plainFix: result.plainFix, plainSeen: result.plainSeen });
    if (JOB.mode === "save") {
      await page.click(SEL.saveBtn, { label: "임시저장 누르기" });
      await page.waitForFunction((arg) => {
        const t = document.querySelector("iframe#mainFrame").contentDocument.querySelector(arg.s)?.innerText.trim();
        return t && t !== arg.before;
      }, { s: SEL.saveCount, before: result.saveCountBefore }, { timeout: 15000 }).catch(() => {});
      result.saveCountAfter = await inFrame((s) => document.querySelector("iframe#mainFrame").contentDocument.querySelector(s)?.innerText.trim(), SEL.saveCount);
      result.status = result.saveCountAfter && result.saveCountAfter !== result.saveCountBefore ? "saved" : "save_unconfirmed";
    } else {
      await publish();
    }
    await page.screenshot({ path: `${JOB.shotDir}/after.png` });
    await save();
    await task.finish({ keep: [] });
    console.log("RESULT", result.status);
  }
} catch (e) {
  result.error = String(e && e.message || e).slice(0, 500);
  try { await page.screenshot({ path: `${JOB.shotDir}/error.png` }); } catch {}
  await save();
  console.log("ERROR", result.error);
  // 실패 시 화면은 사용자가 볼 수 있게 남겨 둠
}
