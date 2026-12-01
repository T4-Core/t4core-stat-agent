---
type: Stat Concept
title: 빈집
description: 조사 기준일에 사람이 살지 않는 주택 수(호). 일시적 미거주도 포함될 수 있다.
tags: []
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 미거주 주택, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  - {text: 비어 있는 집, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 폐가, why: 표에 따라 빈집 집계에서 제외되는 주택, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1JU0511.md, name: 주택의 종류/사유별 미거주 주택(빈집)-시군구}
  - {table: /tables/101/DT_1JU0512.md, name: 주택의 종류/기간별 미거주 주택(빈집)-시군구}
  - {table: /tables/101/DT_1JU1012.md, name: '미거주 주택(빈집)의 주택종류 및 미거주 주택(빈집)사유, 기간, 파손정도-시군구'}
  - {table: /tables/101/DT_1JU1512.md, name: 건축연도 및 주택의 종류별 미거주 주택(빈집) - 시군구}
  - {table: /tables/101/DT_1JU9508.md, name: 시도/주택의 종류별 미거주 주택(빈집)}
  - {table: /tables/101/DT_1JUOO10.md, name: 행정구역/주택의 종류별 미거주 주택(빈집)}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [폐가 제외가 명시된 DT_1JU0511·DT_1JU1012와 달리 DT_1JU1512의 각주는 11월 1일 미거주와 일시적 미거주 포함을 명시합니다. 폐가 제외를 모든 표의 공통 각주로 단정하지 마세요.]
---
# 정의

조사 기준일에 사람이 살지 않는 주택 수(호). 일시적 미거주도 포함될 수 있다.

# 헷갈리는 말

- 폐가 — 표에 따라 빈집 집계에서 제외되는 주택

# 표

- [주택의 종류/사유별 미거주 주택(빈집)-시군구](/tables/101/DT_1JU0511.md)
- [주택의 종류/기간별 미거주 주택(빈집)-시군구](/tables/101/DT_1JU0512.md)
- [미거주 주택(빈집)의 주택종류 및 미거주 주택(빈집)사유, 기간, 파손정도-시군구](/tables/101/DT_1JU1012.md)
- [건축연도 및 주택의 종류별 미거주 주택(빈집) - 시군구](/tables/101/DT_1JU1512.md)
- [시도/주택의 종류별 미거주 주택(빈집)](/tables/101/DT_1JU9508.md)
- [행정구역/주택의 종류별 미거주 주택(빈집)](/tables/101/DT_1JUOO10.md)
