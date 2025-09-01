# epc_planner/epc_parser.py
import re
from typing import Tuple, Optional
from .model import EpcReport, BuildingShell, Systems

# ------------------ PDF metin çıkarma ------------------ #

def _try_import_pypdf2():
    try:
        from PyPDF2 import PdfReader  # type: ignore
        return PdfReader
    except Exception:
        return None

def _ocr_pdf(path: str) -> str:
    """Basit OCR: pytesseract + pdf2image. Dil: nld+eng varsa onu kullan, yoksa eng."""
    text_parts = []
    try:
        import pytesseract  # type: ignore
        from pdf2image import convert_from_path  # type: ignore
        try:
            langs = pytesseract.get_languages(config="")
        except Exception:
            langs = []
        lang = "nld+eng" if any(l in langs for l in ("nld", "nl")) else "eng"
        pages = convert_from_path(path, dpi=300)
        for pil in pages:
            try:
                txt = pytesseract.image_to_string(pil, lang=lang) or ""
                if txt.strip():
                    text_parts.append(txt)
            except Exception:
                continue
    except Exception:
        return ""
    return "\n".join(text_parts)

def extract_text_from_pdf(path: str, ocr_mode: str = "auto") -> str:
    """
    ocr_mode: 'never' | 'auto' | 'always'
    """
    text = ""
    PdfReader = _try_import_pypdf2()
    if PdfReader is not None:
        try:
            reader = PdfReader(path)
            for page in reader.pages:
                try:
                    t = page.extract_text() or ""
                    if t:
                        text += t + "\n"
                except Exception:
                    continue
        except Exception:
            pass

    need_ocr = (ocr_mode == "always") or (ocr_mode == "auto" and (not text or len(text) < 50))
    if need_ocr:
        ocr_text = _ocr_pdf(path)
        if ocr_text and len(ocr_text) > len(text):
            text = ocr_text

    return text or ""

# ------------------ Tekil alan parser'ları ------------------ #

def parse_epc_value(text: str) -> Optional[float]:
    # OCR varyantlarına tolerans: m² / m2 / m? ; “jaar/year/yıl”
    pats = [
        r'(\d{2,4})\s*kwh\s*/\s*(?:m[²2?])\s*·?\s*\(?(?:jaar|year|yıl)\)?',
        r'Energielabel[^0-9]{0,20}(\d{2,4})\s*kwh',
        r'Berekende\s+energiescore[^0-9]{0,20}(\d{2,4})',
    ]
    for p in pats:
        m = re.search(p, text, flags=re.IGNORECASE)
        if m:
            try:
                return float(m.group(1))
            except Exception:
                pass
    return None

def parse_area_m2(text: str) -> Optional[float]:
    # Kapak: "oppervlakte: 156 m2"
    m = re.search(r'oppervlakte\s*:\s*([0-9]{2,4})\s*m[²2?]\b', text, re.IGNORECASE)
    if m:
        try:
            return float(m.group(1))
        except Exception:
            pass
    # Detay tablo: "Bruikbare vloeroppervlakte (m2) 156"
    m = re.search(r'Bruikbare\s+vloeroppervlakte\s*\(\s*m[²2?]\s*\)\s*([0-9]{2,4})', text, re.IGNORECASE)
    if m:
        try:
            return float(m.group(1))
        except Exception:
            pass
    return None

def parse_heating_coverage_pct(text: str) -> Optional[float]:
    # "84% van de woning wordt verwarmd" → 84.0
    m = re.search(r'([0-9]{1,3})\s*%\s+van\s+de\s+woning\s+wordt\s+verwarmd', text, re.IGNORECASE)
    if m:
        try:
            return float(m.group(1))
        except Exception:
            return None
    return None

def parse_dhw_volume_l(text: str) -> Optional[float]:
    # OCR: "Volume (l) 30l" / "Volume (1) 30 l" / "Volume (i) 30 l"
    m = re.search(r'Volume\s*\(\s*[l1i]\s*\)\s*([0-9]{1,3})\s*[lL]?\b', text, re.IGNORECASE)
    if m:
        try:
            return float(m.group(1))
        except Exception:
            return None
    return None

