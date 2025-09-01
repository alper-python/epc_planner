
from typing import List, Dict

def format_currency(eur: float, currency: str = "EUR") -> str:
    return f"{eur:,.0f} {currency}"

def pick_cost(row: dict, band: str) -> float:
    if band == "min":
        return float(row["cost_min"] or 0.0)
    if band == "max":
        return float(row["cost_max"] or 0.0)
    return float(row["cost_mid"] or 0.0)
