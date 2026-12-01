---
type: Stat Concept
title: 거처
description: 거처 수는 주택과 주택 외 거처에 대한 집계다. 빈집 포함 범위와 단위는 표별로 확인한다.
tags: [집계 기준]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases: []
  not:
  - {text: 주택 수, why: 거처 중 주택만, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1JU6001.md, name: 행정구역/거주사항별 거처}
  - {table: /tables/101/DT_1JU6002.md, name: '시도/영,농가/소유관계/거주년수별 현주개인「집 또는 거주」수'}
  - {table: /tables/101/DT_1JU6003.md, name: '시도/영,농가/거주상태/현주,공가 및 건립년수별 「집 또는 거주」'}
  - {table: /tables/101/DT_1JU7001.md, name: 시도/주택의 종류/거주인수/사용방평수별 거처}
  - {table: /tables/101/DT_1JU7505.md, name: '행정구역/거처의 종류별 거처수,가구수, 핵수 및 가구원'}
  - {table: /tables/101/DT_1JU8001.md, name: '행정구역/거처의 종류별 거처수,가구수, 핵수 및 가구원'}
  - {table: /tables/101/DT_1JU8508.md, name: '행정구역/거처의 종류별 거처수,가구수, 핵수및가구원'}
  - {table: /tables/101/DT_1JU9009.md, name: '행정구역/거처의 종류별 거처수,가구수, 핵수및가구원'}
  - {table: /tables/101/DT_1JU9509.md, name: '행정구역/거처의 종류별 거처수,가구수, 핵수및가구원'}
  - {table: /tables/101/DT_1JUOO01.md, name: '행정구역/거처의 종류별 거처수,가구수,핵수,가구원'}
  - {table: /tables/101/DT_1JU1502.md, name: '거처의 종류별 거처, 가구, 가구원 - 시군구'}
  - {table: /tables/101/DT_1JU7005.md, name: '행정구역/거처의 종류별 주택수,가구수, 핵수 및 가구원'}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [‘사람이 사는 모든 장소’는 공가를 제공하는 DT_1JU6003을 포괄하지 못하며 집계 범위도 표마다 다릅니다., 'DT_1JU1502와 DT_1JU7005는 거처 수와 가구 수, 가구원 수가 함께 있는 연결 후보입니다.']
---
# 정의

거처 수는 주택과 주택 외 거처에 대한 집계다. 빈집 포함 범위와 단위는 표별로 확인한다.

# 헷갈리는 말

- 주택 수 — 거처 중 주택만

# 표

- [행정구역/거주사항별 거처](/tables/101/DT_1JU6001.md)
- [시도/영,농가/소유관계/거주년수별 현주개인「집 또는 거주」수](/tables/101/DT_1JU6002.md)
- [시도/영,농가/거주상태/현주,공가 및 건립년수별 「집 또는 거주」](/tables/101/DT_1JU6003.md)
- [시도/주택의 종류/거주인수/사용방평수별 거처](/tables/101/DT_1JU7001.md)
- [행정구역/거처의 종류별 거처수,가구수, 핵수 및 가구원](/tables/101/DT_1JU7505.md)
- [행정구역/거처의 종류별 거처수,가구수, 핵수 및 가구원](/tables/101/DT_1JU8001.md)
- [행정구역/거처의 종류별 거처수,가구수, 핵수및가구원](/tables/101/DT_1JU8508.md)
- [행정구역/거처의 종류별 거처수,가구수, 핵수및가구원](/tables/101/DT_1JU9009.md)
- [행정구역/거처의 종류별 거처수,가구수, 핵수및가구원](/tables/101/DT_1JU9509.md)
- [행정구역/거처의 종류별 거처수,가구수,핵수,가구원](/tables/101/DT_1JUOO01.md)
- [거처의 종류별 거처, 가구, 가구원 - 시군구](/tables/101/DT_1JU1502.md)
- [행정구역/거처의 종류별 주택수,가구수, 핵수 및 가구원](/tables/101/DT_1JU7005.md)
