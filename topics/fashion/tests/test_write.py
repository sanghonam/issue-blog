"""패션 글쓰기 — LLM 없이 (가짜 모델)."""
from types import SimpleNamespace

from topics.fashion.write import checks as K
from topics.fashion.write import prompt as P
from topics.fashion.write import run as W

INFO = {"id": "f01", "type": "정보형", "person": "차정원", "item": "패딩", "scene": "부산 바닷가 여행", "scene_date": None,
        "brand": {"brand": "휠라", "brand_en": "FILA", "product": "에어플로우 미드웨이트 다운"}, "brands_seen": ["휠라"],
        "price": {"text": "259,000원 (12월 30일 네이버 쇼핑 기준)", "status": "판매 중", "status_text": "12월 30일 기준 판매 중"},
        "photos": [{"no": 1, "use": "스타 사진", "desc": "a", "file": "x"}, {"no": 2, "use": "스타 사진", "desc": "b", "file": "x"},
                   {"no": 3, "use": "상품 사진", "desc": "c", "file": "x"}], "excerpts": []}
SCENE = dict(INFO, id="f04", type="장면형", person="전소연", item="드레스", scene="2026 SBS 가요대전 블랙 드레스",
             brand=None, brands_seen=["OUDE WAAG"], price={})


def out(**kw):
    d = {"title_candidates": [],
         "intro_lines": ["차정원 겨울 바다 여행 사진에서", "생각보다 밝은 실버라서", "패딩 색이 먼저 눈에 들어왔어요"],
         "scene_lines": ["차정원이 부산 바닷가 여행에서", "실버 패딩을 입은 사진을 올렸는데", "제법 화사한 겨울 여행룩이었습니다", "",
                         "바다 앞이라 광택이", "더 환하게 살아나더라고요"],
         "sections": [{"heading": "", "blocks": [{"photo_nos": [2], "lines": [
             "블랙 비니랑 같이 맞춰서", "얼굴 쪽이 또렷해 보여요 😊", "", "아래로는 짙은 팬츠를 입어",
             "패딩 색이 더 돋보이는 조합이고", "모래사장 배경과도 잘 어울렸습니다", "",
             "소매가 손등을 살짝 덮는 길이여서", "바닷바람 부는 날에도 든든해 보이고", "지퍼를 끝까지 올려 더 포근해 보이네요"]}]}],
         "info_after_section": 1, "info_heading": "차정원 패딩 정보", "product_photo_no": 3,
         "product_lines": ["가볍게 입기 좋은 두께라", "여행 갈 때 챙기기 좋겠더라고요"],
         "outro_lines": ["겨울 바다 여행 코디로", "패딩 하나로 분위기가 나서", "참고하기 좋은 조합이죠"],
         "bolds": ["실버 패딩"], "highlights": [],
         "tags": ["차정원", "패딩", "부산", "휠라", "차정원패딩", "실버패딩", "겨울코디"]}
    d.update(kw)
    return d


def test_info_lines_from_material_only():
    assert K.info_lines(INFO) == ["● 브랜드 : 휠라 (FILA)", "● 제품명 : 에어플로우 미드웨이트 다운",
                                  "● 가격 : 259,000원 (12월 30일 네이버 쇼핑 기준)", "● 판매 : 12월 30일 기준 판매 중"]
    assert K.info_lines(SCENE) == []
    assert all("판매" not in x for x in K.info_lines(dict(INFO, price=dict(INFO["price"], status="검색 안 됨"))))


def test_title_rules():
    body = "\n".join(K.info_lines(INFO))
    good = {"text": "차정원 실버 패딩.. 부산 바다에서 입은 그 패딩 얼마야?", "type": "P2", "hidden_answer": "259,000원"}
    assert K.title_check(good, INFO, body) == []
    assert K.title_score(good, INFO) == {"궁금증 끝": 3, "가격 단어": 1, "말줄임": 1, "인물 맨 앞": 2, "길이": 2, "1순위": 1}
    assert "말줄임은 점 2개만" in K.title_check(dict(good, text="차정원 실버 패딩... 부산 바다에서 입은 패딩 얼마야?"), INFO, body)
    assert any("본문에 없음" in x for x in K.title_check(dict(good, hidden_answer="몽클레르"), INFO, body))
    s = {"text": "SBS 가요대전 레드카펫.. OUDE WAAG 입은 전소연 드레스", "type": "P5", "hidden_answer": ""}
    assert "장면형에 브랜드 'OUDE WAAG'" in K.title_check(s, SCENE, "")
    assert "장면형에 P2 (브랜드·가격 타입)" in K.title_check(dict(s, text="가요대전 레드카펫에서 시선 끈 전소연 드레스 얼마야?", type="P2"), SCENE, "")
    assert K.first_choice(SCENE) == "P5" and K.first_choice(dict(INFO, price={"status": "품절"})) == "P3"


