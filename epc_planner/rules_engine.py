
from typing import Dict, List, Tuple
from .model import EpcReport
from .utils import load_yaml_like

def load_thresholds(path: str) -> Dict[str, float]:
    data = load_yaml_like(path)
    return {k: float(v) for k, v in data.items()}

def load_defaults(path: str) -> Dict[str, float]:
    d = load_yaml_like(path)
    s = float(d.get("space_heating_share", 0.65))
    dhw = float(d.get("dhw_share", 0.15))
    o = float(d.get("other_share", 0.20))
    tot = s+dhw+o
    if tot <= 0: 
        s, dhw, o = 0.65, 0.15, 0.20
        tot = 1.0
    s, dhw, o = s/tot, dhw/tot, o/tot
    d["space_heating_share"] = s
    d["dhw_share"] = dhw
    d["other_share"] = o
    return d

def epc_components(E0: float, defaults: Dict[str, float]) -> Dict[str, float]:
    s = defaults["space_heating_share"]
    d = defaults["dhw_share"]
    o = defaults["other_share"]
    return {"heat": E0*s, "dhw": E0*d, "other": E0*o}

def combine_effects(E0: float, measures: List[dict], defaults: Dict[str, float]) -> float:
    comps = epc_components(E0, defaults)
    for m in measures:
        scope = m["scope"]
        et = m["effect_type"]
        val = float(m["effect_value"])
        if et == "percent":
            if scope in ("heat","dhw"):
                comps[scope] *= (1.0 - val)
            elif scope == "total":
                for k in comps.keys():
                    comps[k] *= (1.0 - val)
        elif et == "absolute":
            total = comps["heat"] + comps["dhw"] + comps["other"]
            total = max(total - val, 0.0)
            shares = epc_components(1.0, defaults)
            ssum = shares["heat"] + shares["dhw"] + shares["other"]
            for k in comps.keys():
                comps[k] = total * (shares[k]/ssum)
    return comps["heat"] + comps["dhw"] + comps["other"]

def meets_target(E: float, target_label: str, thresholds: Dict[str,float]) -> bool:
    thr = thresholds.get(target_label.upper())
    if thr is None:
        return False
    return E <= float(thr)
