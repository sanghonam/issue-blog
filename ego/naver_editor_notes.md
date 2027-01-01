# 네이버 스마트에디터 셀렉터 메모 (Stage 7 Step 2, 2026-12-29 확인 · 2026-12-30 꾸밈 추가)

> 처음(2026-12-29)에는 화면을 열어 구조만 읽었고, 아래 "꾸밈" 절은 실제 입력 시험(2026-12-30)으로 확인했다. 실제로 쓰는 값은 `ego/publish_naver.mjs` 맨 위 `SEL` 상수다. 네이버가 화면을 바꾸면 둘을 같이 고친다.
> 클래스 이름 뒤 `__xxxx`는 빌드마다 바뀔 수 있어 **앞부분 일치**(`[class^=publish_btn]`)로 찾는다.

## 들어가기
- 주소: `https://blog.naver.com/GoBlogWrite.naver` → 그 프로필에 로그인된 블로그의 글쓰기로 이동
- 편집기는 **`iframe#mainFrame` 안**. 불러오는 동안 점 3개 로딩 → `.se-documentTitle`이 생길 때까지 기다림
- 로그인 안 됨이면 로그인 화면으로 감 → 중단하고 사용자에게 알림

## 편집기
| 무엇 | 셀렉터 |
|---|---|
| 제목 칸 | `.se-documentTitle .se-title-text` (빈 칸 안내문 "제목") |
| 본문 첫 칸 | `.se-component.se-text` 안 `.se-text-paragraph` (안내문 "글감과 함께 나의 일상을 기록해보세요!") |
| 사진 | 도구 버튼 `button[data-name=image]` → 파일 선택 창 (`waitForFileChooser`) |
| 인용구 | `button[data-name=quotation]` (2개: 넣기 / 모양 고르기). 실제 입력은 `role:button[name="인용구 추가"]`(기본 따옴표 모양). 모양을 고르려면 목록 `button[data-name=quotation].se-document-toolbar-select-option-button` → `button[data-name=quotation][data-value=quotation_line]`(버티컬 라인 = 왼쪽 세로 막대). 값은 `default`·`quotation_line`·`quotation_bubble`·`quotation_underline`·`quotation_postit`·`quotation_corner` (2027-01-01 확인). 누르면 바로 그 모양 칸이 생기고 커서가 그 안에 있음. 출처 칸은 비워 둠 |
| 구분선 | `button[data-name=horizontal-line]`. 실제 입력은 `role:button[name="구분선 추가"]` |
| 링크 미리보기 | `button[data-name=oglink]` → 창 `.se-popup-oglink`: 주소 `.se-popup-oglink-input`(복사한 주소가 자동으로 들어갈 수 있어 비우고 입력), 검색 `.se-popup-oglink-button`, 미리보기 제목 `.se-popup-oglink-preview .se-oglink-title`(앞 글이 남아 있을 수 있음 → 바뀐 뒤 확인), 확인 `button:has-text("확인")`, 닫기 `.se-popup-close-button`. 카드 지우기: 카드 누르고 Delete. 글자 링크 `button[data-name=text-link]` |
| 임시저장 | 머리 `button[class^=save_btn]` (옆 숫자 = 임시저장 글 수 `save_count_btn`) |
| 발행 창 열기 | 머리 `button[class^=publish_btn]` — **창만 열림**, 다시 누르면 닫힘 |

## 꾸밈 (2026-12-30 입력 시험으로 확인, `publish_naver.mjs`)

스크립트로 잡은 선택은 에디터가 알아보지 못한다. 그래서 굵게·형광펜·소제목은 **줄을 다 치고 Enter → 윗줄로 올라가 Shift+화살표로 구절을 고름 → 버튼 → 아랫줄로 돌아옴** 순서로 입힌다. 입력 중에 켜고 끄면 다음 줄로 번진다.

| 무엇 | 셀렉터 / 방법 |
|---|---|
| 굵게 | `.se-toolbar button[data-name=bold] >> nth=0` — 본문 칸에서는 굵게 버튼이 2개 보여서 첫 번째 |
| 글자 크기 | 열기 `.se-toolbar button[data-name=font-size] >> nth=0` → `button[data-name=font-size][data-value=fs19] >> nth=0` (본문 크기는 블로그 관리의 글쓰기 기본 설정값. 스크립트는 시작할 때 도구 막대의 크기를 읽어 `baseSize`로 씀, 2027-01-01) |
| 형광펜 | 열기 `.se-toolbar button[data-name=background-color]` → 연노랑 `button.se-color-palette[data-color="#fff8b2"] >> nth=0` (없으면 `#fff593`), 끄기 `button.se-color-palette-no-color >> nth=0` |
| 글자색 | 열기 `.se-toolbar button[data-name=font-color]` → 검정 `button.se-color-palette[data-color="#000000"] >> nth=0`. 빈 줄에서 켜 두면 Enter로 생긴 줄도 검정을 물려받음 (2026-12-30 시험). 본문·소제목·같이 보면 좋은 글 칸마다 치기 전에 켬 |
| 소제목 | 에디터 `소제목` 서식(`text-format` → `sectionTitle`)은 **쓰지 않는다**. 본문 소제목은 연예·패션 모두 인용구 버티컬 라인(위 인용구 줄, 2027-01-01). 글 끝 "같이 보면 좋은 글 👀" 줄과 모양 설정을 끈 소제목은 그 줄을 `Shift+Home`으로 골라 굵게 + `fs19` |
| 물려받기 막기 | 새 본문 칸은 앞의 굵게·19·노란색을 물려받는다. 본문을 치기 전에 도구 막대의 굵게 버튼 상태·크기 글자를 보고 켜져 있으면 끄고 본문 크기(`baseSize`)로, 형광펜은 '색상 없음'으로 되돌린다 |
| 가운데 정렬 | `.se-toolbar button[data-name=align-drop-down-with-justify]` → `[data-value=center]`. 스티커 같은 칸은 `button[data-name=align][data-value=center]` |
| 스티커 | `.se-toolbar button[data-name=sticker]` — 2026-12-30부터 넣지 않음 (예전 초안에 있어도 건너뜀) |

