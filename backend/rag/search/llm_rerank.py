"""예전 경로 — LLM 재정렬은 backend/rag/rerank/llm.py 로 옮김. 같은 모듈 객체를 가리킴 (캐시·monkeypatch 가 한 곳에 걸리게)"""
import sys

from backend.rag.rerank import llm as _m

sys.modules[__name__] = _m
