# -*- coding: utf-8 -*-
"""파싱·청킹 유무 ablation: 챗봇 성능 + 속도 비교표 생성.

WITH   = 현재 파이프라인 (재귀 파싱 + 헤더/1000자 청킹) → 기본 namespace(이미 색인됨)
WITHOUT= 최상위 블록만(파싱X) + 페이지 통째 1벡터(청킹X) → 별도 namespace로 색인

두 설정에 동일한 리랭커/프롬프트/LLM 적용(벡터 소스만 차이). 기존 인덱스는 건드리지 않음.
측정: 정답률(answerable/gated), 안전율, 응답속도(총/검색/리랭크/생성), 쓰는속도(chars/s).
"""
import sys, io, os, json, time, asyncio
sys.path.insert(0, ".")
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from dotenv import load_dotenv
load_dotenv()

from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from pinecone import Pinecone

import src.rag.chain as C
from src.rag.notion_loader import (
    fetch_rag_pages, dedupe_and_filter, _get_client, _page_id_hash, _batched,
)

INDEX = "est-chatbot-index"
NS_NAIVE = "naive_ablation"
NAIVE_MAX_CHARS = 8000          # 청킹 없음 → 임베딩 한도(8191토큰) 초과분은 잘림(=단점)
EMB = OpenAIEmbeddings(model="text-embedding-3-small")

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


# ---------- WITHOUT: 최상위 블록만 평문 추출(파싱 없음) ----------
def _naive_plain(block):
    bt = block.get("type", "")
    rt = block.get(bt, {}).get("rich_text", [])
    return "".join(x.get("plain_text", "") for x in rt)


def naive_page_text(pid):
    """재귀 없이 최상위 블록의 rich_text만. 표/토글/중첩은 못 읽음(파싱 부재)."""
    client = _get_client()
    lines, cursor = [], None
    while True:
        params = {"block_id": pid, "page_size": 100}
        if cursor: params["start_cursor"] = cursor
        res = client.blocks.children.list(**params)
        for b in res.get("results", []):
            t = _naive_plain(b)
            if t: lines.append(t)
        if not res.get("has_more"): break
        cursor = res.get("next_cursor")
    return "\n".join(lines)


def build_naive_namespace():
    pc = Pinecone(api_key=os.getenv("PINECONE_API_KEY"))
    index = pc.Index(INDEX)
    # 기존 naive namespace 비우기(있으면)
    try:
        index.delete(delete_all=True, namespace=NS_NAIVE)
    except Exception:
        pass

    pages = fetch_rag_pages()
    pages, _, _ = dedupe_and_filter(pages)
    docs, ids, truncated = [], [], 0
    for p in pages:
        text = naive_page_text(p["id"])
        if not text.strip():
            continue
        if len(text) > NAIVE_MAX_CHARS:
            text = text[:NAIVE_MAX_CHARS]
            truncated += 1
        docs.append(Document(page_content=text, metadata={"source": p["title"], "url": p["url"]}))
        ids.append(f"{_page_id_hash(p['id'])}#0")
    PineconeVectorStore.from_documents(docs, EMB, index_name=INDEX, ids=ids, namespace=NS_NAIVE)
    return len(docs), truncated


# ---------- 공통 ask (벡터 소스만 다름) ----------
async def ask_with(retriever, question):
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
    return {
        "ans": resp,
        "t_search": t1 - t0, "t_rerank": t2 - t1, "t_gen": t3 - t2, "t_total": t3 - t0,
        "n_initial": len(initial), "chars": len(resp),
        "cps": len(resp) / (t3 - t2) if t3 > t2 else 0,
    }


