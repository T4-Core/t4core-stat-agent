---
type: Stat Concept
title: 체류외국인
description: '출입국 기준 국내 체류 외국인 전체: 등록외국인 + 외국국적동포 거소신고자 + 단기체류자. 귀화자는 빠짐'
tags: [집계 기준]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 국내 체류 외국인, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 외국인주민, why: 지자체 기준 인원이며 한국 국적 취득자와 출생 시 한국 국적을 얻은 자녀를 포함한다., by: 'draft:okf-expand/1'}
  - {text: 등록외국인, why: 체류외국인 중 외국인 등록자만, by: 'draft:okf-expand/1'}
  - {text: 외국인 입국자, why: 그해 들어온 횟수(흐름), by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/111/DT_1B040A5.md, name: 국적(지역) 및 체류자격별 체류외국인 현황}
  - {table: /tables/111/DT_1B040A5A.md, name: 국적(지역) 및 체류자격별 체류외국인 현황}
  - {table: /tables/111/DT_1B040A5B.md, name: 국적(지역) 및 체류자격별 체류외국인 현황}
  - {table: /tables/111/DT_1B040A5C.md, name: 국적(지역) 및 체류자격별 체류외국인 현황}
  - {table: /tables/111/DT_1B040A6.md, name: 국적(지역) 및 연령별 체류외국인 현황}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [전체 구성은 2023·2025년 전국 원본 합계에서 등록·거소신고·단기체류 세 항목의 합과 일치했습니다. 다만 ‘외국인주민’ 비교 항목의 ‘단기체류자 없음’은 과도합니다. TX_11025_A014_A는 단기체류기간을 넘긴 불법체류자를 기타 외국인에 포함합니다.]
---
# 정의

출입국자및체류외국인통계의 체류외국인. 장기체류(등록외국인·거소신고)와 단기체류를 모두 합친다. 지자체 외국인주민과 값이 다르다.

# 헷갈리는 말

- 외국인주민 — 지자체 기준 인원이며 한국 국적 취득자와 출생 시 한국 국적을 얻은 자녀를 포함한다.
- 등록외국인 — 체류외국인 중 외국인 등록자만
- 외국인 입국자 — 그해 들어온 횟수(흐름)

# 표

- [국적(지역) 및 체류자격별 체류외국인 현황](/tables/111/DT_1B040A5.md)
- [국적(지역) 및 체류자격별 체류외국인 현황](/tables/111/DT_1B040A5A.md)
- [국적(지역) 및 체류자격별 체류외국인 현황](/tables/111/DT_1B040A5B.md)
- [국적(지역) 및 체류자격별 체류외국인 현황](/tables/111/DT_1B040A5C.md)
- [국적(지역) 및 연령별 체류외국인 현황](/tables/111/DT_1B040A6.md)
