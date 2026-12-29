# 네이버 스마트에디터 셀렉터 메모 (Stage 7 Step 2, 2026-12-29 확인)

> 화면을 열어 구조만 읽음. 입력·저장·발행은 하지 않음. 네이버가 화면을 바꾸면 여기와 `publish_naver.mjs` 맨 위 상수를 같이 고친다.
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
| 인용구 | `button[data-name=quotation]` (2개: 넣기 / 모양 고르기) |
| 구분선 | `button[data-name=horizontal-line]` |
| 링크 미리보기 | `button[data-name=oglink]` → 창 `.se-popup-oglink`: 주소 `.se-popup-oglink-input`(복사한 주소가 자동으로 들어갈 수 있어 비우고 입력), 검색 `.se-popup-oglink-button`, 미리보기 제목 `.se-popup-oglink-preview .se-oglink-title`(앞 글이 남아 있을 수 있음 → 바뀐 뒤 확인), 확인 `button:has-text("확인")`, 닫기 `.se-popup-close-button`. 카드 지우기: 카드 누르고 Delete. 글자 링크 `button[data-name=text-link]` |
| 임시저장 | 머리 `button[class^=save_btn]` (옆 숫자 = 임시저장 글 수 `save_count_btn`) |
| 발행 창 열기 | 머리 `button[class^=publish_btn]` — **창만 열림**, 다시 누르면 닫힘 |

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

## 예약 발행 (2026-12-29 실측, 1편 예약 성공)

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
