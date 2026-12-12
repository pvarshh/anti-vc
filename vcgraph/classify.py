"""Investor type: from a source's own label when it has one, otherwise from the
name and from how the investor behaves (mostly grants -> government, mostly
debt -> lender, ...). Order matters: the first rule that fires wins."""

from __future__ import annotations

import re
from collections import Counter

ACCELERATOR_NAMES = re.compile(
    r"accelerat|incubat|y combinator|techstars|startupbootcamp|start-?up chile|"
    r"\bwayra\b|500 startups|500 global|plug ?(and|&) ?play|seedcamp|dreamit|angelpad|"
    r"entrepreneur first|founder institute|rockstart|\bsosv\b|hax\b|indiebio|"
    r"chinaccelerator|alchemist|launchpad|\blabs?\b.*(seed|start)|startup ?(school|lab)|"
    r"masschallenge|antler\b|venture ?lab|bootcamp|nxtp labs|parallel18|startup sauna|"
    r"\bfounders? ?(fund|space)?\s*program|healthbox|blueprint health|imagine k12|founderfuel|launchhouse|"
    r"gamefounders|bizdom|jfdi|betaspring|jumpstart foundry|boomstartup|ark challenge|afsquare|"
    r"startup wise guys|capital factory|brandery|surge ventures program|zeroth", re.I)
ANGEL_GROUP_NAMES = re.compile(
    r"\bangels\b|angel (network|group|club|investors|forum|fund|syndicate|capital group)|"
    r"business angels|keiretsu forum|band of angels|\bsyndicate\b", re.I)
GOVERNMENT_NAMES = re.compile(
    r"department of|ministry|government|national (institutes?|science|research)|"
    r"\bagency\b|commission|european union|horizon 2020|\bsbir\b|innovate uk|"
    r"enterprise ireland|skolkovo|\bbpifrance\b|\boseo\b|chief scientist|"
    r"innovation authority|\bnih\b|\bnsf\b|\bdarpa\b|economic development|"
    r"development (bank|corporation|agency)|state of |city of |\bkfw\b", re.I)
UNIVERSITY_NAMES = re.compile(r"universit|college|institute of technology|\bmit\b", re.I)
CROWDFUNDING_NAMES = re.compile(
    r"crowdcube|seedrs|syndicateroom|wefunder|republic\.co|startengine|ourcrowd|"
    r"crowdfund|companisto|seedinvest|fundedbyme|equitynet|invesdor", re.I)
LENDER_NAMES = re.compile(r"\bbank\b|venture (debt|lending|finance)|\blending\b|\bcredit\b|"
                          r"finance corp|capital finance", re.I)
KNOWN_LENDERS = re.compile(
    r"western technology investment|hercules (technology|capital)|trinity capital|"
    r"oxford finance|horizon technology finance|square 1 bank|silicon valley bank|"
    r"lighthouse capital|tritium partners|runway growth|bridge bank|comerica|"
    r"pinnacle ventures|triplepoint|venture lending (and|&) leasing|wti\b", re.I)
_BRANDS = (
    "intel|google|salesforce|qualcomm|cisco|samsung|comcast|siemens|bosch|sap|"
    "microsoft|dell|nokia|ge|bmw i|johnson & johnson|novartis|roche|pfizer|merck|"
    "citi|american express|amex|verizon|telefonica|tencent|alibaba|baidu|rakuten|"
    "recruit|cyberagent|mitsui|kddi|docomo|singtel|naspers|yahoo|amazon|facebook|"
    "twitter|hearst|time warner|bertelsmann|axel springer|lilly|astrazeneca|gsk|"
    "sanofi|bayer|basf|shell|chevron|airbus|boeing|lockheed martin|unilever|nestle|"
    "pepsico|coca-cola|walmart|nike|disney|sony|panasonic|hitachi|toshiba|fujitsu|"
    "nec|canon|xerox|hp|hewlett packard|ibm|oracle|adobe|nvidia|amd|micron|"
    "applied|kaiser permanente|cigna|aetna|humana|ups|fedex|visa|mastercard|paypal|"
    "goldman sachs|morgan stanley|jp ?morgan|wells fargo|barclays|hsbc|ubs|"
    "credit suisse|deutsche telekom|t-venture|orange digital|vodafone|at&t|xiaomi|"
    "jd|meituan|didi|bytedance|grab|gojek|reliance|tata|infosys|mahindra|"
    "softbank|legend|lenovo|huawei|zte|foxconn|lg|sk|hyundai|kakao|naver|line|"
    "medtronic|abbott|baxter|boston scientific|ge healthcare|philips|"
    "volkswagen|daimler|toyota|honda|nissan|ford|gm|general motors|renault|"
    "porsche|audi|continental|michelin|bp|eni|equinor|saudi aramco|aramco"
)
CORPORATE_NAMES = re.compile(
    rf"^({_BRANDS})\b.*\b(ventures?|capital|investments?|innovation|vc|"
    rf"technology ventures|digital ventures|strategic)\b|^gv$|"
    rf"corporate venture|\bm12\b", re.I)
