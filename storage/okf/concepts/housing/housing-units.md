---
type: Stat Concept
title: 주택 수
description: 주택을 호 단위로 센다. 빈집 포함 여부와 다가구 구분거처 반영 여부는 표별 집계 기준을 따른다.
tags: [집계 기준]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 집 수, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  - {text: 주택 호수, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 가구, why: 사는 사람의 생활 단위 — 주택 수와 다름, by: 'draft:okf-expand/1'}
  - {text: 거처, why: 주택 + 주택이외의 거처, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1JU0001.md, name: 총조사 주택총괄(행정구역/주택의 종류/ 거주가구수/ 총방수별)}
  - {table: /tables/101/DT_1JU0501.md, name: 주택의 종류별 주택-읍면동}
  - {table: /tables/101/DT_1JU0503.md, name: 주택의 종류/연건평/거주가구수별 주택-시군구}
  - {table: /tables/101/DT_1JU0504.md, name: 주택의 종류/연건평/거주인수별 주택-시군구}
  - {table: /tables/101/DT_1JU0505.md, name: 주택의 종류/연건평/총방수별 주택-시군구}
  - {table: /tables/101/DT_1JU0506.md, name: 주택의 종류/연건평/건축년도별 주택-시군구}
  - {table: /tables/101/DT_1JU0507.md, name: 주택의 종류/연건평/편익시설수별 단독주택-시군구}
  - {table: /tables/101/DT_1JU0508.md, name: 연건평/대지면적별 단독주택-시군구}
  - {table: /tables/101/DT_1JU0510.md, name: 연건평/거주가구수별 단독주택-시군구}
  - {table: /tables/101/DT_1JU0513.md, name: 주택의 종류/거주가구수 /총방수별 주택-시군구}
  - {table: /tables/101/DT_1JU1001.md, name: 주택의 종류별 주택-읍면동}
  - {table: /tables/101/DT_1JU1003.md, name: '주택의 종류, 연면적 및 거주인수별 주택-시군구'}
  - {table: /tables/101/DT_1JU1004.md, name: 주택의 종류 및 총방수별 주택-시군구}
  - {table: /tables/101/DT_1JU1005.md, name: '주택의 종류, 연면적 및 총방수별 주택-시군구'}
  - {table: /tables/101/DT_1JU1006.md, name: '주택의 종류, 연면적 및 건축연도별 주택-시군구'}
  - {table: /tables/101/DT_1JU1007.md, name: 연면적 및 거주가구수별 단독주택-시군구}
  - {table: /tables/101/DT_1JU1008.md, name: 거주가구수 및 총방수별 단독주택-시군구}
  - {table: /tables/101/DT_1JU1009.md, name: 연면적 및 편익시설수별 단독주택-시군구}
  - {table: /tables/101/DT_1JU1011.md, name: 연면적 및 대지면적별 단독주택-시도}
  - {table: /tables/101/DT_1JU1501.md, name: '주택의 종류별 주택 - 읍면동(연도 끝자리 0, 5), 시군구(그 외 연도)'}
  - {table: /tables/101/DT_1JU1503.md, name: '주택의 종류, 연면적 및 거주인수별 주택 - 시군구'}
  - {table: /tables/101/DT_1JU1507.md, name: 연면적 및 거주가구수별 단독주택 - 시군구}
  - {table: /tables/101/DT_1JU1511.md, name: 연면적 및 대지면적별 단독주택 - 시도}
  - {table: /tables/101/DT_1JU1520.md, name: '주택의 종류, 연면적 및 건축연도별 주택 - 시군구'}
  - {table: /tables/101/DT_1JU1521.md, name: 주택의 종류 및 건축 경과연수별 주택 - 시군구}
  - {table: /tables/101/DT_1JU2022.md, name: 주택의 종류 및 총방수별 주택 - 시군구}
  - {table: /tables/101/DT_1JU2023.md, name: '주택의 종류, 연면적 및 총방수별 주택 - 시군구'}
  - {table: /tables/101/DT_1JU2024.md, name: 거주가구수 및 총방수별 단독주택 - 시군구}
  - {table: /tables/101/DT_1JU2025.md, name: 연면적 및 편익시설수별 단독주택 - 시군구}
  - {table: /tables/101/DT_1JU7002.md, name: 시도/주택의 종류/거주인수/사용방수별 주택}
  - {table: /tables/101/DT_1JU7003.md, name: 시도/거주가구수별 주택}
  - {table: /tables/101/DT_1JU7004.md, name: 시도/소유관계별 주택 및 가구원}
  - {table: /tables/101/DT_1JU7501.md, name: 시도/주택의 종류/거주인수/사용방수별 주택}
  - {table: /tables/101/DT_1JU7503.md, name: 시도/소유관계/가구원수별 주택}
  - {table: /tables/101/DT_1JU7504.md, name: 시도/건축시기/건평수별 주택}
  - {table: /tables/101/DT_1JU8002.md, name: 행정구역/주택의 종류/점유형태별 주택}
  - {table: /tables/101/DT_1JU8003.md, name: 시도/주택의종류/거주가구수별 주택}
  - {table: /tables/101/DT_1JU8004.md, name: 시도/주택의 종류/건평/거주인수별 주택}
  - {table: /tables/101/DT_1JU8005.md, name: 행정구역/주택의종류/건축재료/건축년도별 주택}
  - {table: /tables/101/DT_1JU8006.md, name: 행정구역/주택의종류/외벽재료/지붕재료별 주택}
  - {table: /tables/101/DT_1JU8007.md, name: 행정구역/주택의종류/부대시설별 주택}
  - {table: /tables/101/DT_1JU8008.md, name: 행정구역/주택의종류/건축년도/난방시설별 주택}
  - {table: /tables/101/DT_1JU8009.md, name: 시도/건평/대지면적별 단독주택}
  - {table: /tables/101/DT_1JU8501.md, name: 행정구역/주택의 종류/점유형태별 주택}
  - {table: /tables/101/DT_1JU8502.md, name: 시도/주택의종류/거주가구수별 주택}
  - {table: /tables/101/DT_1JU8503.md, name: 시도/주택의 종류/연면적/거주인수별 주택}
  - {table: /tables/101/DT_1JU8504.md, name: 행정구역/주택의종류/주택의편익시설별 주택}
  - {table: /tables/101/DT_1JU8505.md, name: 행정구역/주택의종류/난방시설별 주택}
  - {table: /tables/101/DT_1JU8507.md, name: 시도/건축연면적/거주가구수별 단독주택}
  - {table: /tables/101/DT_1JU8509.md, name: 시도/건축연면적/편익시설수별 단독주택}
  - {table: /tables/101/DT_1JU9001.md, name: 행정구역/주택의종류/점유형태별 주택}
  - {table: /tables/101/DT_1JU9002.md, name: 시도/주택의종류/연면적/거주인수별 주택}
  - {table: /tables/101/DT_1JU9003.md, name: 행정구역/주택의종류/건축재료/건축년도별 주택}
  - {table: /tables/101/DT_1JU9004.md, name: 행정구역/주택의종류/외벽재료/지붕재료별 주택}
  - {table: /tables/101/DT_1JU9005.md, name: 시도/주택의종류/거주가구수별 주택}
  - {table: /tables/101/DT_1JU9006.md, name: 행정구역/건축연면적/편익시설수별 단독주택}
  - {table: /tables/101/DT_1JU9007.md, name: 시도/연면적/거주가구수별 단독주택}
  - {table: /tables/101/DT_1JU900A.md, name: 시도/건축연면적/대지면적별 단독주택}
  - {table: /tables/101/DT_1JU9501.md, name: 행정구역/주택의 종류/점유형태별 주택}
  - {table: /tables/101/DT_1JU9502.md, name: 행정구역/주택의 종류/연건평/거주인수별 주택}
  - {table: /tables/101/DT_1JU9503.md, name: 시도/주택의 종류/연건평/총방수별 주택}
  - {table: /tables/101/DT_1JU9507.md, name: 시도/연건평/거주가구수별 단독주택}
  - {table: /tables/101/DT_1JU950A.md, name: 시도/주택의종류/연건평/건축년도별 주택}
  - {table: /tables/101/DT_1JU950B.md, name: 행정구역/연건평/편익시설수별 단독주택}
  - {table: /tables/101/DT_1JU950C.md, name: 시도/연건평/대지면적별 단독주택}
  - {table: /tables/101/DT_1JUOO02.md, name: 행정구역/주택의 종류/점유형태별 총조사주택}
  - {table: /tables/101/DT_1JUOO03.md, name: 행정구역/주택의 종류/연건평/거주인수별 총조사주택}
  - {table: /tables/101/DT_1JUOO04.md, name: 행정구역/주택의 종류/연건평/총방수별 총조사주택}
  - {table: /tables/101/DT_1JUOO05.md, name: 행정구역/주택의 종류/연건평/건축년도별 총조사주택}
  - {table: /tables/101/DT_1JUOO06.md, name: 행정구역/연건평/단독주택의 종류/편익시설수별 단독주택(총조사)}
  - {table: /tables/101/DT_1JUOO07.md, name: 행정구역/연건평/단독주택의 종류/대지면적별 단독주택(총조사)}
  - {table: /tables/101/DT_1JUOO08.md, name: 행정구역/연건평/단독주택의 종류/거주가구수별 단독주택(총조사)}
  - {table: /tables/101/DT_1MH2090.md, name: 다가구 구분거처를 반영한 주택수(부가자료) - 시군구}
  - {table: /tables/101/DT_1TS1003.md, name: 2010년 행정구역 기준 주택수 추이(2000~2010)}
  - {table: /tables/101/DT_1TS2007.md, name: 2010년 행정구역 기준 주택수 추이(1990~2010)}
  - {table: /tables/101/DT_1TS2008.md, name: 2000년 행정구역 기준 주택수 추이(1990~2000)}
  - {table: /tables/101/DT_1WE2070.md, name: (반)지하 및 옥탑 주택 - 시군구}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [DT_1JU7001·DT_1JU7005·DT_1JUOO09의 전체 거처 집계에는 주택 외 거처도 들어갑니다. 주택 항목을 따로 지정해야 이 개념과 일치합니다., DT_1JU7502는 제목이 주택이지만 항목 단위가 모두 가구입니다. 호 단위 주택 수인지 원자료 확인 전에는 제외하세요., 'DT_1JU8503은 항목 단위가 없고, DT_1MH2090은 다가구주택 구분거처를 반영한 부가 지표라 일반 주택 총계와 바로 대체할 수 없습니다.']
