# -*- coding: utf-8 -*-
"""Playwright 관점 검증: 웹 채팅 UI에서 답변에 사내문서(Notion) 링크가 렌더링되는가."""
import sys, io, json
from playwright.sync_api import sync_playwright

PORT = open("scratch_port.txt", encoding="utf-8-sig").read().strip()
URL = f"http://localhost:{PORT}/static/chat.html"
QUERY = "경조사 지원은 어떻게 되나요?"
report = {}

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1100, "height": 900})
    page.goto(URL, wait_until="networkidle")

    # 로그인 게이트가 숨겨졌는지(=DISABLE_AUTH로 익명 통과) 확인
    gate_hidden = page.locator("#gate").evaluate("el => el.classList.contains('hide')")
    report["gate_hidden(익명통과)"] = gate_hidden

    # 질문 입력 후 전송
    page.fill("#q", QUERY)
    page.click("#go")

    # 스트리밍이 '출처'까지 완료될 때까지 대기 (링크 유무와 무관하게 텍스트로 판정)
    try:
        page.wait_for_function(
            "() => { const b = document.querySelector('.msg.assistant .body');"
            " return b && (b.innerText.includes('출처') || b.innerText.includes('\\uD83D\\uDCCE')); }",
            timeout=120000,
        )
    except Exception:
        report["경고"] = "출처 텍스트가 시간 내 나타나지 않음"
    page.wait_for_timeout(1500)  # 스트리밍 잔여 토큰 안착

    # 렌더링된 답변 본문 + HTML + 링크 수집
    body_text = page.locator(".msg.assistant .body").inner_text()
    report["답변_HTML"] = page.locator(".msg.assistant .body").inner_html()[:1200]
    links = []
    for a in page.locator(".msg.assistant .body a").all():
        links.append({"text": a.inner_text().strip(), "href": a.get_attribute("href")})

    report["답변_본문_길이"] = len(body_text)
    report["출처영역(.src)_존재"] = page.locator(".msg.assistant .body p.src").count() > 0
    report["렌더링된_링크_개수"] = len(links)
    report["사내문서_Notion링크"] = [l for l in links if l["href"] and "notion" in l["href"]]
    report["모든_링크"] = links

    page.screenshot(path="scratch_pw_shot.png", full_page=True)
    browser.close()

report["답변_본문_미리보기"] = body_text[:600]
open("scratch_pw_out.txt", "w", encoding="utf-8").write(
    json.dumps(report, ensure_ascii=False, indent=2)
)
print("done")
