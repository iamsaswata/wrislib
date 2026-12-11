from __future__ import annotations

import difflib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..exceptions import AmbiguousLocationError, LocationNotFoundError

_PUNCTUATION_RE = re.compile(r"[.,\-/'()]")
_WHITESPACE_RE = re.compile(r"\s+")
_DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "locations_gw.json"

_SEARCH_COLUMNS = ["level", "name", "state", "state_code", "district_ids"]
_STATE_FRAME_COLUMNS = ["state", "state_code", "district_count"]
_DISTRICT_FRAME_COLUMNS = ["district", "state", "state_code", "district_ids"]


@dataclass(frozen=True)
class DistrictRecord:
    name: str
    state: str
    state_code: str
    ids: tuple[int, ...]
    raw_names: tuple[str, ...]


@dataclass(frozen=True)
class StateRecord:
    state_code: str
    state: str
    districts: tuple[DistrictRecord, ...]


def normalize_name(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = stripped.lower().replace("&", " and ")
    depunct = _PUNCTUATION_RE.sub(" ", lowered)
    return _WHITESPACE_RE.sub(" ", depunct).strip()


STATE_ALIASES: dict[str, str] = {
    "orissa": "odisha",
    "uttaranchal": "uttarakhand",
    "pondicherry": "puducherry",
    "nct of delhi": "delhi",
    "new delhi": "delhi",
    "andaman and nicobar islands": "andaman and nicobar",
    "andaman nicobar": "andaman and nicobar",
    "dadra and nagar haveli and daman and diu": "dadra and nagar haveli",
    "dadra nagar haveli": "dadra and nagar haveli",
    "jammu kashmir": "jammu and kashmir",
    "j and k": "jammu and kashmir",
    "chattisgarh": "chhattisgarh",
}

DISTRICT_ALIASES: dict[str, str] = {
    "24 parganas north": "north 24 parganas",
    "24 parganas south": "south 24 parganas",
    "agar": "agar malwa",
    "ahilyanagar": "ahmadnagar",
    "ahmadabad": "ahmedabad",
    "ahmednagar": "ahmadnagar",
    "ajitgarh": "mohali",
    "ali rajpur": "alirajpur",
    "alipur duar": "alipurduar",
    "alleppey": "alappuzha",
    "ambedkarnagar": "ambedkar nagar",
    "amdavad": "ahmedabad",
    "amethi": "amethi c s m nagar",
    "amraoti": "amravati",
    "amroha": "jyotiba phule nagar",
    "anakapalli": "anakapalle",
    "anantapuramu": "anantapur",
    "ananthapur": "anantapur",
    "ananthapuramu": "anantapur",
    "angul": "anugul",
    "arvalli": "aravalli",
    "ashoknagar": "ashok nagar",
    "asifabad": "kumuram bheem",
    "badaun": "budaun",
    "badayun": "budaun",
    "badwani": "barwani",
    "bagalkot": "bagalkote",
    "bagpat": "baghpat",
    "balasore": "baleshwar",
    "baleswar": "baleshwar",
    "baloda bazar": "balodabazar",
    "baloda bazar bhatapara": "balodabazar",
    "balodabazar bhatapara": "balodabazar",
    "balrampur ramanujganj": "balrampur",
    "banaras": "varanasi",
    "banas kantha": "banaskantha",
    "bandipore": "bandipora",
    "bandipura": "bandipora",
    "bara banki": "barabanki",
    "baragarh": "bargarh",
    "baramulla": "baramula",
    "bardhaman": "barddhaman",
    "baroda": "vadodara",
    "bellary": "ballari",
    "benaras": "varanasi",
    "benares": "varanasi",
    "bengaluru rural": "bangalore rural",
    "bengaluru south": "ramanagar",
    "bengaluru urban": "bangalore urban",
    "bhabua": "kaimur",
    "bhadradri kothagudem": "bhadradri",
    "bhagat singh nagar": "nawanshahr bhagat singh nagar",
    "bhatinda": "bathinda",
    "bhilsa": "vidisha",
    "bhir": "beed",
    "bhupalapally": "bhupalpally",
    "bid": "beed",
    "bishenpur": "bishnupur",
    "bolangir": "balangir",
    "bombay": "mumbai city",
    "bombay city": "mumbai city",
    "bombay suburban": "mumbai suburban",
    "boudh": "baudh",
    "broach": "bharuch",
    "bulandshahar": "buland shahar",
    "bulandshahr": "buland shahar",
    "buldhana": "buldana",
    "bulsar": "valsad",
    "burdwan": "barddhaman",
    "calicut": "kozhikode",
    "cannanore": "kannur",
    "cape comorin": "kanyakumari",
    "cawnpore": "kanpur nagar",
    "central delhi": "central",
    "chamarajanagar": "chamarajanagara",
    "chamrajanagar": "chamarajanagara",
    "chamrajnagar": "chamarajanagara",
    "chanda": "chandrapur",
    "chhatrapati sambhaji nagar": "aurangabad",
    "chhatrapati sambhajinagar": "aurangabad",
    "chhattarpur": "chhatarpur",
    "chhota udepur": "chhota udaipur",
    "chhotaudepur": "chhota udaipur",
    "chicacole": "srikakulam",
    "chickmagalur": "chikkamagaluru",
    "chidambaranar": "thoothukudi tuticorin",
    "chikballapur": "chikkaballapura",
    "chikballapura": "chikkaballapura",
    "chikkaballapur": "chikkaballapura",
    "chikkamagalur": "chikkamagaluru",
    "chikmagalur": "chikkamagaluru",
    "chitaldrug": "chitradurga",
    "chitorgarh": "chittorgarh",
    "chittaurgarh": "chittorgarh",
    "chittor": "chittorgarh",
    "chota udaipur": "chhota udaipur",
    "chota udepur": "chhota udaipur",
    "cochin": "ernakulam",
    "conjeevaram": "kancheepuram",
    "conjeeveram": "kancheepuram",
    "coochbehar": "cooch behar",
    "cutch": "kachchh",
    "dadra nagar haveli": "dadra and nagar haveli",
    "dahod": "dohad",
    "dakshin 24 parganas": "south 24 parganas",
    "dakshin bastar dantewada": "dantewada",
    "dakshina kannada": "dakshin kannada",
    "dangs": "dang",
    "dantewara": "dantewada",
    "darjeeling": "darjiling",
    "davangere": "davanagere",
    "dehra dun": "dehradun",
    "deogarh": "debagarh",
    "devbhoomi dwarka": "devbhumi dwarka",
    "dharashiv": "osmanabad",
    "dharwar": "dharwad",
    "dhaulpur": "dholpur",
    "dhulia": "dhule",
    "drug": "durg",
    "east bardhaman": "purba bardhaman",
    "east burdwan": "purba bardhaman",
    "east champaran": "purba champaran",
    "east delhi": "east",
    "east khandesh": "jalgaon",
    "east midnapore": "east medinipur",
    "east singhbhum": "purbi singhbhum",
    "faizabad": "ayodhya",
    "ferozabad": "firozabad",
    "ferozpur": "ferozepur",
    "firozepur": "ferozepur",
    "firozpur": "ferozepur",
    "gadwal": "jogulamba gadwal",
    "gandhi nagar": "gandhinagar",
    "gariyaband": "gariaband",
    "gaurela pendra marwahi": "gaurella pendra marwahi",
    "gautam budh nagar": "g b nagar",
    "gautambuddha nagar": "g b nagar",
    "gb nagar": "g b nagar",
    "gondiya": "gondia",
    "hanamkonda": "warangal urban",
    "hanumakonda": "warangal urban",
    "haora": "howrah",
    "hardwar": "haridwar",
    "hazaribagh": "hazaribag",
    "hissar": "hisar",
    "idikki": "idukki",
    "j p nagar": "jyotiba phule nagar",
    "jagatsinghpur": "jagatsinghapur",
    "jagtial": "jagityal",
    "jahanabad": "jehanabad",
    "jajpur": "jajapur",
    "jalor": "jalore",
    "jayashankar": "bhupalpally",
    "jayashankar bhupalapally": "bhupalpally",
    "jayashankar bhupalpally": "bhupalpally",
    "jp nagar": "jyotiba phule nagar",
    "jubbulpore": "jabalpur",
    "jullundur": "jalandhar",
    "junagarh": "junagadh",
    "kabirdham kawardha": "kabirdham",
    "kadapa": "cuddapah",
    "kaimur bhabua": "kaimur",
    "kaira": "kheda",
    "kamarajar": "virudhunagar",
    "kamrup rural": "kamrup",
    "kanchipuram": "kancheepuram",
    "kanniyakumari": "kanyakumari",
    "kanpur": "kanpur nagar",
    "kanpur urban": "kanpur nagar",
    "kanya kumari": "kanyakumari",
    "karikal": "karaikal",
    "kasargod": "kasaragod",
    "kashi": "varanasi",
    "kausambi": "kaushambi",
    "kawardha": "kabirdham",
    "kendrapada": "kendrapara",
    "keonjhar": "kendujhar",
    "khandwa": "east nimar",
    "khargon": "west nimar",
    "khargone": "west nimar",
    "khurda": "khordha",
    "kistna": "krishna",
    "koch bihar": "cooch behar",
    "kochbihar": "cooch behar",
    "kochi": "ernakulam",
    "koderma": "kodarma",
    "kolaba": "raigad",
    "komaram bheem": "kumuram bheem",
    "komaram bheem asifabad": "kumuram bheem",
    "konaseema": "kona seema",
    "korea": "koriya",
    "kotah": "kota",
    "kothagudem": "bhadradri",
    "kovai": "coimbatore",
    "kulaba": "raigad",
    "kulu": "kullu",
    "kumuram bheem asifabad": "kumuram bheem",
    "kushi nagar": "kushinagar",
    "kusinagar": "kushinagar",
    "kutch": "kachchh",
    "lahaul and spiti": "lahul and spiti",
    "lakhimpur kheri": "kheri",
    "madhipura": "madhepura",
    "madras": "chennai",
    "madura": "madurai",
    "mahaboobnagar": "mahbubnagar",
    "mahabubnagar": "mahbubnagar",
    "mahamaya nagar": "hathras",
    "mahamayanagar": "hathras",
    "mahbubabad": "mahabubabad",
    "mahendergarh": "mahendragarh",
    "mahrajganj": "maharajganj",
    "malda": "maldah",
    "malkanagiri": "malkangiri",
    "mandasor": "mandsaur",
    "mangalore": "dakshin kannada",
    "mangaluru": "dakshin kannada",
    "manipur north": "senapati",
    "maunath bhanjan": "mau",
    "maunathbhanjan": "mau",
    "medchal malkajgiri": "medchal",
    "medinipur": "mednipur",
    "mehsana": "mahesana",
    "mewat": "nuh",
    "midnapore": "mednipur",
    "midnapur": "mednipur",
    "mikir hills": "karbi anglong",
    "mohindergarh": "mahendragarh",
    "monghyr": "munger",
    "morigaon": "marigaon",
    "muktsar": "shri muktsar sahib",
    "mulug": "mulugu",
    "mumbai": "mumbai city",
    "muttra": "mathura",
    "muzaffar nagar": "muzaffarnagar",
    "mysuru": "mysore",
    "nabarangpur": "nabarangapur",
    "nadiad": "kheda nadiad",
    "nagapatnam": "nagapattinam",
    "nagar kurnool": "nagarkurnool",
    "naini tal": "nainital",
    "narmadapuram": "hoshangabad",
    "narsinghpur": "narsimhapur",
    "narsingpur": "narsimhapur",
    "nasik": "nashik",
    "nawadah": "nawada",
    "nawanshahr": "nawan shahr",
    "nawapara": "nuapada",
    "nawarangpur": "nabarangapur",
    "negapatam": "nagapattinam",
    "nellai": "tirunelveli",
    "nilgiri": "nilgiris",
    "nimach": "neemuch",
    "north and middle andaman": "north middle andaman",
    "north bastar kanker": "kanker",
    "north canara": "uttara kannada",
    "north east delhi": "north east",
    "north kanara": "uttara kannada",
    "north lakhimpur": "lakhimpur",
    "north twenty four parganas": "north 24 parganas",
    "north west delhi": "north west",
    "northeast": "north east",
    "northeast delhi": "north east",
    "northwest": "north west",
    "northwest delhi": "north west",
    "nowgong": "nagaon",
    "nowrangpur": "nabarangapur",
    "nuapara": "nuapada",
    "ongole": "prakasam",
    "ootacamund": "nilgiris",
    "ooty": "nilgiris",
    "padrauna": "kushinagar",
    "pakaur": "pakur",
    "palamu": "palamau",
    "palghat": "palakkad",
    "panch mahal": "panchmahals",
    "panch mahals": "panchmahals",
    "panchmahal": "panchmahals",
    "partabgarh": "pratapgarh",
    "parvathipuram manyam": "parvathipuram",
    "paschim barddhaman": "paschim bardhaman",
    "paschim burdwan": "paschim bardhaman",
    "paschim champaran": "pashchim champaran",
    "paschim medinipur": "west medinipur",
    "paschim midnapore": "west medinipur",
    "paschim nimar": "west nimar",
    "paschim singhbhum": "pashchimi singhbhum",
    "pashchim medinipur": "west medinipur",
    "pashchim singhbhum": "paschim singbhum",
    "pasumpon": "sivaganga",
    "peddapalli": "peddapally",
    "periyar": "erode",
    "phulabani": "kandhamal",
    "phulbani": "kandhamal",
    "pondicherry": "puducherry",
    "poona": "pune",
    "poonch": "punch",
    "prakasham": "prakasam",
    "prayagraj": "praygraj",
    "pudukottai": "pudukkottai",
    "purba barddhaman": "purba bardhaman",
    "purba burdwan": "purba bardhaman",
    "purba medinipur": "east medinipur",
    "purba midnapore": "east medinipur",
    "purba singhbhum": "purbi singhbhum",
    "purbi champaran": "purba champaran",
    "purnea": "purnia",
    "purulia": "puruliya",
    "purvi champaran": "purba champaran",
    "quilon": "kollam",
    "rae bareli": "raibareli",
    "raebareli": "raibareli",
    "rai bareli": "raibareli",
    "raj samand": "rajsamand",
    "rajanna sircilla": "sircilla",
    "rajanna siricilla": "sircilla",
    "rajouri": "rajauri",
    "rama bai nagar": "kanpur dehat",
    "ramabai nagar": "kanpur dehat",
    "ramanagara": "ramanagar",
    "ramanagaram": "ramanagar",
    "ramnad": "ramanathapuram",
    "ranga reddi": "ranga reddy",
    "rangareddi": "ranga reddy",
    "riasi": "reasi",
    "ribhoi": "ri bhoi",
    "roopnagar": "ropar",
    "rupnagar": "ropar",
    "s a s nagar": "mohali",
    "s b s nagar": "nawan shahr",
    "s p s r nellore": "nellore",
    "sabar kantha": "sabarkantha",
    "sahibganj": "sahebganj",
    "sambhajinagar": "aurangabad",
    "sangareddi": "sanga reddy",
    "sangareddy": "sanga reddy",
    "sant kabeer nagar": "sant kabir nagar",
    "sant kabirnagar": "sant kabir nagar",
    "sant ravidas nagar bhadohi": "bhadohi",
    "sarguja": "surguja",
    "sas nagar": "sahibzada ajit singh nagar",
    "saugor": "sagar",
    "sawaimadhopur": "sawai madhopur",
    "seraikela kharsawan": "saraikela",
    "shaheed bhagat singh nagar": "sbs nagar",
    "shahid bhagat singh nagar": "nawan shahr",
    "shahjahanpur": "shahjhanpur",
    "shekhpura": "sheikhpura",
    "shimoga": "shivamogga",
    "sholapur": "solapur",
    "shravasti": "shrawasti",
    "shri ganganagar": "ganganagar",
    "sibsagar": "sivsagar",
    "siddharth nagar": "siddharthnagar",
    "sidharthnagar": "siddharthnagar",
    "sindhudurg": "sindudurg",
    "siricilla": "sircilla",
    "sirmour": "sirmaur",
    "sirmur": "sirmaur",
    "sivagangai": "sivaganga",
    "sivasagar": "sivsagar",
    "sonebhadra": "sonbhadra",
    "sonepat": "sonipat",
    "sonepur": "sonapur",
    "south bastar dantewada": "dantewada",
    "south canara": "dakshin kannada",
    "south delhi": "south",
    "south kanara": "dakshin kannada",
    "south twenty four parganas": "south 24 parganas",
    "south west delhi": "south west",
    "southwest": "south west",
    "southwest delhi": "south west",
    "spsr nellore": "nellore",
    "sravasti": "shrawasti",
    "sri ganganagar": "ganganagar",
    "sri muktsar sahib": "shri muktsar sahib",
    "sri potti sriramulu nellore": "nellore",
    "sribhumi": "karimganj",
    "sriganganagar": "ganganagar",
    "subarnapur": "sonapur",
    "sundergarh": "sundargarh",
    "surendra nagar": "surendranagar",
    "tanjore": "thanjavur",
    "taran taran": "tarn taran",
    "tarntaran": "tarn taran",
    "thana": "thane",
    "the dangs": "dang",
    "the nilgiris": "nilgiris",
    "thiruchirappalli": "thiruchirapalli",
    "thirunelveli": "tirunelveli",
    "thiruppur": "tiruppur",
    "thiruvallur": "tiruvallur",
    "thiruvannamalai": "tiruvannamalai",
    "thiruvarur": "tiruvarur",
    "thoothukkudi": "thoothukudi tuticorin",
    "thoothukudi": "thoothukudi tuticorin",
    "tinnevelly": "tirunelveli",
    "tiruchirapalli": "thiruchirapalli",
    "tirupur": "tiruppur",
    "trichinopoly": "thiruchirapalli",
    "trichy": "tiruchirappalli",
    "trivandrum": "thiruvananthapuram",
    "tumakuru": "tumkur",
    "udhagamandalam": "nilgiris",
    "udhamsingh nagar": "udham singh nagar",
    "udipi": "udupi",
    "umballa": "ambala",
    "unao": "unnao",
    "us nagar": "udham singh nagar",
    "usmanabad": "osmanabad",
    "uttar 24 parganas": "north 24 parganas",
    "uttar bastar kanker": "kanker",
    "uttar kannada": "uttara kannada",
    "vicarabad": "vikarabad",
    "vijayanagar": "vijayanagara",
    "vijayanagaram": "vizianagaram",
    "vijayapura": "vijayapur",
    "vishakhapatnam": "visakhapatnam",
    "vizag": "visakhapatnam",
    "vizagapatam": "visakhapatnam",
    "vizianagram": "vizianagaram",
    "waltair": "visakhapatnam",
    "wanaparti": "wanaparthy",
    "warangal": "warangal rural",
    "west bardhaman": "paschim bardhaman",
    "west burdwan": "paschim bardhaman",
    "west champaran": "pashchim champaran",
    "west delhi": "west",
    "west midnapore": "west medinipur",
    "west singhbhum": "pashchimi singhbhum",
    "wynad": "wayanad",
    "y s r": "cuddapah",
    "y s r kadapa": "cuddapah",
    "yadadri bhuvanagiri": "yadadri",
    "yadagiri": "yadgir",
    "yadgiri": "yadgir",
    "yamuna nagar": "yamunanagar",
    "yeotmal": "yavatmal",
    "ysr": "cuddapah",
    "ysr district": "cuddapah",
    "ysr kadapa": "cuddapah",
}

_SCOPED_DISTRICT_ALIASES: dict[str, tuple[str, str]] = {
    "balrampur ramanujganj": ("chhattisgarh", "balrampur"),
    "chhatrapati sambhaji nagar": ("maharashtra", "aurangabad"),
    "chhatrapati sambhajinagar": ("maharashtra", "aurangabad"),
    "sambhajinagar": ("maharashtra", "aurangabad"),
    "vijayapura": ("karnataka", "vijayapur"),
}

VARIANT_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("chhattisgarh", ("rajnandgaon", "rajnadgaon")),
    ("gujarat", ("kheda", "kheda nadiad")),
    ("gujarat", ("mahesana", "mehana")),
    ("haryana", ("gurugram", "gurgaon")),
    ("jharkhand", ("pashchimi singhbhum", "paschim singbhum")),
    ("karnataka", ("ballari", "ballari bellary")),
    ("karnataka", ("belagavi", "belgaum")),
    ("karnataka", ("vijayapur", "bijapur")),
    ("karnataka", ("kodagu", "coorg")),
    ("karnataka", ("kalaburagi", "gulbarga")),
    ("kerala", ("thrissur", "trichur")),
    ("maharashtra", ("amravati", "amaravati")),
    ("punjab", ("mohali", "sahibzada ajit singh nagar")),
    ("punjab", ("shri muktsar sahib", "mukatsar")),
    ("punjab", ("nawan shahr", "nawanshahr bhagat singh nagar", "sbs nagar")),
    ("rajasthan", ("jhunjhunu", "jhunjhunun")),
    ("tamil nadu", ("tiruchirappalli", "thiruchirapalli")),
    ("tamil nadu", ("thoothukudi tuticorin", "tuticorin")),
    ("tamil nadu", ("viluppuram", "villupuram")),
    ("telangana", ("ranga reddy", "rangareddy")),
    ("uttar pradesh", ("praygraj", "allahabad")),
    ("uttar pradesh", ("gautam buddha nagar", "g b nagar")),
    ("uttar pradesh", ("bhadohi", "sant ravidas nagar")),
    ("west bengal", ("kolkata", "calcutta")),
    ("west bengal", ("hooghly", "hugli")),
    ("west bengal", ("dakshin dinajpur", "south dinajpur")),
    ("west bengal", ("uttar dinajpur", "north dinajpur")),
)


