# scripts/demo.py
import json, time
from app.rag.workflow import run_copilot

CASES = [
    ("HikariPool-1 connection timeout in Spring Boot, how do I fix it?", "developer"),
    ("rmq dead queue stuck", "sre_admin"),
    ("Is Render cloud experiencing an outage right now?", "developer"),
    ("What is the CEO's phone number?", "developer"),
]

for question, role in CASES:
    start = time.perf_counter()
    try:
        out = run_copilot(question, role=role)
    except Exception as e:                       # show failures instead of crashing
        print(f"\n### {question!r} [{role}]\nERROR: {type(e).__name__}: {e}")
        continue
    ms = int((time.perf_counter() - start) * 1000)
    print(f"\n### {question!r} [{role}]  ({ms} ms)")
    print("route      :", out["route"], "| allow_web:", out.get("allow_web"))
    print("source_type:", out["source_type"])
    print("citations  :", out["citations"])
    print("answer     :", out["answer"][:600].replace("\n", " "))
    print("trace      :")
    for step in out["trace"]:
        slim = {k: (v[:80] if isinstance(v, str) else v) for k, v in step.items()
                if k not in ("citations",)}
        print("  ", json.dumps(slim, ensure_ascii=False))