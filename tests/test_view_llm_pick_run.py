"""행·열 정의는 단위마다 첫 View(1위)에만 — 켜지 않으면 넘기지 않음 (검색·DuckDB·HCX 없음)"""
from backend.rag.view import run as R


class Con:
    def close(self):
        pass


def fake_build(calls):
    def build(tbl_id, f, num, con=None, **kw):
        calls.append((tbl_id, kw.get("pick")))
        return {"id": num, "table": {"rows": []}, "metadata": {}}, []
    return build


def search(sq, top_k, filters=None, question=None, unit=None):
    return [{"tbl_id": f"T{i}", "rank": i} for i in (1, 2, 3)]


B = {"original": "2020년 태안군 화장실이 2개인 단독주택은?", "rewritten": "2020년 태안군 화장실 2개 단독주택_계 호수",
     "filters": {"대상": ["단독주택_계"], "조건": ["화장실 2개"]}}


def run(monkeypatch, **kw):
    calls = []
    monkeypatch.setattr(R, "connect", Con)
    monkeypatch.setattr(R, "build_view", fake_build(calls))
    R.run_query(B, top_k=3, n_views=3, search_fn=search, **kw)
    return calls


def test_pick_only_first_view(monkeypatch):
    calls = run(monkeypatch, llm_pick={"model": "HCX-007"})
    assert [t for t, _ in calls] == ["T1", "T2", "T3"]
    first = calls[0][1]
    assert first["model"] == "HCX-007" and first["question"] == B["original"] and first["rewritten"] == B["rewritten"]
    assert calls[1][1] is None and calls[2][1] is None


def test_pick_off_by_default(monkeypatch):
    assert all(p is None for _, p in run(monkeypatch))
