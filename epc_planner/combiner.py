import itertools
from typing import List, Dict, Tuple, Optional
from .rules_engine import combine_effects, meets_target
from .model import EpcReport

def safe_eval(expr: str, context: dict) -> bool:
    if expr is None or expr.strip() == "" or expr.strip().lower() == "true":
        return True
    try:
        return bool(eval(expr, {"__builtins__": {}}, context))
    except Exception:
        return False

def measure_applicable(measure: dict, rep: EpcReport) -> bool:
    ctx = {
        "shell": rep.shell,
        "systems": rep.systems,
        "True": True, "False": False, "None": None
    }
    expr = measure.get("applies_if")
    return safe_eval(expr, ctx)

def group_by_subcat(measures: List[dict]):
    groups = {}
    for m in measures:
        groups.setdefault(m["subcat"], []).append(m)
    return groups

def generate(measures: List[dict], rep: EpcReport, target_label: str, thresholds: Dict[str,float],
             defaults: Dict[str,float], max_combo_size: int = 5, limit: int = 200,
             must_ids: Optional[List[str]] = None, exclude_ids: Optional[List[str]] = None,
             sort_band: str = "mid", prefer_few: bool = True) -> List[dict]:
    applicable = [m for m in measures if measure_applicable(m, rep)]
    if exclude_ids:
        ex = set(exclude_ids)
        applicable = [m for m in applicable if m["id"] not in ex]
    if must_ids:
        app_ids = {m["id"] for m in applicable}
        if not set(must_ids).issubset(app_ids):
            return []

    results = []
    for r in range(1, max_combo_size+1):
        for combo in itertools.combinations(applicable, r):
            sub_set = set(m["subcat"] for m in combo)
            if len(sub_set) < len(combo):
                continue
            E0 = rep.epc_or_default()
            E = combine_effects(E0, list(combo), defaults)
            if meets_target(E, target_label, thresholds):
                cost_min = sum(m["cost_min"] or 0 for m in combo)
                cost_mid = sum(m["cost_mid"] or 0 for m in combo)
                cost_max = sum(m["cost_max"] or 0 for m in combo)
                sort_cost = cost_mid if sort_band == "mid" else (cost_min if sort_band == "min" else cost_max)
                results.append({
                    "combo": combo,
                    "E0": E0, "E": E,
                    "delta": E0 - E,
                    "num_measures": len(combo),
                    "cost_min": cost_min, "cost_mid": cost_mid, "cost_max": cost_max,
                    "sort_cost": sort_cost
                })
                if len(results) >= limit:
                    if prefer_few:
                        results.sort(key=lambda x: (x["num_measures"], x.get("sort_cost", x["cost_mid"]), x["E"]))
                    else:
                        results.sort(key=lambda x: (x.get("sort_cost", x["cost_mid"]), x["E"], x["num_measures"]))
                    return results
    if prefer_few:
        results.sort(key=lambda x: (x["num_measures"], x.get("sort_cost", x["cost_mid"]), x["E"]))
    else:
        results.sort(key=lambda x: (x.get("sort_cost", x["cost_mid"]), x["E"], x["num_measures"]))
    return results[:limit]