def test_body_check_catches_rules():
    d = out()
    blocks = K.assemble(d, INFO)
    # 도입 → 대표 → 장면 → 섹션(사진+글) → 정보 섹션(1번 섹션 뒤) → 마무리
    assert [b["kind"] for b in blocks] == ["text", "photo", "text", "photo", "text", "heading", "info", "photo", "text", "text"]
    assert K.body_check(d, blocks, INFO)["errors"] == []
    short = out(intro_lines=[], scene_lines=["짧아요"], outro_lines=[], product_lines=[])
    assert any("짧음" in x for x in K.body_check(short, K.assemble(short, INFO), INFO)["errors"])
    nophoto = out(sections=[{"heading": "", "blocks": [{"photo_nos": [], "lines": ["장면 이야기"]}]}])
    assert "사진 없는 글 블록 (사진마다 글을 붙인다)" in K.body_check(nophoto, K.assemble(nophoto, INFO), INFO)["errors"]
    tail = out(outro_lines=[f"마무리 {k}번째 줄을 길게 써요" for k in range(30)])
    assert any("마지막 사진 뒤" in x for x in K.body_check(tail, K.assemble(tail, INFO), INFO)["errors"])
    bad = out(sections=[{"heading": "", "blocks": [{"photo_nos": [3, 1], "lines": ["예쁘게 입었어요", "둘째 줄", "셋째 줄"]}]}],
              product_photo_no=2)
    e = K.body_check(bad, K.assemble(bad, INFO), INFO)["errors"]
    assert any("스타 사진이 아닌 3번" in x for x in e) and any("상품 사진 아님" in x for x in e)
    # 문단 끝 말투: 다 ~요면 되돌림, 사실 ~습니다는 조금 괜찮음
    yo = out(scene_lines=["차정원이 바닷가에서 입었어요", "", "광택이 살아났어요"], outro_lines=["좋은 조합이에요"],
             sections=[{"heading": "", "blocks": [{"photo_nos": [2], "lines": ["비니를 맞췄어요", "", "팬츠를 입었어요", "", "잘 어울려요"]}]}])
    assert any("문단 끝 '어요'" in x for x in K.body_check(yo, K.assemble(yo, INFO), INFO)["errors"])
    # 2026-12-31 사용자 "고·차이 이런 식으로 끝내니까 읽다 끊기는 느낌": 문단은 끝난 문장으로 맺는다
    assert K.dangling("빛 받는 쪽이 더 환하게 빛나고") and K.dangling("스트래플리스 라인도 그대로인데") and K.dangling("컷마다 표정만 바뀌는 재미까지")
    assert not K.dangling("질리지 않는 드레스더라고요") and not K.dangling("오늘 코디 중 최고")
    assert K.noun_end("광택 있는 소재라 가능한 차이") and not K.noun_end("이렇게 잘 어울릴 줄이야") and not K.noun_end("매번 화보로 만드는 윈터!")
    cut = out(sections=[{"heading": "", "blocks": [{"photo_nos": [2], "lines": ["비니까지 은색으로 맞췄는데", "빛 받는 쪽이 더 환하게 빛나고", "", "광택 소재라 가능한 차이"]}]}])
    assert any("끝나지 않은 말" in x for x in K.body_check(cut, K.assemble(cut, INFO), INFO)["errors"])
    nn = out(scene_lines=["차정원이 바닷가에서 입은", "실버 패딩", "", "광택 있는 소재"], outro_lines=["겨울 바다에서 본", "겨울 바다 코디"],
             sections=[{"heading": "", "blocks": [{"photo_nos": [2], "lines": ["은색 비니", "", "잘 어울려요"]}]}])
    assert any("여러 줄 문단을 명사로 끝냄" in x for x in K.body_check(nn, K.assemble(nn, INFO), INFO)["errors"])
    assert K.ending_kind("미우미우 제품이라고 합니다") == "습니다" and K.ending_kind("포인트는 목걸이 하나") == "명사·기타"
    assert K.ending_kind("더 또렷하더라고요 😊") == "요:더라고요"
    assert K.product_highlight(INFO, out(highlights=[])) == [INFO["brand"].get("product") or INFO["brand"]["brand"]]
    assert K.product_highlight({**INFO, "type": "장면형"}, out(highlights=["실버 패딩", "x"])) == ["실버 패딩"]
    assert K.product_highlight({**INFO, "type": "장면형"}, out(highlights=["패딩"])) == []
    assert K.product_highlight({**INFO, "type": "장면형"}, out(highlights=[])) == []
    noname = out(intro_lines=["노란 체크가 먼저", "눈에 들어오더라고요"])
    assert any("이름이 없음" in x for x in K.body_check(noname, K.assemble(noname, INFO), INFO)["errors"])
    many = out(sections=[{"heading": "", "blocks": [{"photo_nos": [2], "lines": ["비니를 맞췄어요", "팬츠를 입었어요", "", "광택이 살아났어요", "색이 예뻐요", "", "잘 어울려요", "분위기가 좋아요", "", "따뜻해 보여요", "가볍게 입었어요", "", "색이 환해요", "길이도 좋아요"]}]}])
    assert any("~요로 끝나는 줄" in x for x in K.body_check(many, K.assemble(many, INFO), INFO)["errors"])
    assert "대표 사진(1번)을 본문에 다시 씀" in e
    assert K.BG_TEXT.search("'026' 글자가 걸린 포토월에서도") and K.BG_TEXT.search("MBC 글자가 보이는 배경 앞에서") and not K.BG_TEXT.search("핑크 포토월 앞에 서니")
    bg = out(scene_lines=["차정원이 '026' 글자가 걸린", "포토월 앞에 섰어요"])
    assert any("배경 글자" in x for x in K.body_check(bg, K.assemble(bg, INFO), INFO)["errors"])
    sc = out(info_heading="", product_photo_no=0, product_lines=[], intro_lines=["OUDE WAAG 드레스", "30만원대예요"], tags=["전소연", "OUDEWAAG"])
    e = K.body_check(sc, K.assemble(sc, SCENE), SCENE)["errors"]
    assert "장면형 본문에 가격" in e and "장면형 본문에 브랜드 'OUDE WAAG'" in e and any("태그에 브랜드" in x for x in e)