---
# 정의

주택을 호 단위로 센다. 빈집 포함 여부와 다가구 구분거처 반영 여부는 표별 집계 기준을 따른다.

# 헷갈리는 말

- 가구 — 사는 사람의 생활 단위 — 주택 수와 다름
- 거처 — 주택 + 주택이외의 거처

# 표

- [총조사 주택총괄(행정구역/주택의 종류/ 거주가구수/ 총방수별)](/tables/101/DT_1JU0001.md)
- [주택의 종류별 주택-읍면동](/tables/101/DT_1JU0501.md)
- [주택의 종류/연건평/거주가구수별 주택-시군구](/tables/101/DT_1JU0503.md)
- [주택의 종류/연건평/거주인수별 주택-시군구](/tables/101/DT_1JU0504.md)
- [주택의 종류/연건평/총방수별 주택-시군구](/tables/101/DT_1JU0505.md)
- [주택의 종류/연건평/건축년도별 주택-시군구](/tables/101/DT_1JU0506.md)
- [주택의 종류/연건평/편익시설수별 단독주택-시군구](/tables/101/DT_1JU0507.md)
- [연건평/대지면적별 단독주택-시군구](/tables/101/DT_1JU0508.md)
- [연건평/거주가구수별 단독주택-시군구](/tables/101/DT_1JU0510.md)
- [주택의 종류/거주가구수 /총방수별 주택-시군구](/tables/101/DT_1JU0513.md)
- [주택의 종류별 주택-읍면동](/tables/101/DT_1JU1001.md)
- [주택의 종류, 연면적 및 거주인수별 주택-시군구](/tables/101/DT_1JU1003.md)
- [주택의 종류 및 총방수별 주택-시군구](/tables/101/DT_1JU1004.md)
- [주택의 종류, 연면적 및 총방수별 주택-시군구](/tables/101/DT_1JU1005.md)
- [주택의 종류, 연면적 및 건축연도별 주택-시군구](/tables/101/DT_1JU1006.md)
- [연면적 및 거주가구수별 단독주택-시군구](/tables/101/DT_1JU1007.md)
- [거주가구수 및 총방수별 단독주택-시군구](/tables/101/DT_1JU1008.md)
- [연면적 및 편익시설수별 단독주택-시군구](/tables/101/DT_1JU1009.md)
- [연면적 및 대지면적별 단독주택-시도](/tables/101/DT_1JU1011.md)
- [주택의 종류별 주택 - 읍면동(연도 끝자리 0, 5), 시군구(그 외 연도)](/tables/101/DT_1JU1501.md)
- [주택의 종류, 연면적 및 거주인수별 주택 - 시군구](/tables/101/DT_1JU1503.md)
- [연면적 및 거주가구수별 단독주택 - 시군구](/tables/101/DT_1JU1507.md)
- [연면적 및 대지면적별 단독주택 - 시도](/tables/101/DT_1JU1511.md)
- [주택의 종류, 연면적 및 건축연도별 주택 - 시군구](/tables/101/DT_1JU1520.md)
- [주택의 종류 및 건축 경과연수별 주택 - 시군구](/tables/101/DT_1JU1521.md)
- [주택의 종류 및 총방수별 주택 - 시군구](/tables/101/DT_1JU2022.md)
- [주택의 종류, 연면적 및 총방수별 주택 - 시군구](/tables/101/DT_1JU2023.md)
- [거주가구수 및 총방수별 단독주택 - 시군구](/tables/101/DT_1JU2024.md)
- [연면적 및 편익시설수별 단독주택 - 시군구](/tables/101/DT_1JU2025.md)
- [시도/주택의 종류/거주인수/사용방수별 주택](/tables/101/DT_1JU7002.md)
- 외 47개 (프론트매터 binds)
