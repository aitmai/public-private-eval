"""Server-side chart generation (matplotlib, Agg backend) -> PNG bytes for
embedding as <img> tags. No JS charting library."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def _fig_to_png_bytes(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()


def regression_chart(
    comps: list[dict],
    private_growth: float | None = None,
    private_margin: float | None = None,
    private_implied_multiple: float | None = None,
) -> bytes:
    """EV/Revenue vs. growth scatter across the comp set, with the private
    company's implied point overlaid (if available)."""
    fig, ax = plt.subplots(figsize=(6, 4.5))

    xs = [c["revenue_growth"] * 100 for c in comps if c.get("revenue_growth") is not None and c.get("ev_revenue") is not None]
    ys = [c["ev_revenue"] for c in comps if c.get("revenue_growth") is not None and c.get("ev_revenue") is not None]
    labels = [c["ticker"] for c in comps if c.get("revenue_growth") is not None and c.get("ev_revenue") is not None]

    ax.scatter(xs, ys, color="#4C78A8", s=60, zorder=3, label="public comps")
    for x, y, label in zip(xs, ys, labels):
        ax.annotate(label, (x, y), textcoords="offset points", xytext=(5, 5), fontsize=8)

    if private_growth is not None and private_implied_multiple is not None:
        ax.scatter(
            [private_growth * 100],
            [private_implied_multiple],
            color="#E45756",
            s=110,
            marker="*",
            zorder=4,
            label="private company (implied)",
        )

    ax.set_xlabel("YoY revenue growth (%)")
    ax.set_ylabel("EV / Revenue")
    ax.set_title("Growth-adjusted multiple")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    return _fig_to_png_bytes(fig)


def trajectory_chart(growth_result: dict, target_ticker: str) -> bytes:
    """Projected revenue path (baseline vs. AI-accelerated) against the
    target comp's current revenue as a horizontal milestone line."""
    fig, ax = plt.subplots(figsize=(6, 4.5))

    baseline = growth_result["baseline"]
    accelerated = growth_result["accelerated"]
    target_revenue = baseline["target_revenue"]

    # The projection runs a fixed number of years for programmatic use, but
    # plotting all of it squashes the interesting early years -- a gentle
    # decay slope compounds to absurd figures decades out. Only plot a
    # window a bit past whichever scenario reaches the target first.
    parity_years = [y for y in (baseline["years_to_parity"], accelerated["years_to_parity"]) if y is not None]
    horizon = (max(parity_years) + 2) if parity_years else len(baseline["path"]) - 1

    baseline_path = [p for p in baseline["path"] if p[0] <= horizon]
    accelerated_path = [p for p in accelerated["path"] if p[0] <= horizon]

    bx = [p[0] for p in baseline_path]
    by = [p[1] / 1e6 for p in baseline_path]
    ax_x = [p[0] for p in accelerated_path]
    ay = [p[1] / 1e6 for p in accelerated_path]

    ax.plot(bx, by, color="#4C78A8", marker="o", markersize=3, label="baseline")
    ax.plot(ax_x, ay, color="#F58518", marker="o", markersize=3, label=f"AI-accelerated (+{growth_result['ai_accel']:.0%})")
    ax.axhline(target_revenue / 1e6, color="#54A24B", linestyle="--", label=f"{target_ticker} current revenue")

    if baseline["years_to_parity"] is not None:
        ax.axvline(baseline["years_to_parity"], color="#4C78A8", linestyle=":", alpha=0.6)
    if accelerated["years_to_parity"] is not None:
        ax.axvline(accelerated["years_to_parity"], color="#F58518", linestyle=":", alpha=0.6)

    ax.set_xlabel("Years from today")
    ax.set_ylabel("Revenue ($M)")
    ax.set_title(f"Projected path to {target_ticker}'s scale")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    return _fig_to_png_bytes(fig)
