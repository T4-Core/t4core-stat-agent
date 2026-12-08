"""
파이프라인 설정 — configs/pipeline.yaml (또는 환경변수 PIPELINE_CONFIG) → Settings

  from backend.core.settings import get_settings, with_overrides
  s = get_settings()                          # 파일에서 한 번 읽어 캐시
  s2 = with_overrides({"base_year": 2025})    # 일부만 바꾼 설정 (API 요청의 overrides 와 같은 방법)

검색 채널 가중치·계수는 configs/search.yaml (backend/rag/search/engine.py)
"""
import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field


class Settings(BaseModel):
    # 필수 슬롯·시점 규칙
    required_slots: list[str] = Field(default_factory=lambda: ["시점", "지역", "대상"])
    base_year: int = 2026
    base_year_mode: str = "data"                 # data = CSV 값 사전의 최신 연도 / fixed = base_year
    trend_years: int = 5
    # '요즘·최근' → 시점 없이 표마다 가진 최신 연도 (recent_min_year 전에 끝난 표는 '없음')
    recent_words: list[str] = Field(default_factory=lambda: ["최근", "요즘", "근래", "요새", "최신"])
    # '현재·지금' → current_year 한 해만 (그 해가 없는 표는 다른 해로 대신하지 않고 '없음')
    current_words: list[str] = Field(default_factory=lambda: ["현재", "지금"])
    current_year: int = 2025
    recent_min_year: int = 2020
    trend_words: list[str] = Field(default_factory=lambda: ["추이", "변화", "흐름", "추세", "동향", "변동"])
    trend_intents: list[str] = Field(default_factory=lambda: ["추이"])
    year_axes: list[str] = Field(default_factory=lambda: ["연도", "연도별", "년도", "해", "시점", "기간", "연간"])
    year_compare_years: int = 0                  # 해끼리 비교(비교축 연도)인데 시점이 없을 때: 0 = 표의 수록 기간 전체 / N = 최근 N년
    n_options: int = 20
    clarify_mode: str = "soft"                   # soft = 없는 시점=최신·지역=전국으로 진행 / strict = needs_clarification
    # 동의어·CSV 값 사전
    csv_scope: str = "selected"
    min_alias_len: int = 2
    fuzzy_cutoff: float = 0.72
    contain_min_len: int = 2
    # 검색 문장
    search_text_mode: str = "rule"               # rule = 재작성 문장 + CSV 표준 이름 / llm = HCX 로 한 번 더
    question_terms: bool = True
    question_terms_max_share: float = 0.15
    question_terms_max: int = 6
    role_units: bool = True
    # 정규 어휘 사전 (query_analyzer/vocab.py) — 재작성 슬롯 값 중 표 항목·분류 코드·질문 원문 어디에도 근거 없는 값
    vocab_check: str = "drop"                    # drop = 지움(지역·성별 값은 그 칸으로 옮김) / log = 기록만 / off
    vocab_slots: list[str] = Field(default_factory=lambda: ["대상", "지표", "조건"])
    vocab_alias_fill: bool = True                # 질문의 별칭('싱글맘') → 정규 이름('모+미혼자녀')을 조건에 더함
    slot_prompt_mode: str = "strict"             # strict = 지금 프롬프트 / relaxed = 지표를 확신할 때만·내용어 보존·역할·제외·단위 (slots.RELAX_SYS)
    question_word_check: bool = False            # 질문의 명사 중 슬롯·검색 문장 어디에도 없는 것 → 검색 문장 끝에 (최대 3, 필터에는 없음)
    vocab_demote_text: bool = False              # drop 으로 지운 값 중 질문에 있는 말로만 된 값 → 필터에선 빼고 검색 문장에만 남김
                                                 # ('이주배경 내국인' 이 사전에 없어 지워지면 검색어에서도 사라지던 문제). 기본 끔
    vocab_path: str = ""                         # 비우면 CSV_INDEX_DIR/vocab.json (없으면 CSV 값 사전으로 바로 만듦)
    # 벡터 후보 (query_analyzer/vocab_suggest.py) — 질문 낱말이 사전에 없을 때 비슷한 표 이름 후보. 확정은 HCX(후보 안에서만)·사람
    vocab_suggest: str = "log"                   # off / log = 후보만 기록 / hcx = HCX 가 후보 목록 안에서 같은 뜻만 고름
    vocab_suggest_embedder: str = "hcx"          # hcx | arctic-ko | bge-m3-ko | ens-ko | hash (벡터 파일과 같은 임베더)
    vocab_suggest_k: int = 5
    vocab_suggest_min_score: float = 0.55        # 코사인 하한 — 임베더마다 다르니 log 로 보고 조정
    vocab_suggest_max_terms: int = 3             # 질문 하나에서 후보를 찾을 낱말 수
    vocab_suggest_learn: bool = True             # hcx 가 고른 짝 → 학습 사전 '승인 대기' (승인 전엔 쓰지 않음)
    # OKF 지식 카탈로그 (backend/rag/okf, docs/OKF_FORMAT.md) — 빌드(okf_build/CURRENT)가 있으면 정규 어휘 사전·별칭을 거기서 읽음
    okf_use: bool = True
    okf_dir: str = ""                            # 비우면 storage/okf (OKF_DIR)
    okf_build_dir: str = ""                      # 비우면 storage/okf_build (OKF_BUILD_DIR)
    # 서브쿼리
    split_when_no_common_table: bool = True
    split_policy: str = "always"                 # always / no_common_table
    max_sub_queries: int = 4
    # View 묶음 · Point 충돌 · 선택
    view_top_k: int = 10
    view_n_views: int = 3
    view_keep_unusable: bool = True
    view_main_with_subs: bool = False
    view_text_match: bool = False                # View 가 슬롯으로 흔한 말만 맞췄거나 못 고르면 재작성 문장의 단어로 값 고르기 (view/text_match.py)
    view_llm_pick: bool = False                  # 단위의 첫 View 에서 규칙이 약하면 HCX 가 항목·분류 값을 다시 고름 (view/llm_pick.py)
    view_llm_pick_model: str = "HCX-007"
    view_first_only_when_same: bool = False      # View 2개의 겹치는 교차점 값이 모두 같고 2순위에만 있는 교차점이 없으면 1순위만
    view_stitch: bool = False                    # 검색 결과의 stitch(같은 통계의 다른 연도 표)로 View 를 더 만들어 함께 넘김
    view_records_per_unit: int = 0               # >0 = 검색 단위마다 답변으로 넘길 Record 를 이만큼 채움 (View 실패·요청 지표 없는 표는
                                                 #   건너뛰고 다음 후보로) + 자동 선택이어도 고르지 않은 무리의 Record 를 뒤에 함께 (0 = 기존)
    conflict_indicator_core: bool = True         # 지표가 '표 이름에만 있음' 이면 핵심어('혼인건수' → '혼인')로 항목을 다시 확인
    conflict_rel_tol: float = 0.0
    conflict_abs_tol: float = 1e-9
    conflict_allow_partial: list[str] = Field(default_factory=lambda: ["시점"])
    conflict_preview_points: int = 6
    conflict_max_footnotes: int = 8
    selection_ttl_hours: int = 168
    # 기록
    save_runs: bool = False

    def trend_range(self):
        return list(range(self.base_year - self.trend_years + 1, self.base_year + 1))


ENV_OVERRIDES = {"PIPELINE_CLARIFY_MODE": "clarify_mode", "PIPELINE_BASE_YEAR_MODE": "base_year_mode"}


def config_path():
    from backend.core.config import CONFIGS_DIR
    return Path(os.getenv("PIPELINE_CONFIG") or CONFIGS_DIR / "pipeline.yaml")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    p = config_path()
    data = {}
    if p.exists():
        import yaml
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    for env, key in ENV_OVERRIDES.items():
        if os.getenv(env):
            data[key] = os.environ[env]
    return Settings(**data)


def with_overrides(overrides=None) -> Settings:
    s = get_settings()
    return s.model_copy(update=dict(overrides)) if overrides else s
