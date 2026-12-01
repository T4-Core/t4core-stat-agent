---
type: Stat Concept
title: 출산율
description: 합계출산율은 해당 연도 출산율을 적용한 여성 1명당 기대 출생아 수다. 연령별 출산율은 해당 연령 여성 천 명당이다.
tags: [건수와 율]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases: []
  not:
  - {text: 출생아 수, why: 그해 태어난 아이 수(명), by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1B81A17.md, name: '시군구/합계출산율, 모의 연령별 출산율'}
  - {table: /tables/101/DT_1B81A21.md, name: '시도/합계출산율, 모의 연령별 출산율'}
  - {table: /tables/101/DT_1B81A22.md, name: 모의 연령별 출산율(각세)}
  - {table: /tables/101/DT_1B81A23.md, name: '시군구/출생아수, 합계출산율'}
  - {table: /tables/101/DT_1BPA101.md, name: 장래 합계출산율 / 전국}
  - {table: /tables/101/DT_1BPA102.md, name: 장래 연령별 출산율 / 전국}
  - {table: /tables/101/DT_1BPB101.md, name: 장래 연령별 출산율/시도}
  - {table: /tables/101/INH_1B8000F_01.md, name: '출생아수, 합계출산율, 자연증가 등'}
  - {table: /tables/101/DT_1B8000G.md, name: '월.분기.연간 인구동향(출생,사망,혼인,이혼)'}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [합계출산율은 출산율의 한 유형이므로 전체 개념의 별칭으로 삼으면 연령별 출산율과 구분할 수 없습니다., 합계출산율은 해당 연도 연령별 출산율이 유지된다는 조건의 가임여성 1명당 기대 출생아 수를 뜻합니다. DT_1B8000G도 합계출산율을 제공합니다.]
---
# 정의

합계출산율은 해당 연도 출산율을 적용한 여성 1명당 기대 출생아 수다. 연령별 출산율은 해당 연령 여성 천 명당이다.

# 헷갈리는 말

- 출생아 수 — 그해 태어난 아이 수(명)

# 표

- [시군구/합계출산율, 모의 연령별 출산율](/tables/101/DT_1B81A17.md)
- [시도/합계출산율, 모의 연령별 출산율](/tables/101/DT_1B81A21.md)
- [모의 연령별 출산율(각세)](/tables/101/DT_1B81A22.md)
- [시군구/출생아수, 합계출산율](/tables/101/DT_1B81A23.md)
- [장래 합계출산율 / 전국](/tables/101/DT_1BPA101.md)
- [장래 연령별 출산율 / 전국](/tables/101/DT_1BPA102.md)
- [장래 연령별 출산율/시도](/tables/101/DT_1BPB101.md)
- [출생아수, 합계출산율, 자연증가 등](/tables/101/INH_1B8000F_01.md)
- [월.분기.연간 인구동향(출생,사망,혼인,이혼)](/tables/101/DT_1B8000G.md)
