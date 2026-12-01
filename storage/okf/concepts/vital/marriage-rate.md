---
type: Stat Concept
title: 혼인율
description: 혼인 건수를 인구 천 명당으로 나타낸 율. 조혼인율·연령별 혼인율·일반혼인율은 분모를 구분한다.
tags: [건수와 율]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases: []
  not:
  - {text: 혼인건수, why: 그해 혼인 신고 건수(건), by: 'draft:okf-expand/1'}
  - {text: 유배우 비율, why: 현재 배우자가 있는 인구의 비중, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1B83A15.md, name: 시도/성/연령별 혼인율}
  - {table: /tables/101/DT_1B83A34.md, name: 시도/일반혼인율}
  - {table: /tables/101/INH_1B8000F_03.md, name: '혼인건수, 조혼인율'}
  - {table: /tables/101/DT_1B8000G.md, name: '월.분기.연간 인구동향(출생,사망,혼인,이혼)'}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [일반혼인율 표 DT_1B83A34는 연령 구분 없이 천 명당을 표시합니다. 일반혼인율과 해당 연령 인구 천 명당의 연령별 혼인율을 한 묶음으로 설명하면 분모가 혼동됩니다., ‘결혼율’은 혼인율 외에 현재 결혼한 사람의 비중으로 읽힐 수 있습니다. DT_1B8000G는 조혼인율·일반혼인율을 제공합니다.]
---
# 정의

혼인 건수를 인구 천 명당으로 나타낸 율. 조혼인율·연령별 혼인율·일반혼인율은 분모를 구분한다.

# 헷갈리는 말

- 혼인건수 — 그해 혼인 신고 건수(건)
- 유배우 비율 — 현재 배우자가 있는 인구의 비중

# 표

- [시도/성/연령별 혼인율](/tables/101/DT_1B83A15.md)
- [시도/일반혼인율](/tables/101/DT_1B83A34.md)
- [혼인건수, 조혼인율](/tables/101/INH_1B8000F_03.md)
- [월.분기.연간 인구동향(출생,사망,혼인,이혼)](/tables/101/DT_1B8000G.md)
