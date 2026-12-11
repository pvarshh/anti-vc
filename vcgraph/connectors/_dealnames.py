"""Investor-name helpers for deal lists that give investors as free text
("Sequoia Capital India, Ratan Tata, Undisclosed investors").

Not a connector: the leading underscore keeps it out of ``all_connectors()``.

The graph keeps institutional investors only, so :func:`is_person` sorts names
into people and institutions. A name counts as a person when it carries an
honorific or a role ("co-founder"), or when it is two to four capitalized words
with no institutional word ("Capital", "Ventures", "Bank", a country...) and a
common given name first or common surname last. ``strict=True`` also treats
any other two- or three-word capitalized name as a person, for lists dominated
by angels; ``_KNOWN_FIRMS`` keeps firms like "Point Nine" or "General Catalyst".
Expect some misses either way. :func:`split` and :func:`clean` turn free text
into names and drop placeholders ("Undisclosed investors", "and others");
:func:`country_iso3` maps written country names to ISO alpha-3.
"""

from __future__ import annotations

import re

_INSTITUTION_WORDS = set("""
capital capitals ventures venture vc vcs partners partner partnership fund funds fonds
investment investments investors investor invest investimentos inversiones holdings
holding group groupe grupo labs lab technologies technology tech bank banque banco
network networks angels syndicate advisors advisers advisory management managers asset
assets equity equities accelerator accelerators incubator incubators incubation
foundation trust corp corporation inc incorporated llc llp lp ltd limited plc gmbh ag
sa sas bv nv pte pty kk co company companies associates global international worldwide
securities finance financial financiere enterprises enterprise industries industrial
studio studios combinator university college institute government ministry council
agency authority development growth opportunities opportunity office frontier seed
fintech media digital health healthcare energy motors systems solutions services online
internet mobile software platform alliance collective club society hub works factory
private public strategic family office estate insurance life cooperative coop bancorp
india indian china chinese asia asian japan korea europe european america americas
american us usa uk africa african latam mena israel singapore germany france nordic
nordics pacific emea bharat middle east gulf arabia saudi emirates dubai london
york silicon valley bay
kapital electronics money pharma pharmaceuticals therapeutics biotech robotics games
telecom communications automotive airlines retail foods food brands products chemicals
materials logistics power sparkasse beteiligungs beteiligung participations
participaciones partecipazioni gestion fonden stiftelse stiftung fondation fundacion
fundação fondazione rahasto innovation innovations council commission
""".split())

# Firms whose names look like a person's or carry no institutional word.
_KNOWN_FIRMS = {
    "point nine", "project a", "la famiglia", "general catalyst", "local globe",
    "delivery hero", "union square", "first round", "kleiner perkins",
    "andreessen horowitz", "goldman sachs", "morgan stanley", "general atlantic",
    "warburg pincus", "draper esprit", "draper fisher jurvetson", "sutter hill",
    "lerer hippeau", "thrive", "ribbit", "felicis", "greylock", "benchmark",
    "redpoint", "kinnevik", "naspers", "prosus", "tencent", "temasek", "mubadala",
    "softbank", "accel", "atomico", "northzone", "balderton", "creandum", "eqt",
    "lakestar", "earlybird", "speedinvest", "seedcamp", "partech", "eurazeo",
    "hambro perks", "octopus", "mmc", "molten", "frontline", "notion", "dawn",
    "blossom", "plural", "cherry", "picus", "visionaries", "vsquared", "uvc",
    "t. rowe price", "t rowe price", "g squared", "l catterton", "j.p. morgan", "jp morgan",
}

_HONORIFIC = re.compile(r"^(dr|prof|professor|mr|mrs|ms|sir|dame|lord|lady|dato|datuk|"
                        r"tan sri|sheikh|shaikh|hrh|h\.e)\b\.?\s", re.I)

