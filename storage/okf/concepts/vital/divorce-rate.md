---
type: Stat Concept
title: 이혼율
description: 이혼 건수를 인구 천 명당으로 나타낸 율. 조이혼율·연령별 이혼율·일반이혼율은 분모를 구분한다.
tags: [건수와 율]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases: []
  not:
  - {text: 이혼건수, why: 그해 이혼 신고 건수(건), by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1B85009.md, name: 시도/성/연령별 이혼율}
  - {table: /tables/101/DT_1B85031.md, name: 시도/일반이혼율}
  - {table: /tables/101/INH_1B8000F_04.md, name: '이혼건수, 조이혼율'}
  - {table: /tables/101/DT_1B8000G.md, name: '월.분기.연간 인구동향(출생,사망,혼인,이혼)'}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: ['DT_1B85009는 해당 연령 인구 천 명당을 명시하고, DT_1B85031은 천 명당이라는 단위만 표시합니다. 일반이혼율을 유배우 인구 천 명당으로 보는 근거는 연결 표에서 확인되지 않습니다.', DT_1B8000G에는 조이혼율과 일반이혼율이 모두 있습니다.]
---
# 정의

이혼 건수를 인구 천 명당으로 나타낸 율. 조이혼율·연령별 이혼율·일반이혼율은 분모를 구분한다.

# 헷갈리는 말

- 이혼건수 — 그해 이혼 신고 건수(건)

# 표

- [시도/성/연령별 이혼율](/tables/101/DT_1B85009.md)
- [시도/일반이혼율](/tables/101/DT_1B85031.md)
- [이혼건수, 조이혼율](/tables/101/INH_1B8000F_04.md)
- [월.분기.연간 인구동향(출생,사망,혼인,이혼)](/tables/101/DT_1B8000G.md)
