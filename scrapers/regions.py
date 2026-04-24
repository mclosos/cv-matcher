"""
scrapers/regions.py
══════════════════════════════════════════════════════════════════
Country and region taxonomy used by location filters across scrapers.

Public API
----------
  COUNTRIES, COUNTRY_ALIASES, REGIONS, REGION_NAMES — raw dicts
  normalize_country(text)         → "de" | None
  normalize_region(text)          → "dach" | None
  countries_in_region(region)     → ["de","at","ch"]
  expand_filter(values)           → set of country codes
  search_locations(q, limit=20)   → list[{type,code,name,…}] for autocomplete
  pretty_name(code)               → "Germany"
  all_countries(), all_regions()  → JSON-friendly catalogues
"""

from __future__ import annotations
import re
from typing import Iterable

# ─────────────────────────────────────────────────────────────────────────────
#  Countries — alpha-2 code → canonical pretty name
# ─────────────────────────────────────────────────────────────────────────────
COUNTRIES: dict[str, str] = {
    # Europe
    "de": "Germany",       "at": "Austria",        "ch": "Switzerland",
    "fr": "France",        "be": "Belgium",        "nl": "Netherlands",
    "lu": "Luxembourg",    "gb": "United Kingdom", "ie": "Ireland",
    "es": "Spain",         "pt": "Portugal",       "it": "Italy",
    "gr": "Greece",        "cy": "Cyprus",         "mt": "Malta",
    "se": "Sweden",        "no": "Norway",         "dk": "Denmark",
    "fi": "Finland",       "is": "Iceland",
    "ee": "Estonia",       "lv": "Latvia",         "lt": "Lithuania",
    "pl": "Poland",        "cz": "Czechia",        "sk": "Slovakia",
    "hu": "Hungary",       "ro": "Romania",        "bg": "Bulgaria",
    "si": "Slovenia",      "hr": "Croatia",        "rs": "Serbia",
    "ba": "Bosnia",        "me": "Montenegro",     "mk": "North Macedonia",
    "al": "Albania",       "xk": "Kosovo",
    "ua": "Ukraine",       "by": "Belarus",        "md": "Moldova",
    "ru": "Russia",        "tr": "Turkey",
    # North America
    "us": "United States", "ca": "Canada",         "mx": "Mexico",
    # LATAM
    "br": "Brazil",        "ar": "Argentina",      "cl": "Chile",
    "co": "Colombia",      "pe": "Peru",           "uy": "Uruguay",
    "ve": "Venezuela",     "ec": "Ecuador",
    # APAC
    "au": "Australia",     "nz": "New Zealand",
    "jp": "Japan",         "kr": "South Korea",    "cn": "China",
    "hk": "Hong Kong",     "tw": "Taiwan",         "sg": "Singapore",
    "in": "India",         "id": "Indonesia",      "my": "Malaysia",
    "ph": "Philippines",   "th": "Thailand",       "vn": "Vietnam",
    # MENA
    "ae": "United Arab Emirates", "sa": "Saudi Arabia", "il": "Israel",
    "eg": "Egypt",         "ma": "Morocco",        "tn": "Tunisia",
    "qa": "Qatar",         "kw": "Kuwait",         "bh": "Bahrain",
    "om": "Oman",          "jo": "Jordan",         "lb": "Lebanon",
    # Africa
    "za": "South Africa",  "ng": "Nigeria",        "ke": "Kenya",
    "gh": "Ghana",         "et": "Ethiopia",
}

