"""pytest setup: a summary table for the LLM evals in test_llm_intents.py."""


def pytest_terminal_summary(terminalreporter):
    try:
        from test_llm_intents import MODEL, RESULTS
    except Exception:
        return
    if not RESULTS:
        return
    w = terminalreporter
    w.section(f"LLM evals ({MODEL} on the Hailo)")
    for group in ("classify", "pipeline"):
        rows = [r for r in RESULTS if r["group"] == group]
        if not rows:
            continue
        passed = sum(r["ok"] for r in rows)
        llm = [r["seconds"] for r in rows if r["seconds"] > 0]
        timing = f", LLM {sum(llm) / len(llm):.1f}s on average" if llm else ""
        w.write_line(f"{group}: {passed}/{len(rows)} correct ({100 * passed / len(rows):.0f}%){timing}")
        for r in rows:
            mark = "ok  " if r["ok"] else "FAIL"
            secs = f"{r['seconds']:4.1f}s" if r["seconds"] > 0 else "rules"
            w.write_line(f"  {mark} {secs:>5}  {r['got']:<9} (want {r['expected']:<14}) {r['phrase']}")
        w.write_line("")
