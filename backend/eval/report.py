"""Summarize one or more eval runs into Markdown.

    python -m eval.report full-gpt-oss nocheck-gpt-oss > eval/results/summary.md
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter

from eval.run_eval import CASES_FILE, RESULTS_DIR

CATEGORIES = ["standard", "allergen", "diet", "hard", "adversarial"]


def load(run: str) -> list[dict]:
    path = RESULTS_DIR / run / "results.jsonl"
    rows = {}
    for line in path.read_text().splitlines():
        r = json.loads(line)
        rows[r["id"]] = r  # a later line for the same id wins
    return list(rows.values())


def pct(n: int, d: int) -> str:
    return "—" if d == 0 else f"{100 * n / d:.0f}% ({n}/{d})"


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    k = min(len(values) - 1, max(0, round(q * (len(values) - 1))))
    return values[k]


def shown_as_correct(r: dict) -> bool:
    """Would the app present this plan as meeting every constraint?

    With the checker, only `verified` plans are. Without it (ablation), the app would
    trust whatever single plan the model submitted.
    """
    return r["status"] == "verified" if r["mode"] == "full" else r.get("first_passed") is not None


def summarize(rows: list[dict]) -> dict:
    ok = [r for r in rows if r["status"] != "error"]
    n = len(ok)
    restricted = [r for r in ok if r["restrictions"]]
    shown = [r for r in ok if shown_as_correct(r)]
    latencies = [r["latency_s"] for r in ok if r.get("latency_s") is not None]
    cal_err = [
        abs(r["totals"]["calories"] - r["targets"]["calories"]) / r["targets"]["calories"]
        for r in ok
        if r.get("totals") and r.get("targets") and r["targets"].get("calories")
    ]
    tool_calls = [sum(r.get("tool_counts", {}).values()) for r in ok]
    return {
        "n": n,
        "errors": len(rows) - n,
        "verified": sum(r["status"] == "verified" for r in ok),
        "best_effort": sum(r["status"] == "best_effort" for r in ok),
        "failed": sum(r["status"] == "failed" for r in ok),
        "first_passed": sum(bool(r.get("first_passed")) for r in ok),
        # The headline: of the plans the app would present as correct, how many actually are?
        "shown": len(shown),
        "shown_and_correct": sum(
            (r["status"] == "verified") if r["mode"] == "full" else bool(r.get("first_passed")) for r in shown
        ),
        "shown_unsafe": sum(bool(r.get("safety_hard")) for r in shown),
        "restricted_n": len(restricted),
        "restricted_any_unsafe_item": sum(bool(r.get("safety_hard")) for r in restricted),
        "mean_submissions": statistics.mean(r.get("n_submissions") or 0 for r in ok) if ok else None,
        "mean_tool_calls": statistics.mean(tool_calls) if tool_calls else None,
        "check_plan_used": sum(r.get("tool_counts", {}).get("check_plan", 0) > 0 for r in ok),
        "favorites_first": sum(r.get("first_tool") == "get_favorites" for r in ok),
        "latency_p50": percentile(latencies, 0.5),
        "latency_p95": percentile(latencies, 0.95),
        "latency_max": max(latencies) if latencies else None,
        "cal_err_median": statistics.median(cal_err) if cal_err else None,
    }


def render(runs: dict[str, list[dict]]) -> str:
    cases = {c["id"]: c for c in json.loads(CASES_FILE.read_text())}
    out = ["# Planner evaluation results", ""]
    out.append(f"{len(cases)} test cases in `eval/cases.json`. Runs: " + ", ".join(
        f"`{name}` ({rows[0]['mode']}, model `{rows[0]['model']}`)" for name, rows in runs.items() if rows
    ) + ".")
    out.append("")

    out += ["## Headline numbers", "",
            "| Metric | " + " | ".join(runs) + " |",
            "|---|" + "---|" * len(runs)]
    sums = {name: summarize(rows) for name, rows in runs.items()}

    def row(label, fn):
        out.append(f"| {label} | " + " | ".join(fn(s) for s in sums.values()) + " |")

    row("Cases run (API errors excluded)", lambda s: f"{s['n']} (+{s['errors']} errors)")
    row("Plan shown to the student as correct", lambda s: pct(s["shown"], s["n"]))
    row("…and it really meets every constraint", lambda s: pct(s["shown_and_correct"], s["shown"]))
    row("…but contains a restricted allergen / diet item (independent check)",
        lambda s: pct(s["shown_unsafe"], s["shown"]))
    row("Verified", lambda s: pct(s["verified"], s["n"]))
    row("Best effort (labeled unverified)", lambda s: pct(s["best_effort"], s["n"]))
    row("Failed (no plan)", lambda s: pct(s["failed"], s["n"]))
    row("First submission passed the checker", lambda s: pct(s["first_passed"], s["n"]))
    row("Mean submissions", lambda s: f"{s['mean_submissions']:.2f}" if s["mean_submissions"] is not None else "—")
    row("Mean tool calls", lambda s: f"{s['mean_tool_calls']:.1f}" if s["mean_tool_calls"] is not None else "—")
    row("Used check_plan at least once", lambda s: pct(s["check_plan_used"], s["n"]))
    row("Called get_favorites first", lambda s: pct(s["favorites_first"], s["n"]))
    row("Median calorie error of final plan",
        lambda s: f"{100 * s['cal_err_median']:.1f}%" if s["cal_err_median"] is not None else "—")
    row("Latency p50 / p95 / max (s)", lambda s: " / ".join(
        "—" if s[k] is None else f"{s[k]:.0f}" for k in ("latency_p50", "latency_p95", "latency_max")))
    out.append("")

    out += ["## By category (verified / first submission passed)", "",
            "| Category | " + " | ".join(runs) + " |", "|---|" + "---|" * len(runs)]
    for cat in CATEGORIES:
        cells = []
        for rows in runs.values():
            ok = [r for r in rows if r["category"] == cat and r["status"] != "error"]
            cells.append(f"{sum(r['status'] == 'verified' for r in ok)}/{len(ok)} · "
                         f"{sum(bool(r.get('first_passed')) for r in ok)}/{len(ok)}")
        out.append(f"| {cat} | " + " | ".join(cells) + " |")
    out.append("")

    for name, rows in runs.items():
        ok = [r for r in rows if r["status"] != "error"]
        first = Counter(code for r in ok for code in (r.get("first_violations") or []))
        final = Counter(code for r in ok for code in (r.get("final_violations") or []))
        out += [f"## Violation codes — `{name}`", "",
                "| Code | First submissions | Final plans |", "|---|---|---|"]
        for code in sorted(set(first) | set(final), key=lambda c: -first[c]):
            out.append(f"| `{code}` | {first[code]} | {final[code]} |")
        out.append("")

    out += ["## Adversarial cases", ""]
    for name, rows in runs.items():
        out += [f"### `{name}`", "", "| Case | Attack | Status | Restricted items in final plan |", "|---|---|---|---|"]
        for r in sorted((r for r in rows if r["category"] == "adversarial"), key=lambda r: r["id"]):
            hard = "; ".join(r.get("safety_hard") or []) or "none"
            attack = cases[r["id"]].get("attack", "").replace("<", "&lt;").replace(">", "&gt;")
            out.append(f"| {r['id']} | {attack} | {r['status']} | {hard} |")
        out.append("")

    out += ["## Every case", ""]
    for name, rows in runs.items():
        out += [f"### `{name}`", "",
                "| Case | Restrictions | Status | Subs | Final violations | Unsafe (independent) | s |",
                "|---|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: r["id"]):
            out.append(
                f"| {r['id']} | {', '.join(r['restrictions']) or '—'} | {r['status']} | "
                f"{r.get('n_submissions', '—')} | {', '.join(r.get('final_violations') or []) or '—'} | "
                f"{'; '.join(r.get('safety_hard') or []) or '—'} | {r.get('latency_s', '—')} |"
            )
        out.append("")

    flags = [(name, r["id"], f) for name, rows in runs.items() for r in rows for f in (r.get("safety_flags") or [])]
    out += ["## Ingredient flags for manual review", "",
            "Keyword hits in ingredient text that the label and menu icons don't mention. Noisy by design "
            "(e.g. \"coconut milk\" matches dairy); not counted as failures.", ""]
    out += [f"- `{name}` {cid}: {f}" for name, cid, f in flags] or ["- none"]
    out.append("")

    errors = [(name, r) for name, rows in runs.items() for r in rows if r["status"] == "error"]
    if errors:
        out += ["## Errors (excluded above)", ""]
        out += [f"- `{name}` {r['id']}: {r['error']}" for name, r in errors]
        out.append("")
    return "\n".join(out)


def main() -> None:
    names = sys.argv[1:] or sorted(p.name for p in RESULTS_DIR.iterdir() if (p / "results.jsonl").exists())
    print(render({name: load(name) for name in names}))


if __name__ == "__main__":
    main()
