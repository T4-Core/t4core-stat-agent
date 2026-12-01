---
type: Stat Concept
title: 등록외국인
description: 출입국 당국에 외국인으로 등록한 사람의 수다. 거소신고 동포와 단기체류자는 별도 집계한다.
tags: [집계 기준]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 외국인 등록자, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 외국인주민, why: 지자체 집계 — 한국 국적 취득자와 출생 시 한국 국적을 얻은 자녀 포함, by: 'draft:okf-expand/1'}
  - {text: 체류외국인, why: 등록외국인 + 거소신고 동포 + 단기체류자, by: 'draft:okf-expand/1'}
  - {text: 단기체류외국인, why: 등록하지 않고 짧게 머무는 외국인, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/111/DT_1B040A10.md, name: 시군구별 및 연령별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A11.md, name: 시군구별 및 체류자격별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A11A.md, name: 시군구별 및 체류자격별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A4.md, name: 시군구별 및 성별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A7.md, name: 국적(지역) 및 체류자격별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A7A.md, name: 국적(지역) 및 체류자격별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A8.md, name: 국적(지역) 및 연령별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A9.md, name: 시군구별 및 국적(지역)별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A9A.md, name: 시군구별 및 국적(지역)별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A9B.md, name: 시군구별 및 국적(지역)별 등록외국인 현황}
  - {table: /tables/111/DT_1B040A9C.md, name: 시군구별 및 국적(지역)별 등록외국인 현황}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [연결된 표에서는 등록외국인 분류를 확인할 수 있으나 90일 기준을 적용하는 구체 조건은 각주에 없습니다. 체류기간만으로 판별하는 대신 외국인 등록 여부를 핵심으로 표시하는 것이 안전합니다.]
---
# 정의

출입국 당국에 외국인으로 등록한 사람의 수다. 거소신고 동포와 단기체류자는 별도 집계한다.

# 헷갈리는 말

- 외국인주민 — 지자체 집계 — 한국 국적 취득자와 출생 시 한국 국적을 얻은 자녀 포함
- 체류외국인 — 등록외국인 + 거소신고 동포 + 단기체류자
- 단기체류외국인 — 등록하지 않고 짧게 머무는 외국인

# 표

- [시군구별 및 연령별 등록외국인 현황](/tables/111/DT_1B040A10.md)
- [시군구별 및 체류자격별 등록외국인 현황](/tables/111/DT_1B040A11.md)
- [시군구별 및 체류자격별 등록외국인 현황](/tables/111/DT_1B040A11A.md)
- [시군구별 및 성별 등록외국인 현황](/tables/111/DT_1B040A4.md)
- [국적(지역) 및 체류자격별 등록외국인 현황](/tables/111/DT_1B040A7.md)
- [국적(지역) 및 체류자격별 등록외국인 현황](/tables/111/DT_1B040A7A.md)
- [국적(지역) 및 연령별 등록외국인 현황](/tables/111/DT_1B040A8.md)
- [시군구별 및 국적(지역)별 등록외국인 현황](/tables/111/DT_1B040A9.md)
- [시군구별 및 국적(지역)별 등록외국인 현황](/tables/111/DT_1B040A9A.md)
- [시군구별 및 국적(지역)별 등록외국인 현황](/tables/111/DT_1B040A9B.md)
- [시군구별 및 국적(지역)별 등록외국인 현황](/tables/111/DT_1B040A9C.md)
