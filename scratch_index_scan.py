# -*- coding: utf-8 -*-
"""인덱스에 '연차/휴가' 관련 문서가 실제로 존재하는지 확인.
   threshold 없이 raw similarity 로 뽑고, 내용에 '연차/휴가/유급' 문자열이 있는지 검사."""
import json
from src.rag.retriever import get_vectorstore

vs = get_vectorstore()
report = {}
for q in ["연차 휴가 유급휴가 연차휴가 반차 월차", "연차 신청", "휴가"]:
    # threshold 없는 raw 유사도 검색 (as_retriever의 0.3 컷 우회)
    hits = vs.similarity_search_with_score(q, k=20)
    rows = []
    for doc, score in hits:
        c = doc.page_content
        rows.append({
            "score": round(float(score), 3),
            "source": doc.metadata.get("source", ""),
            "연차포함": ("연차" in c),
            "휴가포함": ("휴가" in c),
            "preview": c[:60],
        })
    report[q] = rows

# 내용에 '연차'가 들어간 문서가 하나라도 있나?
any_yeoncha = any(r["연차포함"] for rows in report.values() for r in rows)
report["_결론_연차문서_존재여부"] = any_yeoncha
open("scratch_index_scan_out.txt", "w", encoding="utf-8").write(
    json.dumps(report, ensure_ascii=False, indent=2))
print("done, any_yeoncha=", any_yeoncha)
