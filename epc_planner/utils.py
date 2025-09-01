
import os, json, csv, re
from typing import Dict, Any, List, Optional

def load_yaml_like(path: str) -> dict:
    """Very small YAML subset loader: key: value pairs per line, or use PyYAML if present."""
    data = {}
    try:
        import yaml  # type: ignore
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        pass
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"): 
                continue
            if ":" in s:
                k, v = s.split(":", 1)
                k = k.strip()
                v = v.strip()
                if re.fullmatch(r"[-+]?\d+(\.\d+)?", v):
                    v = float(v) if "." in v else int(v)
                data[k] = v
    return data

def load_measures_csv(path: str) -> List[dict]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        rdr = csv.DictReader(f)
        for r in rdr:
            r["effect_value"] = float(r["effect_value"]) if r["effect_value"] else 0.0
            r["cap"] = float(r["cap"]) if r["cap"] else None
            for k in ["cost_min","cost_mid","cost_max"]:
                r[k] = float(r[k]) if r[k] else None
            rows.append(r)
    return rows
