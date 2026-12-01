---
type: Stat Table
title: 인구규모별 행정구역수
description: 인구총조사 · Y 2000 · 분류 인구규모별 · 항목 7개 (시수, 구수, 군수 …)
resource: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1INOO06
tags: [인구총조사]
generated: {by: 'process:okf-tables/1', at: '2026-11-23T11:43:10+09:00'}
x-t4-table:
  org_id: '101'
  tbl_id: DT_1INOO06
  survey: 인구총조사
  periods:
    Y: ['2000']
  dims:
  - level: 1
    name: 인구규모별
    kind: other
    n_codes: 19
    total_code: '00'
    codes:
    - {code: '00', name: 계, total: true}
    - {code: '28', name: 5000 미만}
    - {code: '27', name: 5000 - 10000}
    - {code: '26', name: 10000 - 15000}
    - {code: '25', name: 15000 - 20000}
    - {code: '24', name: 20000 - 25000}
    - {code: '23', name: 25000 - 30000}
    - {code: '22', name: 30000 - 35000}
    - {code: '21', name: 35000 - 40000}
    - {code: '20', name: 40000 - 45000}
    - {code: '19', name: 45000 - 50000}
    - {code: '18', name: 50000 - 100000}
    - {code: '17', name: 100000 - 150000}
    - {code: '16', name: 150000 - 200000}
    - {code: '15', name: 200000 - 300000}
    - {code: '14', name: 300000 - 400000}
    - {code: '13', name: 400000 - 500000}
    - {code: '12', name: 500000 - 1000000 미만}
    - {code: '11', name: 1000000 이상}
  items:
  - {id: T10, name: 시수, unit: 개}
  - {id: T20, name: 구수, unit: 개}
  - {id: T30, name: 군수, unit: 개}
  - {id: T40, name: 동읍면계, unit: 개}
  - {id: T41, name: 동수, unit: 개}
  - {id: T42, name: 읍수, unit: 개}
  - {id: T43, name: 면수, unit: 개}
x-t4-summary:
  text: 인구 규모 범위에 해당하는 시·구·군과 동·읍·면의 개수(개)를 센다. 각 구간에서 사람 수 대신 지역 수를 보여준다.
  terms: [동네 개수]
  by: draft:describe/1
  at: '2026-12-01T12:01:49+09:00'
  review: {verdict: ok, by: 'review:cross', at: '2026-12-01T12:01:20+09:00', note: 자동 검사 통과(표본 밖)}
---
# 인구규모별 행정구역수

- 조사: 인구총조사 · 작성: 국가데이터처 조사관리국 인구총조사과
- 수록 기간: Y 2000
- KOSIS: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1INOO06

# Schema

## 분류

| 단계 | 분류 | 종류 | 코드 수 | 합계 코드 | 코드 |
|---|---|---|---|---|---|
| 1 | 인구규모별 | other | 19 | 00 | 00 계, 28 5000 미만, 27 5000 - 10000, 26 10000 - 15000, 25 15000 - 20000, 24 20000 - 25000, 23 25000 - 30000, 22 30000 - 35000, 21 35000 - 40000, 20 40000 - 45000, 19 45000 - 50000, 18 50000 - 100000, 17 100000 - 150000, 16 150000 - 200000, 15 200000 - 300000, 14 300000 - 400000, 13 400000 - 500000, 12 500000 - 1000000 미만, 11 1000000 이상 |

## 항목

| ID | 이름 | 단위 | 성격 | 더할 수 있음 |
|---|---|---|---|---|
| T10 | 시수 | 개 |  |  |
| T20 | 구수 | 개 |  |  |
| T30 | 군수 | 개 |  |  |
| T40 | 동읍면계 | 개 |  |  |
| T41 | 동수 | 개 |  |  |
| T42 | 읍수 | 개 |  |  |
| T43 | 면수 | 개 |  |  |

# 메모

<!-- human:start -->
<!-- human:end -->
