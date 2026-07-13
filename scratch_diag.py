import requests, io, time
p = open("scratch_port.txt", encoding="utf-8-sig").read().strip()
for _ in range(30):
    try:
        if requests.get(f"http://localhost:{p}/api/me", timeout=3).ok: break
    except Exception: time.sleep(1)

out = io.StringIO()
cases = [
    ("인사(KO)", "안녕하세요"),
    ("인사(EN)", "hi"),
    ("감사(JA)", "ありがとう"),
    ("혼합→정상파이프라인", "안녕하세요 회의실은 어떻게 예약하나요?"),
]
for label, q in cases:
    t0 = time.time()
    r = requests.get(f"http://localhost:{p}/api/test",
                     params={"query": q, "user_id": f"st_{label}"}, timeout=90)
    dt = time.time() - t0
    reply = r.json()["reply"]
    out.write(f"### [{label}] '{q}'  ({dt:.2f}s)\n{reply}\n\n")
open("scratch_diag_out.txt", "w", encoding="utf-8").write(out.getvalue())
print("done")