def _pick_primary_record(records: tuple[DistrictRecord, ...], raw_query: str) -> DistrictRecord:
    lowered = raw_query.strip().lower()
    for record in records:
        if record.name.strip().lower() == lowered:
            return record
    return records[0]


def _format_suggestions(
    key: str,
    candidates: dict[str, str],
    limit: int = 3,
) -> str:
    matches = difflib.get_close_matches(key, list(candidates.keys()), n=limit, cutoff=0.6)
    seen: list[str] = []
    for match in matches:
        display = candidates[match]
        if display not in seen:
            seen.append(display)
    if not seen:
        return ""
    return f" Did you mean: {', '.join(seen)}?"


class LocationRegistry:
    def __init__(self, data_path: Path | str | None = None) -> None:
        self._data_path: Path = Path(data_path) if data_path is not None else _DEFAULT_DATA_PATH
        self._loaded: bool = False
        self._states: tuple[StateRecord, ...] = ()
        self._states_by_norm: dict[str, StateRecord] = {}
        self._states_by_code: dict[str, StateRecord] = {}
        self._districts: tuple[DistrictRecord, ...] = ()
        self._districts_by_state_and_norm: dict[tuple[str, str], tuple[DistrictRecord, ...]] = {}
        self._districts_by_norm: dict[str, tuple[DistrictRecord, ...]] = {}
        self._variant_lookup: dict[tuple[str, str], tuple[str, ...]] = {}

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._data_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        states: list[StateRecord] = []
        states_by_norm: dict[str, StateRecord] = {}
        states_by_code: dict[str, StateRecord] = {}
        all_districts: list[DistrictRecord] = []
        by_state_and_norm: dict[tuple[str, str], list[DistrictRecord]] = {}
        by_norm: dict[str, list[DistrictRecord]] = {}

        for state_entry in payload.get("states", []):
            state_name = str(state_entry["state"])
            state_code = str(state_entry["state_code"])
            state_norm = normalize_name(state_name)
            state_districts: list[DistrictRecord] = []

            for district_entry in state_entry.get("districts", []):
                district_name = str(district_entry["name"])
                ids = tuple(int(item) for item in district_entry.get("ids", ()))
                raw_names = tuple(
                    str(item) for item in district_entry.get("raw_names", (district_name,))
                )
                record = DistrictRecord(
                    name=district_name,
                    state=state_name,
                    state_code=state_code,
                    ids=ids,
                    raw_names=raw_names,
                )
                state_districts.append(record)
                all_districts.append(record)
                district_norm = normalize_name(district_name)
                by_state_and_norm.setdefault((state_norm, district_norm), []).append(record)
                by_norm.setdefault(district_norm, []).append(record)

            state_record = StateRecord(
                state_code=state_code,
                state=state_name,
                districts=tuple(state_districts),
            )
            states.append(state_record)
            states_by_norm[state_norm] = state_record
            states_by_code[state_code] = state_record

        variant_lookup: dict[tuple[str, str], tuple[str, ...]] = {}
        for state_norm, group in VARIANT_GROUPS:
            for member in group:
                variant_lookup[(state_norm, member)] = group

        self._states = tuple(states)
        self._states_by_norm = states_by_norm
        self._states_by_code = states_by_code
        self._districts = tuple(all_districts)
        self._districts_by_state_and_norm = {
            key: tuple(records) for key, records in by_state_and_norm.items()
        }
        self._districts_by_norm = {
            key: tuple(records) for key, records in by_norm.items()
        }
        self._variant_lookup = variant_lookup
        self._loaded = True

    def list_states(self) -> list[StateRecord]:
        self._ensure_loaded()
        return list(self._states)

    def list_districts(self, state: str | None = None) -> list[DistrictRecord]:
        self._ensure_loaded()
        if state is None:
            return list(self._districts)
        state_record = self.resolve_state(state)
        return list(state_record.districts)

    def resolve_state(self, state: str) -> StateRecord:
        self._ensure_loaded()
        key = normalize_name(state)
        if key in self._states_by_norm:
            return self._states_by_norm[key]

        alias_target = STATE_ALIASES.get(key)
        if alias_target is not None and alias_target in self._states_by_norm:
            return self._states_by_norm[alias_target]

        stripped = state.strip()
        if stripped in self._states_by_code:
            return self._states_by_code[stripped]

        candidates: dict[str, str] = {
            norm: record.state for norm, record in self._states_by_norm.items()
        }
        for alias, target in STATE_ALIASES.items():
            if target in self._states_by_norm:
                candidates[alias] = self._states_by_norm[target].state

        suggestion = _format_suggestions(key, candidates)
        raise LocationNotFoundError(f"Unknown state {state!r}.{suggestion}")

    def _lookup_in_state(
        self,
        state_norm: str,
        key: str,
    ) -> tuple[DistrictRecord, ...]:
        direct = self._districts_by_state_and_norm.get((state_norm, key))
        if direct:
            return direct

        scoped = _SCOPED_DISTRICT_ALIASES.get(key)
        if scoped is not None:
            if scoped[0] == state_norm:
                return self._districts_by_state_and_norm.get(scoped, ())
            return ()

        alias_target = DISTRICT_ALIASES.get(key)
        if alias_target is not None:
            return self._districts_by_state_and_norm.get((state_norm, alias_target), ())

        return ()

    def resolve_district(
        self,
        district: str,
        state: str | None = None,
    ) -> DistrictRecord:
        self._ensure_loaded()
        key = normalize_name(district)

        if state is not None:
            state_record = self.resolve_state(state)
            state_norm = normalize_name(state_record.state)
            matched = self._lookup_in_state(state_norm, key) if key else ()
            if matched:
                return _pick_primary_record(matched, district)

            candidates: dict[str, str] = {
                normalize_name(rec.name): rec.name for rec in state_record.districts
            }
            for alias, target in DISTRICT_ALIASES.items():
                if (state_norm, target) in self._districts_by_state_and_norm:
                    candidates[alias] = self._districts_by_state_and_norm[(state_norm, target)][0].name
            suggestion = _format_suggestions(key, candidates)
            raise LocationNotFoundError(
                f"Unknown district {district!r} in state {state_record.state!r}.{suggestion}"
            )

        matched: tuple[DistrictRecord, ...] = ()
        if key:
            direct = self._districts_by_norm.get(key)
            if direct:
                matched = direct
            elif key in _SCOPED_DISTRICT_ALIASES:
                matched = self._districts_by_state_and_norm.get(_SCOPED_DISTRICT_ALIASES[key], ())
            elif key in DISTRICT_ALIASES:
                matched = self._districts_by_norm.get(DISTRICT_ALIASES[key], ())

        if not matched:
            candidates = {
                norm: records[0].name for norm, records in self._districts_by_norm.items()
            }
            for alias, target in DISTRICT_ALIASES.items():
                if target in self._districts_by_norm:
                    candidates[alias] = self._districts_by_norm[target][0].name
            suggestion = _format_suggestions(key, candidates)
            raise LocationNotFoundError(f"Unknown district {district!r}.{suggestion}")

        by_state: dict[str, list[DistrictRecord]] = {}
        for record in matched:
            by_state.setdefault(record.state, []).append(record)

        if len(by_state) > 1:
            states_list = ", ".join(sorted(by_state.keys()))
            raise AmbiguousLocationError(
                f"District {district!r} is ambiguous across states: {states_list}. Specify state."
            )

        only_state_records = tuple(next(iter(by_state.values())))
        return _pick_primary_record(only_state_records, district)

    def resolve_district_variants(
        self,
        district: str,
        state: str | None = None,
    ) -> list[DistrictRecord]:
        primary = self.resolve_district(district, state=state)
        state_norm = normalize_name(primary.state)
        primary_norm = normalize_name(primary.name)

        result: list[DistrictRecord] = [primary]
        seen: set[tuple[str, str, tuple[int, ...]]] = {
            (primary.state_code, primary.name, primary.ids)
        }

        def add_bucket(norm_name: str) -> None:
            for record in self._districts_by_state_and_norm.get((state_norm, norm_name), ()):
                identity = (record.state_code, record.name, record.ids)
                if identity not in seen:
                    seen.add(identity)
                    result.append(record)

        add_bucket(primary_norm)
        for sibling_norm in self._variant_lookup.get((state_norm, primary_norm), ()):
            add_bucket(sibling_norm)

        return result

    def _match_rank(
        self,
        raw_name: str,
        raw_query: str,
        norm_query: str,
        alias_target: str | None,
    ) -> int | None:
        norm_name = normalize_name(raw_name)
        lowered_name = raw_name.lower()
        if norm_query == norm_name or (alias_target is not None and alias_target == norm_name):
            return 0
        if norm_name.startswith(norm_query) or lowered_name.startswith(raw_query):
            return 1
        if (
            norm_query in norm_name
            or raw_query in lowered_name
            or (alias_target is not None and alias_target in norm_name)
        ):
            return 2
        return None

    def search(
        self,
        query: str,
        *,
        level: str = "all",
        state: str | None = None,
        limit: int = 20,
    ) -> pd.DataFrame:
        self._ensure_loaded()
        if level not in {"all", "state", "district"}:
            raise ValueError(f"Invalid level {level!r}. Expected 'all', 'state', or 'district'.")
        if limit <= 0:
            return pd.DataFrame(columns=_SEARCH_COLUMNS)

        raw_query = query.strip().lower()
        norm_query = normalize_name(query)
        if not raw_query and not norm_query:
            return pd.DataFrame(columns=_SEARCH_COLUMNS)

        scoped_state = self.resolve_state(state) if state is not None else None
        state_alias_target = STATE_ALIASES.get(norm_query)
        district_alias_target = DISTRICT_ALIASES.get(norm_query)

        ranked_rows: list[tuple[int, int, str, str, dict[str, object]]] = []

        if level in {"all", "state"}:
            states = [scoped_state] if scoped_state is not None else list(self._states)
            for state_rec in states:
                rank = self._match_rank(
                    state_rec.state,
                    raw_query,
                    norm_query,
                    state_alias_target,
                )
                if rank is not None:
                    ranked_rows.append(
                        (
                            rank,
                            0,
                            state_rec.state.lower(),
                            state_rec.state.lower(),
                            {
                                "level": "state",
                                "name": state_rec.state,
                                "state": state_rec.state,
                                "state_code": state_rec.state_code,
                                "district_ids": (),
                            },
                        )
                    )

        if level in {"all", "district"}:
            districts = (
                list(scoped_state.districts)
                if scoped_state is not None
                else list(self._districts)
            )
            for dist_rec in districts:
                rank = self._match_rank(
                    dist_rec.name,
                    raw_query,
                    norm_query,
                    district_alias_target,
                )
                if rank is not None:
                    ranked_rows.append(
                        (
                            rank,
                            1,
                            dist_rec.name.lower(),
                            dist_rec.state.lower(),
                            {
                                "level": "district",
                                "name": dist_rec.name,
                                "state": dist_rec.state,
                                "state_code": dist_rec.state_code,
                                "district_ids": dist_rec.ids,
                            },
                        )
                    )

        ranked_rows.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
        rows = [item[4] for item in ranked_rows[:limit]]
        return pd.DataFrame(rows, columns=_SEARCH_COLUMNS)

    def locations_frame(
        self,
        level: str = "state",
        *,
        state: str | None = None,
        search: str | None = None,
    ) -> pd.DataFrame:
        self._ensure_loaded()
        if level not in {"state", "district"}:
            raise ValueError(f"Invalid level {level!r}. Expected 'state' or 'district'.")

        norm_search = normalize_name(search) if search is not None else ""

        if level == "state":
            states = [self.resolve_state(state)] if state is not None else list(self._states)
            state_alias_targets: set[str] = set()
            if norm_search:
                for alias_key, target in STATE_ALIASES.items():
                    if alias_key.startswith(norm_search) or (
                        len(norm_search) >= 4 and norm_search in alias_key
                    ):
                        state_alias_targets.add(target)
            rows: list[dict[str, object]] = []
            for state_rec in states:
                state_norm = normalize_name(state_rec.state)
                if (
                    norm_search
                    and norm_search not in state_norm
                    and state_norm not in state_alias_targets
                ):
                    continue
                rows.append(
                    {
                        "state": state_rec.state,
                        "state_code": state_rec.state_code,
                        "district_count": len(state_rec.districts),
                    }
                )
            return pd.DataFrame(rows, columns=_STATE_FRAME_COLUMNS)

        districts = self.list_districts(state=state)
        scoped_targets: set[tuple[str, str]] = set()
        unscoped_targets: set[str] = set()
        if norm_search:
            for alias_key, target in DISTRICT_ALIASES.items():
                matched_alias = alias_key.startswith(norm_search) or (
                    len(norm_search) >= 4 and norm_search in alias_key
                )
                if not matched_alias:
                    continue
                if alias_key in _SCOPED_DISTRICT_ALIASES:
                    scoped_targets.add(_SCOPED_DISTRICT_ALIASES[alias_key])
                else:
                    unscoped_targets.add(target)
        rows = []
        for dist_rec in districts:
            dist_norm = normalize_name(dist_rec.name)
            state_norm = normalize_name(dist_rec.state)
            if norm_search:
                matched_direct = norm_search in dist_norm
                matched_alias = (
                    (state_norm, dist_norm) in scoped_targets
                    or dist_norm in unscoped_targets
                )
                if not matched_direct and not matched_alias:
                    continue
            rows.append(
                {
                    "district": dist_rec.name,
                    "state": dist_rec.state,
                    "state_code": dist_rec.state_code,
                    "district_ids": dist_rec.ids,
                }
            )
        return pd.DataFrame(rows, columns=_DISTRICT_FRAME_COLUMNS)


_DEFAULT_REGISTRY: LocationRegistry | None = None


def get_registry() -> LocationRegistry:
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = LocationRegistry()
    return _DEFAULT_REGISTRY
