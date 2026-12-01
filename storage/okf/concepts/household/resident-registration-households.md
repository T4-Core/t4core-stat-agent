---
type: Stat Concept
title: 주민등록세대
description: 주민등록표상 세대 수. 인구총조사 '가구'(함께 사는 생활 단위)와 집계 단위가 달라 값이 다름
tags: [집계 기준]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 주민등록 세대, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  - {text: 주민등록상 세대 수, by: 'draft:okf-expand/1', at: '2026-12-01T12:21:28+09:00'}
  not:
  - {text: 일반가구, why: 인구총조사의 생활 단위 가구, by: 'draft:okf-expand/1'}
  - {text: 가구, why: 인구총조사 기준의 가구, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1B040B3.md, name: 행정구역(시군구)별 주민등록세대수}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [‘세대수’ 단독은 주택·아파트 세대 수에도 쓰입니다. 비교 목록의 ‘가구’는 총조사·추계 등으로 갈릴 수 있으므로 ‘총조사 가구’로 한정하세요.]
---
# 정의

주민등록인구현황의 세대 수. 실제로 함께 사는지와 관계없이 주민등록표 단위로 센다.

# 헷갈리는 말

- 일반가구 — 인구총조사의 생활 단위 가구
- 가구 — 인구총조사 기준의 가구

# 표

- [행정구역(시군구)별 주민등록세대수](/tables/101/DT_1B040B3.md)
