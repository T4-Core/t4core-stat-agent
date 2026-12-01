---
type: Stat Table
title: 시도/건축연면적/대지면적별 단독주택
description: 주택총조사 · Y 1990 · 분류 시도별, 건축연면적별 · 항목 13개 (총계, 10평미만, 10-14 …)
resource: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1JU900A
tags: [주택총조사]
generated: {by: 'process:okf-tables/1', at: '2026-11-23T11:43:11+09:00'}
x-t4-table:
  org_id: '101'
  tbl_id: DT_1JU900A
  survey: 주택총조사
  periods:
    Y: ['1990']
  dims:
  - level: 1
    name: 시도별
    kind: geo
    n_codes: 46
    total_code: '00'
    codes:
    - {code: '00', name: 전국, total: true}
    - {code: 0A, name: 시부}
    - {code: 0C, name: 읍부}
    - {code: 0D, name: 면부}
    - {code: '11', name: 서울특별시}
    - {code: '21', name: 부산직할시}
    - {code: '22', name: 대구직할시}
    - {code: '23', name: 인천직할시}
    - {code: '24', name: 광주직할시}
    - {code: '25', name: 대전직할시}
    - {code: '31', name: 경기도}
    - {code: 3100A, name: 시부, parent: '31'}
    - {code: 3100C, name: 읍부, parent: '31'}
    - {code: 3100D, name: 면부, parent: '31'}
    - {code: '32', name: 강원도}
    - {code: 3200A, name: 시부, parent: '32'}
    - {code: 3200C, name: 읍부, parent: '32'}
    - {code: 3200D, name: 면부, parent: '32'}
    - {code: '33', name: 충청북도}
    - {code: 3300A, name: 시부, parent: '33'}
    - {code: 3300C, name: 읍부, parent: '33'}
    - {code: 3300D, name: 면부, parent: '33'}
    - {code: '34', name: 충청남도}
    - {code: 3400A, name: 시부, parent: '34'}
    - {code: 3400C, name: 읍부, parent: '34'}
    - {code: 3400D, name: 면부, parent: '34'}
    - {code: '35', name: 전라북도}
    - {code: 3500A, name: 시부, parent: '35'}
    - {code: 3500C, name: 읍부, parent: '35'}
    - {code: 3500D, name: 면부, parent: '35'}
    - {code: '36', name: 전라남도}
    - {code: 3600A, name: 시부, parent: '36'}
    - {code: 3600C, name: 읍부, parent: '36'}
    - {code: 3600D, name: 면부, parent: '36'}
    - {code: '37', name: 경상북도}
    - {code: 3700A, name: 시부, parent: '37'}
    - {code: 3700C, name: 읍부, parent: '37'}
    - {code: 3700D, name: 면부, parent: '37'}
    - {code: '38', name: 경상남도}
    - {code: 3800A, name: 시부, parent: '38'}
    - {code: 3800C, name: 읍부, parent: '38'}
    - {code: 3800D, name: 면부, parent: '38'}
    - {code: '39', name: 제주도}
    - {code: 3900A, name: 시부, parent: '39'}
    - {code: 3900C, name: 읍부, parent: '39'}
    - {code: 3900D, name: 면부, parent: '39'}
  - level: 2
    name: 건축연면적별
    kind: other
    n_codes: 10
    total_code: '00'
    codes:
    - {code: '00', name: 총계, total: true}
    - {code: '06', name: 7평미만}
    - {code: '07', name: 7-9평}
    - {code: 09, name: 9-14평}
    - {code: '14', name: 14-19평}
    - {code: '19', name: 19-29평}
    - {code: '29', name: 29-39평}
    - {code: '39', name: 39-49평}
    - {code: '49', name: 49-69평}
    - {code: '55', name: 69평이상}
  items:
  - {id: T10, name: 총계, unit: 호, total: true}
  - {id: T11, name: 10평미만, unit: 호}
  - {id: T12, name: 10-14, unit: 호}
  - {id: T13, name: 14-19, unit: 호}
  - {id: T14, name: 19-29, unit: 호}
  - {id: T15, name: 29-39, unit: 호}
  - {id: T16, name: 39-49, unit: 호}
  - {id: T17, name: 49-69, unit: 호}
  - {id: T18, name: 69-99, unit: 호}
  - {id: T19, name: 99-149, unit: 호}
  - {id: T20, name: 149-199, unit: 호}
  - {id: T21, name: 199-249, unit: 호}
  - {id: T22, name: 249평이상, unit: 호}
x-t4-summary:
  text: 1990년 시도별 단독주택 수(호)를 건축 연면적(7평미만~)과 대지면적(10평미만~)으로 나눈 옛 표. 빈집 제외
  terms: [단독주택 대지 평수]
  by: draft:describe/1
  at: '2026-12-01T12:20:46+09:00'
  review: {verdict: ok, by: 'review:cross', at: null, note: 집계 대상과 분류 기준이 근거와 일치합니다.}
---
# 시도/건축연면적/대지면적별 단독주택

- 조사: 주택총조사
- 수록 기간: Y 1990
- KOSIS: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1JU900A

# Schema

## 분류

| 단계 | 분류 | 종류 | 코드 수 | 합계 코드 | 코드 |
|---|---|---|---|---|---|
| 1 | 시도별 | geo | 46 | 00 | 00 전국, 0A 시부, 0C 읍부, 0D 면부, 11 서울특별시, 21 부산직할시, 22 대구직할시, 23 인천직할시, 24 광주직할시, 25 대전직할시, 31 경기도, 3100A 시부, 3100C 읍부, 3100D 면부, 32 강원도, 3200A 시부, 3200C 읍부, 3200D 면부, 33 충청북도, 3300A 시부, 3300C 읍부, 3300D 면부, 34 충청남도, 3400A 시부, 3400C 읍부, 3400D 면부, 35 전라북도, 3500A 시부, 3500C 읍부, 3500D 면부, 36 전라남도, 3600A 시부, 3600C 읍부, 3600D 면부, 37 경상북도, 3700A 시부, 3700C 읍부, 3700D 면부, 38 경상남도, 3800A 시부, 3800C 읍부, 3800D 면부, 39 제주도, 3900A 시부, 3900C 읍부, 3900D 면부 |
| 2 | 건축연면적별 | other | 10 | 00 | 00 총계, 06 7평미만, 07 7-9평, 09 9-14평, 14 14-19평, 19 19-29평, 29 29-39평, 39 39-49평, 49 49-69평, 55 69평이상 |

## 항목

| ID | 이름 | 단위 | 성격 | 더할 수 있음 |
|---|---|---|---|---|
| T10 | 총계 | 호 |  |  |
| T11 | 10평미만 | 호 |  |  |
| T12 | 10-14 | 호 |  |  |
| T13 | 14-19 | 호 |  |  |
| T14 | 19-29 | 호 |  |  |
| T15 | 29-39 | 호 |  |  |
| T16 | 39-49 | 호 |  |  |
| T17 | 49-69 | 호 |  |  |
| T18 | 69-99 | 호 |  |  |
| T19 | 99-149 | 호 |  |  |
| T20 | 149-199 | 호 |  |  |
| T21 | 199-249 | 호 |  |  |
| T22 | 249평이상 | 호 |  |  |

# 주석

- 주 : 주택에는 미거주 주택(빈집)제외.

# 메모

<!-- human:start -->
<!-- human:end -->
