---
type: Stat Concept
title: 추계가구
description: 장래가구추계의 가구 전망치. 총조사 일반가구와 다른 추계값
tags: [집계 기준, 추계]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 장래가구, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  - {text: 가구 전망, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 일반가구, why: 인구총조사의 실적값, by: 'draft:okf-expand/1'}
  - {text: 인구총조사 일반가구 수, why: 인구총조사에서 조사한 일반가구 수, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1BZ05011.md, name: 가구주의 성/연령별 추계가구-전국}
  - {table: /tables/101/DT_1BZ05012.md, name: 가구주의 성/연령/혼인상태별 추계가구-전국}
  - {table: /tables/101/DT_1BZ0502.md, name: 가구주의 연령/가구유형별 추계가구-전국}
  - {table: /tables/101/DT_1BZ05041.md, name: 가구주의 성/연령별 추계가구-시도}
  - {table: /tables/101/DT_1BZ05042.md, name: 가구주의 성/연령/혼인상태별 추계가구-시도}
  - {table: /tables/101/DT_1BZ0505.md, name: 가구주의 연령/가구유형별 추계가구_시도}
  - {table: /tables/101/DT_1BZ0506.md, name: 가구주의 연령/가구원수별 추계가구_시도}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [‘일반가구’ 자체가 실적값이라는 설명은 범위가 넓습니다. 비교 항목을 ‘인구총조사 일반가구 수’로 좁히면 추계 표의 가구 범주와 구분됩니다.]
---
# 정의

장래가구추계가 가구주 성·연령·가구유형 등으로 낸 추계 가구 수. 질문에 추계·전망·미래가 있을 때의 기준이다.

# 헷갈리는 말

- 일반가구 — 인구총조사의 실적값
- 인구총조사 일반가구 수 — 인구총조사에서 조사한 일반가구 수

# 표

- [가구주의 성/연령별 추계가구-전국](/tables/101/DT_1BZ05011.md)
- [가구주의 성/연령/혼인상태별 추계가구-전국](/tables/101/DT_1BZ05012.md)
- [가구주의 연령/가구유형별 추계가구-전국](/tables/101/DT_1BZ0502.md)
- [가구주의 성/연령별 추계가구-시도](/tables/101/DT_1BZ05041.md)
- [가구주의 성/연령/혼인상태별 추계가구-시도](/tables/101/DT_1BZ05042.md)
- [가구주의 연령/가구유형별 추계가구_시도](/tables/101/DT_1BZ0505.md)
- [가구주의 연령/가구원수별 추계가구_시도](/tables/101/DT_1BZ0506.md)