# ------------------ Yardımcılar ------------------ #

def _find_any(text: str, terms) -> bool:
    tl = text.lower()
    return any(t.lower() in tl for t in terms)

def _slice_between(text: str, start_kw: str, end_kws: list) -> str:
    tl = text.lower()
    i = tl.find(start_kw.lower())
    if i == -1:
        return ""
    j_positions = [tl.find(ek.lower(), i + len(start_kw)) for ek in end_kws]
    j_positions = [j for j in j_positions if j != -1]
    j = min(j_positions) if j_positions else len(text)
    return text[i:j]

# ------------------ Yüksek seviye alan parser'ları ------------------ #

def parse_shell_and_systems(text: str) -> Tuple[BuildingShell, Systems, dict]:
    """
    Dönen 3. öğe: meta (örn. ventilation_note, solar_thermal_present, pv_kwp vb.)
    """
    sh = BuildingShell()
    sys = Systems()
    meta = {}

    # --- WINDOWS: sadece ilgili bölümlerden karar ver (genel metin değil)
    ven_sec = _slice_between(text, "Vensters", ["Dakvensters", "Deuren", "Technische fiche van de vensters", "Muren", "Vloeren"])
    ven_tech = _slice_between(text, "Technische fiche van de vensters", ["Technische fiche van de deuren", "Muren", "Vloeren", "Ruimteverwarming"])

    has_single = bool(re.search(r'\benkel\s+glas\b|\benh?kele\s+beglazing\b', ven_sec, re.IGNORECASE) or
                      re.search(r'\benkel\s+glas\b|\benh?kele\s+beglazing\b', ven_tech, re.IGNORECASE) or
                      re.search(r'van\s+de\s+vensters\s+heeft\s+enkel[e]?\s+beglazing', ven_sec, re.IGNORECASE))
    has_double = bool(re.search(r'\bdubbel\s+glas\b|\bdubbele\s+beglazing\b', ven_sec, re.IGNORECASE) or
                      re.search(r'\bdubbel\s+glas\b|\bdubbele\s+beglazing\b', ven_tech, re.IGNORECASE))
    has_triple = bool(re.search(r'\bdrievoudig[e]?\s+beglazing\b|\btriple\b', ven_sec, re.IGNORECASE) or
                      re.search(r'\bdrievoudig[e]?\s+beglazing\b|\btriple\b', ven_tech, re.IGNORECASE))

    # “en kötü durum” önceliği
    if has_single:
        sh.windows = "single"
    elif has_double:
        sh.windows = "double_old"
    elif has_triple:
        sh.windows = "triple"

    # --- ROOF / WALLS / FLOORS: “(vermoedelijk) niet geïsoleerd” → uninsulated
    if _find_any(text, ["hellend dak", "plat dak", "dak", "çatı"]):
        if _find_any(text, ["niet geïsoleerd", "niet geisoleerd", "isolatie onbekend", "vermoedelijk niet"]):
            sh.roof = "uninsulated"
        elif _find_any(text, ["geïsoleerd", "geisoleerd", "isolatie aanwezig"]):
            sh.roof = "insulated"
    if _find_any(text, ["muur", "muren", "gevel", "duvar"]):
        if _find_any(text, ["niet geïsoleerd", "niet geisoleerd", "isolatie afwezig", "vermoedelijk niet"]):
            sh.walls = "uninsulated"
        elif _find_any(text, ["geïsoleerd", "geisoleerd", "isolatie aanwezig"]):
            sh.walls = "insulated"
    if _find_any(text, ["vloer", "vloeren", "zemin"]):
        if _find_any(text, ["niet geïsoleerd", "niet geisoleerd", "vermoedelijk niet"]):
            sh.floors = "uninsulated"
        elif _find_any(text, ["geïsoleerd", "geisoleerd", "isolatie aanwezig"]):
            sh.floors = "insulated"

    # --- Airtightness
    if _find_any(text, ["luchtdichtheid"]):
        if _find_any(text, ["niet gemeten", "niet bekend", "onbekend", "bilinmiyor"]):
            sh.airtightness = "unknown"
        elif _find_any(text, ["slecht", "poor"]):
            sh.airtightness = "poor"
        elif _find_any(text, ["goed", "iyi"]):
            sh.airtightness = "good"

    # --- Heating
    if _find_any(text, ["gaskachel", "kachel"]):
        sys.heating = "stove_gas"
    if _find_any(text, ["condensatieketel", "yoğuşmalı", "condensing boiler"]):
        if sys.heating is None:
            sys.heating = "condensing_boiler"
    cov = parse_heating_coverage_pct(text)
    if cov is not None:
        try:
            sys.heating_cov_pct = float(cov)
        except Exception:
            pass

    # --- DHW (yalnızca teknik fişten; öneri metni *dahil değil*)
    # “Type toestel elektrische weerstandverwarming” → electric_boiler
    if re.search(r'Type\s+toestel\s+elektrische\s+weerstandsverwarming', text, re.IGNORECASE):
        sys.dhw = "electric_boiler"
    elif re.search(r'Type\s+toestel\s+warmtepompboiler|warmtepomp-boiler', text, re.IGNORECASE):
        sys.dhw = "hp_cylinder"
    elif _find_any(text, ["zonneboiler aanwezig"]):
        sys.dhw = "solar_thermal"

    v_l = parse_dhw_volume_l(text)
    if v_l is not None:
        try:
            sys.dhw_volume_l = float(v_l)
        except Exception:
            pass

    # --- Ventilation (sınıf + kısa not)
    m = re.search(r'Ventilatie[^A-Z0-9]{0,6}(E3|C\+|C|D)', text, re.IGNORECASE)
    if m:
        sys.ventilation = m.group(1).upper()
    m2 = re.search(r'(Te\s+weinig\s+ventilatievoorzieningen|Onvoldoende\s+ventilatievoorzieningen|Voldoende\s+ventilatievoorzieningen)', text, re.IGNORECASE)
    if m2:
        meta["ventilation_note"] = m2.group(1).strip()

    # --- Cooling
    if _find_any(text, ["koeling", "koelinstallatie"]):
        if _find_any(text, ["afwezig", "geen", "yok"]):
            sys.cooling = "none"
        else:
            sys.cooling = "ac_split"

    # --- PV / Zonneboiler yok (kapak/özetteki net cümleler)
    if _find_any(text, ["er zijn geen zonnepanelen aanwezig", "geen zonnepanelen aanwezig"]):
        sys.pv = False
    if _find_any(text, ["er is geen zonneboiler", "geen zonneboiler aanwezig"]):
        meta["solar_thermal_present"] = False

    return sh, sys, meta

