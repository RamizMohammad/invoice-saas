"""
Balance checks that catch misread amounts, which no single field shows:

  running balance   balance[i] = balance[i-1] + credit - debit, row by row
  period            opening + credits - debits = closing
  printed totals    the summary's total debits / credits = the rows' sums

A failing check adds a warning and caps the confidence of the fields
involved at 0.5, so a reviewer looks there first. One rupee of tolerance
covers rounding on the printout.
"""

from __future__ import annotations

from typing import Any

from src.engine.extraction.generic.extractor import PostProcess
from src.engine.extraction.models.outcome import Warning

TOLERANCE = 1.0
CAP = 0.5


def _amount(value: Any) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def check_balances(data: dict[str, Any]) -> PostProcess:
    post = PostProcess()
    rows = data.get("transactions") or []

    broken = 0
    previous = data.get("opening_balance")
    for index, row in enumerate(rows):
        balance = row.get("balance")
        if isinstance(previous, int | float) and isinstance(balance, int | float):
            expected = previous + _amount(row.get("credit")) - _amount(row.get("debit"))
            if abs(expected - balance) > TOLERANCE:
                broken += 1
                for name in ("debit", "credit", "balance"):
                    post.caps[f"transactions.{index}.{name}"] = CAP
        if isinstance(balance, int | float):
            previous = balance
    if broken:
        post.warnings.append(
            Warning("running_balance_mismatch", f"{broken} transaction row(s) do not add up to the printed balance.")
        )

    credits = sum(_amount(r.get("credit")) for r in rows)
    debits = sum(_amount(r.get("debit")) for r in rows)
    opening, closing = data.get("opening_balance"), data.get("closing_balance")
    known = isinstance(opening, int | float) and isinstance(closing, int | float) and rows
    if known and abs(opening + credits - debits - closing) > TOLERANCE:
        post.caps["opening_balance"] = post.caps["closing_balance"] = CAP
        post.warnings.append(
            Warning("closing_balance_mismatch", "Opening balance plus credits minus debits is not the closing balance.")
        )
    for name, total in (("total_credits", credits), ("total_debits", debits)):
        printed = data.get(name)
        if isinstance(printed, int | float) and rows and abs(printed - total) > TOLERANCE:
            post.caps[name] = CAP
            post.warnings.append(
                Warning(f"{name}_mismatch", f"The printed {name.replace('_', ' ')} differ from the rows.")
            )
    return post