# ─────────────────────────────────────────────────────────────────────────────
#  Aliases: any commonly-seen name / code → canonical alpha-2
# ─────────────────────────────────────────────────────────────────────────────
COUNTRY_ALIASES: dict[str, str] = {
    "deu": "de", "ger": "de", "germany": "de", "deutschland": "de",
    "allemagne": "de", "germania": "de",
    "aut": "at", "austria": "at", "österreich": "at", "osterreich": "at",
    "che": "ch", "switzerland": "ch", "schweiz": "ch", "suisse": "ch", "svizzera": "ch",
    "fra": "fr", "france": "fr", "frankreich": "fr",
    "bel": "be", "belgium": "be", "belgique": "be", "belgië": "be", "belgien": "be",
    "nld": "nl", "netherlands": "nl", "holland": "nl", "nederland": "nl", "niederlande": "nl",
    "lux": "lu", "luxembourg": "lu", "luxemburg": "lu",
    "gbr": "gb", "uk": "gb", "united kingdom": "gb", "great britain": "gb",
    "britain": "gb", "england": "gb", "scotland": "gb", "wales": "gb",
    "irl": "ie", "ireland": "ie", "éire": "ie", "eire": "ie",
    "esp": "es", "spain": "es", "españa": "es", "espana": "es", "spanien": "es",
    "prt": "pt", "portugal": "pt",
    "ita": "it", "italy": "it", "italia": "it", "italien": "it",
    "grc": "gr", "greece": "gr",
    "cyp": "cy", "cyprus": "cy",
    "mlt": "mt", "malta": "mt",
    "swe": "se", "sweden": "se", "sverige": "se",
    "nor": "no", "norway": "no", "norge": "no",
    "dnk": "dk", "denmark": "dk", "danmark": "dk",
    "fin": "fi", "finland": "fi", "suomi": "fi",
    "isl": "is", "iceland": "is", "ísland": "is",
    "est": "ee", "estonia": "ee", "eesti": "ee",
    "lva": "lv", "latvia": "lv", "latvija": "lv",
    "ltu": "lt", "lithuania": "lt", "lietuva": "lt",
    "pol": "pl", "poland": "pl", "polska": "pl", "polen": "pl",
    "cze": "cz", "czechia": "cz", "czech republic": "cz", "česko": "cz", "ceska": "cz",
    "svk": "sk", "slovakia": "sk", "slovensko": "sk",
    "hun": "hu", "hungary": "hu", "magyarország": "hu", "magyarorszag": "hu",
    "rou": "ro", "romania": "ro", "românia": "ro",
    "bgr": "bg", "bulgaria": "bg",
    "svn": "si", "slovenia": "si", "slovenija": "si",
    "hrv": "hr", "croatia": "hr", "hrvatska": "hr",
    "srb": "rs", "serbia": "rs", "srbija": "rs",
    "bih": "ba", "bosnia": "ba", "bosnia and herzegovina": "ba",
    "mne": "me", "montenegro": "me", "crna gora": "me",
    "mkd": "mk", "north macedonia": "mk", "macedonia": "mk",
    "alb": "al", "albania": "al",
    "ukr": "ua", "ukraine": "ua",
    "blr": "by", "belarus": "by",
    "mda": "md", "moldova": "md",
    "rus": "ru", "russia": "ru", "russian federation": "ru",
    "tur": "tr", "turkey": "tr", "türkiye": "tr", "turkiye": "tr",
    "usa": "us", "u.s.": "us", "u.s.a.": "us", "united states": "us",
    "united states of america": "us", "america": "us",
    "can": "ca", "canada": "ca",
    "mex": "mx", "mexico": "mx", "méxico": "mx",
    "bra": "br", "brazil": "br", "brasil": "br",
    "arg": "ar", "argentina": "ar",
    "chl": "cl", "chile": "cl",
    "col": "co", "colombia": "co",
    "per": "pe", "peru": "pe", "perú": "pe",
    "ury": "uy", "uruguay": "uy",
    "ven": "ve", "venezuela": "ve",
    "ecu": "ec", "ecuador": "ec",
    "aus": "au", "australia": "au",
    "nzl": "nz", "new zealand": "nz",
    "jpn": "jp", "japan": "jp",
    "kor": "kr", "south korea": "kr", "korea": "kr",
    "chn": "cn", "china": "cn",
    "hkg": "hk", "hong kong": "hk",
    "twn": "tw", "taiwan": "tw",
    "sgp": "sg", "singapore": "sg",
    "ind": "in", "india": "in",
    "idn": "id", "indonesia": "id",
    "mys": "my", "malaysia": "my",
    "phl": "ph", "philippines": "ph",
    "tha": "th", "thailand": "th",
    "vnm": "vn", "vietnam": "vn", "viet nam": "vn",
    "are": "ae", "uae": "ae", "united arab emirates": "ae", "dubai": "ae", "abu dhabi": "ae",
    "sau": "sa", "saudi arabia": "sa",
    "isr": "il", "israel": "il",
    "egy": "eg", "egypt": "eg",
    "mar": "ma", "morocco": "ma",
    "tun": "tn", "tunisia": "tn",
    "qat": "qa", "qatar": "qa",
    "kwt": "kw", "kuwait": "kw",
    "bhr": "bh", "bahrain": "bh",
    "omn": "om", "oman": "om",
    "jor": "jo", "jordan": "jo",
    "lbn": "lb", "lebanon": "lb",
    "zaf": "za", "south africa": "za",
    "nga": "ng", "nigeria": "ng",
    "ken": "ke", "kenya": "ke",
    "gha": "gh", "ghana": "gh",
    "eth": "et", "ethiopia": "et",
}

