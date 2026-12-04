"""A small local table of places: the London airports, plus common destinations from London.

It is used for display names, region filters and autocomplete. Providers return IATA codes;
a code missing from this table still works everywhere, it just shows as the bare code with
region "Other".
"""

from __future__ import annotations

import math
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

# Finer areas inside each region, for the region filters. Most go by country; a few by place
# (the Canaries, Madeira and the Azores are their own holiday market).
SUBREGIONS: dict[str, list[str]] = {
    _E: ["UK & Ireland", "Western Europe", "Spain & Portugal", "Canaries & Atlantic islands", "Italy & Malta",
         "Greece, Cyprus & Turkey", "Balkans & Adriatic", "Central Europe", "Nordics & Baltics"],
    _M: ["Middle East", "North Africa", "Sub-Saharan Africa & islands"],
    _A: ["South-East Asia", "East Asia", "South Asia & Maldives"],
    _N: ["USA", "Canada"],
    _C: ["Mexico & Caribbean", "Central & South America"],
    _O: ["Australia & New Zealand"],
}
_SUB_BY_COUNTRY: dict[str, str] = {
    **dict.fromkeys(["United Kingdom", "Ireland", "Jersey"], "UK & Ireland"),
    **dict.fromkeys(["France", "Netherlands", "Belgium", "Germany", "Switzerland", "Austria"], "Western Europe"),
    **dict.fromkeys(["Spain", "Portugal"], "Spain & Portugal"),
    **dict.fromkeys(["Italy", "Malta"], "Italy & Malta"),
    **dict.fromkeys(["Greece", "Cyprus", "Turkey"], "Greece, Cyprus & Turkey"),
    **dict.fromkeys(["Croatia", "Slovenia", "Montenegro", "Albania", "Serbia", "Bulgaria", "Romania"],
                    "Balkans & Adriatic"),
    **dict.fromkeys(["Czechia", "Hungary", "Poland"], "Central Europe"),
    **dict.fromkeys(["Denmark", "Sweden", "Norway", "Finland", "Iceland", "Estonia", "Latvia", "Lithuania"],
                    "Nordics & Baltics"),
    **dict.fromkeys(["UAE", "Qatar", "Oman", "Jordan", "Israel"], "Middle East"),
    **dict.fromkeys(["Egypt", "Morocco", "Tunisia"], "North Africa"),
    **dict.fromkeys(["South Africa", "Kenya", "Tanzania", "Mauritius", "Seychelles", "Cape Verde", "Gambia", "Ghana"],
                    "Sub-Saharan Africa & islands"),
    **dict.fromkeys(["Thailand", "Singapore", "Malaysia", "Indonesia", "Philippines", "Vietnam"], "South-East Asia"),
    **dict.fromkeys(["Hong Kong", "Japan", "South Korea", "Taiwan", "China"], "East Asia"),
    **dict.fromkeys(["India", "Sri Lanka", "Maldives", "Nepal"], "South Asia & Maldives"),
    "United States": "USA", "Canada": "Canada",
    **dict.fromkeys(["Mexico", "Cuba", "Barbados", "Antigua and Barbuda", "Saint Lucia", "Jamaica",
                     "Dominican Republic", "Grenada", "Trinidad and Tobago"], "Mexico & Caribbean"),
    **dict.fromkeys(["Peru", "Colombia", "Brazil", "Argentina", "Chile", "Costa Rica"], "Central & South America"),
    **dict.fromkeys(["Australia", "New Zealand"], "Australia & New Zealand"),
}
_SUB_BY_CODE = dict.fromkeys(["TCI", "TFS", "LPA", "ACE", "FUE", "FNC", "PDL"], "Canaries & Atlantic islands")


def subregion_of(code: str, country: str) -> str | None:
    return _SUB_BY_CODE.get(code) or _SUB_BY_COUNTRY.get(country)


def in_region(row: dict, region: str) -> bool:
    """A region filter value is either a whole region ("Europe") or an area in one ("Nordics & Baltics")."""
    return row.get("region") == region or row.get("subregion") == region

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
        return {"code": code, "name": f"London {LONDON_AIRPORTS[code]}", "country": "United Kingdom", "region": _E,
                "subregion": "UK & Ireland"}
    if p:
        return {**asdict(p), "code": code, "subregion": subregion_of(p.code, p.country)}
    return {"code": code, "name": code, "country": "", "region": "Other", "subregion": None}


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

