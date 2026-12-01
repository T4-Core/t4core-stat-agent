---
type: Stat Concept
title: 추계인구
description: 장래인구추계의 인구다. 과거 확정인구와 출산·사망·이동 가정을 적용한 전망치를 포함한다.
tags: [집계 기준, 추계]
status: stable
generated: {by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
x-t4-concept:
  aliases:
  - {text: 장래인구, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  - {text: 인구 전망, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  - {text: 미래 인구, by: 'draft:okf-expand/1', at: '2026-12-01T11:59:46+09:00'}
  not:
  - {text: 주민등록인구, why: 주민등록부 등록 기준의 실적값, by: 'draft:okf-expand/1'}
  - {text: 총조사인구, why: 인구총조사의 실적값, by: 'draft:okf-expand/1'}
  binds:
  - {table: /tables/101/DT_1BPA001.md, name: '성 및 연령별 추계인구(1세별, 5세별) / 전국'}
  - {table: /tables/101/DT_1BPA003.md, name: '주요 연령계층별 추계인구(생산연령인구, 고령인구 등) / 전국'}
  - {table: /tables/101/DT_1BPA401.md, name: '시나리오별 추계인구(총인구, 인구구조, 성비 등) / 전국'}
  - {table: /tables/101/DT_1BPA402.md, name: 시나리오별 추계인구(성 및 5세별 추계인구) / 전국}
  - {table: /tables/101/DT_1BPB001.md, name: '성 및 연령별 추계인구(1세별, 5세별)/시도'}
  - {table: /tables/101/DT_1BPB003.md, name: '주요 연령계층별 추계인구(생산연령인구, 고령인구 등)/시도'}
  calc: []
x-t4-review:
  by: review:independent
  verdict: fix
  at: '2026-12-01T12:21:28+09:00'
  issues: [DT_1BPA001은 1960~2022년이 확정인구임을 명시합니다. 미래 가정을 과거까지 일괄 적용하는 것으로 읽히는 설명을 고쳐야 합니다., DT_1BPB003 등 시도편은 국내이동 가정도 사용하며 일부 표에는 무이동 시나리오가 있습니다.]
---
# 정의

장래인구추계의 인구다. 과거 확정인구와 출산·사망·이동 가정을 적용한 전망치를 포함한다.

# 헷갈리는 말

- 주민등록인구 — 주민등록부 등록 기준의 실적값
- 총조사인구 — 인구총조사의 실적값

# 표

- [성 및 연령별 추계인구(1세별, 5세별) / 전국](/tables/101/DT_1BPA001.md)
- [주요 연령계층별 추계인구(생산연령인구, 고령인구 등) / 전국](/tables/101/DT_1BPA003.md)
- [시나리오별 추계인구(총인구, 인구구조, 성비 등) / 전국](/tables/101/DT_1BPA401.md)
- [시나리오별 추계인구(성 및 5세별 추계인구) / 전국](/tables/101/DT_1BPA402.md)
- [성 및 연령별 추계인구(1세별, 5세별)/시도](/tables/101/DT_1BPB001.md)
- [주요 연령계층별 추계인구(생산연령인구, 고령인구 등)/시도](/tables/101/DT_1BPB003.md)
