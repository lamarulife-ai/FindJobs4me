"""All Indian states / union territories with major cities, location classification and region scopes."""

from __future__ import annotations

import re

# Ordered by prominence: first entries are the main hubs (used as search cities).
STATE_CITIES: dict[str, list[str]] = {
    "Andhra Pradesh": ["visakhapatnam", "vizag", "vijayawada", "guntur", "tirupati", "nellore", "kurnool", "rajahmundry", "kakinada", "amaravati", "anantapur"],
    "Arunachal Pradesh": ["itanagar", "naharlagun", "pasighat", "tawang"],
    "Assam": ["guwahati", "dibrugarh", "silchar", "jorhat", "tezpur", "nagaon"],
    "Bihar": ["patna", "gaya", "muzaffarpur", "bhagalpur", "darbhanga", "purnia", "purnea", "begusarai", "arrah", "chapra", "chhapra", "hajipur", "munger", "katihar", "saharsa", "siwan", "motihari", "nalanda", "rajgir", "sasaram", "bettiah", "kishanganj", "samastipur", "madhubani", "sitamarhi", "buxar", "jehanabad", "mokama", "bihta", "danapur", "araria"],
    "Chhattisgarh": ["raipur", "bhilai", "bilaspur, chhattisgarh", "durg", "korba", "raigarh", "naya raipur"],
    "Goa": ["panaji", "margao", "vasco da gama", "mapusa", "ponda"],
    "Gujarat": ["ahmedabad", "surat", "vadodara", "rajkot", "gandhinagar", "bhavnagar", "jamnagar", "anand", "gift city", "morbi", "vapi"],
    "Haryana": ["gurugram", "gurgaon", "faridabad", "panipat", "ambala", "karnal", "hisar", "rohtak", "sonipat", "manesar", "panchkula", "dlf cyber city"],
    "Himachal Pradesh": ["shimla", "dharamshala", "solan", "mandi", "baddi", "kullu", "manali"],
    "Jharkhand": ["ranchi", "jamshedpur", "dhanbad", "bokaro", "deoghar", "hazaribagh", "giridih", "ramgarh", "dumka", "chaibasa", "medininagar"],
    "Karnataka": ["bengaluru", "bangalore", "mysuru", "mysore", "mangaluru", "mangalore", "hubballi", "hubli", "belagavi", "belgaum", "dharwad", "davangere", "kalaburagi", "whitefield", "electronic city", "koramangala", "indiranagar", "marathahalli", "hsr layout"],
    "Kerala": ["kochi", "cochin", "thiruvananthapuram", "trivandrum", "kozhikode", "calicut", "thrissur", "kollam", "kannur", "ernakulam", "technopark", "infopark"],
    "Madhya Pradesh": ["indore", "bhopal", "jabalpur", "gwalior", "ujjain", "sagar", "rewa", "satna", "ratlam"],
    "Maharashtra": ["mumbai", "pune", "navi mumbai", "thane", "nagpur", "nashik", "aurangabad, maharashtra", "chhatrapati sambhajinagar", "kolhapur", "solapur", "pimpri", "chinchwad", "hinjewadi", "amravati", "magarpatta", "kharadi", "baner", "powai", "bkc", "airoli"],
    "Manipur": ["imphal", "churachandpur", "thoubal"],
    "Meghalaya": ["shillong", "tura", "jowai"],
    "Mizoram": ["aizawl", "lunglei"],
    "Nagaland": ["kohima", "dimapur", "mokokchung"],
    "Odisha": ["bhubaneswar", "cuttack", "rourkela", "sambalpur", "berhampur", "brahmapur", "puri", "balasore", "jharsuguda", "orissa"],
    "Punjab": ["ludhiana", "amritsar", "jalandhar", "patiala", "mohali", "bathinda", "pathankot", "sas nagar"],
    "Rajasthan": ["jaipur", "jodhpur", "udaipur", "kota", "ajmer", "bikaner", "alwar", "bhiwadi", "sikar"],
    "Sikkim": ["gangtok", "namchi", "gyalshing"],
    "Tamil Nadu": ["chennai", "coimbatore", "madurai", "tiruchirappalli", "trichy", "salem", "tirunelveli", "erode", "vellore", "hosur", "tiruppur", "thanjavur", "sriperumbudur", "omr", "siruseri", "guindy"],
    "Telangana": ["hyderabad", "secunderabad", "warangal", "nizamabad", "karimnagar", "khammam", "hitech city", "gachibowli", "madhapur", "kondapur"],
    "Tripura": ["agartala", "udaipur, tripura", "dharmanagar"],
    "Uttar Pradesh": ["lucknow", "noida", "greater noida", "kanpur", "varanasi", "banaras", "prayagraj", "allahabad", "gorakhpur", "ghaziabad", "agra", "meerut", "bareilly", "aligarh", "moradabad", "jhansi", "ayodhya", "mathura", "saharanpur", "kakori", "sector 62"],
    "Uttarakhand": ["dehradun", "haridwar", "roorkee", "haldwani", "rudrapur", "rishikesh", "uttaranchal"],
    "West Bengal": ["kolkata", "calcutta", "howrah", "siliguri", "durgapur", "asansol", "kharagpur", "haldia", "kalyani", "salt lake", "new town", "bardhaman", "malda", "rajarhat"],
    "Andaman and Nicobar Islands": ["port blair", "andaman", "nicobar"],
    "Chandigarh": ["chandigarh"],
    "Dadra and Nagar Haveli and Daman and Diu": ["daman", "silvassa", "diu", "dadra"],
    "Delhi": ["new delhi", "delhi", "delhi ncr", "ncr", "dwarka", "connaught place", "okhla", "nehru place"],
    "Jammu and Kashmir": ["srinagar", "jammu", "anantnag", "baramulla", "kashmir"],
    "Ladakh": ["leh", "kargil", "ladakh"],
    "Lakshadweep": ["kavaratti", "lakshadweep"],
    "Puducherry": ["puducherry", "pondicherry", "karaikal", "mahe", "yanam"],
}

