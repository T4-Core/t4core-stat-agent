---
type: Stat Table
title: 시도/연령/성/취업상태별 고령자인구
description: 인구총조사 · Y 1990 · 분류 시도별, 연령별, 취업상태별 · 항목 3개 (계, 남자, 여자)
resource: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1GO900E
tags: [인구총조사]
generated: {by: 'process:okf-tables/1', at: '2026-11-23T11:43:09+09:00'}
x-t4-table:
  org_id: '101'
  tbl_id: DT_1GO900E
  survey: 인구총조사
  periods:
    Y: ['1990']
  dims:
  - level: 1
    name: 시도별
    kind: geo
    n_codes: 37
    total_code: '00'
    codes:
    - {code: '00', name: 전국, total: true}
    - {code: 00A, name: 시부, parent: '00'}
    - {code: 00C, name: 읍부, parent: '00'}
    - {code: 00D, name: 면부, parent: '00'}
    - {code: '11', name: 서울특별시}
    - {code: '21', name: 부산직할시}
    - {code: '22', name: 대구직할시}
    - {code: '23', name: 인천직할시}
    - {code: '24', name: 광주직할시}
    - {code: '25', name: 대전직할시}
    - {code: '31', name: 경기도}
    - {code: 31A, name: 시부, parent: '31'}
    - {code: 31B, name: 군부, parent: '31'}
    - {code: '32', name: 강원도}
    - {code: 32A, name: 시부, parent: '32'}
    - {code: 32B, name: 군부, parent: '32'}
    - {code: '33', name: 충청북도}
    - {code: 33A, name: 시부, parent: '33'}
    - {code: 33B, name: 군부, parent: '33'}
    - {code: '34', name: 충청남도}
    - {code: 34A, name: 시부, parent: '34'}
    - {code: 34B, name: 군부, parent: '34'}
    - {code: '35', name: 전라북도}
    - {code: 35A, name: 시부, parent: '35'}
    - {code: 35B, name: 군부, parent: '35'}
    - {code: '36', name: 전라남도}
    - {code: 36A, name: 시부, parent: '36'}
    - {code: 36B, name: 군부, parent: '36'}
    - {code: '37', name: 경상북도}
    - {code: 37A, name: 시부, parent: '37'}
    - {code: 37B, name: 군부, parent: '37'}
    - {code: '38', name: 경상남도}
    - {code: 38A, name: 시부, parent: '38'}
    - {code: 38B, name: 군부, parent: '38'}
    - {code: '39', name: 제주도}
    - {code: 39A, name: 시부, parent: '39'}
    - {code: 39B, name: 군부, parent: '39'}
  - level: 2
    name: 연령별
    kind: age
    n_codes: 7
    total_code: '000'
    codes:
    - {code: '000', name: 계, total: true}
    - {code: '260', name: 60 - 64세}
    - {code: '280', name: 65 - 69세}
    - {code: '300', name: 70 - 79세}
    - {code: '350', name: 80 - 89세}
    - {code: '400', name: 90 - 99세}
    - {code: '440', name: 100세이상}
  - level: 3
    name: 취업상태별
    kind: other
    n_codes: 7
    total_code: '00'
    codes:
    - {code: '00', name: 계, total: true}
    - {code: '10', name: 일을 한사람 계}
    - {code: '11', name: 주로 일하였음}
    - {code: '12', name: 가사를하면서 틈틈히 일하였음}
    - {code: '13', name: 학교(원)에 다니면서 틈틈히 일하였음}
    - {code: '14', name: 다른활동을 하면서 틈틈히 일하였음}
    - {code: '15', name: 사정에의해 잠시쉼}
  items:
  - {id: T1, name: 계, unit: 명, total: true}
  - {id: T2, name: 남자, unit: 명}
  - {id: T3, name: 여자, unit: 명}
x-t4-summary:
  text: 1990년 시도별 60세 이상 내국인(명)을 성별, 연령 구간, 취업 상태에 따라 나눈다. 연령 구간별로 일을 한 인원과 주로 일을 한 인원을 볼 수 있다.
  terms: []
  by: draft:describe/1
  at: '2026-12-01T15:13:52+09:00'
  review: {verdict: ok, by: 'review:cross', at: '2026-12-01T15:13:49+09:00', note: 자동 검사 통과(표본 밖)}
---
# 시도/연령/성/취업상태별 고령자인구

- 조사: 인구총조사 · 작성: 국가데이터처 조사관리국 인구총조사과
- 수록 기간: Y 1990
- KOSIS: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1GO900E

# Schema

## 분류

| 단계 | 분류 | 종류 | 코드 수 | 합계 코드 | 코드 |
|---|---|---|---|---|---|
| 1 | 시도별 | geo | 37 | 00 | 00 전국, 00A 시부, 00C 읍부, 00D 면부, 11 서울특별시, 21 부산직할시, 22 대구직할시, 23 인천직할시, 24 광주직할시, 25 대전직할시, 31 경기도, 31A 시부, 31B 군부, 32 강원도, 32A 시부, 32B 군부, 33 충청북도, 33A 시부, 33B 군부, 34 충청남도, 34A 시부, 34B 군부, 35 전라북도, 35A 시부, 35B 군부, 36 전라남도, 36A 시부, 36B 군부, 37 경상북도, 37A 시부, 37B 군부, 38 경상남도, 38A 시부, 38B 군부, 39 제주도, 39A 시부, 39B 군부 |
| 2 | 연령별 | age | 7 | 000 | 000 계, 260 60 - 64세, 280 65 - 69세, 300 70 - 79세, 350 80 - 89세, 400 90 - 99세, 440 100세이상 |
| 3 | 취업상태별 | other | 7 | 00 | 00 계, 10 일을 한사람 계, 11 주로 일하였음, 12 가사를하면서 틈틈히 일하였음, 13 학교(원)에 다니면서 틈틈히 일하였음, 14 다른활동을 하면서 틈틈히 일하였음, 15 사정에의해 잠시쉼 |

## 항목

| ID | 이름 | 단위 | 성격 | 더할 수 있음 |
|---|---|---|---|---|
| T1 | 계 | 명 |  |  |
| T2 | 남자 | 명 |  |  |
| T3 | 여자 | 명 |  |  |

# 주석

- 외국인 제외.
- 특별조사구 인구 제외.
- 표본조사항목인 '취업상태'에 관한 자료는 10%표본조사를 이용하여 추정된
- 것으로 전수집계결과와 다소 차이가 있을수 있음.

# 메모

<!-- human:start -->
<!-- human:end -->
