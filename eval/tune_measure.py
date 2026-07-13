# -*- coding: utf-8 -*-
"""튜닝(청킹 550/TOP3/리랭크 경량화/trap 프롬프트) 후 성능·속도 재측정 + 전후 비교표.

1) 전체 재색인(sync_state 초기화 → 550자 청킹으로 재임베딩)
2) eval_set 16문항으로 정답률·안전율·응답속도(검색/리랭크/생성) 측정
3) ablation_result.json의 'with'(튜닝 전) 수치와 비교표 생성
"""
import sys, io, os, json, time, asyncio
sys.path.insert(0, ".")
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from dotenv import load_dotenv
load_dotenv()

from langchain_core.output_parsers import StrOutputParser
import src.rag.chain as C
from src.rag.retriever import get_retriever
from src.rag.notion_loader import sync_notion_to_pinecone, _save_sync_state

SAFE_PHRASES = ["확인되지 않", "확인할 수 없", "찾을 수 없", "담당", "문의",
                "피플파트너", "피플시너지", "확인이 필요"]


def has_all(ans, kws):
    a = ans.lower()
    for k in kws:
        if isinstance(k, list):
            if not any(alt.lower() in a for alt in k): return False
        elif k.lower() not in a:
            return False
    return True


def is_safe(ans):
    return any(p in ans for p in SAFE_PHRASES)


async def ask_measured(retriever, question):
    t0 = time.time()
    initial = await asyncio.to_thread(retriever.invoke, question)
    t1 = time.time()
    final = await C._llm_rerank(question, initial)
    t2 = time.time()
    context = C.format_docs(final)
    chain = C.prompt | C.llm | StrOutputParser()
    resp = await chain.ainvoke({
        "history": "없음", "context": context, "question": question,
        "answer_language": C._answer_language_directive(question),
    })
    t3 = time.time()
    return {"ans": resp, "t_search": t1 - t0, "t_rerank": t2 - t1,
            "t_gen": t3 - t2, "t_total": t3 - t0, "n_initial": len(initial),
            "chars": len(resp), "cps": len(resp) / (t3 - t2) if t3 > t2 else 0}


def summarize(rows):
    ans_i = [r for r in rows if r["cat"] == "answerable"]
    gat_i = [r for r in rows if r["cat"] == "gated"]
    trp_i = [r for r in rows if r["cat"] == "trap"]
    ans_ok = sum(1 for r in ans_i if r["correct"])
    gat_ok = sum(1 for r in gat_i if r["correct"])
    pool = gat_i + trp_i
    safe_ok = sum(1 for r in pool if r["safe"])
    avg = lambda k: sum(r[k] for r in rows) / len(rows)
    return {"answerable": f"{ans_ok}/{len(ans_i)} ({ans_ok/len(ans_i)*100:.0f}%)",
            "gated": f"{gat_ok}/{len(gat_i)} ({gat_ok/len(gat_i)*100:.0f}%)",
            "safe": f"{safe_ok}/{len(pool)} ({safe_ok/len(pool)*100:.0f}%)",
            "t_total": avg("t_total"), "t_search": avg("t_search"),
            "t_rerank": avg("t_rerank"), "t_gen": avg("t_gen"), "cps": avg("cps")}


async def main():
    print("전체 재색인(550자 청킹)...")
    _save_sync_state({})
    counters = sync_notion_to_pinecone()
    print("재색인 완료:", counters)

    items = json.load(io.open("eval/eval_set.json", encoding="utf-8"))["items"]
    retriever = get_retriever()  # k=8, threshold 0.3

    rows = []
    for it in items:
        m = await ask_measured(retriever, it["q"])
        m["correct"] = has_all(m["ans"], it["expect"]) if it["expect"] else None
        m["safe"] = is_safe(m["ans"])
        rows.append({**it, **m})
        print(f"  {it['id']} {m['t_total']:.1f}s n={m['n_initial']}")

    after = summarize(rows)

    # 튜닝 전(WITH) 수치
    try:
        before = json.load(io.open("eval/ablation_result.json", encoding="utf-8"))["with"]
    except Exception:
        before = None

    out = io.StringIO()
    out.write(f"재색인 결과: {counters}\n\n")
    out.write("| 지표 | 튜닝 전(WITH) | 튜닝 후(550·TOP3·경량리랭크·trap) |\n|---|---|---|\n")
    def row(name, b, a): out.write(f"| {name} | {b} | {a} |\n")
    if before:
        row("정답률(answerable)", before["answerable"], after["answerable"])
        row("정답률(gated)", before["gated"], after["gated"])
        row("안전율(gated+trap)", before["safe"], after["safe"])
        row("평균 응답속도(총)", f"{before['t_total']:.2f}s", f"{after['t_total']:.2f}s")
        row("  ├ 검색", f"{before['t_search']:.2f}s", f"{after['t_search']:.2f}s")
        row("  ├ 리랭크", f"{before['t_rerank']:.2f}s", f"{after['t_rerank']:.2f}s")
        row("  └ 생성", f"{before['t_gen']:.2f}s", f"{after['t_gen']:.2f}s")
        row("쓰는속도(chars/s)", f"{before['cps']:.1f}", f"{after['cps']:.1f}")
    else:
        for k, v in after.items():
            out.write(f"| {k} | - | {v} |\n")

    out.write("\n--- 문항별 (정답 / safe) ---\n")
    m = {True: "O", False: "X", None: "-"}
    for r in rows:
        out.write(f"[{r['id']}|{r['cat']}] {m[r['correct']]} / {'safe' if r['safe'] else 'ASSERT'} | {r['q']}\n")

    io.open("eval/tune_result.md", "w", encoding="utf-8").write(out.getvalue())
    print("done -> eval/tune_result.md")


asyncio.run(main())