PE_NAMES = re.compile(r"private equity|buyout|\bkkr\b|blackstone|carlyle|\btpg\b|"
                      r"apollo global|warburg pincus|bain capital|general atlantic|"
                      r"silver lake|thoma bravo|vista equity|hellman|advent international", re.I)
VENTURE_WORDS = re.compile(r"\bventures?\b|\bvc\b|seed|startup", re.I)
VC_WORDS = re.compile(r"\b(ventures?|capital|partners|fund|funds|investments?|vc|holdings)\b", re.I)
ASSET_MANAGER_NAMES = re.compile(r"fidelity (investments|management)|t\. ?rowe price|wellington management|"
                                 r"blackrock|vanguard|capital research|franklin templeton|invesco|"
                                 r"baillie gifford|morgan stanley investment management|janus", re.I)
SOVEREIGN_NAMES = re.compile(r"temasek|\bgic\b|mubadala|public investment fund|"
                             r"qatar investment|abu dhabi investment|kuwait investment|"
                             r"khazanah|sovereign", re.I)


# Labels a source applies too broadly to decide on their own: Crunchbase 2013
# filed many VC firms as "companies", and Form D's fund-type box reads "private
# equity fund" for many venture funds.
WEAK_HINTS = {("crunchbase2013", "corporate_vc"), ("sec_form_d", "private_equity")}
# Sources whose label is set by hand for that one firm.
CURATED_SOURCES = ("curated", "portfolios")
MIN_TYPED_ROUNDS = 3
VENTURE_ROUNDS = ("venture", "seed", "pre_seed", "angel", "accelerator", "convertible_note")


def classify(name: str, hints: list, round_types: Counter) -> str:
    """Return one of records.FIRM_TYPES. `hints` holds (source, label) pairs in
    source-priority order (bare labels count as from an unnamed source)."""
    hints = [h if isinstance(h, tuple) else (None, h) for h in hints if h]
    hints = [(s, h) for s, h in hints if h and h != "unknown"]
    # A label set by hand wins, "vc" included.
    for s, h in hints:
        if s in CURATED_SOURCES:
            return h
    # Round mix over rounds whose type a source recorded; a listing on a firm's
    # page has no round type and says nothing about how the firm invests.
    typed = {t: k for t, k in round_types.items() if t and t != "unknown"}
    n = sum(typed.values())
    share = (lambda t: typed.get(t, 0) / n) if n >= MIN_TYPED_ROUNDS else (lambda t: 0.0)
    venture_rounds = sum(share(t) for t in VENTURE_ROUNDS)
    # A private-equity label loses to a venture name or a record of venture rounds
    # (Venrock, Lakestar), unless the name is a buyout house's.
    venture_like = not PE_NAMES.search(name) and (bool(VENTURE_WORDS.search(name)) or venture_rounds >= 0.6)
    strong = [(s, h) for s, h in hints if (s, h) not in WEAK_HINTS
              and not (h == "private_equity" and venture_like)]
    says_vc = any(h == "vc" for _, h in strong)
    # A specific label from a source wins (an accelerator's own directory says
    # "accelerator"). Generic labels ("vc", "corporate_vc") are weak: many
    # sources apply them to every investor, so the name and behaviour rules run first.
    for _, h in strong:
        if h not in ("vc", "corporate_vc"):
            return h
    if share("grant") >= 0.5 or GOVERNMENT_NAMES.search(name):
        return "government"
    if UNIVERSITY_NAMES.search(name) and not re.search(r"ventures|capital|partners", name, re.I):
        return "university"
    if (share("debt") >= 0.5 or KNOWN_LENDERS.search(name)
            or (LENDER_NAMES.search(name) and share("debt") >= 0.2)):
        return "lender"
    if share("equity_crowdfunding") >= 0.4 or CROWDFUNDING_NAMES.search(name):
        return "crowdfunding"
    if ACCELERATOR_NAMES.search(name):
        return "accelerator"
    if ANGEL_GROUP_NAMES.search(name):
        return "angel_group"
    if SOVEREIGN_NAMES.search(name):
        return "sovereign"
    if ASSET_MANAGER_NAMES.search(name):
        return "asset_manager"
    if CORPORATE_NAMES.search(name):
        return "corporate_vc"
    if PE_NAMES.search(name) or share("private_equity") + share("post_ipo_equity") >= 0.5:
        return "private_equity"
    if says_vc or VENTURE_WORDS.search(name):
        return "vc"
    # Only weak or generic labels left.
    labels = {h for _, h in hints}
    if "corporate_vc" in labels and not VC_WORDS.search(name):
        return "corporate_vc"
    if "private_equity" in labels and not venture_like:
        return "private_equity"
    return "vc"
