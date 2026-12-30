# -*- coding: utf-8 -*-
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from stages.stage08_homefeed import fashion as F  # noqa: E402


def _p(text: str) -> str:
    return f'<p class="se-text-paragraph se-text-paragraph-align-center " id="x"><span>{text}</span></p>'


def _img(name: str, w: int, h: int, caption: str = "") -> str:
    cap = f'<div class="se-module se-module-text se-caption">{_p(caption)}</div>' if caption else ""
    return (f'<div class="se-component se-image se-l-default"><img src="x" data-lazy-src="https://postfiles.pstatic.net/a/b/{name}?type=w773" '
            f'data-width="{w}" data-height="{h}" class="se-image-resource" />{cap}</div>')


PAGE = (
    '<html><div class="se-main-container">'
    + _img("IMG_0317.JPG", 600, 800, "@걍밍경 유튜브")
    + '<div class="se-component se-text se-l-default">'
    + _p("강민경 유튜브 영상에 송혜교가 나왔어요.")
    + _p("본인 인스타그램 피드에도 올렸더라고요.")
    + _p("● 제품명 : 클로브 스트라이프 플리스")
    + _p("● 가격 : 158,000원 (15% 할인 134,300원)")
    + _p("카멜은 2월 3일 예약배송이에요. 찾아보니 공식몰 기준이에요.")
    + _p("*이미지출처 : 송혜교 인스타그램, 클로브")
    + "</div>"
    + _img("01_CLOVE_fleece_camel.jpg", 800, 800)
    + _img("image.png", 900, 500)
    + '<div class="se-component se-oglink se-l-default"><a href="https://smartstore.naver.com/abc/products/1" class="se-oglink-info">x</a></div>'
    + '<div class="se-component se-oglink se-l-default"><a href="https://blog.naver.com/me/1" class="se-oglink-info">x</a></div>'
    + '</div><div class="_checkVisible"></div></html>'
)


def test_source_signals():
    s = F.source_signals(PAGE)
    assert s["mentions"]["유튜브"] == 1 and s["mentions"]["인스타그램·SNS"] >= 2  # 출처 줄도 인스타 언급으로 센다
    assert s["mentions"]["쇼핑몰·가격 검색"] == 1 and s["mentions"]["브랜드 공식(몰·계정·모델)"] == 1
    assert s["has_credit"] and s["captions"] == 1 and s["caption_credit"] == 1
    assert s["credit_kinds"]["인스타그램"] >= 1 and s["credit_kinds"]["유튜브"] == 1
    assert s["prices"] == 2 and s["spec_fields"] == ["가격", "제품명"]
    assert s["discount"] and s["stock"] and s["speculate"] and not s["disclosure"]
    assert s["links"] == {"네이버 쇼핑·스토어": 1, "블로그(같은 블로그·다른 블로그)": 1}
    im = s["images"]
    assert im["n"] == 3 and im["square"] == 1 and im["portrait"] == 1 and im["landscape"] == 1 and im["png"] == 1
    assert im["file_kinds"] == {"폰 사진·스크린샷(IMG_숫자)": 1, "영문 설명 이름(브랜드몰·보도사진 등)": 1, "붙여넣기(image.png)": 1}


def test_file_kind_and_selection():
    assert F.file_kind("IMG＿2690.JPG").startswith("폰")
    assert F.file_kind("SE-87D19AEF-ABA5-4256-8C6D-F8E4429085A0.jpg").startswith("에디터")
    assert F.file_kind("900_1_(4)_(3).jpg").startswith("그 밖")
    assert F.is_star_fashion({"names": ["송혜교"], "directory": "패션·미용", "title": "송혜교 근황"})
    assert F.is_star_fashion({"names": ["수지"], "directory": "방송", "title": "수지 유퀴즈 203만원 가디건"})
    assert not F.is_star_fashion({"names": ["김대석"], "directory": "요리·레시피", "title": "알토란 김대석 돼지불백 레시피"})
    assert not F.is_star_fashion({"names": [], "directory": "패션·미용", "title": "연예인들의 머플러 코디 모음"})


def test_group_stats():
    r = {"blog_id": "a", "log_no": 1, "title": "송혜교 후리스", "chars": 800, "tags": ["a"], "added_at": "2026-12-29T22:00:00+09:00",
         "headings": [{"element": "quotation:line"}], "decorations": [{"kinds": ["bold"]}], "styles": {"polite": 8, "plain": 2},
         "hf": {"retrievers": {"category_best_global": 2}, "exposures": 2, "first_seen": "2026-12-30T10:00:00+09:00"},
         "src": F.source_signals(PAGE)}
    g = F.group_stats([r])
    assert g["posts"] == 1 and g["price_posts"] == 100.0 and g["credit_any"] == 100.0
    assert g["hour_bands"]["21~23시"] == 100.0 and g["lag_hours_median"] == 12.0 and g["polite_share"] == 80.0
    assert g["heading_elements"] == {"quotation": 100.0} and g["retrievers"] == {"category_best_global": 100.0}
    md = F.to_markdown({"groups": {"SF_HF": g}, "blogs": [], "examples": []})
    assert "홈판 스타 패션 (1글·1블로그)" in md
