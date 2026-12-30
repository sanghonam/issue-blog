# -*- coding: utf-8 -*-
"""옛 경로 별칭 → topics/entertain/collect/parsers.py (DESIGN §9.9).
기존 테스트·코드가 이 경로로 불러와도 같은 모듈 객체를 쓰게 한다(monkeypatch가 진짜 모듈에 닿도록)."""
import sys

import topics.entertain.collect.parsers as _m

sys.modules[__name__] = _m
