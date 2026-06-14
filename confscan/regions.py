"""Anh xa quoc gia -> khu vuc, va thu tu sap xep Chau Au -> Chau A -> khac."""

EUROPE = {
    "austria", "belgium", "bulgaria", "croatia", "cyprus", "czech republic", "czechia",
    "denmark", "estonia", "finland", "france", "germany", "greece", "hungary",
    "iceland", "ireland", "italy", "latvia", "lithuania", "luxembourg", "malta",
    "netherlands", "the netherlands", "norway", "poland", "portugal", "romania",
    "slovakia", "slovenia", "spain", "sweden", "switzerland", "uk", "united kingdom",
    "england", "scotland", "wales", "northern ireland", "serbia", "ukraine",
    "albania", "bosnia and herzegovina", "north macedonia", "macedonia", "montenegro",
    "moldova", "belarus", "russia", "russian federation", "monaco", "liechtenstein",
    "andorra", "san marino", "kosovo",
}

ASIA = {
    "china", "p.r. china", "pr china", "hong kong", "macau", "macao", "taiwan",
    "japan", "south korea", "korea", "korea, south", "republic of korea", "north korea",
    "vietnam", "viet nam", "thailand", "singapore", "malaysia", "indonesia",
    "philippines", "the philippines", "cambodia", "laos", "myanmar", "brunei",
    "india", "pakistan", "bangladesh", "sri lanka", "nepal", "bhutan", "maldives",
    "mongolia", "kazakhstan", "uzbekistan", "kyrgyzstan", "tajikistan", "turkmenistan",
    "united arab emirates", "uae", "saudi arabia", "qatar", "kuwait", "bahrain",
    "oman", "israel", "jordan", "lebanon", "turkey", "türkiye", "iran", "iraq",
    "azerbaijan", "armenia", "georgia", "yemen", "syria", "palestine", "timor-leste",
}

NORTH_AMERICA = {
    "usa", "united states", "united states of america", "us", "u.s.a.", "u.s.",
    "canada", "mexico", "cuba", "jamaica", "panama", "costa rica", "guatemala",
    "honduras", "nicaragua", "el salvador", "belize", "bahamas", "barbados",
    "dominican republic", "haiti", "trinidad and tobago", "puerto rico",
}

SOUTH_AMERICA = {
    "brazil", "argentina", "chile", "colombia", "peru", "ecuador", "uruguay",
    "paraguay", "bolivia", "venezuela", "guyana", "suriname",
}

OCEANIA = {
    "australia", "new zealand", "fiji", "papua new guinea", "samoa", "guam",
    "new caledonia", "french polynesia",
}

AFRICA = {
    "south africa", "egypt", "morocco", "tunisia", "algeria", "kenya", "nigeria",
    "ghana", "ethiopia", "tanzania", "uganda", "rwanda", "senegal", "cameroon",
    "ivory coast", "cote d'ivoire", "zambia", "zimbabwe", "botswana", "namibia",
    "mauritius", "libya", "sudan", "mozambique", "angola", "madagascar",
}

# Bang cua My / thanh pho hay xuat hien mot minh trong truong place
US_STATES_AND_CITIES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
    "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina",
    "south dakota", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "west virginia", "wisconsin", "wyoming", "washington dc",
    "washington d.c.", "district of columbia", "mexico city",
}

ONLINE_WORDS = {"online", "virtual", "virtual conference", "remote", "hybrid", "internet"}

# Thu tu hien thi theo yeu cau: Chau Au -> Chau A -> con lai
REGION_ORDER = ["Europe", "Asia", "North America", "South America",
                "Oceania", "Africa", "Online", "Unknown"]
REGION_SORT = {r: i for i, r in enumerate(REGION_ORDER)}

_REGION_MAP = {}
for _names, _region in [(EUROPE, "Europe"), (ASIA, "Asia"),
                        (NORTH_AMERICA, "North America"),
                        (US_STATES_AND_CITIES, "North America"),
                        (SOUTH_AMERICA, "South America"),
                        (OCEANIA, "Oceania"), (AFRICA, "Africa"),
                        (ONLINE_WORDS, "Online")]:
    for _n in _names:
        _REGION_MAP[_n] = _region


def country_to_region(country: str) -> str:
    if not country:
        return "Unknown"
    return _REGION_MAP.get(country.strip().lower(), "Unknown")


def split_place(place: str):
    """'Vancouver, Canada' -> ('Vancouver', 'Canada'); 'Online' -> ('', 'Online')."""
    place = (place or "").strip()
    if not place or place.upper() == "TBD":
        return "", ""
    if place.lower() in ONLINE_WORDS:
        return "", place
    parts = [p.strip() for p in place.split(",") if p.strip()]
    if len(parts) == 1:
        return "", parts[0]
    return ", ".join(parts[:-1]), parts[-1]


def region_sort_value(region: str) -> int:
    return REGION_SORT.get(region, len(REGION_ORDER))
