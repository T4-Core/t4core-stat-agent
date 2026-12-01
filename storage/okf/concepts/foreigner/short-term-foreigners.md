---
type: Stat Concept
title: 단기체류외국인
description: 출입국 통계의 단기체류외국인 수다. 사증면제·관광통과·단기방문 등 체류자격으로 구분한다.
tags: [집계 기준]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 단기 체류 외국인, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 등록외국인, why: 출입국 당국에 외국인 등록을 한 사람, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/111/DT_1B040A12.md, name: 국적(지역) 및 체류자격별 단기체류외국인 현황}
  - {table: /tables/111/DT_1B040A12A.md, name: 국적(지역) 및 체류자격별 단기체류외국인 현황}
  - {table: /tables/111/DT_1B040A13.md, name: 국적(지역) 및 연령별 단기체류외국인 현황}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [연결된 표는 단기체류 분류를 확인할 수 있지만 실제 체류 기간이나 등록 여부만으로 90일 경계를 확정할 근거는 없습니다. 분류 기준을 체류자격으로 설명하세요., 등록외국인 비교 설명도 ‘출입국 당국에 외국인 등록을 한 사람’으로 맞추세요.]
---
# 정의

출입국 통계의 단기체류외국인 수다. 사증면제·관광통과·단기방문 등 체류자격으로 구분한다.

# 헷갈리는 말

- 등록외국인 — 출입국 당국에 외국인 등록을 한 사람

# 표

- [국적(지역) 및 체류자격별 단기체류외국인 현황](/tables/111/DT_1B040A12.md)
- [국적(지역) 및 체류자격별 단기체류외국인 현황](/tables/111/DT_1B040A12A.md)
- [국적(지역) 및 연령별 단기체류외국인 현황](/tables/111/DT_1B040A13.md)
