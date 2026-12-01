---
type: Stat Table
title: 현거주지/성/직업/1년전거주지별 이동인구(14세이상)
description: 인구총조사 · Y 1985 · 분류 현거주지별, 직업별, 1년전거주지별 · 항목 3개 (계, 남자, 여자)
resource: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1MI850A
tags: [인구총조사]
generated: {by: 'process:okf-tables/1', at: '2026-11-23T11:43:11+09:00'}
x-t4-table:
  org_id: '101'
  tbl_id: DT_1MI850A
  survey: 인구총조사
  periods:
    Y: ['1985']
  dims:
  - level: 1
    name: 현거주지별
    kind: other
    n_codes: 18
    total_code: '00'
    codes:
    - {code: '00', name: 전국, total: true}
    - {code: 00A, name: 시부, parent: '00'}
    - {code: 00B, name: 군부, parent: '00'}
    - {code: '11', name: 서울특별시}
    - {code: '21', name: 부산직할시}
    - {code: '22', name: 대구직할시}
    - {code: '23', name: 인천직할시}
    - {code: '31', name: 경기도}
    - {code: '32', name: 강원도}
    - {code: '33', name: 충청북도}
    - {code: '34', name: 충청남도}
    - {code: 34A, name: 대전시, parent: '34'}
    - {code: '35', name: 전라북도}
    - {code: '36', name: 전라남도}
    - {code: 36A, name: 광주시, parent: '36'}
    - {code: '37', name: 경상북도}
    - {code: '38', name: 경상남도}
    - {code: '39', name: 제주도}
  - level: 2
    name: 직업별
    kind: other
    n_codes: 8
    total_code: '00'
    codes:
    - {code: '00', name: 계, total: true}
    - {code: '11', name: 전문기술및관련직종사자}
    - {code: '12', name: 행정및관리직종사자}
    - {code: '13', name: 사무및관련직종사자}
    - {code: '14', name: 판매종사자}
    - {code: '15', name: 서비스직종사자}
    - {code: '16', name: 농업축산업임업수산업및수렵업종사자}
    - {code: '17', name: 생산및관련종사자운수장비운전사및단순노무자}
  - level: 3
    name: 1년전거주지별
    kind: other
    n_codes: 38
    total_code: '00'
    codes:
    - {code: '00', name: 전국, total: true}
    - {code: 00A, name: 시부, parent: '00'}
    - {code: 00B, name: 군부, parent: '00'}
    - {code: '11', name: 서울특별시}
    - {code: '21', name: 부산직할시}
    - {code: '22', name: 대구직할시}
    - {code: '23', name: 인천직할시}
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
    - {code: 34B, name: 대전시, parent: '34'}
    - {code: 34C, name: 군부, parent: '34'}
    - {code: '35', name: 전라북도}
    - {code: 35A, name: 시부, parent: '35'}
    - {code: 35B, name: 군부, parent: '35'}
    - {code: '36', name: 전라남도}
    - {code: 36A, name: 시부, parent: '36'}
    - {code: 36B, name: 광주시, parent: '36'}
    - {code: 36C, name: 군부, parent: '36'}
    - {code: '37', name: 경상북도}
    - {code: 37A, name: 시부, parent: '37'}
    - {code: 37B, name: 군부, parent: '37'}
    - {code: '38', name: 경상남도}
    - {code: 38A, name: 시부, parent: '38'}
    - {code: 38B, name: 군부, parent: '38'}
    - {code: '39', name: 제주도}
    - {code: 39A, name: 시부, parent: '39'}
    - {code: 39B, name: 군부, parent: '39'}
    - {code: '60', name: 기타}
    - {code: '90', name: 미상}
  items:
  - {id: T1, name: 계, unit: 명, total: true}
  - {id: T2, name: 남자, unit: 명}
  - {id: T3, name: 여자, unit: 명}
x-t4-summary:
  text: 1985년 14세 이상 이동인구(명)를 당시 거주지와 1년 전 거주지, 성별 및 직업으로 나눈다. 같은 직업에서 이동 전후 지역별 인원을 확인할 수 있다.
  terms: []
  by: draft:describe/1
  at: '2026-12-01T15:13:53+09:00'
  review: {verdict: ok, by: 'review:cross', at: '2026-12-01T15:13:49+09:00', note: 직접 읽음}
---
# 현거주지/성/직업/1년전거주지별 이동인구(14세이상)

- 조사: 인구총조사 · 작성: 국가데이터처 조사관리국 인구총조사과
- 수록 기간: Y 1985
- KOSIS: https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1MI850A

# Schema

## 분류

| 단계 | 분류 | 종류 | 코드 수 | 합계 코드 | 코드 |
|---|---|---|---|---|---|
| 1 | 현거주지별 | other | 18 | 00 | 00 전국, 00A 시부, 00B 군부, 11 서울특별시, 21 부산직할시, 22 대구직할시, 23 인천직할시, 31 경기도, 32 강원도, 33 충청북도, 34 충청남도, 34A 대전시, 35 전라북도, 36 전라남도, 36A 광주시, 37 경상북도, 38 경상남도, 39 제주도 |
| 2 | 직업별 | other | 8 | 00 | 00 계, 11 전문기술및관련직종사자, 12 행정및관리직종사자, 13 사무및관련직종사자, 14 판매종사자, 15 서비스직종사자, 16 농업축산업임업수산업및수렵업종사자, 17 생산및관련종사자운수장비운전사및단순노무자 |
| 3 | 1년전거주지별 | other | 38 | 00 | 00 전국, 00A 시부, 00B 군부, 11 서울특별시, 21 부산직할시, 22 대구직할시, 23 인천직할시, 31 경기도, 31A 시부, 31B 군부, 32 강원도, 32A 시부, 32B 군부, 33 충청북도, 33A 시부, 33B 군부, 34 충청남도, 34A 시부, 34B 대전시, 34C 군부, 35 전라북도, 35A 시부, 35B 군부, 36 전라남도, 36A 시부, 36B 광주시, 36C 군부, 37 경상북도, 37A 시부, 37B 군부, 38 경상남도, 38A 시부, 38B 군부, 39 제주도, 39A 시부, 39B 군부, 60 기타, 90 미상 |

## 항목

| ID | 이름 | 단위 | 성격 | 더할 수 있음 |
|---|---|---|---|---|
| T1 | 계 | 명 |  |  |
| T2 | 남자 | 명 |  |  |
| T3 | 여자 | 명 |  |  |

# 주석

- 특별조사구 인구, 영외거주 직업군인 및 방위소집 근무자 제외.
- 특별조사구
- ☞일반조사구와는 달리 조사원의 출입이 제한되거나 조사원에 의한 조사가
- 불가능한 지역으로서 재외주재공관, 경찰서, 전투(의무)경찰대, 교도소,
- 소년원, 군부대 등에 대하여 별도로 설정한 조사구를 말한다.
- 1년전 거주지
- ▷ 1세이상인 사람에 대하여 1년전(89.11. 1)에 거주하였던 곳을 말한다.
- 다만 집을 떠나 군에 입대한 경우에는 그가 속했던 가구와 같이 있었던
- 곳으로 보았다.

# 메모

<!-- human:start -->
<!-- human:end -->