# ------------------ Ana parse ------------------ #

def parse(path: str, ocr_mode: str = "auto") -> EpcReport:
    text = extract_text_from_pdf(path, ocr_mode=ocr_mode) or ""
    rep = EpcReport()
    rep.meta["path"] = path
    rep.meta["text_len"] = len(text)

    if not text:
        return rep

    # EPC
    rep.epc_value_kwh_m2 = parse_epc_value(text)

    # Alan m²
    area = parse_area_m2(text)
    if area is not None:
        rep.area_m2 = float(area)
        rep.meta["area_m2"] = rep.area_m2
        rep.meta["area_source"] = "pdf_scored"

    # Kabuk + Sistemler
    sh, sys, meta = parse_shell_and_systems(text)
    rep.shell = sh
    rep.systems = sys
    rep.meta.update(meta)

    # Debug
    print(
        "[debug] vent:",
        getattr(rep.systems, "ventilation", None),
        "| vent_note:",
        rep.meta.get("ventilation_note"),
        "| dhw:",
        getattr(rep.systems, "dhw", None),
        getattr(rep.systems, "dhw_volume_l", None),
        "| heat:",
        getattr(rep.systems, "heating", None),
        getattr(rep.systems, "heating_cov_pct", None),
        "| roof/wall/floor:",
        rep.shell.roof,
        rep.shell.walls,
        rep.shell.floors,
        "| windows:",
        rep.shell.windows,
    )

    return rep