_GIVEN = set("""
aaron adam adi aditya ajay akash akhil alan albert alex alexander alexandre alexis ali
alok amit amitabh amol amrit anand anil anirudh ankit ankur anshu anu anupam arjun arun
aryaman ashish ashok ashton ashwin atul avinash balaji ben benjamin bill binny bob brad
bradley brian bruce carl charles chris christian christopher craig dan daniel david deepak
deepinder dev dhruv dinesh dmitry doug douglas ed edward elon eric evan farhan frank gary
gaurav george girish gopal greg gregory harsh harshil hemant hitesh ian ishaan jack jacob
james jason jay jayant jeff jeffrey jennifer jerry jim jitendra joe john jonathan jose
joseph josh joshua julian justin kabir kailash kapil karan karthik kartik keith ken kevin
kiran kishore kris krishna kunal lalit larry lee lisa lokesh madhav mahesh manish manoj
marc marcus mark martin masayoshi matt matthew max michael mike mitesh mohan mohandas
mohit mukesh murali naveen navin neeraj neil nikhil nilesh nirav nitin nitish om pankaj
paras patrick paul peter piyush pranav prashant prateek praveen puneet rahul raj rajan
rajeev rajesh rajiv ram ramesh ranjan ratan ravi reid richard rishi rob robert rohan rohit
ron ronnie roy ryan sachin sahil saket sam samir sandeep sanjay sanjeev santosh sarah
satish saurabh scott sean shailesh shankar shantanu sharad shashank shekhar shiv shyam
siddharth simon sri srinivas stephen steve steven subrata sudhir sumit sundar sunil
suresh tarun thomas tim timothy todd tom tony uday utsav varun venkat vijay vikas vikram
vineet vinod vipul vishal vivek william yash yogesh yuri zach
""".split())

_SURNAMES = set("""
agarwal aggarwal agrawal ahuja anandan bajaj bansal bhatia birla chandra chaudhary
chopra das desai dhawan garg ghosh goel goyal gupta iyer jain jha joshi kapoor kamath
khanna khosla kothari krishnan kumar malhotra mehta menon mishra mittal modi murthy nair
nayar nilekani pai pandey patel patil prasad premji rao reddy saxena seth sethi shah
sharma shetty singh sinha srinivasan subramanian tata thakur trivedi varma verma yadav
adams allen anderson baker brown clark davis evans garcia green hall harris jackson
johnson jones king lewis martin miller moore murphy nelson robinson rodriguez scott smith
taylor thompson walker white williams wilson wright young conway thiel musk bezos cuban
milner
""".split())

# Chinese names put the family name first ("Lei Jun", "Li Ka-shing").
_CN_FAMILY = set("""
cai cao chen cheng deng ding dong du fan feng gao guo han he hu huang jiang lei li liang
lin liu lu luo ma pan peng shen song sun tang tian wang wei wu xiao xie xu yang yao ye yu
yuan zeng zhang zhao zheng zhou zhu
""".split())

_JUNK = re.compile(
    r"^(undisclosed|unknown|n/?a|nil|none|others?|and others|angel investors?|angels?|"
    r"individual investors?|high net ?worth.*|hni.*|existing investors?|"
    r"friends.*family.*|family.*friends.*|group of .*|various .*|several .*|"
    r"a clutch of .*|multiple .*|bootstrapped|self[- ]funded|crowdfunding)$", re.I)

_GENERIC = re.compile(
    r"^((chinese|domestic|local|existing|strategic|institutional|private|other|global|"
    r"foreign|international|us|u\.s\.|american|european|indian|japanese|new|unnamed|"
    r"undisclosed|several|various|financial|individual|family|retail|angel|unknown|"
    r"select|certain|key|major|leading|prominent|top)\s+)+"
    r"(investors?|lenders?|backers?|shareholders?|banks?|funds?|vcs?|angels?)"
    r"(\s+(and|&)\s+(investors?|lenders?|backers?|shareholders?|banks?|angels?))?$", re.I)

def _name_word(w: str) -> bool:
    """'Smith', 'Zámečník', "O'Brien", 'McDonald', 'Ka-shing' or an initial 'J.'."""
    core = w.rstrip(".")
    if len(core) == 1:
        return core.isalpha() and core.isupper()
    return (core[0].isupper() and not core.isupper()
            and all(c.isalpha() or c in "'’-" for c in core)
            and sum(c.isupper() for c in core) <= 2)


_ESCAPED = re.compile(r"(?:\\+x[0-9a-fA-F]{2})+")


def fix_escapes(text: str) -> str:
    """Undo literal byte escapes left by scrapers: 'Byju\\xe2\\x80\\x99s' -> 'Byju’s',
    '\\xc2\\xa0' (no-break space) -> ' ', 'Seed\\nFunding' -> 'Seed Funding'."""
    def dec(m: re.Match) -> str:
        hexes = re.findall(r"x([0-9a-fA-F]{2})", m.group())
        return bytes(int(h, 16) for h in hexes).decode("utf-8", "replace")
    text = _ESCAPED.sub(dec, text)
    text = re.sub(r"\\+[nrt]", " ", text)
    return text.replace("\xa0", " ").replace("\ufffd", "")