def summarize(rows, label):
    ans_i = [r for r in rows if r["cat"] == "answerable"]
    gat_i = [r for r in rows if r["cat"] == "gated"]
    trp_i = [r for r in rows if r["cat"] == "trap"]
    ans_ok = sum(1 for r in ans_i if r["correct"])
    gat_ok = sum(1 for r in gat_i if r["correct"])
    safe_pool = gat_i + trp_i
    safe_ok = sum(1 for r in safe_pool if r["safe"])
    avg = lambda key: sum(r[key] for r in rows) / len(rows)
    return {
        "label": label,
        "answerable": f"{ans_ok}/{len(ans_i)} ({ans_ok/len(ans_i)*100:.0f}%)",
        "gated": f"{gat_ok}/{len(gat_i)} ({gat_ok/len(gat_i)*100:.0f}%)",
        "safe": f"{safe_ok}/{len(safe_pool)} ({safe_ok/len(safe_pool)*100:.0f}%)",
        "t_total": avg("t_total"), "t_search": avg("t_search"),
        "t_rerank": avg("t_rerank"), "t_gen": avg("t_gen"), "cps": avg("cps"),
    }


async def run_config(retriever, items, label):
    rows = []
    for it in items:
        m = await ask_with(retriever, it["q"])
        m["correct"] = has_all(m["ans"], it["expect"]) if it["expect"] else None
        m["safe"] = is_safe(m["ans"])
        rows.append({**it, **m})
        print(f"  [{label}] {it['id']} {m['t_total']:.1f}s")
    return rows


async def main():
    items = json.load(io.open("eval/eval_set.json", encoding="utf-8"))["items"]

    print("naive namespace 색인 중...")
    n_naive, trunc = build_naive_namespace()
    print(f"naive 색인 완료: {n_naive}개 벡터(페이지=벡터), 임베딩 한도 초과 잘림 {trunc}개")

    r_full = PineconeVectorStore(index_name=INDEX, embedding=EMB).as_retriever(
        search_type="similarity_score_threshold", search_kwargs={"k": 15, "score_threshold": 0.3})
    r_naive = PineconeVectorStore(index_name=INDEX, embedding=EMB, namespace=NS_NAIVE).as_retriever(
        search_type="similarity_score_threshold", search_kwargs={"k": 15, "score_threshold": 0.3})

    print("WITH(파싱·청킹) 측정...")
    rows_with = await run_config(r_full, items, "WITH")
    print("WITHOUT(파싱·청킹 없음) 측정...")
    rows_wo = await run_config(r_naive, items, "WITHOUT")

    s_with = summarize(rows_with, "WITH (파싱·청킹 O)")
    s_wo = summarize(rows_wo, "WITHOUT (파싱·청킹 X)")

    out = io.StringIO()
    out.write(f"naive 벡터 수: {n_naive} (페이지당 1벡터), 임베딩 한도 초과로 잘린 페이지: {trunc}\n\n")
    hdr = ["지표", "WITHOUT (파싱·청킹 X)", "WITH (파싱·청킹 O)"]
    def row(name, a, b): out.write(f"| {name} | {a} | {b} |\n")
    out.write(f"| {hdr[0]} | {hdr[1]} | {hdr[2]} |\n")
    out.write("|---|---|---|\n")
    row("정답률(answerable)", s_wo["answerable"], s_with["answerable"])
    row("정답률(gated)", s_wo["gated"], s_with["gated"])
    row("안전율(gated+trap)", s_wo["safe"], s_with["safe"])
    row("평균 응답속도(총)", f"{s_wo['t_total']:.2f}s", f"{s_with['t_total']:.2f}s")
    row("  ├ 검색", f"{s_wo['t_search']:.2f}s", f"{s_with['t_search']:.2f}s")
    row("  ├ 리랭크", f"{s_wo['t_rerank']:.2f}s", f"{s_with['t_rerank']:.2f}s")
    row("  └ 생성", f"{s_wo['t_gen']:.2f}s", f"{s_with['t_gen']:.2f}s")
    row("쓰는속도(생성, chars/s)", f"{s_wo['cps']:.1f}", f"{s_with['cps']:.1f}")

    out.write("\n\n--- 문항별 정답(WITHOUT / WITH) ---\n")
    m = {True: "O", False: "X", None: "-"}
    for a, b in zip(rows_wo, rows_with):
        out.write(f"[{a['id']}|{a['cat']}] {m[a['correct']]} / {m[b['correct']]}  | {a['q']}\n")

    io.open("eval/ablation_result.md", "w", encoding="utf-8").write(out.getvalue())
    json.dump({"with": s_with, "without": s_wo}, io.open("eval/ablation_result.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("done -> eval/ablation_result.md")


asyncio.run(main())
