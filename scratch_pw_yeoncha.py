# -*- coding: utf-8 -*-
"""Playwright UI 재현: 웹 채팅에서 '연차는 어떻게 신청하나요?' 답변을 확인."""
import json
from playwright.sync_api import sync_playwright

PORT = "58390"
URL = f"http://localhost:{PORT}/static/chat.html"
QUERY = "연차는 어떻게 신청하나요?"
report = {"query": QUERY}

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1100, "height": 900})
    page.goto(URL, wait_until="networkidle")
    report["gate_hidden(익명통과)"] = page.locator("#gate").evaluate(
        "el => el.classList.contains('hide')")

    page.fill("#q", QUERY)
    page.click("#go")

    # 스트리밍 완료 대기: 답변 본문이 안정될 때까지(출처 or 확인되지 않습니다)
    try:
        page.wait_for_function(
            "() => { const b = document.querySelector('.msg.assistant .body');"
            " return b && (b.innerText.includes('출처') "
            " || b.innerText.includes('확인되지 않습니다')"
            " || b.innerText.includes('\\uD83D\\uDCCE')); }",
            timeout=120000,
        )
    except Exception:
        report["경고"] = "완료 신호가 시간 내 안 나타남"
    page.wait_for_timeout(1500)

    body_text = page.locator(".msg.assistant .body").inner_text()
    report["답변_본문"] = body_text
    report["폴백_여부"] = "확인되지 않습니다" in body_text
    report["렌더링된_링크_개수"] = page.locator(".msg.assistant .body a").count()
    page.screenshot(path="scratch_pw_yeoncha_shot.png", full_page=True)
    browser.close()

open("scratch_pw_yeoncha_out.txt", "w", encoding="utf-8").write(
    json.dumps(report, ensure_ascii=False, indent=2))
print("done, 폴백=", report["폴백_여부"])
