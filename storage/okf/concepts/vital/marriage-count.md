---
type: Stat Concept
title: 혼인건수
description: 혼인 사건 수(건). 인구동향 총괄표는 신고 시점으로 집계하며 발생기준 표도 따로 제공된다.
tags: [건수와 율]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 결혼 건수, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 혼인율, why: 인구 기준으로 환산한 혼인 건수로 조혼인율과 연령별·일반 혼인율의 분모를 구분한다., by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1B83A02.md, name: 혼인부부의 연령별 혼인}
  - {table: /tables/101/DT_1B83A03.md, name: 시도/연령(각세)별 혼인}
  - {table: /tables/101/DT_1B83A04.md, name: 시도/직업별(~2007) 혼인}
  - {table: /tables/101/DT_1B83A06.md, name: 시도/초혼연령별 혼인}
  - {table: /tables/101/DT_1B83A07.md, name: 시도/재혼연령별 혼인}
  - {table: /tables/101/DT_1B83A08.md, name: 시도/초혼부부의 연령차별 혼인}
  - {table: /tables/101/DT_1B83A11.md, name: 시도/부부의 혼인종류별 혼인}
  - {table: /tables/101/DT_1B83A12.md, name: 시도/사별후 재혼연령별 혼인}
  - {table: /tables/101/DT_1B83A13.md, name: 시도/이혼후 재혼연령별 혼인}
  - {table: /tables/101/DT_1B83A14.md, name: 시도/재혼부부의 연령차별 혼인}
  - {table: /tables/101/DT_1B83A16.md, name: 연령/교육정도별 혼인}
  - {table: /tables/101/DT_1B83A22.md, name: 한국인 아내의 혼인종류/외국인 남편의 국적별 혼인}
  - {table: /tables/101/DT_1B83A24.md, name: 시도/시군구별 외국인과의 혼인}
  - {table: /tables/101/DT_1B83A25.md, name: 농림어업종사자와 외국인 아내와의 혼인}
  - {table: /tables/101/DT_1B83A31.md, name: 한국인 남편의 혼인종류/외국인 아내의 국적별 혼인}
  - {table: /tables/101/DT_1B83A32.md, name: 시도/직업별(2008~) 혼인}
  - {table: /tables/101/DT_1B83A33.md, name: 시도/연령(5세)별 혼인}
  - {table: /tables/101/DT_1B83A35.md, name: 시도/시군구/월별 혼인}
  - {table: /tables/101/DT_1B83A36.md, name: 초혼부부의 연령별 혼인}
  - {table: /tables/101/DT_1B83B29.md, name: 시도/시군구/외국인 아내의 국적별 혼인}
  - {table: /tables/101/DT_1B83B30.md, name: 시도/시군구/외국인 남편의 국적별 혼인}
  - {table: /tables/101/DT_1BB0001.md, name: 다문화 유형별 혼인}
  - {table: /tables/101/INH_1B8000F_03.md, name: '혼인건수, 조혼인율'}
  - {table: /tables/101/DT_1B8000G.md, name: '월.분기.연간 인구동향(출생,사망,혼인,이혼)'}
  - {table: /tables/101/DT_1B83A23.md, name: 시도/시군구별 혼인종류}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [비교 항목 ‘혼인율’ 설명의 전체 인구 천 명당은 조혼인율에 해당합니다. 연령별·일반 혼인율의 분모도 구분하세요., 'DT_1B83A23은 혼인 종류별 건수, DT_1B8000G는 신고월 기준 혼인 건수를 제공하는 연결 후보입니다.']
---
# 정의

혼인 사건 수(건). 인구동향 총괄표는 신고 시점으로 집계하며 발생기준 표도 따로 제공된다.

# 헷갈리는 말

- 혼인율 — 인구 기준으로 환산한 혼인 건수로 조혼인율과 연령별·일반 혼인율의 분모를 구분한다.

# 표

- [혼인부부의 연령별 혼인](/tables/101/DT_1B83A02.md)
- [시도/연령(각세)별 혼인](/tables/101/DT_1B83A03.md)
- [시도/직업별(~2007) 혼인](/tables/101/DT_1B83A04.md)
- [시도/초혼연령별 혼인](/tables/101/DT_1B83A06.md)
- [시도/재혼연령별 혼인](/tables/101/DT_1B83A07.md)
- [시도/초혼부부의 연령차별 혼인](/tables/101/DT_1B83A08.md)
- [시도/부부의 혼인종류별 혼인](/tables/101/DT_1B83A11.md)
- [시도/사별후 재혼연령별 혼인](/tables/101/DT_1B83A12.md)
- [시도/이혼후 재혼연령별 혼인](/tables/101/DT_1B83A13.md)
- [시도/재혼부부의 연령차별 혼인](/tables/101/DT_1B83A14.md)
- [연령/교육정도별 혼인](/tables/101/DT_1B83A16.md)
- [한국인 아내의 혼인종류/외국인 남편의 국적별 혼인](/tables/101/DT_1B83A22.md)
- [시도/시군구별 외국인과의 혼인](/tables/101/DT_1B83A24.md)
- [농림어업종사자와 외국인 아내와의 혼인](/tables/101/DT_1B83A25.md)
- [한국인 남편의 혼인종류/외국인 아내의 국적별 혼인](/tables/101/DT_1B83A31.md)
- [시도/직업별(2008~) 혼인](/tables/101/DT_1B83A32.md)
- [시도/연령(5세)별 혼인](/tables/101/DT_1B83A33.md)
- [시도/시군구/월별 혼인](/tables/101/DT_1B83A35.md)
- [초혼부부의 연령별 혼인](/tables/101/DT_1B83A36.md)
- [시도/시군구/외국인 아내의 국적별 혼인](/tables/101/DT_1B83B29.md)
- [시도/시군구/외국인 남편의 국적별 혼인](/tables/101/DT_1B83B30.md)
- [다문화 유형별 혼인](/tables/101/DT_1BB0001.md)
- [혼인건수, 조혼인율](/tables/101/INH_1B8000F_03.md)
- [월.분기.연간 인구동향(출생,사망,혼인,이혼)](/tables/101/DT_1B8000G.md)
- [시도/시군구별 혼인종류](/tables/101/DT_1B83A23.md)