# Approximate main-airport coordinates (lat, lon), for distances and value-per-km ranking.
COORDS: dict[str, tuple[float, float]] = {
    "LON": (51.5, -0.12), "EDI": (55.95, -3.36), "GLA": (55.87, -4.43), "BFS": (54.66, -6.22),
    "INV": (57.54, -4.05), "JER": (49.21, -2.2), "DUB": (53.42, -6.27), "ORK": (51.84, -8.49),
    "PAR": (49.0, 2.55), "NCE": (43.66, 7.22), "MRS": (43.44, 5.22), "LYS": (45.73, 5.08),
    "BOD": (44.83, -0.71), "TLS": (43.63, 1.37), "GNB": (45.36, 5.33), "AMS": (52.31, 4.76),
    "EIN": (51.45, 5.37), "BRU": (50.9, 4.48), "BER": (52.37, 13.5), "MUC": (48.35, 11.79),
    "FRA": (50.03, 8.57), "HAM": (53.63, 9.99), "CGN": (50.87, 7.14), "GVA": (46.24, 6.11),
    "ZRH": (47.46, 8.55), "BSL": (47.6, 7.53), "VIE": (48.11, 16.57), "SZG": (47.79, 13.0),
    "INN": (47.26, 11.34), "PRG": (50.1, 14.26), "BUD": (47.44, 19.26), "KRK": (50.08, 19.78),
    "WAW": (52.17, 20.97), "GDN": (54.38, 18.47), "CPH": (55.62, 12.65), "STO": (59.65, 17.92),
    "OSL": (60.19, 11.1), "TOS": (69.68, 18.92), "HEL": (60.32, 24.96), "RVN": (66.56, 25.83),
    "REK": (63.99, -22.6), "TLL": (59.41, 24.83), "RIX": (56.92, 23.97), "VNO": (54.63, 25.29),
    "MAD": (40.47, -3.56), "BCN": (41.3, 2.08), "AGP": (36.67, -4.5), "ALC": (38.28, -0.56),
    "VLC": (39.49, -0.48), "SVQ": (37.42, -5.9), "BIO": (43.3, -2.91), "PMI": (39.55, 2.74),
    "IBZ": (38.87, 1.37), "MAH": (39.86, 4.22), "TCI": (28.3, -16.4), "TFS": (28.04, -16.57),
    "LPA": (27.93, -15.39), "ACE": (28.95, -13.6), "FUE": (28.45, -13.86), "LIS": (38.77, -9.13),
    "OPO": (41.24, -8.68), "FAO": (37.01, -7.97), "FNC": (32.7, -16.77), "PDL": (37.74, -25.7),
    "ROM": (41.8, 12.25), "MIL": (45.63, 8.72), "VCE": (45.5, 12.35), "NAP": (40.88, 14.29),
    "FLR": (43.81, 11.2), "PSA": (43.68, 10.39), "BLQ": (44.53, 11.29), "TRN": (45.2, 7.65),
    "CTA": (37.47, 15.07), "PMO": (38.18, 13.1), "CAG": (39.25, 9.06), "OLB": (40.9, 9.52),
    "BRI": (41.14, 16.76), "MLA": (35.86, 14.48), "ATH": (37.94, 23.94), "SKG": (40.52, 22.97),
    "HER": (35.34, 25.18), "CHQ": (35.53, 24.15), "RHO": (36.41, 28.09), "CFU": (39.6, 19.91),
    "JTR": (36.4, 25.48), "JMK": (37.44, 25.35), "ZTH": (37.75, 20.88), "KGS": (36.79, 27.09),
    "EFL": (38.12, 20.5), "LCA": (34.88, 33.62), "PFO": (34.72, 32.49), "IST": (41.26, 28.74),
    "AYT": (36.9, 30.8), "DLM": (36.71, 28.79), "BJV": (37.25, 27.66), "ADB": (38.29, 27.16),
    "SPU": (43.54, 16.3), "DBV": (42.56, 18.27), "ZAG": (45.74, 16.07), "PUY": (44.89, 13.92),
    "LJU": (46.22, 14.46), "TIV": (42.4, 18.72), "TIA": (41.41, 19.72), "BEG": (44.82, 20.31),
    "SOF": (42.7, 23.41), "BOJ": (42.57, 27.52), "BUH": (44.57, 26.08), "DXB": (25.25, 55.36),
    "AUH": (24.43, 54.65), "DOH": (25.27, 51.61), "MCT": (23.59, 58.28), "AMM": (31.72, 35.99),
    "TLV": (32.01, 34.89), "CAI": (30.12, 31.41), "SSH": (27.98, 34.39), "HRG": (27.18, 33.8),
    "RAK": (31.61, -8.04), "AGA": (30.33, -9.41), "FEZ": (33.93, -4.98), "TNG": (35.73, -5.92),
    "TUN": (36.85, 10.23), "NBE": (36.08, 10.44), "CPT": (-33.97, 18.6), "JNB": (-26.14, 28.24),
    "NBO": (-1.32, 36.93), "ZNZ": (-6.22, 39.22), "MRU": (-20.43, 57.68), "SEZ": (-4.67, 55.52),
    "SID": (16.74, -22.95), "BVC": (16.14, -22.89), "BJL": (13.34, -16.65), "ACC": (5.61, -0.17),
    "BKK": (13.69, 100.75), "HKT": (8.11, 98.32), "CNX": (18.77, 98.96), "SIN": (1.36, 103.99),
    "KUL": (2.75, 101.71), "HKG": (22.31, 113.92), "TYO": (35.55, 139.78), "OSA": (34.43, 135.24),
    "SEL": (37.46, 126.44), "TPE": (25.08, 121.23), "BJS": (40.08, 116.58), "SHA": (31.14, 121.81),
    "DPS": (-8.75, 115.17), "MNL": (14.51, 121.02), "SGN": (10.82, 106.66), "HAN": (21.22, 105.81),
    "DEL": (28.56, 77.1), "BOM": (19.09, 72.87), "GOI": (15.38, 73.83), "CMB": (7.18, 79.88),
    "MLE": (4.19, 73.53), "KTM": (27.7, 85.36), "NYC": (40.64, -73.78), "BOS": (42.36, -71.01),
    "WAS": (38.95, -77.46), "CHI": (41.98, -87.9), "MIA": (25.79, -80.29), "ORL": (28.43, -81.31),
    "LAX": (33.94, -118.41), "SFO": (37.62, -122.38), "LAS": (36.08, -115.15), "SEA": (47.45, -122.31),
    "DEN": (39.86, -104.67), "ATL": (33.64, -84.43), "MSY": (29.99, -90.26), "HNL": (21.32, -157.92),
    "YTO": (43.68, -79.63), "YVR": (49.19, -123.18), "YMQ": (45.47, -73.74), "YYC": (51.13, -114.01),
    "MEX": (19.44, -99.07), "CUN": (21.04, -86.87), "HAV": (22.99, -82.41), "BGI": (13.07, -59.49),
    "ANU": (17.14, -61.79), "UVF": (13.73, -60.95), "MBJ": (18.5, -77.91), "PUJ": (18.57, -68.36),
    "GND": (12.0, -61.79), "POS": (10.6, -61.34), "LIM": (-12.02, -77.11), "BOG": (4.7, -74.15),
    "CTG": (10.44, -75.51), "RIO": (-22.81, -43.25), "SAO": (-23.43, -46.47), "BUE": (-34.82, -58.54),
    "SCL": (-33.39, -70.79), "SJO": (9.99, -84.2), "SYD": (-33.95, 151.18), "MEL": (-37.67, 144.84),
    "BNE": (-27.38, 153.12), "PER": (-31.94, 115.97), "AKL": (-37.01, 174.79), "CHC": (-43.49, 172.53),
}


def distance_km(code: str, origin: str = LONDON) -> float | None:
    """Great-circle distance between two places (city or airport codes), or None if unknown."""
    a, b = COORDS.get(city_of(origin)), COORDS.get(city_of(code))
    if not a or not b:
        return None
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return round(2 * 6371 * math.asin(math.sqrt(h)))
