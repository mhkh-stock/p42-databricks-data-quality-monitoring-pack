#!/usr/bin/env python3
"""Build the 3 charts for P42 from the summary JSON / DB.

  outputs/dq_score_trend.png    daily DQ score, SLA lines, worst day
  outputs/rule_pass_rates.png   average pass rate per rule (42 days)
  outputs/daily_volume.png      bronze vs silver rows per day

Run: python3 src/build_charts.py   (after src/analysis.py)
"""
import json
import sys
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
NAVY, RED, AMBER, GREEN, GREY = "#1F4E79", "#C00000", "#ED7D31", \
    "#548235", "#808080"


def main():
    if not (OUT / "dq_summary.json").is_file():
        print("FAIL: missing outputs/dq_summary.json - run "
              "src/analysis.py first", file=sys.stderr)
        raise SystemExit(1)
    s = json.loads((OUT / "dq_summary.json").read_text())
    if not s.get("scorecard"):
        print("FAIL: summary scorecard is empty - re-run src/analysis.py",
              file=sys.stderr)
        raise SystemExit(1)
    card = s["scorecard"]
    days = [date.fromisoformat(r["date"]) for r in card]
    scores = [r["dq_score"] for r in card]

    # 1. DQ score trend with SLA bands.
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.axhspan(95, 101, color=GREEN, alpha=0.08)
    ax.axhspan(90, 95, color=AMBER, alpha=0.12)
    ax.axhline(95, color=GREEN, ls="--", lw=1, label="SLA met (>= 95)")
    ax.axhline(90, color=RED, ls="--", lw=1, label="SLA breached (< 90)")
    ax.plot(days, scores, color=NAVY, lw=2, marker="o", ms=3,
            label="Daily DQ score")
    worst = min(card, key=lambda r: r["dq_score"])
    wd = date.fromisoformat(worst["date"])
    ax.plot([wd], [worst["dq_score"]], "o", color=RED, ms=9)
    ax.annotate(f"worst {worst['date']}\n{worst['dq_score']:.2f}",
                (wd, worst["dq_score"]), xytext=(-70, -38),
                textcoords="offset points", color=RED, fontsize=9,
                arrowprops=dict(arrowstyle="->", color=RED))
    for r in card:
        if r["rules_fail"]:
            ax.plot([date.fromisoformat(r["date"])], [r["dq_score"]],
                    "o", color=RED, ms=5)
    ax.set_ylim(min(88, min(scores) - 2), 101)
    ax.set_ylabel("DQ score (0-100)")
    ax.set_title(f"P42 SAMPLE - daily data-quality score, Swat Valley "
                 f"Traders ({len(card)} days)\nred dots = days with a failed rule",
                 fontsize=11)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    fig.autofmt_xdate(rotation=30)
    ax.legend(fontsize=8, loc="lower left")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "dq_score_trend.png", dpi=150)
    plt.close(fig)

    # 2. Average pass rate per rule.
    rules = s["dq"]["rule_averages"]
    labels = [f"{rid} {v['rule_name']}" for rid, v in rules.items()]
    avgs = [v["avg_pass_rate"] for v in rules.values()]
    colours = [RED if v["fails"] else GREEN for v in rules.values()]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.barh(labels[::-1], avgs[::-1], color=colours[::-1])
    ax.set_xlim(min(90, min(avgs) - 1), 100.4)
    ax.set_xlabel(f"Average pass rate % over {len(card)} days")
    ax.set_title("P42 SAMPLE - average pass rate by DQ rule\n"
                 "red = rule failed at least once in the window",
                 fontsize=11)
    for i, v in enumerate(avgs[::-1]):
        ax.text(v + 0.05, i, f"{v:.2f}%", va="center", fontsize=8)
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "rule_pass_rates.png", dpi=150)
    plt.close(fig)

    # 3. Bronze vs silver volume (quarantine gap = defects removed).
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.bar(days, [r["bronze_rows"] for r in card], color=GREY,
           label="Bronze rows received")
    ax.bar(days, [r["silver_rows"] for r in card], color=NAVY,
           label="Silver rows kept")
    ax.set_ylabel("Rows per day")
    ax.set_title("P42 SAMPLE - bronze received vs silver kept per day\n"
                 "the grey cap is quarantined defects", fontsize=11)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    fig.autofmt_xdate(rotation=30)
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "daily_volume.png", dpi=150)
    plt.close(fig)
    print("wrote dq_score_trend.png, rule_pass_rates.png, "
          "daily_volume.png")


if __name__ == "__main__":
    main()
