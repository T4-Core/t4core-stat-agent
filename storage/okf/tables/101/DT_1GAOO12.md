---
type: Stat Table
title: 행정구역/거처의 종류/주거시설 형태별 총조사가구(일반가구)
description: 인구총조사 · Y 2000 · 분류 행정구역별, 거처종류별 · 항목 31개 (가구, 입식부엌, 입식부엌-단독 …)
resource: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1GAOO12
tags: [인구총조사]
generated: {by: 'process:okf-tables/1', at: '2026-11-23T11:43:09+09:00'}
x-t4-table:
  org_id: '101'
  tbl_id: DT_1GAOO12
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
  - level: 2
    name: 거처종류별
    kind: other
    n_codes: 8
    total_code: '00'
    codes:
    - {code: '00', name: 계, total: true}
    - {code: '10', name: 주택}
    - {code: '11', name: 단독주택}
    - {code: '12', name: 아파트}
    - {code: '14', name: 연립주택}
    - {code: '15', name: 다세대주택}
    - {code: '16', name: 영업용 건물내 주택}
    - {code: '20', name: 주택이외의 거처}
  items:
  - {id: T100, name: 가구, unit: 가구}
  - {id: T210, name: 입식부엌, unit: 가구}
  - {id: T211, name: 입식부엌-단독, unit: 가구}
  - {id: T212, name: 입식부엌-공동, unit: 가구}
  - {id: T213, name: 입식부엌-미상, unit: 가구}
  - {id: T220, name: 재래식 부엌, unit: 가구}
  - {id: T221, name: 재래식 부엌-단독, unit: 가구}
  - {id: T222, name: 재래식 부엌-공동, unit: 가구}
  - {id: T223, name: 재래식부엌-미상, unit: 가구}
  - {id: T230, name: 부엌시설 없음, unit: 가구}
  - {id: T240, name: 부엌시설 미상, unit: 가구}
  - {id: T310, name: 수세식 화장실, unit: 가구}
  - {id: T311, name: 수세식 화장실-단독, unit: 가구}
  - {id: T312, name: 수세식 화장실-공동, unit: 가구}
  - {id: T313, name: 수세식화장실-미상, unit: 가구}
  - {id: T320, name: 재래식 화장실, unit: 가구}
  - {id: T321, name: 재래식 화장실-단독, unit: 가구}
  - {id: T322, name: 재래식 화장실-공동, unit: 가구}
  - {id: T323, name: 재래식화장실-미상, unit: 가구}
  - {id: T330, name: 화장실 시설 없음, unit: 가구}
  - {id: T340, name: 화장실 시설 미상, unit: 가구}
  - {id: T410, name: 온수 목욕시설, unit: 가구}
  - {id: T411, name: 온수 목욕시설-단독, unit: 가구}
  - {id: T412, name: 온수 목욕시설-공동, unit: 가구}
  - {id: T413, name: 온수 목욕시설-미상, unit: 가구}
  - {id: T420, name: 비온수 목욕시설, unit: 가구}
  - {id: T421, name: 비온수 목욕시설-단독, unit: 가구}
  - {id: T422, name: 비온수 목욕시설-공동, unit: 가구}
  - {id: T423, name: 비온수 목욕시설-미상, unit: 가구}
  - {id: T430, name: 목욕시설 없음, unit: 가구}
  - {id: T440, name: 목욕시설 미상, unit: 가구}
x-t4-summary:
  text: 행정구역과 거처별 일반가구 수(가구)를 집계한다. 입식·재래식 부엌과 단독·공동 사용이 나뉘며 시설이나 사용형태 미상 항목이 있다.
  terms: []
  by: draft:describe/1
  at: '2026-12-01T12:01:49+09:00'
  review: {verdict: ok, by: 'review:cross', at: '2026-12-01T12:01:20+09:00', note: 자동 검사 통과(표본 밖)}
---
# 행정구역/거처의 종류/주거시설 형태별 총조사가구(일반가구)

- 조사: 인구총조사 · 작성: 국가데이터처 조사관리국 인구총조사과
- 수록 기간: Y 2000
- KOSIS: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1GAOO12

# Schema

## 분류

| 단계 | 분류 | 종류 | 코드 수 | 합계 코드 | 코드 |
|---|---|---|---|---|---|
| 1 | 행정구역별 | geo | 314 | 00 | [314개 — 분류 파일](/classifications/geo-26aa1a1a.md) 예: 전국, 읍부, 면부, 동부, 서울특별시, 종로구, 중구, 용산구 |
| 2 | 거처종류별 | other | 8 | 00 | 00 계, 10 주택, 11 단독주택, 12 아파트, 14 연립주택, 15 다세대주택, 16 영업용 건물내 주택, 20 주택이외의 거처 |

## 항목

| ID | 이름 | 단위 | 성격 | 더할 수 있음 |
|---|---|---|---|---|
| T100 | 가구 | 가구 |  |  |
| T210 | 입식부엌 | 가구 |  |  |
| T211 | 입식부엌-단독 | 가구 |  |  |
| T212 | 입식부엌-공동 | 가구 |  |  |
| T213 | 입식부엌-미상 | 가구 |  |  |
| T220 | 재래식 부엌 | 가구 |  |  |
| T221 | 재래식 부엌-단독 | 가구 |  |  |
| T222 | 재래식 부엌-공동 | 가구 |  |  |
| T223 | 재래식부엌-미상 | 가구 |  |  |
| T230 | 부엌시설 없음 | 가구 |  |  |
| T240 | 부엌시설 미상 | 가구 |  |  |
| T310 | 수세식 화장실 | 가구 |  |  |
| T311 | 수세식 화장실-단독 | 가구 |  |  |
| T312 | 수세식 화장실-공동 | 가구 |  |  |
| T313 | 수세식화장실-미상 | 가구 |  |  |
| T320 | 재래식 화장실 | 가구 |  |  |
| T321 | 재래식 화장실-단독 | 가구 |  |  |
| T322 | 재래식 화장실-공동 | 가구 |  |  |
| T323 | 재래식화장실-미상 | 가구 |  |  |
| T330 | 화장실 시설 없음 | 가구 |  |  |
| T340 | 화장실 시설 미상 | 가구 |  |  |
| T410 | 온수 목욕시설 | 가구 |  |  |
| T411 | 온수 목욕시설-단독 | 가구 |  |  |
| T412 | 온수 목욕시설-공동 | 가구 |  |  |
| T413 | 온수 목욕시설-미상 | 가구 |  |  |
| T420 | 비온수 목욕시설 | 가구 |  |  |
| T421 | 비온수 목욕시설-단독 | 가구 |  |  |
| T422 | 비온수 목욕시설-공동 | 가구 |  |  |
| T423 | 비온수 목욕시설-미상 | 가구 |  |  |
| T430 | 목욕시설 없음 | 가구 |  |  |
| T440 | 목욕시설 미상 | 가구 |  |  |

# 주석

- 미상은 시설 및 사용형태의 미상을 포함하여 계와 일치하지 않음

# 메모

<!-- human:start -->
<!-- human:end -->
