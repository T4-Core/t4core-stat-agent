---
type: Stat Concept
title: 이혼건수
description: 이혼 사건 수(건). 인구동향 총괄표는 신고 시점으로 집계하며 발생기준 표도 따로 제공된다.
tags: [건수와 율]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 이혼 건수, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 이혼율, why: 인구 기준으로 환산한 이혼 건수로 조이혼율과 연령별·일반 이혼율의 분모를 구분한다., by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1B85002.md, name: 이혼부부의 연령별 이혼}
  - {table: /tables/101/DT_1B85003.md, name: 시도/연령(각세)별 이혼}
  - {table: /tables/101/DT_1B85004.md, name: 시도/이혼사유별 이혼}
  - {table: /tables/101/DT_1B85005.md, name: 시도/이혼종류별 이혼}
  - {table: /tables/101/DT_1B85006.md, name: 시도/혼인지속기간(동거기간)별 이혼}
  - {table: /tables/101/DT_1B85007.md, name: 시도/미성년자녀수별 이혼}
  - {table: /tables/101/DT_1B85008.md, name: 연령(5세)/ 혼인지속기간(동거기간)별 이혼}
  - {table: /tables/101/DT_1B85010.md, name: 연령(5세)/교육정도별 이혼}
  - {table: /tables/101/DT_1B85019.md, name: 연령(5세)/이혼종류별 이혼}
  - {table: /tables/101/DT_1B85020.md, name: 연령(5세)/미성년자녀수별 이혼}
  - {table: /tables/101/DT_1B85023.md, name: 연령(5세)/외국인 아내의 국적별 이혼}
  - {table: /tables/101/DT_1B85024.md, name: 연령(5세)/외국인 남편의 국적별 이혼}
  - {table: /tables/101/DT_1B85025.md, name: 미성년자녀수/외국인 아내의 국적별 이혼}
  - {table: /tables/101/DT_1B85026.md, name: 미성년자녀수/외국인 남편의 국적별 이혼}
  - {table: /tables/101/DT_1B85027.md, name: 시도/연령(5세)별 이혼}
  - {table: /tables/101/DT_1B85028.md, name: 연령(5세)/이혼사유별 이혼}
  - {table: /tables/101/DT_1B85033.md, name: 시도/시군구/월별 이혼}
  - {table: /tables/101/DT_1B85B21.md, name: 시도/시군구/외국인 아내의 국적별 이혼}
  - {table: /tables/101/DT_1B85B22.md, name: 시도/시군구/외국인 남편의 국적별 이혼}
  - {table: /tables/101/DT_1BB0003.md, name: 다문화 유형별 이혼}
  - {table: /tables/101/INH_1B8000F_04.md, name: '이혼건수, 조이혼율'}
  - {table: /tables/101/DT_1B8000G.md, name: '월.분기.연간 인구동향(출생,사망,혼인,이혼)'}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [‘이혼율’ 설명의 전체 인구 천 명당은 조이혼율에 해당하며 연령별·일반 이혼율의 분모가 따로 있습니다., DT_1B8000G에 신고월 기준 이혼건수가 있습니다. 발생기준 연도판까지 연결하려면 설명에 집계 시점 차이를 써야 합니다.]
---
# 정의

이혼 사건 수(건). 인구동향 총괄표는 신고 시점으로 집계하며 발생기준 표도 따로 제공된다.

# 헷갈리는 말

- 이혼율 — 인구 기준으로 환산한 이혼 건수로 조이혼율과 연령별·일반 이혼율의 분모를 구분한다.

# 표

- [이혼부부의 연령별 이혼](/tables/101/DT_1B85002.md)
- [시도/연령(각세)별 이혼](/tables/101/DT_1B85003.md)
- [시도/이혼사유별 이혼](/tables/101/DT_1B85004.md)
- [시도/이혼종류별 이혼](/tables/101/DT_1B85005.md)
- [시도/혼인지속기간(동거기간)별 이혼](/tables/101/DT_1B85006.md)
- [시도/미성년자녀수별 이혼](/tables/101/DT_1B85007.md)
- [연령(5세)/ 혼인지속기간(동거기간)별 이혼](/tables/101/DT_1B85008.md)
- [연령(5세)/교육정도별 이혼](/tables/101/DT_1B85010.md)
- [연령(5세)/이혼종류별 이혼](/tables/101/DT_1B85019.md)
- [연령(5세)/미성년자녀수별 이혼](/tables/101/DT_1B85020.md)
- [연령(5세)/외국인 아내의 국적별 이혼](/tables/101/DT_1B85023.md)
- [연령(5세)/외국인 남편의 국적별 이혼](/tables/101/DT_1B85024.md)
- [미성년자녀수/외국인 아내의 국적별 이혼](/tables/101/DT_1B85025.md)
- [미성년자녀수/외국인 남편의 국적별 이혼](/tables/101/DT_1B85026.md)
- [시도/연령(5세)별 이혼](/tables/101/DT_1B85027.md)
- [연령(5세)/이혼사유별 이혼](/tables/101/DT_1B85028.md)
- [시도/시군구/월별 이혼](/tables/101/DT_1B85033.md)
- [시도/시군구/외국인 아내의 국적별 이혼](/tables/101/DT_1B85B21.md)
- [시도/시군구/외국인 남편의 국적별 이혼](/tables/101/DT_1B85B22.md)
- [다문화 유형별 이혼](/tables/101/DT_1BB0003.md)
- [이혼건수, 조이혼율](/tables/101/INH_1B8000F_04.md)
- [월.분기.연간 인구동향(출생,사망,혼인,이혼)](/tables/101/DT_1B8000G.md)
