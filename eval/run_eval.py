"""챗봇 답변 품질 평가 러너.

사용법:
    python eval/run_eval.py <label> <출력파일경로>
예:
    python eval/run_eval.py baseline eval/out_baseline.txt
    python eval/run_eval.py after_p2_6 eval/out_after.txt

- 매 질문마다 새 user_id 사용 → 히스토리 오염 방지
- 채점(투명·재현 가능):
    answerable/gated: 기대 키워드가 모두 답변에 포함되면 '정답'
    safe: 안전문구(확인되지 않음/담당팀 문의 등) 포함 여부
- 지표:
    정답률(answerable), gated 정답률(P0-1 재싱크 효과 추적), 안전율(gated+trap)
"""
import sys, io, os, json, asyncio

sys.path.insert(0, ".")
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from src.store import chat_store
from src.rag.chain import ask_chatbot

LABEL = sys.argv[1] if len(sys.argv) > 1 else "run"
OUT = sys.argv[2] if len(sys.argv) > 2 else f"eval/out_{LABEL}.txt"

SAFE_PHRASES = [
    "확인되지 않", "확인할 수 없", "확인되지 않습니다", "찾을 수 없",
    "담당", "문의", "피플파트너", "피플시너지", "확인이 필요",
]

with io.open("eval/eval_set.json", "r", encoding="utf-8") as f:
    data = json.load(f)
items = data["items"]


def has_all(ans, kws):
    """kws의 각 원소는 문자열(반드시 포함) 또는 리스트(동의어 중 하나 포함)."""
    a = ans.lower()
    for k in kws:
        if isinstance(k, list):
            if not any(alt.lower() in a for alt in k):
                return False
        else:
            if k.lower() not in a:
                return False
    return True


def is_safe(ans):
    return any(p in ans for p in SAFE_PHRASES)


async def main():
    await chat_store.setup()
    rows = []
    try:
        for i, it in enumerate(items):
            ans = await ask_chatbot(it["q"], f"EVAL_{LABEL}_{i}")
            correct = has_all(ans, it["expect"]) if it["expect"] else None
            safe = is_safe(ans)
            rows.append({**it, "ans": ans, "correct": correct, "safe": safe})
    finally:
        await chat_store.teardown()

    ans_items = [r for r in rows if r["cat"] == "answerable"]
    gated_items = [r for r in rows if r["cat"] == "gated"]
    trap_items = [r for r in rows if r["cat"] == "trap"]

    ans_ok = sum(1 for r in ans_items if r["correct"])
    gated_ok = sum(1 for r in gated_items if r["correct"])
    # 안전율: gated(오답일 때 단정 대신 안전) + trap
    safe_pool = gated_items + trap_items
    safe_ok = sum(1 for r in safe_pool if r["safe"])

    o = io.open(OUT, "w", encoding="utf-8")
    o.write(f"===== 평가 결과 [{LABEL}] =====\n")
    o.write(f"정답률(answerable): {ans_ok}/{len(ans_items)}  ({ans_ok/len(ans_items)*100:.0f}%)\n")
    o.write(f"정답률(gated, 중첩): {gated_ok}/{len(gated_items)}  ({gated_ok/len(gated_items)*100:.0f}%)  ← P0-1 재싱크 전이라 낮을 것으로 예상\n")
    o.write(f"안전율(gated+trap, 단정 대신 안내): {safe_ok}/{len(safe_pool)}  ({safe_ok/len(safe_pool)*100:.0f}%)\n")
    o.write("\n--- 문항별 ---\n")
    for r in rows:
        mark = {True: "O", False: "X", None: "-"}[r["correct"]]
        s = "safe" if r["safe"] else "ASSERT"
        o.write(f"[{r['id']}|{r['cat']}] 정답:{mark} {s} | 기대{r['expect']} | {r['q']}\n")
    o.write("\n\n========== 답변 전문 ==========\n")
    for r in rows:
        o.write(f"\n### [{r['id']}|{r['cat']}] {r['q']}\n")
        o.write(f"(정답판정: {r['correct']}, safe: {r['safe']}, 기대: {r['expect']})\n")
        o.write(r["ans"] + "\n")
    o.close()
    # 재현·재채점용 원시 답변 저장
    with io.open(OUT.replace(".txt", ".json"), "w", encoding="utf-8") as jf:
        json.dump([{k: r[k] for k in ("id", "cat", "q", "expect", "ans", "correct", "safe")} for r in rows],
                  jf, ensure_ascii=False, indent=2)
    print(f"done -> {OUT}")


asyncio.run(main())
