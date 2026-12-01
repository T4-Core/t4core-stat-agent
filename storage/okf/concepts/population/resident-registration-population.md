---
type: Stat Concept
title: 주민등록인구
description: 주민등록부에 등록된 사람 수(거주자·거주불명자·재외국민 포함). 인구의 기본 기준
tags: [집계 기준]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 주민등록 인구, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  - {text: 주민등록 인구 수, by: 'draft:okf-expand/1', at: '2026-12-01T12:21:28+09:00'}
  not:
  - {text: 총조사인구, why: 인구총조사가 실제 거주를 센 인구 — 등록 여부와 다름, by: 'draft:okf-expand/1'}
  - {text: 추계인구, why: 장래인구추계의 추계값, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1B04005.md, name: 행정구역(읍면동)별/5세별 주민등록인구}
  - {table: /tables/101/DT_1B04005N.md, name: 행정구역(읍면동)별/5세별 주민등록인구(2011년~)}
  - {table: /tables/101/DT_1B04006.md, name: 행정구역(시군구)별/1세별 주민등록인구}
  - {table: /tables/101/DT_1B040A3.md, name: '행정구역(시군구)별, 성별 인구수'}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [‘등록 인구’는 출입국 등록외국인 등도 가리킬 수 있습니다.]
---
# 정의

행정안전부 주민등록 자료로 센 인구. 등록구분 '전체' 는 거주자·거주불명자·재외국민을 포함한다. 실제 거주를 센 총조사인구, 추계값인 추계인구와 값이 다르다.

# 헷갈리는 말

- 총조사인구 — 인구총조사가 실제 거주를 센 인구 — 등록 여부와 다름
- 추계인구 — 장래인구추계의 추계값

# 표

- [행정구역(읍면동)별/5세별 주민등록인구](/tables/101/DT_1B04005.md)
- [행정구역(읍면동)별/5세별 주민등록인구(2011년~)](/tables/101/DT_1B04005N.md)
- [행정구역(시군구)별/1세별 주민등록인구](/tables/101/DT_1B04006.md)
- [행정구역(시군구)별, 성별 인구수](/tables/101/DT_1B040A3.md)
