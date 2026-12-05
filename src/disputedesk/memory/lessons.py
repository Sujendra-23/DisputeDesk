"""Turn recorded dispute outcomes into lessons: historical win rates per evidence pattern.

A lesson row is {"features": {...}, "n": fought cases, "won": cases won}, aggregated
in SQL from case_outcomes (only challenged cases with a portal verdict count). The
rows are JSON-safe so they live in the LangGraph checkpoint state; `Lessons`
answers the decider's synchronous `historical_win_rate` lookup from them.
"""

from disputedesk.schemas import HistoricalWinRate

Pattern = dict[str, str | bool | None]


class Lessons:
    """Implements decider.LessonLookup over recalled lesson rows."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows

    def historical_win_rate(self, reason_code: str, pattern: Pattern) -> HistoricalWinRate:
        """Exact match on every pattern feature, e.g. 13.1 / ≥250 / delivery / no signature."""
        matching = [
            row
            for row in self.rows
            if row["features"].get("reason_code") == reason_code and row["features"] == pattern
        ]
        return HistoricalWinRate(
            n=sum(row["n"] for row in matching), won=sum(row["won"] for row in matching)
        )


def describe(row: dict) -> str:
    """One readable line for the planner prompt and the memory page."""
    features = ", ".join(f"{key}={value}" for key, value in sorted(row["features"].items()))
    return f"{features}: challenged {row['n']}, won {row['won']}"
