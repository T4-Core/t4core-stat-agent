"""LLM 재정렬 모델 지정 (llm_rerank.model) — 리랭커만 다른 모델(GPT 등)로, 질의 분석 모델은 그대로

HCX·GPT 없음 — 가짜 chat_fn 이 받은 인자를 기록
  1) model 을 주면 chat_fn 에 model 인자가 감 · 안 주면 예전처럼 model 인자 없이 (기존 가짜 함수·기본 모델 그대로)
  2) 캐시 키에 모델 — 같은 질문·후보라도 모델이 다르면 다시 부름 (HCX 로 만든 캐시를 GPT 결과로 쓰지 않게)
     모델을 안 주면 키가 예전과 같음 (이전 실행의 재정렬 캐시를 그대로 이어받음)
  3) 검색기 설정 llm_rerank.model 이 재정렬까지 전달됨
"""
from types import SimpleNamespace

import pytest

from backend.rag.search import llm_rerank as LR
from backend.rag.search.engine import TableSearch
from tests.test_okf_search import Corpus

H = [{"tbl_id": t, "score": 1.0, "rank": i} for i, t in enumerate("ABC", 1)]
F = {t: None for t in "ABC"}
QV = SimpleNamespace(years=[2024], sido=[], subs=[], axis=None, want_age=False, want_sex=False)


def _chat(out, calls):
    def f(messages, schema=None, max_tokens=0, **kw):
        calls.append(kw)
        return out
    return f


def _old_chat(out, calls):
    """model 인자를 모르는 예전 모양의 가짜 함수"""
    def f(messages, schema=None, max_tokens=0):
        calls.append({})
        return out
    return f


@pytest.fixture(autouse=True)
def plain(monkeypatch):
    monkeypatch.setattr(LR, "card", lambda n, h, f, sib_of=None, con_of=None, okf_lines=None: f"[{n}] {h['tbl_id']}")
    LR._cache.clear()
    yield
    LR._cache.clear()


def test_model_passed_to_chat():
    calls = []
    hits, note = LR.rerank("q", QV, H, F, 3, _chat({"order": [3, 1, 2]}, calls), model="gpt-x")
    assert calls == [{"model": "gpt-x"}] and [h["tbl_id"] for h in hits] == ["C", "A", "B"]
    assert note == "llm@gpt-x"


def test_no_model_keeps_old_call():
    calls = []
    hits, note = LR.rerank("q", QV, H, F, 3, _old_chat({"order": [2]}, calls))
    assert calls == [{}] and note == "llm" and hits[0]["tbl_id"] == "B"


def test_cache_key_has_model():
    calls = []
    LR.rerank("q", QV, H, F, 3, _chat({"order": [2]}, calls), model="hcx-a")
    LR.rerank("q", QV, H, F, 3, _chat({"order": [3]}, calls), model="gpt-x")   # 모델이 다르면 다시 부름
    hits, note = LR.rerank("q", QV, H, F, 3, _chat({"order": [1]}, calls), model="gpt-x")
    assert len(calls) == 2 and note == "cache" and hits[0]["tbl_id"] == "C"
    LR.rerank("q", QV, H, F, 3, _chat({"order": [1]}, calls))                  # 모델 없음 = 또 다른 키
    assert len(calls) == 3


def test_cache_key_without_model_unchanged():
    """모델을 안 주면 키가 예전 모양 그대로 (이전 실행 llm_rerank_cache.jsonl 을 이어받을 수 있게)"""
    calls = []
    LR.rerank("q", QV, H, F, 3, _chat({"order": [2]}, calls))
    (key,) = list(LR._cache)
    assert "gpt" not in key and "model" not in key


def test_search_setting_reaches_rerank():
    calls = []
    q = "2024년 세종 세대구성별 가구"                                              # 후보 2개 (하나면 재정렬을 건너뜀)
    s = TableSearch(Corpus(), facets_source="meta", llm_rerank=True, chat_fn=_chat({"order": [1]}, calls),
                    settings={"llm_rerank": {"model": "gpt-x"}})
    r = s.search(q, None, 4, question=q, today="2026-11-23")
    assert calls and all(c == {"model": "gpt-x"} for c in calls) and r["llm"].endswith("@gpt-x")
    old = []
    off = TableSearch(Corpus(), facets_source="meta", llm_rerank=True, chat_fn=_old_chat({"order": [1]}, old))
    r = off.search(q, None, 4, question=q, today="2026-11-23")                  # 설정에 model 이 없으면 예전 호출
    assert old == [{}] and r["llm"] == "llm"


# ── 섞기 (llm_rerank.mode = blend) ─────────────────────────────
def test_blend_keeps_strong_original():
    """GPT 순서 C·A·B, 원래 A·B·C → blend(k=5, 1:1) 는 A·C·B (원래 1위를 GPT 순위 하나 차이로 뒤집지 않음)
    A: 1/(5+2) + 1/(5+1) = .310 · C: 1/(5+1) + 1/(5+3) = .292 · B: 1/(5+3) + 1/(5+2) = .268"""
    calls = []
    hits, note = LR.rerank("q", QV, H, F, 3, _chat({"order": [3, 1, 2]}, calls), mode="blend")
    assert [h["tbl_id"] for h in hits] == ["A", "C", "B"] and note == "llm+blend"
    assert [h["stages"]["llm"]["rank"] for h in hits] == [2, 1, 3]                # GPT 가 준 순위는 그대로 남김


def test_blend_weight_follows_llm():
    calls = []
    hits, _ = LR.rerank("q", QV, H, F, 3, _chat({"order": [3, 1, 2]}, calls), mode="blend", blend_weight=3.0)
    assert hits[0]["tbl_id"] == "C"                                              # GPT 쪽 가중을 크게 하면 GPT 1위


def test_blend_reuses_cache():
    """섞는 방식은 캐시 키에 없음 — replace 로 받은 GPT 답을 blend 시험에 다시 씀 (GPT 0회)"""
    calls = []
    a, _ = LR.rerank("q", QV, H, F, 3, _chat({"order": [3, 1, 2]}, calls))
    b, note = LR.rerank("q", QV, H, F, 3, _chat({"order": [1]}, calls), mode="blend")
    assert len(calls) == 1 and note == "cache+blend"
    assert [h["tbl_id"] for h in a] == ["C", "A", "B"] and [h["tbl_id"] for h in b] == ["A", "C", "B"]


def test_search_blend_setting():
    calls = []
    q = "2024년 세종 세대구성별 가구"
    s = TableSearch(Corpus(), facets_source="meta", llm_rerank=True, chat_fn=_chat({"order": [2, 1]}, calls),
                    settings={"llm_rerank": {"mode": "blend", "base_weight": 5.0}})
    base = TableSearch(Corpus(), facets_source="meta", llm_rerank=False).search(q, None, 4, question=q, today="2026-11-23")
    r = s.search(q, None, 4, question=q, today="2026-11-23")
    assert r["llm"] == "llm+blend" and r["hits"][0]["tbl_id"] == base["hits"][0]["tbl_id"]   # 원래 쪽이 크면 원래 1위