# Extra aliases that identify a state directly.
_STATE_ALIASES: dict[str, list[str]] = {
    "Jammu and Kashmir": ["j&k", "jammu & kashmir"],
    "Andaman and Nicobar Islands": ["andaman & nicobar"],
    "Dadra and Nagar Haveli and Daman and Diu": ["dadra & nagar haveli", "daman & diu"],
    "Delhi": ["nct of delhi"],
    "Uttarakhand": ["uttaranchal"],
    "Odisha": ["orissa"],
    "Telangana": [],
}

ALL_STATES: list[str] = sorted(STATE_CITIES.keys())

BIHAR_NEARBY_STATES: list[str] = [
    "Bihar", "Jharkhand", "Uttar Pradesh", "West Bengal", "Odisha", "Chhattisgarh",
]

# Dynamic neighboring-state graph so any configured home_state works accurately
STATE_NEIGHBORS: dict[str, tuple[str, ...]] = {
    "Andhra Pradesh": ("Telangana", "Tamil Nadu", "Karnataka", "Odisha", "Chhattisgarh", "Puducherry"),
    "Arunachal Pradesh": ("Assam", "Nagaland"),
    "Assam": ("West Bengal", "Meghalaya", "Tripura", "Mizoram", "Manipur", "Nagaland", "Arunachal Pradesh"),
    "Bihar": ("Jharkhand", "Uttar Pradesh", "West Bengal", "Odisha", "Chhattisgarh"),
    "Chhattisgarh": ("Madhya Pradesh", "Maharashtra", "Telangana", "Andhra Pradesh", "Odisha", "Jharkhand", "Uttar Pradesh"),
    "Delhi": ("Haryana", "Uttar Pradesh", "Rajasthan", "Chandigarh", "Uttarakhand"),
    "Goa": ("Maharashtra", "Karnataka"),
    "Gujarat": ("Maharashtra", "Madhya Pradesh", "Rajasthan", "Dadra and Nagar Haveli and Daman and Diu"),
    "Haryana": ("Delhi", "Punjab", "Himachal Pradesh", "Uttarakhand", "Uttar Pradesh", "Rajasthan", "Chandigarh"),
    "Himachal Pradesh": ("Punjab", "Haryana", "Uttarakhand", "Jammu and Kashmir", "Ladakh", "Chandigarh"),
    "Jharkhand": ("Bihar", "West Bengal", "Odisha", "Chhattisgarh", "Uttar Pradesh"),
    "Karnataka": ("Maharashtra", "Goa", "Kerala", "Tamil Nadu", "Andhra Pradesh", "Telangana"),
    "Kerala": ("Tamil Nadu", "Karnataka", "Puducherry"),
    "Madhya Pradesh": ("Uttar Pradesh", "Chhattisgarh", "Maharashtra", "Gujarat", "Rajasthan"),
    "Maharashtra": ("Gujarat", "Madhya Pradesh", "Chhattisgarh", "Telangana", "Karnataka", "Goa"),
    "Manipur": ("Nagaland", "Assam", "Mizoram"),
    "Meghalaya": ("Assam", "West Bengal"),
    "Mizoram": ("Assam", "Manipur", "Tripura"),
    "Nagaland": ("Arunachal Pradesh", "Assam", "Manipur"),
    "Odisha": ("West Bengal", "Jharkhand", "Chhattisgarh", "Andhra Pradesh", "Bihar"),
    "Punjab": ("Haryana", "Himachal Pradesh", "Rajasthan", "Jammu and Kashmir", "Chandigarh"),
    "Rajasthan": ("Punjab", "Haryana", "Uttar Pradesh", "Madhya Pradesh", "Gujarat", "Delhi"),
    "Sikkim": ("West Bengal", "Assam"),
    "Tamil Nadu": ("Kerala", "Karnataka", "Andhra Pradesh", "Puducherry"),
    "Telangana": ("Andhra Pradesh", "Karnataka", "Maharashtra", "Chhattisgarh"),
    "Tripura": ("Assam", "Mizoram"),
    "Uttar Pradesh": ("Uttarakhand", "Himachal Pradesh", "Haryana", "Delhi", "Rajasthan", "Madhya Pradesh", "Chhattisgarh", "Jharkhand", "Bihar"),
    "Uttarakhand": ("Himachal Pradesh", "Haryana", "Uttar Pradesh", "Delhi"),
    "West Bengal": ("Bihar", "Jharkhand", "Odisha", "Sikkim", "Assam"),
    "Chandigarh": ("Punjab", "Haryana", "Himachal Pradesh", "Delhi"),
    "Jammu and Kashmir": ("Himachal Pradesh", "Punjab", "Ladakh"),
    "Ladakh": ("Jammu and Kashmir", "Himachal Pradesh"),
    "Puducherry": ("Tamil Nadu", "Kerala", "Andhra Pradesh"),
}


