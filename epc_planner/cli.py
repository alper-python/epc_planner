# epc_planner/cli.py
import argparse
import csv
import os
import re
from typing import Any, Dict, List, Optional, Iterable

from .epc_parser import parse as parse_epc

from pathlib import Path

# --- I/O helpers -------------------------------------------------------------
def _write_csv(path, rows, fieldnames):
    """
    path: çıkış CSV tam yolu (str)
    rows: list[dict]
    fieldnames: list[str]
    """
    path = str(path)
    out_dir = os.path.dirname(path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    # Hiç satır yoksa sadece başlık yazalım
    if rows is None:
        rows = []
    if fieldnames is None or not fieldnames:
        # rows var ve fieldnames verilmediyse dict anahtarlarından üret
        if rows:
            # anahtarları stabil sıralamak için birleştirelim
            keys = []
            seen = set()
            for r in rows:
                for k in r.keys():
                    if k not in seen:
                        seen.add(k); keys.append(k)
            fieldnames = keys
        else:
            fieldnames = []

    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            # eksik anahtarlar varsa boş geçsin
            safe_row = {k: r.get(k, "") for k in fieldnames}
            w.writerow(safe_row)
# --- Fallback adapter (imza uyumsuzluklarına dayanıklı) ----------------------
def _generate_combos_fallback_adapter(
    report,
    measures,
    target_label,
    limit,
    only_hit=False,
    near_miss=0.0,
    must_ids=None,
    exclude_ids=None,
    thresholds=None,
    defaults=None,
    **kwargs,  # price_eur_per_kwh, primary_to_final, area_m2, area_source vs. extra paramlar sessizce yutulsun
):
    """
    _generate_combos_fallback() fonksiyonunun imzası kod tabanında farklı
    versiyonlarda değişmiş olabileceği için önce "en uzun" imza ile dener,
    TypeError olursa daha kısa varyantlara düşer.
    """
    try:
        # En kapsamlı: report, measures, target_label, limit, only_hit, near_miss, must_ids, exclude_ids, defaults, thresholds
        return _generate_combos_fallback(
            report, measures, target_label, limit, only_hit, near_miss,
            must_ids, exclude_ids, defaults, thresholds
        )
    except TypeError:
        try:
            # Alternatif: report, measures, target_label, limit, only_hit, near_miss, thresholds, defaults
            return _generate_combos_fallback(
                report, measures, target_label, limit, only_hit, near_miss,
                thresholds, defaults
            )
        except TypeError:
            try:
                # En sade: report, measures, target_label, limit
                return _generate_combos_fallback(
                    report, measures, target_label, limit
                )
            except Exception as e3:
                print("[error] fallback adapter could not call _generate_combos_fallback:", e3)
                return []
    except Exception as e:
        print("[error] fallback adapter unexpected:", e)
        return []

# --- thresholds helper -------------------------------------------------------
def _get_thresholds(args):
    """data_dir üzerinden thresholds yükler; yoksa './data' dener."""
    data_dir = getattr(args, "data_dir", "./data")
    return _load_thresholds(data_dir)

# --- helper shims: _as_list & _pick_area ------------------------------------

def _as_list(s):
    """'A,B,C' -> ['A','B','C'] şeklinde temiz listeye çevirir."""
    if not s:
        return []
    if isinstance(s, (list, tuple)):
        return [str(x).strip() for x in s if str(x).strip()]
    # noktalı virgül vs. varsa virgüle çevir
    s = str(s).replace(";", ",")
    return [p.strip() for p in s.split(",") if p.strip()]

def _pick_area(rep, override=None):
    """
    Alanı (m²) seçer ve kaynağı döndürür.
    Öncelik: CLI override > rep.meta > rep.area_m2 > fallback(100).
    """
    if override is not None:
        try:
            return float(override), "cli"
        except Exception:
            print("[warn] --area değeri sayıya çevrilemedi, yok sayılıyor.")

    area = None
    source = None

    # rep.meta içini dene
    meta = getattr(rep, "meta", None)
    if isinstance(meta, dict):
        # EPC belgelerinde 'oppervlakte', 'bruikbare vloeroppervlakte' vb. görünebilir
        for key in ("area_m2", "area", "bruikbare vloeroppervlakte", "oppervlakte"):
            val = meta.get(key)
            if val is None:
                continue
            try:
                # '156 m2' gibi yazımları temizle
                txt = str(val).lower().replace("m²", "").replace("m2", "").replace("m^2", "")
                txt = txt.replace(",", ".")
                area = float("".join(ch for ch in txt if ch.isdigit() or ch == "."))
                source = meta.get("area_source") or "pdf_scored"
                break
            except Exception:
                continue
        if area is None and "area_source" in meta and meta["area_source"]:
            source = meta["area_source"]

    # model alanı
    if area is None:
        val = getattr(rep, "area_m2", None)
        if val is not None:
            try:
                area = float(val)
                source = source or "parser"
            except Exception:
                pass

    # fallback
    if area is None:
        area = 100.0
        source = source or "fallback"
        print("[warn] area not found; using default 100 m².")

    return area, source


# ---- combiner içindeki olası fonksiyon adları için esnek import (opsiyonel)
_COMBINER_FN = None
try:
    from .combiner import generate_combos as _COMBINER_FN  # type: ignore
except Exception:
    try:
        from .combiner import generate as _COMBINER_FN  # type: ignore
    except Exception:
        try:
            from .combiner import make_combinations as _COMBINER_FN  # type: ignore
        except Exception:
            _COMBINER_FN = None


def _safe(v, nd=None):
    return v if v is not None else nd


def _load_defaults(data_dir: str) -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
        "space_heating_share": 0.65,
        "dhw_share": 0.15,
        "other_share": 0.20,
        "max_combo_size": 8,
        "currency": "EUR",
    }
    yaml_path = os.path.join(data_dir, "default.yaml")
    if os.path.exists(yaml_path):
        try:
            import yaml  # type: ignore
            with open(yaml_path, "r", encoding="utf-8") as f:
                y = yaml.safe_load(f) or {}
                if isinstance(y, dict):
                    defaults.update(y)
        except Exception:
            pass
    return defaults