def test_endings_v10_checks():
    # 기본 말투는 ~요 하나: ~습니다 4번 이상, 같은 맺음 3문단 연속은 되돌린다
    sec = lambda ls: [{"heading": "", "blocks": [{"photo_nos": [2], "lines": ls}]}]
    f = out(sections=sec(["비니를 맞춰 썼습니다", "", "팬츠는 짙은 색입니다", "", "배경과도 잘 어울렸습니다", "", "소매가 손등을 덮습니다", "", "따뜻해 보이네요"]))
    assert any("문단 끝 ~습니다" in x for x in K.body_check(f, K.assemble(f, INFO), INFO)["errors"])
    r = out(sections=sec(["비니를 맞춰 썼더라고요", "", "팬츠 색이 짙더라고요", "", "배경과 잘 어울리더라고요", "", "따뜻해 보이네요"]))
    assert any("세 문단 잇달아" in x for x in K.body_check(r, K.assemble(r, INFO), INFO)["errors"])
    # 한 줄 명사 문단은 괜찮고, 여러 줄 문단 끝의 명사 조각만 센다
    one = out(sections=sec(["은색 비니 하나", "", "아래로는 짙은 팬츠를 입어", "패딩 색이 더 돋보이네요"]))
    assert not any("명사로 끝냄" in x for x in K.body_check(one, K.assemble(one, INFO), INFO)["errors"])


def test_prompt_has_all_rule_docs():
    s = P.build_system_prompt()
    assert "<공통 규칙>" in s and "<제목 규칙>" in s and "<본문 규칙>" in s and "반응이 좋았던" in s
    assert P.target_length(2) == (280, 460) and P.target_length(8) == (820, 1240)


def test_prompt_fits_windows_command_line():
    # 지시문은 claude 명령줄 인자로 간다. 윈도우 한도(32,767자)를 넘으면 글쓰기가 통째로 실패한다
    s = P.build_system_prompt()
    assert len(s) <= P.PROMPT_MAX, f"지시문 {len(s)}자: 규칙 문서를 줄이거나 SKIP_SECTIONS를 늘린다"
    assert "연예 글과 무엇이 다른가" not in s and "## 4. 문체" in s and "## 9. 본문 뼈대 예시" in s


def test_write_one_retries_on_error():
    calls = []
    title = {"text": "차정원 실버 패딩.. 부산 바다에서 입은 그 패딩 얼마야?", "type": "P2", "hidden_answer": "259,000원"}

    def llm(**kw):
        calls.append(kw["user"])
        last = "공감 눌러 주세요" if len(calls) == 1 else "예쁘게 입은 하루"
        return SimpleNamespace(ok=True, cost_usd=0.01, data=out(title_candidates=[title], outro_lines=out()["outro_lines"] + [last]))
    w = W.write_one(INFO, llm, "fake", log=lambda m: None, qa_model=None)
    assert len(calls) == 2 and "고쳐서" in calls[1] and "<지난 답>" in calls[1] and w["check"]["errors"] == [] and w["title"] == title["text"]
    assert "<h1>" in W.to_html([(INFO, w)]) and "사진 출처" in W.to_markdown(INFO, w)


