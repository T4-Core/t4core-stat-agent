---
type: Stat Table
title: 행정구역별 총조사가구 및 가구원
description: 인구총조사 · Y 2000 · 분류 행정구역별 · 항목 20개 (총가구, 총가구원, 총가구원-남 …)
resource: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1GAOO01
tags: [인구총조사]
generated: {by: 'process:okf-tables/1', at: '2026-11-23T11:43:09+09:00'}
x-t4-table:
  org_id: '101'
  tbl_id: DT_1GAOO01
  survey: 인구총조사
  periods:
    Y: ['2000']
  dims:
  - level: 1
    name: 행정구역별
    kind: geo
    n_codes: 314
    total_code: '00'
    classification: /classifications/geo-26aa1a1a.md
    examples: [전국, 읍부, 면부, 동부, 서울특별시, 종로구, 중구, 용산구]
  items:
  - {id: T110, name: 총가구, unit: 가구}
  - {id: T120, name: 총가구원, unit: 명}
  - {id: T121, name: 총가구원-남, unit: 명}
  - {id: T122, name: 총가구원-여, unit: 명}
  - {id: T210, name: 일반가구, unit: 가구}
  - {id: T220, name: 일반가구원, unit: 명}
  - {id: T221, name: 일반가구원-남, unit: 명}
  - {id: T222, name: 일반가구원-여, unit: 명}
  - {id: T310, name: 집단가구, unit: 가구}
  - {id: T320, name: 집단가구원, unit: 명}
  - {id: T321, name: 집단가구원-남, unit: 명}
  - {id: T322, name: 집단가구원-여, unit: 명}
  - {id: T410, name: 집단시설가구, unit: 가구}
  - {id: T420, name: 집단시설가구원, unit: 명}
  - {id: T421, name: 집단시설가구원-남, unit: 명}
  - {id: T422, name: 집단시설가구원-여, unit: 명}
  - {id: T510, name: 외국인가구, unit: 가구}
  - {id: T520, name: 외국인가구원, unit: 명}
  - {id: T521, name: 외국인가구원-남, unit: 명}
  - {id: T522, name: 외국인가구원-여, unit: 명}
x-t4-summary:
  text: 행정구역별 전체 및 일반가구 등 유형별 가구 수(가구)와 그 가구의 가구원 수(명)를 함께 제공한다. 가구원은 남녀로 나뉜다.
  terms: []
  by: draft:describe/1
  at: '2026-12-01T12:01:51+09:00'
  review: {verdict: ok, by: 'review:cross', at: '2026-12-01T12:01:20+09:00', note: 자동 검사 통과(표본 밖)}
---
# 행정구역별 총조사가구 및 가구원

- 조사: 인구총조사 · 작성: 국가데이터처 조사관리국 인구총조사과
- 수록 기간: Y 2000
- KOSIS: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1GAOO01

# Schema

## 분류

| 단계 | 분류 | 종류 | 코드 수 | 합계 코드 | 코드 |
|---|---|---|---|---|---|
| 1 | 행정구역별 | geo | 314 | 00 | [314개 — 분류 파일](/classifications/geo-26aa1a1a.md) 예: 전국, 읍부, 면부, 동부, 서울특별시, 종로구, 중구, 용산구 |

## 항목

| ID | 이름 | 단위 | 성격 | 더할 수 있음 |
|---|---|---|---|---|
| T110 | 총가구 | 가구 |  |  |
| T120 | 총가구원 | 명 |  |  |
| T121 | 총가구원-남 | 명 |  |  |
| T122 | 총가구원-여 | 명 |  |  |
| T210 | 일반가구 | 가구 |  |  |
| T220 | 일반가구원 | 명 |  |  |
| T221 | 일반가구원-남 | 명 |  |  |
| T222 | 일반가구원-여 | 명 |  |  |
| T310 | 집단가구 | 가구 |  |  |
| T320 | 집단가구원 | 명 |  |  |
| T321 | 집단가구원-남 | 명 |  |  |
| T322 | 집단가구원-여 | 명 |  |  |
| T410 | 집단시설가구 | 가구 |  |  |
| T420 | 집단시설가구원 | 명 |  |  |
| T421 | 집단시설가구원-남 | 명 |  |  |
| T422 | 집단시설가구원-여 | 명 |  |  |
| T510 | 외국인가구 | 가구 |  |  |
| T520 | 외국인가구원 | 명 |  |  |
| T521 | 외국인가구원-남 | 명 |  |  |
| T522 | 외국인가구원-여 | 명 |  |  |

# 메모

<!-- human:start -->
<!-- human:end -->