def neighbors_for_state(home_state: str) -> set[str]:
    """Return neighboring Indian states for a specific Indian state (empty when All India Equal)."""
    st = (home_state or "").strip()
    return set(STATE_NEIGHBORS.get(st, ()))


SCOPE_ALL = "All India"
HOME_STATE_EQUAL = "All India (Equal)"
INDIA_REGION_SCOPES: list[str] = [SCOPE_ALL, *ALL_STATES]

_FOREIGN = (
    "united states", "usa", "u.s.", "germany", "united kingdom", "london", "canada",
    "australia", "brazil", "latam", "europe", "singapore", "dubai", "uae", "philippines",
    "pakistan", "scotland", "new york", ", ny", ", tx", ", ca", "france", "japan", "netherlands",
    "salt lake city", "berlin", "munich", "amsterdam", "dublin", "ireland", "toronto",
    "vancouver", "sydney", "san francisco", "seattle", "boston", "chicago", "austin",
    "zurich", "madrid", "barcelona", "tokyo",
)

_US_STATE_SUFFIX_RX = re.compile(r",\s*(?:ut|wa|ma|il|co)\b")
_GLOBAL_REMOTE_RX = re.compile(r"\b(?:worldwide|anywhere|apac|asia|global|international)\b|\bist\b", re.I)

_ALL_INDIA_HINTS = ("india", "pan india", "pan-india", "anywhere in india", "all india")


