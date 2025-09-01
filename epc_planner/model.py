
from dataclasses import dataclass, field
from typing import Optional, Dict

@dataclass
class BuildingShell:
    roof: str = "unknown"      # "insulated"/"unknown"/"uninsulated"
    walls: str = "unknown"
    windows: str = "unknown"   # "single"/"double_old"/"double_hr++"/"triple"/"unknown"
    floors: str = "unknown"
    airtightness: str = "unknown"  # "unknown"/"poor"/"ok"/"good"/"measured"

@dataclass
class Systems:
    heating: str = "unknown"       # "stove_gas"/"condensing_boiler"/"hp_air_water"/...
    dhw: str = "unknown"           # "electric_boiler"/"gas_boiler"/"hp_cylinder"/"solar_thermal"
    ventilation: str = "unknown"   # "E3"/"C"/"C+"/"D"/"unknown"
    cooling: str = "unknown"       # "none"/"ac_split"/...
    pv: bool = False

@dataclass
class EpcReport:
    epc_value_kwh_m2: Optional[float] = None
    annual_primary_kwh: Optional[float] = None
    area_m2: Optional[float] = None
    shell: BuildingShell = field(default_factory=BuildingShell)
    systems: Systems = field(default_factory=Systems)
    meta: Dict = field(default_factory=dict)

    def epc_or_default(self, default: float = 400.0) -> float:
        return float(self.epc_value_kwh_m2 if self.epc_value_kwh_m2 is not None else default)
