"""Backtest report generation: Brier score, Sharpe, drawdown, P&L analysis."""

from __future__ import annotations

from tests.backtest.runner import BacktestResults


def brier_score(results: BacktestResults) -> float:
    """Compute Brier score across all trades with probability predictions."""
    trades_with_probs = [t for t in results.trades if t.pi_true is not None and t.settled]
    if not trades_with_probs:
        return 0.0

    total = 0.0
    for t in trades_with_probs:
        outcome = 1.0 if t.settled_correct else 0.0
        total += (t.pi_true - outcome) ** 2
    return total / len(trades_with_probs)


def strategy_breakdown(results: BacktestResults) -> dict[str, dict[str, float | int]]:
    """P&L and win rate broken down by strategy."""
    breakdown: dict[str, dict[str, float | int]] = {}
    for t in results.trades:
        s = t.strategy
        if s not in breakdown:
            breakdown[s] = {"trades": 0, "wins": 0, "pnl": 0.0}
        breakdown[s]["trades"] += 1
        if t.pnl and t.pnl > 0:
            breakdown[s]["wins"] += 1
        breakdown[s]["pnl"] += t.pnl or 0.0

    for s, data in breakdown.items():
        data["win_rate"] = data["wins"] / data["trades"] if data["trades"] > 0 else 0.0
        data["pnl"] = round(data["pnl"], 2)

    return breakdown


def generate_report(results: BacktestResults) -> str:
    """Generate a human-readable backtest report."""
    lines = [
        "=" * 60,
        "POLYBOT BACKTEST REPORT",
        "=" * 60,
        "",
        f"Total Trades:    {len(results.trades)}",
        f"Wins:            {results.win_count}",
        f"Losses:          {results.loss_count}",
        f"Win Rate:        {results.win_rate:.1%}",
        "",
        f"Total P&L:       ${results.total_pnl:,.2f}",
        f"Total Fees:      ${results.total_fees:,.2f}",
        f"Net P&L:         ${results.total_pnl - results.total_fees:,.2f}",
        "",
        f"Sharpe Ratio:    {results.sharpe_ratio:.2f}",
        f"Max Drawdown:    {results.max_drawdown:.1%}",
        f"Peak Equity:     ${results.peak_equity:,.2f}",
        f"Brier Score:     {brier_score(results):.4f}",
        "",
    ]

    breakdown = strategy_breakdown(results)
    if breakdown:
        lines.append("STRATEGY BREAKDOWN:")
        lines.append("-" * 40)
        for strat, data in sorted(breakdown.items()):
            lines.append(
                f"  {strat:20s}  trades={data['trades']:4d}  "
                f"win={data['win_rate']:.1%}  pnl=${data['pnl']:,.2f}"
            )

    lines.append("")
    lines.append("=" * 60)
    return "\n".join(lines)