def test_paragraph_rule():
    assert K.paragraphs(["a", "b", "", "c", "", ""]) == [["a", "b"], ["c"]]
    long = out(intro_lines=["한 줄", "두 줄", "세 줄", "네 줄", "다섯 줄", "여섯 줄"])
    e = K.body_check(long, K.assemble(long, INFO), INFO)["errors"]
    assert any("문단 6줄" in x for x in e)
    assert "<p>한 줄<br>두 줄</p><p>세 줄</p>" in W.to_html([(INFO, {"title": "t", "data": out(), "title_rows": [], "cost_usd": 0,
        "check": {"errors": [], "warnings": [], "chars": [0]}, "blocks": [{"kind": "text", "lines": ["한 줄", "두 줄", "", "세 줄"]}]})])


def test_fact_qa_sends_photos_and_retries():
    """사실 검수: 사진 파일을 같이 보내고, 정보 줄은 검수 본문에서 빼며, 걸린 문장은 다시 쓰기 이유로 넘긴다."""
    from topics.fashion.write import qa as Q
    seen = []
    bad = {"block": 1, "sentence": "흐린 바다 앞에서", "kind": "사진과 다름", "reason": "사진은 맑음", "fix": "맑은 바다 앞에서"}

    def llm(**kw):
        seen.append(kw)
        if kw["schema"] is Q.SCHEMA:
            n_qa = sum(1 for x in seen if x["schema"] is Q.SCHEMA)
            return SimpleNamespace(ok=True, cost_usd=0.001, data={"photos": [], "issues": [bad] if n_qa == 1 else []})
        title = {"text": "차정원 실버 패딩.. 부산 바다에서 입은 그 패딩 얼마야?", "type": "P2", "hidden_answer": "259,000원"}
        return SimpleNamespace(ok=True, cost_usd=0.01, data=out(title_candidates=[title]))
    w = W.write_one(INFO, llm, "fake", log=lambda m: None, qa_model="fake-qa")
    qa_calls = [x for x in seen if x["schema"] is Q.SCHEMA]
    assert len(qa_calls) == 2 and qa_calls[0]["images"] == [p["file"] for p in INFO["photos"]]
    assert "● 브랜드" not in qa_calls[0]["user"].split("<본문>")[1] and "정보 줄(확인된 값)" in qa_calls[0]["user"]
    writer_calls = [x for x in seen if x["schema"] is not Q.SCHEMA]
    assert len(writer_calls) == 2 and "흐린 바다 앞에서" in writer_calls[1]["user"] and w["qa"]["issues"] == []


def test_extra_section_placed_before_outro_and_checked():
    mat = {**SCENE, "photos": SCENE["photos"] + [{"no": len(SCENE["photos"]) + 1, "use": "보탬 사진", "desc": "", "file": "x.jpg",
                                                    "event": "2025 MBC 방송연예대상", "outfit": "검은 벨벳 드레스"}]}
    n = len(mat["photos"])
    d = out(info_heading="", product_photo_no=0, product_lines=[], extra_heading="지난 시상식에서는 이런 드레스",
            extra_blocks=[{"photo_nos": [n], "lines": ["2025 MBC 방송연예대상에서는", "검은 벨벳 드레스를 골랐는데", "이번과는 분위기가 정반대였어요"]}])
    blocks = K.assemble(d, mat)
    kinds = [(b["kind"], b.get("no") or b.get("text")) for b in blocks]
    i = kinds.index(("heading", "지난 시상식에서는 이런 드레스"))
    assert kinds[i + 1] == ("photo", n) and blocks[-1]["lines"] == d["outro_lines"]
    assert not any("보탬" in x for x in K.body_check(d, blocks, mat)["errors"])
    bad = dict(d, extra_blocks=[{"photo_nos": [n], "lines": ["이 드레스도", "참 잘 어울렸어요"]}])
    assert any("어느 자리였는지" in x for x in K.body_check(bad, K.assemble(bad, mat), mat)["errors"])
    wrong = dict(d, extra_blocks=[{"photo_nos": [2], "lines": ["2025 MBC 방송연예대상에서는", "이랬어요"]}])
    assert any("보탬 사진이 아닌 2번" in x for x in K.body_check(wrong, K.assemble(wrong, mat), mat)["errors"])
