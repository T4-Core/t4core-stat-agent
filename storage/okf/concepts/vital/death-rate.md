---
type: Stat Concept
title: 사망률
description: 조사망률은 인구 천 명당, 연결된 연령별 사망률 실적표는 해당 연령 인구 10만 명당 사망자 수다.
tags: [건수와 율]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases: []
  not:
  - {text: 사망자 수, why: 그해 사망한 사람 수(명), by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1B80A13.md, name: '성/연령(5세) 사망자수, 사망률'}
  - {table: /tables/101/DT_1B80A17.md, name: 시도/성/연령(5세)별 사망률(1996~)}
  - {table: /tables/101/DT_1B80A18.md, name: '시군구/성/연령(5세)별 사망자수(1997~), 사망률(1998~)'}
  - {table: /tables/101/DT_1BPA203.md, name: 장래 성 및 연령별 사망률 / 전국}
  - {table: /tables/101/INH_1B8000F_02.md, name: '사망자수, 조사망률, 기대수명'}
  - {table: /tables/101/DT_1B8000G.md, name: '월.분기.연간 인구동향(출생,사망,혼인,이혼)'}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [DT_1B80A13·DT_1B80A17·DT_1B80A18은 연령별 사망률을 인구 10만 명당으로 표시합니다. 조사망률의 인구 천 명당과 분모를 구분해야 합니다., DT_1B8000G에는 조사망률 항목이 있어 연결 후보입니다.]
---
# 정의

조사망률은 인구 천 명당, 연결된 연령별 사망률 실적표는 해당 연령 인구 10만 명당 사망자 수다.

# 헷갈리는 말

- 사망자 수 — 그해 사망한 사람 수(명)

# 표

- [성/연령(5세) 사망자수, 사망률](/tables/101/DT_1B80A13.md)
- [시도/성/연령(5세)별 사망률(1996~)](/tables/101/DT_1B80A17.md)
- [시군구/성/연령(5세)별 사망자수(1997~), 사망률(1998~)](/tables/101/DT_1B80A18.md)
- [장래 성 및 연령별 사망률 / 전국](/tables/101/DT_1BPA203.md)
- [사망자수, 조사망률, 기대수명](/tables/101/INH_1B8000F_02.md)
- [월.분기.연간 인구동향(출생,사망,혼인,이혼)](/tables/101/DT_1B8000G.md)