### 링크 카드 ("같이 보면 좋은 글")

- `.se-toolbar button[data-name=oglink]` → 주소 칸 `.se-popup-oglink-input`을 눌러 `Ctrl+A`·`Delete`로 비우고 한 글자씩 입력 → 검색 `.se-popup-oglink-button` → 미리보기 제목 `.se-popup-oglink-preview .se-oglink-title`이 넣으려는 글 제목과 같아질 때까지 기다림 → 확인 `.se-popup-oglink button:has-text("확인")`
- 넣은 카드는 `.se-component.se-oglink`, 제목은 `.se-oglink-title`. 다 넣은 뒤 같은 제목 카드가 두 번 있으면 뒤의 것을 눌러 Delete로 지우고, 넣으려던 글과 대조한다
- **클립보드 권한 창 막기**: 링크 창은 열릴 때 클립보드를 읽으려 한다. 프로필에 허락이 없으면 브라우저 권한 창이 떠서 무인 실행이 멈춘다(2026-12-30 03:56 회차). 그래서 ① 글쓰기 화면에 들어가자마자 CDP `Browser.setPermission`으로 `blog.naver.com`의 `clipboard-read`·`clipboard-write`를 이번 실행 동안 '거부'로 정하고, ② 링크 창을 열기 전마다 페이지와 `iframe#mainFrame`의 `navigator.clipboard.readText`·`read`를 빈 값을 돌려주게 바꾼다. 주소는 어차피 직접 친다

## 발행 창 (열기만 해서 확인)
| 무엇 | 셀렉터 / 값 |
|---|---|
| 카테고리 | `button[class^=selectbox_button]` (기본값이 계정마다 다름 → 계정 설정에 카테고리 필요) |
| 공개 설정 | `input#open_public`(전체) / `open_neighbor` / `open_both_neighbor` / `open_private`, 라벨 `label[for=...]` |
| 태그 | `input[class^=tag_input]` (최대 30개, 입력 후 Enter) |
| 발행 시간 | `label[for=radio_time1]` 현재 / `label[for=radio_time2]` **예약** |
| 예약 날짜 | `input[class^=input_date]` — **readonly**, 눌러서 달력으로 고름 (Step 4에서 확인) |
| 예약 시 | `select[class^=hour_option]` 00~23 (value "00"…) |
| 예약 분 | `select[class^=minute_option]` 00·10·20·30·40·50 → 10분 단위 (schedule.py와 맞음) |
| 최종 발행 | `button[class^=confirm_btn]` — **이걸 눌러야 실제 발행/예약됨** |

## 예약 발행 (선택, `settings.publish.mode: schedule`일 때만) — 2026-12-29 실측, 1편 예약 성공

> 지금 운영은 `mode: now`(바로 발행)라 이 절은 쓰지 않는다. 바로 발행은 발행 창 → 태그 → 현재 `label[for=radio_time1]` → `button[class^=confirm_btn]`.

- 임시저장 글 불러오기: `button[class^=save_count_btn]` → `div[class^=popup_content] button[class^=article_button]:has-text("제목 일부")` (확인창 없음)
- 발행 창 `button[class^=publish_btn]` → 예약 `label[for=radio_time2]`
- 날짜: `input[class^=input_date]`(읽기 전용) 누르면 jQuery UI 달력 → `.ui-datepicker td:not(.ui-state-disabled) button:text-is("30")`. 다음 달은 `.ui-datepicker-next`
- 시·분: `select[class^=hour_option]`(00~23), `select[class^=minute_option]`(00·10·…·50). 네이티브 value setter + change 이벤트로 바뀜
- 태그: `input[class^=tag_input]`에 한 글자씩 + Enter
- 확정: `button[class^=confirm_btn]` → 블로그 첫 화면으로 이동. 예약 글은 임시저장 목록에서 빠지고 공개 목록에는 안 보임
- 예약 목록 화면 주소는 아직 못 찾음(admin `config/postlist` 등은 404)

## 카테고리·주제 (2026-12-29)

- 카테고리: `button[class^=selectbox_button]`(지금 값이 글자로 보임) → 목록에서 `text="이름"`. 계정별 `publish_accounts.yaml category`
- 주제: `span[class^=theme]`("주제 선택 안 함") → `label[for^="스타·연예인_"]` → `button[class^=ok_btn]`. 지금은 쓰지 않음(settings.publish.topic: null)