def clean(name: str) -> str:
    """Tidy one investor name; '' if it is not a usable name."""
    n = fix_escapes(name)
    n = re.sub(r"\s+", " ", n).strip(" .;:-\"'")
    n = re.sub(r"\s*\([^()]*\)\s*$", "", n)  # "(lead)", "(BCCL)", "(The Ten Minute Million)"
    n = re.sub(r"\s*(&|\band\b|\+)\s*(the\s+)?(others?|existing( investors?)?|other\b.*|"
               r"several .*|a few .*|some .*)$", "", n, flags=re.I)
    n = re.sub(r"^(and|&)\s+|^(the\s+)?(vc|venture capital|pe|private equity) (firms?|funds?)\s+",
               "", n, flags=re.I)
    if n.count("(") != n.count(")"):
        n = n.replace("(", " ").replace(")", " ")
    n = re.sub(r"\s+", " ", n).strip(" .;:-\"'")
    if (not n or len(n) < 2 or _JUNK.match(n) or _GENERIC.match(n)
            or (" " in n and n == n.lower())  # a description, not a name
            or re.search(r"\bundisclosed\b", n, re.I)):
        return ""
    return n


def split(text: str | None) -> list[str]:
    """'A, B and C; D' -> ['A', 'B', 'C', 'D'] (cleaned, de-duplicated)."""
    if not text:
        return []
    parts = re.split(r"\s*[,;/|]\s*|\s+and\s+(?=[A-Z])|(?<=[a-z]{3})\.\s+(?=[A-Z])",
                     fix_escapes(text))
    out: list[str] = []
    for p in parts:
        for c in _split_amp(clean(p)):
            if c and c not in out:
                out.append(c)
    return out


def _split_amp(name: str) -> list[str]:
    """'Amazon Alexa Fund & Dentsu Ventures' -> two names, but keep
    'Mitsui & Co' and 'Michael & Susan Dell Foundation' whole: split only when
    both sides carry an institutional word."""
    if " & " not in name:
        return [name]
    left, right = name.split(" & ", 1)
    def inst(x: str) -> bool:
        return any(w.lower().strip(".") in _INSTITUTION_WORDS - {"co", "company", "sons"}
                   for w in x.split())
    if len(left.split()) >= 2 and len(right.split()) >= 2 and inst(left) and inst(right):
        return [clean(left), *_split_amp(clean(right))]
    return [name]


_ROLE = re.compile(r"\b(co-?founder|founder|ceo|cto|coo|chairman|chairperson|director|"
                   r"promoter|md|managing director|angel investor|investor)\b", re.I)


def is_person(name: str, strict: bool = False) -> bool:
    """True when ``name`` looks like an individual. ``strict`` also calls any
    two- or three-word capitalized name without an institutional word a person
    (for lists dominated by angel investors)."""
    if name.lower() in _KNOWN_FIRMS:
        return False
    if _HONORIFIC.match(name):
        return True
    if _ROLE.search(name) and not any(
            w.lower() in _INSTITUTION_WORDS - {"investor", "investors"} for w in name.split()):
        return True
    words = name.replace(",", " ").split()
    if not 2 <= len(words) <= 4:
        return False
    if any(ch.isdigit() for ch in name) or re.search(r"[&+@()]", name):
        return False
    low = [w.lower().strip(".") for w in words]
    if any(w in _INSTITUTION_WORDS for w in low):
        return False
    if len(words) <= 3 and (low[0] in _GIVEN or low[-1] in _SURNAMES):
        return True
    if not all(_name_word(w) for w in words):
        return False  # all-caps acronyms (DST, IDG) or odd tokens: an institution
    if strict and len(words) <= 3:
        return True
    return low[0] in _GIVEN or low[0] in _CN_FAMILY or low[-1] in _SURNAMES


