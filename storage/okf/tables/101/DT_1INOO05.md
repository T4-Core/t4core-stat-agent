---
type: Stat Table
title: 행정구역/가구주와의 관계/성/혼인상태별 총조사인구
description: 인구총조사 · Y 2000 · 분류 행정구역별, 가구주와관계별, 성별 · 항목 8개 (인구, 15세미만인구, 혼인상태(15세이상)인구 …)
resource: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1INOO05
tags: [인구총조사]
generated: {by: 'process:okf-tables/1', at: '2026-11-23T11:43:10+09:00'}
x-t4-table:
  org_id: '101'
  tbl_id: DT_1INOO05
  survey: 인구총조사
  periods:
    Y: ['2000']
  dims:
  - level: 1
    name: 행정구역별
    kind: geo
    n_codes: 314
    total_code: '00'
    classification: /classifications/geo-b97f7033.md
    examples: [전국, 읍부, 면부, 동부, 서울특별시, 종로구, 중구, 용산구]
  - level: 2
    name: 가구주와관계별
    kind: other
    n_codes: 16
    total_code: '00'
    codes:
    - {code: '00', name: 계, total: true}
    - {code: '01', name: 가구주}
    - {code: '02', name: 가구주의 배우자}
    - {code: '03', name: 자녀}
    - {code: '04', name: 자녀의 배우자}
    - {code: '05', name: 가구주의 부모}
    - {code: '06', name: 배우자의부모}
    - {code: '07', name: 손자녀·그 배우자}
    - {code: 08, name: 증손자녀·그 배우자}
    - {code: 09, name: 조부모}
    - {code: '10', name: 형제자매·그 배우자}
    - {code: '11', name: 형제자매의 자녀·그 배우자}
    - {code: '12', name: 기타 친인척}
    - {code: '13', name: 기타 동거인}
    - {code: '14', name: 미상}
    - {code: '15', name: 집단가구}
  - level: 3
    name: 성별
    kind: sex
    n_codes: 3
    total_code: '0'
    codes:
    - {code: '0', name: 계, total: true}
    - {code: '1', name: 남자}
    - {code: '2', name: 여자}
  items:
  - {id: T10, name: 인구, unit: 명}
  - {id: T20, name: 15세미만인구, unit: 명}
  - {id: T30, name: 혼인상태(15세이상)인구, unit: 명}
  - {id: T31, name: 미혼, unit: 명}
  - {id: T32, name: 유배우, unit: 명}
  - {id: T33, name: 사별, unit: 명}
  - {id: T34, name: 이혼, unit: 명}
  - {id: T35, name: 미상, unit: 명}
x-t4-summary:
  text: 행정구역에서 가구주와의 관계 및 성별 인원(명)을 센다. 15세 미만과 15세 이상 혼인상태별 인원이 나뉘고 외국인은 제외한다.
  terms: []
  by: draft:describe/1
  at: '2026-12-01T12:01:49+09:00'
  review: {verdict: ok, by: 'review:cross', at: '2026-12-01T12:01:20+09:00', note: 자동 검사 통과(표본 밖)}
---
# 행정구역/가구주와의 관계/성/혼인상태별 총조사인구

- 조사: 인구총조사 · 작성: 국가데이터처 조사관리국 인구총조사과
- 수록 기간: Y 2000
- KOSIS: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1INOO05

# Schema

## 분류

| 단계 | 분류 | 종류 | 코드 수 | 합계 코드 | 코드 |
|---|---|---|---|---|---|
| 1 | 행정구역별 | geo | 314 | 00 | [314개 — 분류 파일](/classifications/geo-b97f7033.md) 예: 전국, 읍부, 면부, 동부, 서울특별시, 종로구, 중구, 용산구 |
| 2 | 가구주와관계별 | other | 16 | 00 | 00 계, 01 가구주, 02 가구주의 배우자, 03 자녀, 04 자녀의 배우자, 05 가구주의 부모, 06 배우자의부모, 07 손자녀·그 배우자, 08 증손자녀·그 배우자, 09 조부모, 10 형제자매·그 배우자, 11 형제자매의 자녀·그 배우자, 12 기타 친인척, 13 기타 동거인, 14 미상, 15 집단가구 |
| 3 | 성별 | sex | 3 | 0 | 0 계, 1 남자, 2 여자 |

## 항목

| ID | 이름 | 단위 | 성격 | 더할 수 있음 |
|---|---|---|---|---|
| T10 | 인구 | 명 |  |  |
| T20 | 15세미만인구 | 명 |  |  |
| T30 | 혼인상태(15세이상)인구 | 명 |  |  |
| T31 | 미혼 | 명 |  |  |
| T32 | 유배우 | 명 |  |  |
| T33 | 사별 | 명 |  |  |
| T34 | 이혼 | 명 |  |  |
| T35 | 미상 | 명 |  |  |

# 주석

- 외국인 제외

# 메모

<!-- human:start -->
<!-- human:end -->