def _has(word: str, text: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", text) is not None


def _foreign_hit(lower: str) -> bool:
    for f in _FOREIGN:
        token = f.strip(", ")
        if f.isalpha():
            if _has(token, lower):
                return True
        elif f in lower:
            return True
    return bool(_US_STATE_SUFFIX_RX.search(lower))


def _classify_single_location(location_text: str) -> str | None:
    lower = location_text.lower().strip()
    if not lower:
        return None

    # 1) Explicit Indian state names / aliases (most reliable)
    for state in STATE_CITIES:
        if _has(state.lower(), lower):
            return state
        for alias in _STATE_ALIASES.get(state, []):
            if _has(alias, lower):
                return state

    has_india_hint = any(_has(h, lower) for h in _ALL_INDIA_HINTS)

    # 2) Reject explicitly foreign locations unless 'india' is also explicitly named
    if not has_india_hint and _foreign_hit(lower):
        return None

    # 3) Known cities, IT corridors and neighborhoods
    for state, cities in STATE_CITIES.items():
        for city in cities:
            if _has(city, lower):
                return state

    # 4) Just 'India' (e.g. remote India)
    if has_india_hint:
        return "Other India"

    return None


def classify_indian_region(location_text: str) -> str | None:
    """Return the Indian state / UT of a location string, 'Other India', or None if not India."""
    if not location_text:
        return None
    text = str(location_text).strip()
    if not text:
        return None
    # Mixed multi-location strings like "New York, NY / Bengaluru" -> evaluate each part
    if re.search(r"[/|;]", text):
        parts = [p.strip() for p in re.split(r"[/|;]", text) if p.strip()]
        results = [_classify_single_location(part) for part in parts]
        for region in results:
            if region not in (None, "Other India"):
                return region
        if "Other India" in results:
            return "Other India"
        return None
    return _classify_single_location(text)


def is_global_remote_location(location_text: str) -> bool:
    """True for India-eligible global remote locations (Worldwide, Anywhere, APAC, Asia, IST)."""
    return bool(_GLOBAL_REMOTE_RX.search(location_text or ""))


def matches_india_scope_or_global_remote(location_text: str, work_mode: str, region_scope: str) -> bool:
    """India-scope match that also keeps India-eligible global remote roles (Worldwide/Anywhere/APAC/IST)."""
    if matches_region_scope(location_text, region_scope):
        return True
    if "remote" not in f"{work_mode or ''} {location_text or ''}".lower():
        return False
    return is_global_remote_location(location_text)


def matches_region_scope(location_text: str, region_scope: str) -> bool:
    """True only for Indian locations that satisfy the chosen scope."""
    region = classify_indian_region(location_text)
    if region is None:
        return False
    scope = (region_scope or SCOPE_ALL).strip()
    if scope in (SCOPE_ALL, HOME_STATE_EQUAL, ""):
        return True
    if scope in STATE_CITIES:
        return region == scope
    return scope.lower() in location_text.lower()


def states_for_scope(region_scope: str) -> list[str]:
    scope = (region_scope or SCOPE_ALL).strip()
    if scope in STATE_CITIES:
        return [scope]
    return []


def search_cities_for_scope(region_scope: str, per_state: int = 1) -> list[str]:
    """City names (title-cased) used for city-based portals (Internshala, Freshersworld...)."""
    scope = (region_scope or SCOPE_ALL).strip()
    if scope in (SCOPE_ALL, HOME_STATE_EQUAL, ""):
        return ["Bengaluru", "Hyderabad", "Pune", "Delhi", "Mumbai", "Chennai", "Kolkata", "Ahmedabad"]
    out: list[str] = []
    for st in states_for_scope(scope):
        out.extend(c.title() for c in STATE_CITIES[st][:per_state])
    return out


def linkedin_locations_for_scope(region_scope: str, custom_location: str = "") -> list[str]:
    scope = (region_scope or SCOPE_ALL).strip()
    if scope in (SCOPE_ALL, HOME_STATE_EQUAL, ""):
        locs = [
            "India",
            "Karnataka, India",
            "Maharashtra, India",
            "Telangana, India",
            "Delhi, India",
            "Tamil Nadu, India",
            "Uttar Pradesh, India",
            "West Bengal, India",
            "Gujarat, India",
        ]
    else:
        locs = [f"{st}, India" for st in states_for_scope(scope)] or ["India"]
    custom = (custom_location or "").strip()
    if custom and classify_indian_region(custom) not in (None, "Other India") and matches_region_scope(custom, scope):
        formatted = custom if "india" in custom.lower() else f"{custom}, India"
        if formatted.lower() not in {name.lower() for name in locs}:
            locs.insert(0, formatted)
    return locs