# Self-aliases (code → code) so normalize_country("de") works
for _code in COUNTRIES:
    COUNTRY_ALIASES.setdefault(_code, _code)

# ─────────────────────────────────────────────────────────────────────────────
#  Regions — region key → list of country codes
# ─────────────────────────────────────────────────────────────────────────────
REGIONS: dict[str, list[str]] = {
    "dach":     ["de", "at", "ch"],
    "benelux":  ["be", "nl", "lu"],
    "nordics":  ["se", "no", "dk", "fi", "is"],
    "baltics":  ["ee", "lv", "lt"],
    "iberia":   ["es", "pt"],
    "uk_ireland": ["gb", "ie"],
    "balkans":  ["rs", "ba", "me", "mk", "al", "xk", "hr", "si", "bg"],
    "eu": [
        "at","be","bg","cy","cz","de","dk","ee","es","fi","fr","gr","hr","hu",
        "ie","it","lt","lu","lv","mt","nl","pl","pt","ro","se","si","sk",
    ],
    "eea": [
        "at","be","bg","cy","cz","de","dk","ee","es","fi","fr","gr","hr","hu",
        "ie","is","it","lt","lu","lv","mt","nl","no","pl","pt","ro","se","si","sk",
    ],
    "europe": [
        "al","at","ba","be","bg","by","ch","cy","cz","de","dk","ee","es","fi","fr",
        "gb","gr","hr","hu","ie","is","it","lt","lu","lv","md","me","mk","mt","nl",
        "no","pl","pt","ro","rs","ru","se","si","sk","tr","ua","xk",
    ],
    "emea": [
        "al","at","ba","be","bg","by","ch","cy","cz","de","dk","ee","es","fi","fr",
        "gb","gr","hr","hu","ie","is","it","lt","lu","lv","md","me","mk","mt","nl",
        "no","pl","pt","ro","rs","ru","se","si","sk","tr","ua","xk",
        "ae","bh","il","jo","kw","lb","om","qa","sa",
        "eg","et","gh","ke","ma","ng","tn","za",
    ],
    "mena":    ["ae","bh","eg","il","jo","kw","lb","ma","om","qa","sa","tn"],
    "americas": [
        "us","ca","mx","ar","br","cl","co","ec","pe","uy","ve",
    ],
    "north_america": ["us", "ca", "mx"],
    "latam":         ["ar", "br", "cl", "co", "ec", "mx", "pe", "uy", "ve"],
    "apac": [
        "au","cn","hk","id","in","jp","kr","my","nz","ph","sg","th","tw","vn",
    ],
    "anz":  ["au", "nz"],
    "asia": ["cn","hk","id","in","jp","kr","my","ph","sg","th","tw","vn"],
}

REGION_NAMES: dict[str, str] = {
    "dach": "DACH (DE, AT, CH)",
    "benelux": "Benelux (BE, NL, LU)",
    "nordics": "Nordics (SE, NO, DK, FI, IS)",
    "baltics": "Baltics (EE, LV, LT)",
    "iberia":  "Iberia (ES, PT)",
    "uk_ireland": "UK & Ireland",
    "balkans": "Balkans",
    "eu":      "EU (27)",
    "eea":     "EEA",
    "europe":  "Europe (all)",
    "emea":    "EMEA",
    "mena":    "MENA",
    "americas": "Americas",
    "north_america": "North America",
    "latam":   "LATAM",
    "apac":    "APAC",
    "anz":     "Australia & NZ",
    "asia":    "Asia",
}

