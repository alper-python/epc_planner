import csv, os
from typing import List, Dict

def export_csv(path: str, combos: List[dict]):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow([
                    "combo_id","num_measures",
                    "E0_kWh_m2","E_kWh_m2","delta_kWh_m2",
                    "epc_kWh_m2","area_m2","area_source",
                    "delta_kWh_total","price_eur_per_kwh","primary_to_final","saving_eur_per_year","payback_years",
                    "ventilation","vent_note","dhw","dhw_volume_l","heating","heating_cov_pct","cooling",
                    "windows","roof","walls","floors","airtightness","pv_present","pv_kwp","solar_thermal_present",
                    "cost_min","cost_mid","cost_max","measures","measures_names"
                    ])
        for i, row in enumerate(combos, start=1):
            measures = [m["id"] for m in row["combo"]]
            names = [m["name"] for m in row["combo"]]
            wr.writerow([
                    i, row.get("num_measures",""),
                    f"{row['E0']:.1f}", f"{row['E']:.1f}", f"{row['delta']:.1f}",
                    f"{row.get('epc_kWh_m2','')}", f"{row.get('area_m2','')}", f"{row.get('area_source','')}",
                    f"{row.get('delta_kWh_total','')}", f"{row.get('price_eur_per_kwh','')}", f"{row.get('primary_to_final','')}",
                    f"{row.get('saving_eur_per_year','')}", f"{row.get('payback_years','')}",
                    f"{row.get('ventilation','')}", f"{row.get('vent_note','')}", f"{row.get('dhw','')}", f"{row.get('dhw_volume_l','')}",
                    f"{row.get('heating','')}", f"{row.get('heating_cov_pct','')}", f"{row.get('cooling','')}",
                    f"{row.get('windows','')}", f"{row.get('roof','')}", f"{row.get('walls','')}", f"{row.get('floors','')}", f"{row.get('airtightness','')}",
                    f"{row.get('pv_present','')}", f"{row.get('pv_kwp','')}", f"{row.get('solar_thermal_present','')}",
                    f"{row['cost_min']:.0f}", f"{row['cost_mid']:.0f}", f"{row['cost_max']:.0f}",
                    "|".join(measures), "|".join(names)
                    ])

