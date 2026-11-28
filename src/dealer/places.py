"""A small local table of places: the London airports, plus common destinations from London.

It is used for display names, region filters and autocomplete. Providers return IATA codes;
a code missing from this table still works everywhere, it just shows as the bare code with
region "Other".
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

LONDON = "LON"
LONDON_AIRPORTS = {
    "LHR": "Heathrow", "LGW": "Gatwick", "STN": "Stansted",
    "LTN": "Luton", "LCY": "City", "SEN": "Southend",
}

REGIONS = ["Europe", "Middle East & Africa", "Asia", "North America", "Caribbean & Latin America", "Oceania"]


@dataclass(frozen=True)
class Place:
    code: str
    name: str
    country: str
    region: str


_E, _M, _A, _N, _C, _O = REGIONS

# (city code, name, country, region). City codes where one exists (PAR, ROM, NYC...).
_ROWS: list[tuple[str, str, str, str]] = [
    ("LON", "London", "United Kingdom", _E), ("EDI", "Edinburgh", "United Kingdom", _E),
    ("GLA", "Glasgow", "United Kingdom", _E), ("BFS", "Belfast", "United Kingdom", _E),
    ("INV", "Inverness", "United Kingdom", _E), ("JER", "Jersey", "Jersey", _E),
    ("DUB", "Dublin", "Ireland", _E), ("ORK", "Cork", "Ireland", _E),
    ("PAR", "Paris", "France", _E), ("NCE", "Nice", "France", _E), ("MRS", "Marseille", "France", _E),
    ("LYS", "Lyon", "France", _E), ("BOD", "Bordeaux", "France", _E), ("TLS", "Toulouse", "France", _E),
    ("GNB", "Grenoble", "France", _E), ("AMS", "Amsterdam", "Netherlands", _E),
    ("EIN", "Eindhoven", "Netherlands", _E), ("BRU", "Brussels", "Belgium", _E),
    ("BER", "Berlin", "Germany", _E), ("MUC", "Munich", "Germany", _E), ("FRA", "Frankfurt", "Germany", _E),
    ("HAM", "Hamburg", "Germany", _E), ("CGN", "Cologne", "Germany", _E),
    ("GVA", "Geneva", "Switzerland", _E), ("ZRH", "Zurich", "Switzerland", _E), ("BSL", "Basel", "Switzerland", _E),
    ("VIE", "Vienna", "Austria", _E), ("SZG", "Salzburg", "Austria", _E), ("INN", "Innsbruck", "Austria", _E),
    ("PRG", "Prague", "Czechia", _E), ("BUD", "Budapest", "Hungary", _E), ("KRK", "Krakow", "Poland", _E),
    ("WAW", "Warsaw", "Poland", _E), ("GDN", "Gdansk", "Poland", _E),
    ("CPH", "Copenhagen", "Denmark", _E), ("STO", "Stockholm", "Sweden", _E), ("OSL", "Oslo", "Norway", _E),
    ("TOS", "Tromso", "Norway", _E), ("HEL", "Helsinki", "Finland", _E), ("RVN", "Rovaniemi", "Finland", _E),
    ("REK", "Reykjavik", "Iceland", _E), ("TLL", "Tallinn", "Estonia", _E), ("RIX", "Riga", "Latvia", _E),
    ("VNO", "Vilnius", "Lithuania", _E),
    ("MAD", "Madrid", "Spain", _E), ("BCN", "Barcelona", "Spain", _E), ("AGP", "Malaga", "Spain", _E),
    ("ALC", "Alicante", "Spain", _E), ("VLC", "Valencia", "Spain", _E), ("SVQ", "Seville", "Spain", _E),
    ("BIO", "Bilbao", "Spain", _E), ("PMI", "Palma de Mallorca", "Spain", _E), ("IBZ", "Ibiza", "Spain", _E),
    ("MAH", "Menorca", "Spain", _E), ("TCI", "Tenerife", "Spain", _E), ("TFS", "Tenerife South", "Spain", _E),
    ("LPA", "Gran Canaria", "Spain", _E), ("ACE", "Lanzarote", "Spain", _E), ("FUE", "Fuerteventura", "Spain", _E),
    ("LIS", "Lisbon", "Portugal", _E), ("OPO", "Porto", "Portugal", _E), ("FAO", "Faro", "Portugal", _E),
    ("FNC", "Madeira", "Portugal", _E), ("PDL", "Azores (Ponta Delgada)", "Portugal", _E),
    ("ROM", "Rome", "Italy", _E), ("MIL", "Milan", "Italy", _E), ("VCE", "Venice", "Italy", _E),
    ("NAP", "Naples", "Italy", _E), ("FLR", "Florence", "Italy", _E), ("PSA", "Pisa", "Italy", _E),
    ("BLQ", "Bologna", "Italy", _E), ("TRN", "Turin", "Italy", _E), ("CTA", "Catania", "Italy", _E),
    ("PMO", "Palermo", "Italy", _E), ("CAG", "Cagliari", "Italy", _E), ("OLB", "Olbia", "Italy", _E),
    ("BRI", "Bari", "Italy", _E), ("MLA", "Malta", "Malta", _E),
    ("ATH", "Athens", "Greece", _E), ("SKG", "Thessaloniki", "Greece", _E), ("HER", "Heraklion (Crete)", "Greece", _E),
    ("CHQ", "Chania (Crete)", "Greece", _E), ("RHO", "Rhodes", "Greece", _E), ("CFU", "Corfu", "Greece", _E),
    ("JTR", "Santorini", "Greece", _E), ("JMK", "Mykonos", "Greece", _E), ("ZTH", "Zakynthos", "Greece", _E),
    ("KGS", "Kos", "Greece", _E), ("EFL", "Kefalonia", "Greece", _E),
    ("LCA", "Larnaca", "Cyprus", _E), ("PFO", "Paphos", "Cyprus", _E),
    ("IST", "Istanbul", "Turkey", _E), ("AYT", "Antalya", "Turkey", _E), ("DLM", "Dalaman", "Turkey", _E),
    ("BJV", "Bodrum", "Turkey", _E), ("ADB", "Izmir", "Turkey", _E),
    ("SPU", "Split", "Croatia", _E), ("DBV", "Dubrovnik", "Croatia", _E), ("ZAG", "Zagreb", "Croatia", _E),
    ("PUY", "Pula", "Croatia", _E), ("LJU", "Ljubljana", "Slovenia", _E), ("TIV", "Tivat", "Montenegro", _E),
    ("TIA", "Tirana", "Albania", _E), ("BEG", "Belgrade", "Serbia", _E), ("SOF", "Sofia", "Bulgaria", _E),
    ("BOJ", "Burgas", "Bulgaria", _E), ("BUH", "Bucharest", "Romania", _E),
    ("DXB", "Dubai", "UAE", _M), ("AUH", "Abu Dhabi", "UAE", _M), ("DOH", "Doha", "Qatar", _M),
    ("MCT", "Muscat", "Oman", _M), ("AMM", "Amman", "Jordan", _M), ("TLV", "Tel Aviv", "Israel", _M),
    ("CAI", "Cairo", "Egypt", _M), ("SSH", "Sharm el-Sheikh", "Egypt", _M), ("HRG", "Hurghada", "Egypt", _M),
    ("RAK", "Marrakech", "Morocco", _M), ("AGA", "Agadir", "Morocco", _M), ("FEZ", "Fez", "Morocco", _M),
    ("TNG", "Tangier", "Morocco", _M), ("TUN", "Tunis", "Tunisia", _M), ("NBE", "Enfidha", "Tunisia", _M),
    ("CPT", "Cape Town", "South Africa", _M), ("JNB", "Johannesburg", "South Africa", _M),
    ("NBO", "Nairobi", "Kenya", _M), ("ZNZ", "Zanzibar", "Tanzania", _M), ("MRU", "Mauritius", "Mauritius", _M),
    ("SEZ", "Seychelles", "Seychelles", _M), ("SID", "Sal", "Cape Verde", _M), ("BVC", "Boa Vista", "Cape Verde", _M),
    ("BJL", "Banjul", "Gambia", _M), ("ACC", "Accra", "Ghana", _M),
    ("BKK", "Bangkok", "Thailand", _A), ("HKT", "Phuket", "Thailand", _A), ("CNX", "Chiang Mai", "Thailand", _A),
    ("SIN", "Singapore", "Singapore", _A), ("KUL", "Kuala Lumpur", "Malaysia", _A), ("HKG", "Hong Kong", "Hong Kong", _A),
    ("TYO", "Tokyo", "Japan", _A), ("OSA", "Osaka", "Japan", _A), ("SEL", "Seoul", "South Korea", _A),
    ("TPE", "Taipei", "Taiwan", _A), ("BJS", "Beijing", "China", _A), ("SHA", "Shanghai", "China", _A),
    ("DPS", "Bali", "Indonesia", _A), ("MNL", "Manila", "Philippines", _A), ("SGN", "Ho Chi Minh City", "Vietnam", _A),
    ("HAN", "Hanoi", "Vietnam", _A), ("DEL", "Delhi", "India", _A), ("BOM", "Mumbai", "India", _A),
    ("GOI", "Goa", "India", _A), ("CMB", "Colombo", "Sri Lanka", _A), ("MLE", "Male", "Maldives", _A),
    ("KTM", "Kathmandu", "Nepal", _A),
    ("NYC", "New York", "United States", _N), ("BOS", "Boston", "United States", _N),
    ("WAS", "Washington", "United States", _N), ("CHI", "Chicago", "United States", _N),
    ("MIA", "Miami", "United States", _N), ("ORL", "Orlando", "United States", _N),
    ("LAX", "Los Angeles", "United States", _N), ("SFO", "San Francisco", "United States", _N),
    ("LAS", "Las Vegas", "United States", _N), ("SEA", "Seattle", "United States", _N),
    ("DEN", "Denver", "United States", _N), ("ATL", "Atlanta", "United States", _N),
    ("MSY", "New Orleans", "United States", _N), ("HNL", "Honolulu", "United States", _N),
    ("YTO", "Toronto", "Canada", _N), ("YVR", "Vancouver", "Canada", _N), ("YMQ", "Montreal", "Canada", _N),
    ("YYC", "Calgary", "Canada", _N),
    ("MEX", "Mexico City", "Mexico", _C), ("CUN", "Cancun", "Mexico", _C), ("HAV", "Havana", "Cuba", _C),
    ("BGI", "Barbados", "Barbados", _C), ("ANU", "Antigua", "Antigua and Barbuda", _C),
    ("UVF", "St Lucia", "Saint Lucia", _C), ("MBJ", "Montego Bay", "Jamaica", _C),
    ("PUJ", "Punta Cana", "Dominican Republic", _C), ("GND", "Grenada", "Grenada", _C),
    ("POS", "Port of Spain", "Trinidad and Tobago", _C), ("LIM", "Lima", "Peru", _C),
    ("BOG", "Bogota", "Colombia", _C), ("CTG", "Cartagena", "Colombia", _C), ("RIO", "Rio de Janeiro", "Brazil", _C),
    ("SAO", "Sao Paulo", "Brazil", _C), ("BUE", "Buenos Aires", "Argentina", _C), ("SCL", "Santiago", "Chile", _C),
    ("SJO", "San Jose", "Costa Rica", _C),
    ("SYD", "Sydney", "Australia", _O), ("MEL", "Melbourne", "Australia", _O), ("BNE", "Brisbane", "Australia", _O),
    ("PER", "Perth", "Australia", _O), ("AKL", "Auckland", "New Zealand", _O), ("CHC", "Christchurch", "New Zealand", _O),
]

PLACES: dict[str, Place] = {r[0]: Place(*r) for r in _ROWS}

# Airport -> city code, for providers that answer with airports.
AIRPORT_CITY: dict[str, str] = {
    **dict.fromkeys(LONDON_AIRPORTS, LONDON),
    "CDG": "PAR", "ORY": "PAR", "BVA": "PAR", "FCO": "ROM", "CIA": "ROM", "MXP": "MIL", "LIN": "MIL", "BGY": "MIL",
    "TSF": "VCE", "SXF": "BER", "TXL": "BER", "ARN": "STO", "NYO": "STO", "BMA": "STO", "TRF": "OSL",
    "KEF": "REK", "SAW": "IST", "OTP": "BUH", "CRL": "BRU", "NRT": "TYO", "HND": "TYO",
    "KIX": "OSA", "ICN": "SEL", "GMP": "SEL", "PEK": "BJS", "PKX": "BJS", "PVG": "SHA",
    "DMK": "BKK", "JFK": "NYC", "EWR": "NYC", "LGA": "NYC", "IAD": "WAS", "DCA": "WAS", "BWI": "WAS",
    "ORD": "CHI", "MDW": "CHI", "MCO": "ORL", "YYZ": "YTO", "YUL": "YMQ", "GRU": "SAO", "CGH": "SAO",
    "GIG": "RIO", "EZE": "BUE", "AEP": "BUE", "DWC": "DXB", "XRY": "TFS",
}


def city_of(code: str) -> str:
    code = (code or "").upper()
    return AIRPORT_CITY.get(code, code)


def describe(code: str) -> dict:
    code = (code or "").upper()
    p = PLACES.get(code) or PLACES.get(city_of(code))
    if code in LONDON_AIRPORTS:
        return {"code": code, "name": f"London {LONDON_AIRPORTS[code]}", "country": "United Kingdom", "region": _E}
    if p:
        return {**asdict(p), "code": code}
    return {"code": code, "name": code, "country": "", "region": "Other"}


def region_of(code: str) -> str:
    return describe(code)["region"]


def search(q: str, limit: int = 12) -> list[dict]:
    q = q.strip().lower()
    if not q:
        return []
    exact, starts, contains = [], [], []
    for p in PLACES.values():
        hay = (p.code.lower(), p.name.lower(), p.country.lower())
        if q == hay[0]:
            exact.append(p)
        elif any(h.startswith(q) for h in hay):
            starts.append(p)
        elif any(q in h for h in hay):
            contains.append(p)
    return [asdict(p) for p in (exact + starts + contains)[:limit]]


# City codes that aren't themselves airports (Google Flights wants airport codes).
CITY_AIRPORTS: dict[str, list[str]] = {
    LONDON: list(LONDON_AIRPORTS), "PAR": ["CDG", "ORY"], "ROM": ["FCO", "CIA"], "MIL": ["MXP", "LIN", "BGY"],
    "STO": ["ARN", "BMA"], "REK": ["KEF"], "BUH": ["OTP"], "TCI": ["TFS", "TFN"], "TYO": ["HND", "NRT"],
    "OSA": ["KIX", "ITM"], "SEL": ["ICN", "GMP"], "BJS": ["PEK", "PKX"], "SHA": ["PVG", "SHA"],
    "NYC": ["JFK", "EWR", "LGA"], "WAS": ["IAD", "DCA", "BWI"], "CHI": ["ORD", "MDW"], "ORL": ["MCO"],
    "YTO": ["YYZ"], "YMQ": ["YUL"], "SAO": ["GRU", "CGH"], "RIO": ["GIG"], "BUE": ["EZE", "AEP"],
}


def airports_for(code: str) -> list[str]:
    code = (code or "").upper()
    return CITY_AIRPORTS.get(code, [code])
