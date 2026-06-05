# =====================================================================
# qa_runner.py
# 모델 × 시스템 프롬프트 × 질문 케이스의 모든 조합을 비동기로 실행하고
# 결과를 CSV / JSON 파일로 저장합니다.
#
# 실행 방법:
#   python qa_runner.py
#   python qa_runner.py --concurrency 3   # 동시 요청 수 조절 (기본 3)
# =====================================================================

import asyncio
import argparse
import csv
import json
import os
import time
from datetime import datetime
from itertools import product

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from src.rag.retriever import get_retriever, rerank_documents, format_docs
from src.store.chat_store import get_recent_context
import src.rag.retriever as retriever_module

from test_config import MODELS, SYSTEM_PROMPTS, TEST_CASES, OUTPUT_DIR

load_dotenv()


# ── 단일 조합 실행 ────────────────────────────────────────────────────

async def run_single(
    model: str,
    prompt_cfg: dict,
    case: dict,
    retriever,
    semaphore: asyncio.Semaphore,
) -> dict:
    """
    (모델, 시스템 프롬프트, 질문) 한 조합을 실행하고 결과 dict를 반환합니다.
    retriever를 공유해 반복 초기화 비용을 줄입니다.
    """
    async with semaphore:
        question   = case["question"]
        user_id    = case["user_id"]
        start_time = time.perf_counter()

        result = {
            "timestamp":     datetime.now().isoformat(timespec="seconds"),
            "model":         model,
            "prompt_label":  prompt_cfg["label"],
            "case_label":    case["label"],
            "question":      question,
            "response":      "",
            "latency_sec":   0.0,
            "status":        "ok",
            "error":         "",
        }

        try:
            # 히스토리 조회
            history_list = await asyncio.to_thread(get_recent_context, user_id)
            history = (
                "\n".join([f"{h['role']}: {h['content']}" for h in history_list])
                or "없음"
            )

            # RAG: 검색 → 리랭크 → 포맷
            initial_docs = await asyncio.to_thread(retriever.invoke, question)
            final_docs   = await asyncio.to_thread(rerank_documents, question, initial_docs)
            context      = format_docs(final_docs)

            # LLM 호출
            llm    = ChatOpenAI(model=model, temperature=0)
            prompt = ChatPromptTemplate.from_template(prompt_cfg["template"])
            chain  = prompt | llm | StrOutputParser()

            response = await chain.ainvoke({
                "history":  history,
                "context":  context,
                "question": question,
            })

            result["response"]    = response
            result["latency_sec"] = round(time.perf_counter() - start_time, 2)

        except Exception as e:
            result["status"]      = "error"
            result["error"]       = str(e)
            result["latency_sec"] = round(time.perf_counter() - start_time, 2)
            print(f"  ❌ 오류 [{model} | {prompt_cfg['label']} | {case['label']}]: {e}")

        return result


# ── 전체 실행 ─────────────────────────────────────────────────────────

async def run_all(concurrency: int) -> list[dict]:
    """모든 (모델 × 프롬프트 × 케이스) 조합을 병렬로 실행합니다."""

    # lifespan 없이 직접 실행되는 스크립트이므로 CrossEncoder를 직접 초기화
    if retriever_module._reranker_model is None:
        print("🔄 CrossEncoder 로드 중...")
        from sentence_transformers import CrossEncoder
        retriever_module._reranker_model = CrossEncoder("BAAI/bge-reranker-v2-m3")
        print("✅ CrossEncoder 로드 완료\n")

    retriever = get_retriever()
    if retriever is None:
        raise RuntimeError("Retriever 초기화 실패. 벡터DB 연결을 확인하세요.")

    semaphore    = asyncio.Semaphore(concurrency)
    combinations = list(product(MODELS, SYSTEM_PROMPTS, TEST_CASES))
    total        = len(combinations)

    print(f"\n🚀 QA 테스트 시작: {total}개 조합 (동시 요청 수: {concurrency})")
    print(f"   모델 {len(MODELS)}개 × 프롬프트 {len(SYSTEM_PROMPTS)}개 × 케이스 {len(TEST_CASES)}개\n")

    tasks = [
        run_single(model, prompt_cfg, case, retriever, semaphore)
        for model, prompt_cfg, case in combinations
    ]

    results = []
    for i, coro in enumerate(asyncio.as_completed(tasks), 1):
        res = await coro
        results.append(res)
        status_icon = "✅" if res["status"] == "ok" else "❌"
        print(
            f"  {status_icon} [{i}/{total}] "
            f"{res['model']} | {res['prompt_label']} | {res['case_label']} "
            f"({res['latency_sec']}s)"
        )

    return results


# ── 결과 저장 ─────────────────────────────────────────────────────────

def save_results(results: list[dict]) -> tuple[str, str]:
    """결과를 CSV와 JSON으로 저장하고 두 경로를 반환합니다."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    timestamp  = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_path  = os.path.join(OUTPUT_DIR, f"qa_result_{timestamp}")

    # JSON 저장
    json_path = f"{base_path}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    # CSV 저장 (response 줄바꿈 처리)
    csv_path = f"{base_path}.csv"
    fields   = ["timestamp", "model", "prompt_label", "case_label",
                 "question", "response", "latency_sec", "status", "error"]
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in results:
            row_copy = row.copy()
            row_copy["response"] = row_copy["response"].replace("\n", " | ")
            writer.writerow(row_copy)

    return json_path, csv_path


# ── 요약 출력 ─────────────────────────────────────────────────────────

def print_summary(results: list[dict]) -> None:
    """모델 × 프롬프트 조합별 평균 응답 시간과 성공률을 출력합니다."""
    from collections import defaultdict

    stats: dict[str, dict] = defaultdict(lambda: {"total": 0, "ok": 0, "latency": []})

    for r in results:
        key = f"{r['model']} | {r['prompt_label']}"
        stats[key]["total"] += 1
        if r["status"] == "ok":
            stats[key]["ok"] += 1
            stats[key]["latency"].append(r["latency_sec"])

    print("\n── 조합별 요약 ──────────────────────────────────────────────")
    print(f"{'조합':<40} {'성공률':>8} {'평균응답(s)':>12}")
    print("─" * 64)
    for key, s in sorted(stats.items()):
        success_rate = f"{s['ok']}/{s['total']}"
        avg_latency  = (
            f"{sum(s['latency']) / len(s['latency']):.2f}"
            if s["latency"] else "—"
        )
        print(f"{key:<40} {success_rate:>8} {avg_latency:>12}")
    print("─" * 64)


# ── 진입점 ────────────────────────────────────────────────────────────

async def main(concurrency: int) -> None:
    results = await run_all(concurrency)

    json_path, csv_path = save_results(results)
    print_summary(results)

    print(f"\n💾 결과 저장 완료")
    print(f"   JSON → {json_path}")
    print(f"   CSV  → {csv_path}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RAG QA 테스트 러너")
    parser.add_argument(
        "--concurrency", type=int, default=3,
        help="동시 API 요청 수 (기본값: 3, Rate limit 초과 시 줄이세요)"
    )
    args = parser.parse_args()
    asyncio.run(main(args.concurrency))