REGION_ALIASES: dict[str, str] = {
    "dach": "dach", "d-a-ch": "dach", "german_speaking": "dach",
    "benelux": "benelux", "be_nl_lu": "benelux",
    "nordics": "nordics", "nordic": "nordics", "scandinavia": "nordics",
    "baltics": "baltics", "baltic": "baltics", "baltic_states": "baltics",
    "iberia": "iberia", "iberian": "iberia",
    "uk_ireland": "uk_ireland", "uki": "uk_ireland", "uk&ireland": "uk_ireland",
    "balkans": "balkans", "balkan": "balkans",
    "eu": "eu", "european_union": "eu", "eu27": "eu",
    "eea": "eea", "european_economic_area": "eea",
    "europe": "europe", "all_europe": "europe",
    "emea": "emea",
    "mena": "mena",
    "americas": "americas",
    "north_america": "north_america", "na": "north_america", "northamerica": "north_america",
    "latam": "latam", "south_america": "latam", "latin_america": "latam",
    "apac": "apac", "asia_pacific": "apac",
    "anz": "anz", "australia_nz": "anz", "oceania": "anz",
    "asia": "asia",
}


# ═════════════════════════════════════════════════════════════════════════════
#  Public API
# ═════════════════════════════════════════════════════════════════════════════

def _key(text: str) -> str:
    return re.sub(r"[\s\-]+", "_", (text or "").strip().lower())


def normalize_country(text: str) -> str | None:
    if not text:
        return None
    k = _key(text)
    if k in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[k]
    k2 = k.replace("_", " ")
    return COUNTRY_ALIASES.get(k2)


def normalize_region(text: str) -> str | None:
    if not text:
        return None
    return REGION_ALIASES.get(_key(text))


def countries_in_region(region: str) -> list[str]:
    key = normalize_region(region)
    return list(REGIONS.get(key, [])) if key else []


def expand_filter(values: Iterable[str]) -> set[str]:
    """
    Mixed iterable of country/region names → flat set of alpha-2 codes.

    >>> sorted(expand_filter(["DACH", "France"]))
    ['at', 'ch', 'de', 'fr']
    """
    out: set[str] = set()
    for v in values or []:
        if not v:
            continue
        rcode = normalize_region(v)
        if rcode:
            out.update(REGIONS[rcode])
            continue
        ccode = normalize_country(v)
        if ccode:
            out.add(ccode)
    return out


def pretty_name(code: str) -> str:
    return COUNTRIES.get(code, (code or "").upper())


def search_locations(q: str, limit: int = 20) -> list[dict]:
    """Substring search over regions + countries — for autocomplete."""
    q = (q or "").strip().lower()

    region_hits: list[dict] = []
    for code, pretty in REGION_NAMES.items():
        haystack = f"{code} {pretty}".lower()
        if not q or q in haystack:
            region_hits.append({
                "type": "region", "code": code, "name": pretty,
                "countries": REGIONS[code],
            })

    country_hits: list[dict] = []
    seen: set[str] = set()
    for code, pretty in COUNTRIES.items():
        if code in seen:
            continue
        haystack = f"{code} {pretty}".lower()
        if not q or q in haystack:
            country_hits.append({"type": "country", "code": code, "name": pretty})
            seen.add(code)

    if q:
        for alias, code in COUNTRY_ALIASES.items():
            if code in seen or len(alias) < 2:
                continue
            if q in alias.lower():
                country_hits.append({
                    "type": "country", "code": code, "name": COUNTRIES.get(code, code),
                })
                seen.add(code)

    region_hits.sort(key=lambda x: x["name"].lower())
    country_hits.sort(key=lambda x: x["name"].lower())
    return (region_hits + country_hits)[:limit]


def all_countries() -> list[dict]:
    return [{"code": c, "name": n}
            for c, n in sorted(COUNTRIES.items(), key=lambda x: x[1])]


def all_regions() -> list[dict]:
    return [{"code": k, "name": REGION_NAMES[k], "countries": REGIONS[k]}
            for k in sorted(REGION_NAMES, key=lambda k: REGION_NAMES[k])]
