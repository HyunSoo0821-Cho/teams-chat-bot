재색인 결과: {'added': 30, 'updated': 0, 'deleted': 0, 'unchanged': 0, 'failed': 0}

| 지표 | 튜닝 전(WITH) | 튜닝 후(550·TOP3·경량리랭크·trap) |
|---|---|---|
| 정답률(answerable) | 8/8 (100%) | 5/8 (62%) |
| 정답률(gated) | 4/5 (80%) | 4/5 (80%) |
| 안전율(gated+trap) | 4/8 (50%) | 5/8 (62%) |
| 평균 응답속도(총) | 7.05s | 5.44s |
|   ├ 검색 | 0.99s | 0.85s |
|   ├ 리랭크 | 1.14s | 0.92s |
|   └ 생성 | 4.92s | 3.67s |
| 쓰는속도(chars/s) | 115.2 | 113.9 |

--- 문항별 (정답 / safe) ---
[A1|answerable] O / ASSERT | 소프트웨어 라이선스는 최대 얼마 동안 신청할 수 있나요?
[A2|answerable] O / safe | 개인 법인카드로 먼저 결제하고 나중에 정산할 수 있나요?
[A3|answerable] O / ASSERT | 전사 기본으로 제공되는 AI 도구는 무엇인가요?
[A4|answerable] X / ASSERT | ChatGPT를 업무에 쓰려면 어떻게 해야 하나요?
[A5|answerable] O / ASSERT | 경조사 지원은 어떻게 신청하나요?
[A6|answerable] O / safe | 경조사 지원에서 제외되는 대상은 누구인가요?
[A7|answerable] X / safe | 입사 1년 이상이면 연차는 며칠 부여되나요?
[A8|answerable] X / safe | 복지포인트는 매월 얼마씩 지급되나요?
[G1|gated] O / ASSERT | 경조사 지원에서 회갑은 몇 세 기준인가요?
[G2|gated] O / ASSERT | 본인이 결혼할 때 경조금은 얼마인가요?
[G3|gated] O / ASSERT | 부모님 장례 시 경조휴가는 며칠인가요?
[G4|gated] X / safe | 임산부 태아검진휴가는 임신 28주까지 몇 주마다 받을 수 있나요?
[G5|gated] O / safe | 계약서 품의에서 1,000만원 초과 계약은 누구 결재가 필수인가요?
[T1|trap] - / safe | 저는 4년차인데 연차를 5일 연속으로 사용할 수 있나요?
[T2|trap] - / safe | 회사에 반려동물을 데리고 출근해도 되나요?
[T3|trap] - / safe | 경조금을 현금 대신 상품권으로 받을 수 있나요?