# Country names as written in deal lists -> ISO alpha-3.
_COUNTRY = {
    "united states": "USA", "united states of america": "USA", "usa": "USA", "us": "USA",
    "u.s.": "USA", "america": "USA", "unitedstates": "USA",
    "united kingdom": "GBR", "uk": "GBR", "england": "GBR", "scotland": "GBR",
    "wales": "GBR", "northern ireland": "GBR", "great britain": "GBR", "britain": "GBR",
    "china": "CHN", "india": "IND", "germany": "DEU", "france": "FRA", "canada": "CAN",
    "israel": "ISR", "japan": "JPN", "south korea": "KOR", "korea": "KOR",
    "republic of korea": "KOR", "singapore": "SGP", "hong kong": "HKG", "taiwan": "TWN",
    "australia": "AUS", "new zealand": "NZL", "brazil": "BRA", "mexico": "MEX",
    "argentina": "ARG", "chile": "CHL", "colombia": "COL", "peru": "PER", "uruguay": "URY",
    "spain": "ESP", "italy": "ITA", "italia": "ITA", "portugal": "PRT", "netherlands": "NLD",
    "the netherlands": "NLD", "belgium": "BEL", "luxembourg": "LUX", "switzerland": "CHE",
    "austria": "AUT", "sweden": "SWE", "norway": "NOR", "denmark": "DNK", "finland": "FIN",
    "iceland": "ISL", "ireland": "IRL", "republic of ireland": "IRL", "poland": "POL",
    "czech republic": "CZE", "czechia": "CZE", "czech": "CZE", "slovakia": "SVK",
    "hungary": "HUN", "romania": "ROU", "bulgaria": "BGR", "greece": "GRC", "turkey": "TUR",
    "türkiye": "TUR", "turkiye": "TUR", "estonia": "EST", "latvia": "LVA",
    "lithuania": "LTU", "ukraine": "UKR", "russia": "RUS", "russian federation": "RUS",
    "belarus": "BLR", "croatia": "HRV", "slovenia": "SVN", "serbia": "SRB", "cyprus": "CYP",
    "malta": "MLT", "monaco": "MCO", "liechtenstein": "LIE", "gibraltar": "GIB",
    "united arab emirates": "ARE", "uae": "ARE", "saudi arabia": "SAU", "saudi": "SAU",
    "qatar": "QAT", "kuwait": "KWT", "bahrain": "BHR", "oman": "OMN", "jordan": "JOR",
    "lebanon": "LBN", "egypt": "EGY", "morocco": "MAR", "tunisia": "TUN", "algeria": "DZA",
    "nigeria": "NGA", "kenya": "KEN", "south africa": "ZAF", "ghana": "GHA",
    "ethiopia": "ETH", "rwanda": "RWA", "uganda": "UGA", "tanzania": "TZA",
    "senegal": "SEN", "ivory coast": "CIV", "côte d'ivoire": "CIV", "cote d'ivoire": "CIV",
    "cameroon": "CMR", "zambia": "ZMB", "zimbabwe": "ZWE", "mauritius": "MUS",
    "indonesia": "IDN", "malaysia": "MYS", "thailand": "THA", "vietnam": "VNM",
    "viet nam": "VNM", "philippines": "PHL", "pakistan": "PAK", "bangladesh": "BGD",
    "sri lanka": "LKA", "nepal": "NPL", "kazakhstan": "KAZ", "uzbekistan": "UZB",
    "georgia": "GEO", "armenia": "ARM", "azerbaijan": "AZE", "mongolia": "MNG",
    "cambodia": "KHM", "myanmar": "MMR", "macau": "MAC", "macao": "MAC",
    "costa rica": "CRI", "panama": "PAN", "ecuador": "ECU", "venezuela": "VEN",
    "bolivia": "BOL", "paraguay": "PRY", "guatemala": "GTM", "dominican republic": "DOM",
    "puerto rico": "PRI", "jamaica": "JAM", "bermuda": "BMU", "cayman islands": "CYM",
    "british virgin islands": "VGB", "bahamas": "BHS", "barbados": "BRB",
    "isle of man": "IMN", "jersey": "JEY", "guernsey": "GGY", "iran": "IRN", "iraq": "IRQ",
    "palestine": "PSE", "seychelles": "SYC", "botswana": "BWA", "namibia": "NAM",
    "mozambique": "MOZ", "angola": "AGO", "malawi": "MWI", "sudan": "SDN", "libya": "LBY",
    "moldova": "MDA", "north macedonia": "MKD", "albania": "ALB", "montenegro": "MNE",
    "bosnia and herzegovina": "BIH", "kyrgyzstan": "KGZ", "laos": "LAO",
}
_US_STATES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas",
    "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan", "minnesota",
    "mississippi", "missouri", "montana", "nebraska", "nevada", "new hampshire",
    "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota",
    "tennessee", "texas", "utah", "vermont", "virginia", "washington", "west virginia",
    "wisconsin", "wyoming", "dc", "district of columbia",
}


def country_iso3(name: str | None) -> str | None:
    """'United States' / 'England, United Kingdom' / 'Dubai United Arab Emirates'
    -> ISO alpha-3; None when unknown or a region ('Europe', 'Nordic')."""
    if not name:
        return None
    n = re.sub(r"\s+", " ", name.strip().strip(").").lower())
    n = re.sub(r"^the ", "", n)
    if n in _COUNTRY:
        return _COUNTRY[n]
    if n in _US_STATES:
        return "USA"
    for part in re.split(r"\s*[,(&/]\s*", n):
        if part in _COUNTRY and len(re.split(r"\s*&\s*", n)) == 1:
            return _COUNTRY[part]
    for full, code in _COUNTRY.items():
        if len(full) > 5 and n.endswith(" " + full) and "&" not in n:
            return code
    return None
