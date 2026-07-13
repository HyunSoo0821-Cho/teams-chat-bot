# -*- coding: utf-8 -*-
"""연차 질문 폴백 원인 진단: 리트리버 후보 → 리랭커 선별 → 최종 컨텍스트를 단계별로 출력."""
import asyncio, json
from src.rag.retriever import get_retriever, format_docs
from src.rag.chain import _llm_rerank, _smalltalk_reply

QUERIES = [
    "연차는 어떻게 신청하나요?",
    "연차 신청 방법",
    "휴가 신청",
    "연차",
]

async def main():
    out = []
    retriever = get_retriever()
    out.append(f"retriever is None? {retriever is None}")
    for q in QUERIES:
        st = await _smalltalk_reply(q)
        docs = await asyncio.to_thread(retriever.invoke, q)
        cand = [{"source": d.metadata.get("source",""),
                 "preview": d.page_content[:80]} for d in docs]
        reranked = await _llm_rerank(q, docs)
        rr = [d.metadata.get("source","") for d in reranked]
        out.append({
            "query": q,
            "smalltalk_hijack": st,          # None이어야 정상(인사로 오분류 아님)
            "후보_개수(k<=15)": len(docs),
            "후보_source목록": cand,
            "리랭크후_개수": len(reranked),
            "리랭크후_source": rr,
        })
    open("scratch_yeoncha_out.txt","w",encoding="utf-8").write(
        json.dumps(out, ensure_ascii=False, indent=2))
    print("done")

if __name__ == "__main__":
    import sys
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