def _load_thresholds(data_dir: str) -> Dict[str, float]:
    """
    default.yaml içinde thresholds varsa onu kullan; yoksa yaygın EPC bantlarını ata.
    """
    thresholds = {"A": 100.0, "B": 200.0, "C": 300.0, "D": 400.0, "E": 500.0, "F": 9999.0}
    yaml_path = os.path.join(data_dir, "default.yaml")
    if os.path.exists(yaml_path):
        try:
            import yaml  # type: ignore
            with open(yaml_path, "r", encoding="utf-8") as f:
                y = yaml.safe_load(f) or {}
                if isinstance(y, dict) and isinstance(y.get("thresholds"), dict):
                    for k, v in y["thresholds"].items():
                        try:
                            thresholds[str(k).upper()] = float(v)
                        except Exception:
                            pass
        except Exception:
            pass
    return thresholds


# ---------------- Fallback generator (combiner çalışmazsa) ---------------- #

def _read_measures_csv(path: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        rdr = csv.DictReader(f)
        for row in rdr:
            # normalize & type casts
            for k in ("effect_value", "cap", "cost_min", "cost_mid", "cost_max"):
                if k in row and row[k] not in (None, "", "None"):
                    try:
                        row[k] = float(str(row[k]).replace(",", "."))
                    except Exception:
                        row[k] = None
                else:
                    row[k] = None
            # text trims
            for k in row:
                if isinstance(row[k], str):
                    row[k] = row[k].strip()
            out.append(row)
    return out


def _get_ctx(report) -> Dict[str, Any]:
    return {
        "shell": {
            "roof": getattr(report.shell, "roof", None),
            "walls": getattr(report.shell, "walls", None),
            "windows": getattr(report.shell, "windows", None),
            "floors": getattr(report.shell, "floors", None),
            "airtightness": getattr(report.shell, "airtightness", None),
        },
        "systems": {
            "heating": getattr(report.systems, "heating", None),
            "dhw": getattr(report.systems, "dhw", None),
            "ventilation": getattr(report.systems, "ventilation", None),
        },
        "airtightness": getattr(report.shell, "airtightness", None),
    }


def _parse_list_literal(s: str) -> List[str]:
    # "['a', 'b', 'D(HRV)']" → ["a","b","D(HRV)"]
    items: List[str] = []
    for m in re.finditer(r"'([^']*)'|\"([^\"]*)\"", s):
        items.append((m.group(1) or m.group(2)).strip())
    return items



def _applies(expr: Optional[str], report) -> bool:
    """
    measures_catalog.csv içindeki applies_if ifadesini değerlendirir.
    Desteklenenler:
      - "True" / boş → True
      - shell.x in ['a','b'] / not in [...]
      - systems.x in ['...'] / not in [...]
      - airtightness!=poor / ==, !=
    Tanınmayan bir şey gelirse fail-open: True döner.
    """
    if not expr:
        return True
    e = expr.strip()
    if e.lower() in ("true",):
        return True

    try:
        ctx = _get_ctx(report)

        # --- "<ns>.<field> not in [ ... ]"
        m = re.match(r"^(?P<left>[A-Za-z_]+\.[A-Za-z_]+)\s+not\s+in\s+(\[[^\]]*\])$",
                     e, flags=re.IGNORECASE)
        if m:
            var = m.group("left").lower()
            # sadece köşeli parantez içini al
            list_text = re.search(r"\[[^\]]*\]", e).group(0)
            vals = _parse_list_literal(list_text)
            val = None
            if var.startswith("shell."):
                val = ctx["shell"].get(var.split(".")[1])
            elif var.startswith("systems."):
                val = ctx["systems"].get(var.split(".")[1])
            return val not in vals

        # --- "<ns>.<field> in [ ... ]"
        m = re.match(r"^(?P<left>[A-Za-z_]+\.[A-Za-z_]+)\s+in\s+(\[[^\]]*\])$",
                     e, flags=re.IGNORECASE)
        if m:
            var = m.group("left").lower()
            list_text = re.search(r"\[[^\]]*\]", e).group(0)
            vals = _parse_list_literal(list_text)
            val = None
            if var.startswith("shell."):
                val = ctx["shell"].get(var.split(".")[1])
            elif var.startswith("systems."):
                val = ctx["systems"].get(var.split(".")[1])
            return val in vals

        # --- eşitsizlikler: airtightness!=poor, shell.roof==uninsulated, vb.
        m = re.match(r"^([A-Za-z_.]+)\s*!=\s*'?([A-Za-z0-9_() +\-]+)'?$", e)
        if m:
            left, right = m.group(1).lower(), m.group(2)
            val = None
            if left.startswith("shell."):
                val = ctx["shell"].get(left.split(".")[1])
            elif left.startswith("systems."):
                val = ctx["systems"].get(left.split(".")[1])
            elif left == "airtightness":
                val = ctx.get("airtightness")
            return str(val) != right

        m = re.match(r"^([A-Za-z_.]+)\s*==\s*'?([A-Za-z0-9_() +\-]+)'?$", e)
        if m:
            left, right = m.group(1).lower(), m.group(2)
            val = None
            if left.startswith("shell."):
                val = ctx["shell"].get(left.split(".")[1])
            elif left.startswith("systems."):
                val = ctx["systems"].get(left.split(".")[1])
            elif left == "airtightness":
                val = ctx.get("airtightness")
            return str(val) == right

        # tanınmayan ifade → engellemeyelim
        return True

    except Exception:
        # herhangi bir parsing hatasında engellemek yerine izin ver
        return True



def _eval_combo_E(E0: float, combo: List[Dict[str, Any]], defaults: Dict[str, Any]) -> float:
    sh = float(defaults.get("space_heating_share", 0.65))
    dhw = float(defaults.get("dhw_share", 0.15))
    other = float(defaults.get("other_share", 0.20))

    heat_factor = 1.0
    dhw_factor = 1.0
    absolute_total = 0.0

    for m in combo:
        scope = (m.get("scope") or "").strip().lower()
        kind = (m.get("effect_type") or "").strip().lower()
        val = m.get("effect_value") or 0.0
        try:
            val = float(val)
        except Exception:
            val = 0.0

        if kind == "percent":
            if scope == "heat":
                heat_factor *= (1.0 - val)
            elif scope == "dhw":
                dhw_factor *= (1.0 - val)
        elif kind == "absolute":
            if scope == "total":
                absolute_total += val

    E_heat = E0 * sh * heat_factor
    E_dhw = E0 * dhw * dhw_factor
    E_other = E0 * other
    E = E_heat + E_dhw + E_other - absolute_total
    return max(E, 0.0)


def _combo_costs(combo: List[Dict[str, Any]]) -> Dict[str, float]:
    smin = sum([m.get("cost_min") or 0 for m in combo])
    smid = sum([m.get("cost_mid") or 0 for m in combo])
    smax = sum([m.get("cost_max") or 0 for m in combo])
    return {"cost_min": smin, "cost_mid": smid, "cost_max": smax}


def _has_duplicate_subcat(combo: List[Dict[str, Any]]) -> bool:
    seen = set()
    for m in combo:
        sc = (m.get("subcat") or "").strip().lower()
        if sc in seen:
            return True
        seen.add(sc)
    return False


def _generate_combos_fallback(
    report,
    data_dir: str,
    target: str,
    limit: int,
    must_ids: List[str],
    exclude_ids: List[str],
    defaults: Dict[str, Any],
    thresholds: Dict[str, float],
) -> List[Dict[str, Any]]:
    """
    Basit ama işe yarar kombinasyon üretici (combiner fallback).
    """
    cat_path = os.path.join(data_dir, "measures_catalog.csv")
    measures = _read_measures_csv(cat_path)

    # filtre: exclude
    measures = [m for m in measures if (m.get("id") or "").strip() not in set(exclude_ids)]

    # filtre: applies_if
    measures = [m for m in measures if _applies(m.get("applies_if"), report)]

    # must kontrolü (mevcut mu?)
    id_index = { (m.get("id") or "").strip(): m for m in measures }
    must_measures = []
    for mid in must_ids:
        if mid in id_index:
            must_measures.append(id_index[mid])

    # aday havuz (must hariç diğerleri)
    must_set = set([ (m.get("id") or "").strip() for m in must_measures ])
    pool = [m for m in measures if (m.get("id") or "").strip() not in must_set]

    # kombinasyon kuralları:
    # - aynı subcat'ten en fazla 1
    # - toplam uzunluk <= defaults["max_combo_size"] (ama limit’i aşmayalım)
    max_k = int(defaults.get("max_combo_size", 8))
    E0 = float(getattr(report, "epc_value_kwh_m2", 400.0) or 400.0)
    target_E = float(thresholds.get(str(target).upper(), 9999.0))

    # Brüt brute-force (kademeli artan uzunluk) + erken durdurma
    from itertools import combinations

    results: List[Dict[str, Any]] = []

    # Önce sadece must ile hedefi yakalıyor muyuz?
    base_combo = list(must_measures)
    if base_combo and not _has_duplicate_subcat(base_combo):
        E = _eval_combo_E(E0, base_combo, defaults)
        if E <= target_E:
            costs = _combo_costs(base_combo)
            results.append({
                "E0_kWh_m2": E0,
                "E_kWh_m2": E,
                "delta_kWh_m2": E0 - E,
                **costs,
                "measures": [ (m.get("id") or "").strip() for m in base_combo ],
                "measures_names": [ (m.get("name") or "").strip() for m in base_combo ],
            })

    # Ardından büyüyen kombinasyonlar
    # Not: Havuz büyükse combinatorial olabilir, limit ile kesiyoruz.
    for k in range(1, max_k + 1):
        if len(results) >= limit:
            break
        for subset in combinations(pool, k):
            if len(results) >= limit:
                break
            combo: List[Dict[str, Any]] = base_combo + list(subset)
            if _has_duplicate_subcat(combo):
                continue
            E = _eval_combo_E(E0, combo, defaults)
            if E <= target_E:
                costs = _combo_costs(combo)
                results.append({
                    "E0_kWh_m2": E0,
                    "E_kWh_m2": E,
                    "delta_kWh_m2": E0 - E,
                    **costs,
                    "measures": [ (m.get("id") or "").strip() for m in combo ],
                    "measures_names": [ (m.get("name") or "").strip() for m in combo ],
                })

    # sonuçları maliyete göre sırala ve limitle
    results.sort(key=lambda r: (r.get("cost_mid") or 0))
    return results[:limit]


# ---------------- Yazıcı ---------------- #

def write_csv_rows(
    csv_path: str,
    report,
    combos: List[Dict[str, Any]],
    price_per_kwh: Optional[float],
    primary_to_final: Optional[float],
):
    fieldnames = [
        "combo_id", "num_measures",
        "E0_kWh_m2", "E_kWh_m2", "delta_kWh_m2",
        "epc_kWh_m2", "area_m2", "area_source", "delta_kWh_total",
        "price_eur_per_kwh", "primary_to_final", "saving_eur_per_year", "payback_years",
        "ventilation", "vent_note", "dhw", "dhw_volume_l", "heating", "heating_cov_pct", "cooling",
        "windows", "roof", "walls", "floors", "airtightness",
        "pv_present", "pv_kwp", "solar_thermal_present",
        "cost_min", "cost_mid", "cost_max",
        "measures", "measures_names",
    ]

    area = getattr(report, "area_m2", None) or report.meta.get("area_m2")
    area_src = report.meta.get("area_source")
    epc_val = getattr(report, "epc_value_kwh_m2", None)

    vent = getattr(report.systems, "ventilation", None)
    vent_note = report.meta.get("ventilation_note") or getattr(report.systems, "vent_note", None)
    dhw = getattr(report.systems, "dhw", None)
    dhw_l = report.meta.get("dhw_volume_l") or getattr(report.systems, "dhw_volume_l", None)
    heat = getattr(report.systems, "heating", None)
    heat_cov = report.meta.get("heating_coverage_pct") or getattr(report.systems, "heating_cov_pct", None)
    cool = getattr(report.systems, "cooling", None)
    pv_present = getattr(report.systems, "pv", None)
    pv_kwp = report.meta.get("pv_kwp")
    solar_th = report.meta.get("solar_thermal_present")

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for i, c in enumerate(combos, start=1):
            row: Dict[str, Any] = {}
            row["combo_id"] = i
            row["num_measures"] = len(c.get("measures", []))
            row["E0_kWh_m2"] = _safe(c.get("E0_kWh_m2"))
            row["E_kWh_m2"] = _safe(c.get("E_kWh_m2"))
            row["delta_kWh_m2"] = _safe(c.get("delta_kWh_m2"))
            row["epc_kWh_m2"] = _safe(epc_val)
            row["area_m2"] = _safe(area)
            row["area_source"] = _safe(area_src)

            delta_total = None
            if area and c.get("delta_kWh_m2") is not None and primary_to_final:
                try:
                    delta_total = float(area) * float(c["delta_kWh_m2"]) * float(primary_to_final)
                except Exception:
                    delta_total = None
            row["delta_kWh_total"] = _safe(delta_total)

            row["price_eur_per_kwh"] = _safe(price_per_kwh)
            row["primary_to_final"] = _safe(primary_to_final)

            saving_eur = None
            if delta_total is not None and price_per_kwh:
                try:
                    saving_eur = float(delta_total) * float(price_per_kwh)
                except Exception:
                    saving_eur = None
            row["saving_eur_per_year"] = _safe(round(saving_eur, 0) if saving_eur is not None else None)

            cost_mid = c.get("cost_mid")
            payback = None
            if saving_eur and saving_eur > 0 and cost_mid:
                try:
                    payback = float(cost_mid) / float(saving_eur)
                except Exception:
                    payback = None
            row["payback_years"] = _safe(round(payback, 1) if payback is not None else None)

            row["ventilation"] = _safe(vent)
            row["vent_note"] = _safe(vent_note)
            row["dhw"] = _safe(dhw)
            row["dhw_volume_l"] = _safe(dhw_l)
            row["heating"] = _safe(heat)
            row["heating_cov_pct"] = _safe(heat_cov)
            row["cooling"] = _safe(cool)

            row["windows"] = _safe(report.shell.windows)
            row["roof"] = _safe(report.shell.roof)
            row["walls"] = _safe(report.shell.walls)
            row["floors"] = _safe(report.shell.floors)
            row["airtightness"] = _safe(report.shell.airtightness)

            row["pv_present"] = _safe(pv_present)
            row["pv_kwp"] = _safe(pv_kwp)
            row["solar_thermal_present"] = _safe(solar_th)

            row["cost_min"] = _safe(c.get("cost_min"))
            row["cost_mid"] = _safe(c.get("cost_mid"))
            row["cost_max"] = _safe(c.get("cost_max"))

            row["measures"] = "|".join(c.get("measures", []))
            row["measures_names"] = "|".join(c.get("measures_names", []))

            w.writerow(row)


def _print_sample(combos: List[Dict[str, Any]], how_many: int = 5):
    for c in combos[:how_many]:
        e = c.get("E_kWh_m2")
        d = c.get("delta_kWh_m2")
        cm = c.get("cost_mid")
        ms = c.get("measures", [])
        e_s = f"{e:.1f}" if isinstance(e, (int, float)) else str(e)
        d_s = f"{d:.1f}" if isinstance(d, (int, float)) else str(d)
        print(f"  - {len(ms)} ops | E: {e_s} (Δ {d_s}) | cost_mid €{cm} | {ms}")


def _try_combiner(
    report,
    data_dir: str,
    target: str,
    limit: int,
    must: List[str],
    exclude: List[str],
    sort_band: str,
    area_m2: Optional[float],
    kwh_price: Optional[float],
    primary_to_final: Optional[float],
) -> List[Dict[str, Any]]:
    """
    Var olan combiner'ı çağırmayı dener; başarısız olursa [] döner.
    Burada karmaşık imza sihri yok—sadece birkaç yaygın konumsal deneme.
    """
    if _COMBINER_FN is None:
        return []

    defaults = _load_defaults(data_dir)
    thresholds = _load_thresholds(data_dir)

    attempts = [
        # rep, data_dir, target, limit, thresholds, defaults, must, exclude, sort_band, area_m2, kwh_price, primary_to_final
        (report, data_dir, target, limit, thresholds, defaults, must, exclude, sort_band, area_m2, kwh_price, primary_to_final),
        # rep, data_dir, target, limit, must, exclude, thresholds, defaults
        (report, data_dir, target, limit, must, exclude, thresholds, defaults),
        # rep, data_dir, target, limit, thresholds, defaults
        (report, data_dir, target, limit, thresholds, defaults),
        # rep, data_dir, target, defaults, thresholds
        (report, data_dir, target, defaults, thresholds),
        # rep, data_dir, target, limit
        (report, data_dir, target, limit),
        # rep, data_dir, target
        (report, data_dir, target),
    ]

    last_err = None
    for args in attempts:
        try:
            res = _COMBINER_FN(*args)
            if res is None:
                continue
            combos = res[0] if isinstance(res, tuple) else res
            if combos is None:
                continue
            if isinstance(combos, dict):
                combos = [combos]
            elif not isinstance(combos, list):
                combos = list(combos)
            return combos
        except Exception as e:
            last_err = e
            continue

    if last_err:
        print(f"[error] combiner call failed: {last_err}")
    return []
# ---- Fallback adapter: must/exclude destekler, mevcut _generate_combos_fallback'i kullanır ----
# ---- Fallback adapter: çoklu imza denemesi + must/exclude + finans post-process ----
# ---- Fallback adapter: çoklu imza denemesi + must/exclude + PDF alanlarını doldurma + finans/post-process ----
def _generate_combos_fallback_adapter(
    *,
    report,
    data_dir,
    target,
    limit,
    must=None,
    exclude=None,
    price_eur_per_kwh=None,
    primary_to_final=None,
    thresholds=None,
    defaults=None,
):
    """
    _generate_combos_fallback(...) fonksiyonunu hangi imzayı destekliyorsa
    o imzayla dener. Sonra must/exclude filtrelerini uygular, PDF'ten gelen
    alanlarla satırları zenginleştirir; finans (tasarruf/payback) ve çıktı
    normalizasyonu (measures → pipe string, num_measures) yapar.
    """
    combos = None
    tries = []

    # 1) En kapsamlı positional imza (bazı repo sürümlerinde böyle)
    tries.append(lambda: _generate_combos_fallback(
        report, data_dir, target, limit,
        must or [], exclude or [], (defaults or {}), (thresholds or {})
    ))

    # 2) Aynısının keyword versiyonu (bazı sürümler keyword'lü)
    tries.append(lambda: _generate_combos_fallback(
        report=report, data_dir=data_dir, target=target, limit=limit,
        must_ids=(must or []), exclude_ids=(exclude or []),
        defaults=(defaults or {}), thresholds=(thresholds or {})
    ))

    # 3) thresholds'lu keyword (must/exclude'ü desteklemeyen eski sürümler)
    tries.append(lambda: _generate_combos_fallback(
        report=report, data_dir=data_dir, target=target, limit=limit,
        thresholds=(thresholds or {})
    ))

    # 4) thresholds’suz keyword
    tries.append(lambda: _generate_combos_fallback(
        report=report, data_dir=data_dir, target=target, limit=limit
    ))

    # 5) Minimal positional
    tries.append(lambda: _generate_combos_fallback(
        report, data_dir, target, limit
    ))

    # Denemeleri sırayla çalıştır
    last_err = None
    for attempt in tries:
        try:
            combos = attempt()
            break
        except TypeError as e:
            last_err = e
            combos = None
            continue
        except Exception as e:
            print(f"[error] fallback call failed: {e}")
            combos = None
            break

    if combos is None:
        if last_err:
            print(f"[error] fallback call failed: {last_err}")
        combos = []

    # --- MUST / EXCLUDE filtreleri (gerekirse client-side uygula) ---
    def _ids(row):
        m = row.get("measures")
        if isinstance(m, str):
            return [x.strip() for x in m.split("|") if x.strip()]
        if isinstance(m, (list, tuple)):
            return [str(x).strip() for x in m if str(x).strip()]
        return []

    if must:
        must_set = set(must)
        combos = [r for r in combos if must_set.issubset(set(_ids(r)))]

    if exclude:
        ex_set = set(exclude)
        combos = [r for r in combos if set(_ids(r)).isdisjoint(ex_set)]

    # --- PDF’ten ortak alanları doldur ---
    common = {
        "epc_kWh_m2": getattr(report, "epc_value_kwh_m2", None),
        "area_m2": getattr(report, "area_m2", None),
        "area_source": getattr(report, "meta", {}).get("area_source") if hasattr(report, "meta") else None,
        "ventilation": getattr(getattr(report, "systems", None), "ventilation", None),
        "vent_note": getattr(report, "meta", {}).get("ventilation_note") if hasattr(report, "meta") else None,
        "dhw": getattr(getattr(report, "systems", None), "dhw", None),
        "dhw_volume_l": getattr(getattr(report, "systems", None), "dhw_volume_l", None),
        "heating": getattr(getattr(report, "systems", None), "heating", None),
        "heating_cov_pct": getattr(getattr(report, "systems", None), "heating_cov_pct", None),
        "cooling": getattr(getattr(report, "systems", None), "cooling", None),
        "windows": getattr(getattr(report, "shell", None), "windows", None),
        "roof": getattr(getattr(report, "shell", None), "roof", None),
        "walls": getattr(getattr(report, "shell", None), "walls", None),
        "floors": getattr(getattr(report, "shell", None), "floors", None),
        "airtightness": getattr(getattr(report, "shell", None), "airtightness", None),
        "pv_present": (bool(getattr(getattr(report, "systems", None), "pv", None))
                       if getattr(getattr(report, "systems", None), "pv", None) is not None else None),
        "solar_thermal_present": getattr(report, "meta", {}).get("solar_thermal_present") if hasattr(report, "meta") else None,
    }
    for r in combos:
        for k, v in common.items():
            if v is None:
                continue
            if r.get(k) in (None, "", "unknown"):
                r[k] = v

    # --- Normalizasyon: measures/measures_names → pipe, num_measures üret ---
    def _as_id_list(v):
        if isinstance(v, str):
            return [x.strip() for x in v.split("|") if x.strip()]
        if isinstance(v, (list, tuple)):
            return [str(x).strip() for x in v if str(x).strip()]
        return []

    for r in combos:
        ids_list = _as_id_list(r.get("measures"))
        r["num_measures"] = len(ids_list)
        r["measures"] = "|".join(ids_list)

        names_list = _as_id_list(r.get("measures_names"))
        r["measures_names"] = "|".join(names_list) if names_list else (r.get("measures_names") or "")

        # E0 kWh/m² eksikse rapordan doldur
        try:
            if r.get("E0_kWh_m2") is None and getattr(report, "epc_value_kwh_m2", None) is not None:
                r["E0_kWh_m2"] = float(report.epc_value_kwh_m2)
        except Exception:
            pass

        # delta kWh/m² güvenceye al
        try:
            r["delta_kWh_m2"] = float(r["E0_kWh_m2"]) - float(r["E_kWh_m2"])
        except Exception:
            pass

    # --- Finans / geri ödeme hesabı ---
    price = price_eur_per_kwh if price_eur_per_kwh is not None else None
    pf = primary_to_final if primary_to_final is not None else 1.0
    area = getattr(report, "area_m2", None)

    if price and area and area > 0:
        for r in combos:
            try:
                E0 = float(r.get("E0_kWh_m2"))
                E = float(r.get("E_kWh_m2"))
                delta_m2 = E0 - E
                r["delta_kWh_m2"] = delta_m2

                delta_total = delta_m2 * float(area)
                r["delta_kWh_total"] = delta_total

                r["price_eur_per_kwh"] = float(price)
                r["primary_to_final"] = float(pf)

                saving = delta_total * float(price) * float(pf)
                r["saving_eur_per_year"] = round(saving, 2)

                cm = r.get("cost_mid")
                if cm is not None:
                    cmf = float(cm)
                    r["payback_years"] = round(cmf / saving, 2) if saving > 0 else ""
            except Exception:
                # tekil satır bozuksa atla
                pass

    return combos
# --- helpers (shim) ----------------------------------------------------------

def _safe_get(obj, path, default=None):
    """Dot-path ile güvenli alan okuma: dict / nesne karışık yapılarda çalışır."""
    cur = obj
    for part in path.split("."):
        if cur is None:
            return default
        if isinstance(cur, dict):
            cur = cur.get(part, default)
        else:
            cur = getattr(cur, part, default)
    return cur if cur is not None else default

def _debug_line(rep):
    """PDF/ OCR’dan parse edilen kritik özet bilgiyi tek satırda göster."""
    vent = _safe_get(rep, "systems.ventilation", "unknown")
    vent_note = getattr(getattr(rep, "meta", {}), "get", lambda *_: None)("vent_note") \
                if isinstance(getattr(rep, "meta", None), dict) else None

    dhw = _safe_get(rep, "systems.dhw", "unknown")
    dhw_vol = getattr(rep, "meta", {}).get("dhw_volume_l") if isinstance(getattr(rep, "meta", None), dict) else None

    heat = _safe_get(rep, "systems.heating", "unknown")
    heat_cov = getattr(rep, "meta", {}).get("heating_cov_pct") if isinstance(getattr(rep, "meta", None), dict) else None

    roof  = _safe_get(rep, "shell.roof", "unknown")
    walls = _safe_get(rep, "shell.walls", "unknown")
    floors = _safe_get(rep, "shell.floors", "unknown")
    windows = _safe_get(rep, "shell.windows", "unknown")

    parts = [
        f"vent: {vent}",
        f"vent_note: {vent_note}" if vent_note is not None else "vent_note: None",
        f"dhw: {dhw} {dhw_vol}" if dhw_vol is not None else f"dhw: {dhw} None",
        f"heat: {heat} {heat_cov}" if heat_cov is not None else f"heat: {heat} ",
        f"roof/wall/floor: {roof} {walls} {floors}",
        f"windows: {windows}",
    ]
    print("[debug] " + " | ".join(parts))



def main():
    import argparse, csv, os, sys, inspect

    # --------- güvenli importlar
    try:
        from .epc_parser import parse as parse_epc
    except Exception as e:
        print(f"[error] cannot import epc_parser.parse: {e}")
        sys.exit(1)
    try:
        from . import combiner  # type: ignore
    except Exception:
        combiner = None  # type: ignore

    # --------- argümanlar
    parser = argparse.ArgumentParser(description="EPC Planner CLI")
    parser.add_argument("--pdf", required=True, help="EPC PDF path")
    parser.add_argument("--data-dir", default="./data", help="Data directory")
    parser.add_argument("--target", required=True, choices=list("ABCDEFG"))
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--ocr", default="auto", choices=["never", "auto", "always"])
    parser.add_argument("--must", default="", help="Comma-separated measure IDs that must be included")
    parser.add_argument("--exclude", default="", help="Comma-separated measure IDs to exclude")
    parser.add_argument("--kwh-price", type=float, default=0.30)
    parser.add_argument("--primary-to-final", type=float, default=1.0)
    parser.add_argument("--near-miss", type=float, default=0.0, help="tolerance like 0.10 for 10%% above target")
    parser.add_argument("--only-hit", action="store_true", help="keep only rows meeting target±tolerance")
    parser.add_argument("--area", type=float, default=None, help="override area in m² (optional)")
    parser.add_argument("--out", default=None, help="custom output CSV path (optional)")
    args = parser.parse_args()

    # --------- yardımcılar
    def _csv_to_list(s: str):
        return [x.strip() for x in (s or "").split(",") if x.strip()]

    def _write_csv(path, rows, fieldnames):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in fieldnames})

    def _print_preview(rows, n=5):
        for r in rows[:min(n, len(rows))]:
            nm = r.get("num_measures", "")
            Ek = r.get("E_kWh_m2", "")
            dE = r.get("delta_kWh_m2", "")
            cm = r.get("cost_mid", "")
            ms = r.get("measures", "")
            print(f"  - {nm} ops | E: {Ek} (Δ {dE}) | cost_mid €{cm} | [{ms}]")

    def _safe_get(obj, dotted, default=None):
        try:
            cur = obj
            for part in dotted.split("."):
                cur = getattr(cur, part) if not isinstance(cur, dict) else cur.get(part)
            return cur
        except Exception:
            return default

    # Esnek imza çağırıcı: fonksiyonun parametre adlarını okuyup sadece uyumlu olanları geçirir
    def _flex_call(fn, context_dict):
        sig = inspect.signature(fn)
        kwargs = {}
        missing = []
        for name, par in sig.parameters.items():
            if name in context_dict:
                kwargs[name] = context_dict[name]
            else:
                if par.default is inspect._empty and par.kind in (par.POSITIONAL_OR_KEYWORD, par.KEYWORD_ONLY):
                    missing.append(name)
        if missing:
            # bazı yaygın eşadları tamamla (report/rep, target/target_label vs.)
            aliases = {
                "rep": "report",
                "report": "rep",
                "target": "target_label",
                "target_label": "target",
                "catalog": "measures",
                "measures": "catalog",
            }
            filled = False
            for need in list(missing):
                alias = aliases.get(need)
                if alias and alias in context_dict:
                    kwargs[need] = context_dict[alias]
                    missing.remove(need)
                    filled = True
            if missing and not filled:
                # kalanlar için yapacak bir şey yok; fonksiyona yine de verelim, TypeError dönerse üst katman yakalar
                pass
        return fn(**kwargs)

    # --------- eşikler / varsayılanlar / katalog (varsa proje fonksiyonlarını kullan, yoksa güvenli fallback)
    def _load_thresholds_safe(dd):
        try:
            return _load_thresholds(dd)  # type: ignore
        except Exception:
            return {"A": 100.0, "B": 200.0, "C": 300.0, "D": 400.0, "E": 500.0, "F": 600.0, "G": 700.0}

    def _load_defaults_safe(dd):
        try:
            return _load_defaults(dd)  # type: ignore
        except Exception:
            return {
                "space_heating_share": 0.65,
                "dhw_share": 0.15,
                "other_share": 0.20,
                "max_combo_size": 12,
                "currency": "EUR",
            }

    def _load_measures_safe(dd):
        try:
            return _load_measures(dd)  # type: ignore
        except Exception:
            out = []
            try:
                import csv as _csv, os as _os
                p = _os.path.join(dd, "measures_catalog.csv")
                with open(p, "r", encoding="utf-8") as f:
                    r = _csv.DictReader(f)
                    for row in r:
                        out.append(row)
            except Exception:
                pass
            return out

    thresholds = _load_thresholds_safe(args.data_dir)
    defaults = _load_defaults_safe(args.data_dir)
    measures = _load_measures_safe(args.data_dir)

    # --------- EPC parse
    rep = parse_epc(args.pdf, ocr_mode=args.ocr)
    if not rep:
        print("[error] EPC parsing failed.")
        sys.exit(2)

    # Tek bir debug satırı
    try:
        _debug_line(rep)  # type: ignore
    except Exception:
        sh = getattr(rep, "shell", None)
        sy = getattr(rep, "systems", None)
        meta = getattr(rep, "meta", {}) or {}
        print("[debug] vent: {} | vent_note: {} | dhw: {} {} | heat: {} {} | roof/wall/floor: {} {} {} | windows: {}".format(
            getattr(sy, "ventilation", "unknown"),
            meta.get("vent_note"),
            getattr(sy, "dhw", "unknown"),
            meta.get("dhw_volume_l"),
            getattr(sy, "heating", ""),
            meta.get("heating_cov_pct"),
            getattr(sh, "roof", "unknown"),
            getattr(sh, "walls", "unknown"),
            getattr(sh, "floors", "unknown"),
            getattr(sh, "windows", "unknown"),
        ))

    # --------- E0 ve alan
    E0 = getattr(rep, "epc_value_kwh_m2", None)
    if not E0 and isinstance(getattr(rep, "meta", None), dict):
        E0 = rep.meta.get("epc_kWh_m2")
    if not E0:
        print("[warn] EPC value not found; using default 400 kWh/(m²·y).")
        E0 = 400.0
    E0 = float(E0)

    try:
        area_m2, area_source = _pick_area(rep, args.area)  # type: ignore
    except Exception:
        meta = getattr(rep, "meta", {}) or {}
        area_m2 = (args.area if args.area is not None else meta.get("area_m2") or 100.0)
        area_source = ("cli_arg" if args.area is not None else (meta.get("area_source") or "unknown"))
    try:
        area_m2 = float(area_m2)
    except Exception:
        area_m2 = 100.0

    # --------- must/exclude
    try:
        must_ids = _as_list(getattr(args, "must", None))  # type: ignore
    except Exception:
        must_ids = _csv_to_list(args.must)
    try:
        exclude_ids = _as_list(getattr(args, "exclude", None))  # type: ignore
    except Exception:
        exclude_ids = _csv_to_list(args.exclude)

    # --------- Combiner denemeleri
    combos = []
    if combiner:
        last_err = None
        attempts = [
            # kwargs (modern)
            lambda: combiner.generate(
                report=rep, measures=measures, target_label=args.target,
                thresholds=thresholds, defaults=defaults, limit=args.limit,
                only_hit=args.only_hit, near_miss=args.near_miss,
                must_ids=must_ids, exclude_ids=exclude_ids
            ),
            # positional (tam)
            lambda: combiner.generate(rep, measures, args.target, thresholds, defaults,
                                      args.limit, args.only_hit, args.near_miss, must_ids, exclude_ids),
            # positional (orta)
            lambda: combiner.generate(rep, measures, args.target, thresholds,
                                      args.limit, args.only_hit, args.near_miss),
            # positional (kısa)
            lambda: combiner.generate(rep, measures, args.target, thresholds, defaults, args.limit),
            # çok eski
            lambda: combiner.generate(rep, args.data_dir, args.target, args.limit),
        ]
        for call in attempts:
            try:
                res = call()
                if res:
                    combos = res
                    break
            except Exception as e:
                last_err = e
        if last_err and not combos:
            print("[warn] combiner unavailable or failed:", last_err)

    # --------- Fallback (imza esnek)
    if not combos:
        context = {
            # ana bağlam
            "report": rep, "rep": rep,
            "measures": measures, "catalog": measures,
            "target_label": args.target, "target": args.target,
            "thresholds": thresholds, "defaults": defaults,
            "limit": args.limit, "only_hit": args.only_hit, "near_miss": args.near_miss,
            "must_ids": must_ids, "exclude_ids": exclude_ids,

            # EKLENTİLER — fallback’lerin istediği ekstra girdiler
            "data_dir": args.data_dir,                    # <<< ÖNEMLİ: Hatanın sebebi buydu
            "price_eur_per_kwh": args.kwh_price,
            "kwh_price": args.kwh_price,                  # bazı sürümler bu ismi bekleyebilir
            "primary_to_final": args.primary_to_final,
            "area_m2": area_m2,
            "area_source": area_source,
        }

        used = None
        last_err = None

        fb_adapter = globals().get("_generate_combos_fallback_adapter")
        fb_plain   = globals().get("_generate_combos_fallback")

        # önce adapter
        if callable(fb_adapter):
            try:
                combos = _flex_call(fb_adapter, context)
                used = "fallback_adapter"
            except Exception as e:
                last_err = e

        # sonra düz fallback
        if not combos and callable(fb_plain):
            try:
                combos = _flex_call(fb_plain, context)
                used = "fallback"
            except Exception as e:
                last_err = e

        if last_err and not combos:
            print("[error] fallback call failed:", last_err)

        if combos:
            print(f"[ok] Generated {len(combos)} combos via {used or 'fallback'}")
        else:
            print("[ok] Generated 0 combos via fallback")


    # --------- enrich & hesaplar
    fieldnames = [
        "combo_id","num_measures",
        "E0_kWh_m2","E_kWh_m2","delta_kWh_m2",
        "epc_kWh_m2","area_m2","area_source","delta_kWh_total",
        "price_eur_per_kwh","primary_to_final","saving_eur_per_year","payback_years",
        "ventilation","vent_note","dhw","dhw_volume_l","heating","heating_cov_pct","cooling",
        "windows","roof","walls","floors","airtightness",
        "pv_present","pv_kwp","solar_thermal_present",
        "cost_min","cost_mid","cost_max",
        "measures","measures_names",
        "hit","miss_by_kwh",
    ]

    for r in combos:
        r.setdefault("epc_kWh_m2", E0)
        r.setdefault("E0_kWh_m2", E0)
        r.setdefault("area_m2", area_m2)
        r.setdefault("area_source", area_source)

        r.setdefault("ventilation", _safe_get(rep, "systems.ventilation"))
        r.setdefault("vent_note", (getattr(rep, "meta", {}) or {}).get("vent_note"))
        r.setdefault("dhw", _safe_get(rep, "systems.dhw"))
        r.setdefault("dhw_volume_l", (getattr(rep, "meta", {}) or {}).get("dhw_volume_l"))
        r.setdefault("heating", _safe_get(rep, "systems.heating"))
        r.setdefault("heating_cov_pct", (getattr(rep, "meta", {}) or {}).get("heating_cov_pct"))
        r.setdefault("cooling", _safe_get(rep, "systems.cooling"))
        r.setdefault("windows", _safe_get(rep, "shell.windows"))
        r.setdefault("roof", _safe_get(rep, "shell.roof"))
        r.setdefault("walls", _safe_get(rep, "shell.walls"))
        r.setdefault("floors", _safe_get(rep, "shell.floors"))
        r.setdefault("airtightness", _safe_get(rep, "shell.airtightness"))

        r.setdefault("price_eur_per_kwh", args.kwh_price)
        r.setdefault("primary_to_final", args.primary_to_final)

        if isinstance(r.get("measures"), list):
            r["measures"] = "|".join(r["measures"])
        if isinstance(r.get("measures_names"), list):
            r["measures_names"] = "|".join(r["measures_names"])

        if "num_measures" not in r:
            if isinstance(r.get("measures"), str):
                r["num_measures"] = len([m for m in r["measures"].split("|") if m])
            else:
                r["num_measures"] = ""

        if "E_kWh_m2" in r and ("hit" not in r):
            tgt_allow = float(thresholds[args.target]) * (1.0 + max(0.0, float(args.near_miss)))
            try:
                Ek = float(r["E_kWh_m2"])
            except Exception:
                Ek = 1e9
            r["hit"] = Ek <= tgt_allow
            r["miss_by_kwh"] = max(0.0, Ek - float(thresholds[args.target]))

        if ("delta_kWh_m2" in r) and ("delta_kWh_total" not in r):
            try:
                r["delta_kWh_total"] = float(r["delta_kWh_m2"]) * float(area_m2)
            except Exception:
                pass
        if ("delta_kWh_total" in r) and ("saving_eur_per_year" not in r):
            try:
                r["saving_eur_per_year"] = float(r["delta_kWh_total"]) * float(r["price_eur_per_kwh"]) * float(r["primary_to_final"])
            except Exception:
                pass
        if ("saving_eur_per_year" in r) and ("cost_mid" in r) and ("payback_years" not in r):
            try:
                sy = float(r["saving_eur_per_year"])
                r["payback_years"] = (float(r["cost_mid"]) / sy) if sy > 0 else ""
            except Exception:
                r["payback_years"] = ""

    # sadece hedefi vuranlar
    if args.only_hit and combos:
        tgt_allow = float(thresholds[args.target]) * (1.0 + max(0.0, float(args.near_miss)))
        def _to_float_ok(x):
            try: return float(x)
            except Exception: return None
        combos = [r for r in combos if (_to_float_ok(r.get("E_kWh_m2")) is not None and float(r["E_kWh_m2"]) <= tgt_allow)]

    # id ver
    for i, r in enumerate(combos, start=1):
        r["combo_id"] = i

    # --------- CSV yaz ve önizleme
    out_csv = args.out or os.path.abspath(os.path.join(os.getcwd(), f"combos_{args.target}.csv"))
    _write_csv(out_csv, combos, fieldnames)

    print(f"[ok] Generated {len(combos)} combos → {out_csv}")
    _print_preview(combos, n=5)



if __name__ == "__main__":
    main()
