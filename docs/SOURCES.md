# vcgraph data sources

Survey of open data on venture investors, the companies they backed, and how
those companies turned out, worldwide. Surveyed December 2026. Each row lists
the URL, contents, rough size, time span, geography, license or terms, access
method, and whether a connector exists (`vcgraph/connectors/<name>.py`).

Access codes: **bulk** = direct file download, no login; **API** = keyless
API; **key** = free API key or registration; **login** = account needed
(Kaggle, for example); **paid** = subscription or licence; **HTML** = web
pages only, no export.

Unless marked "survey, not opened", the URLs and sizes below were checked by
fetching them in December 2026.

## 1. Connectors built in this pass

All of these pin their download to a commit, an Internet Archive capture, or
a fetch date, and check sha256 where the file is static. Record counts are
from `python3 -m vcgraph parse <source>` on the pinned data.

| Source | Connector | URL (pinned copy) | Contents | Size | Span | Geography | License / terms | Access |
|---|---|---|---|---|---|---|---|---|
| CrunchBase 2013 Snapshot (MySQL dump, 2013-12-12) | `crunchbase2013` | github.com/akestner/crunchbase-db @ `bc1a42c` (Git LFS; LFS oid = sha256) | Companies, financial orgs, funding rounds and investors, 1.5k venture funds, acquisitions, IPOs, company status with `closed_at` | 340 MB SQL. Staged: 10,439 firms, 39,647 companies, 67,112 investments, 39,647 outcomes, 1,540 funds | 1980s–Dec 2013 | Worldwide, mostly US | Snapshot license.txt: CrunchBase ToS, "Access to CrunchBase 2013 Snapshot" (research use; do not redistribute the files) | bulk |
| Jay R. Ritter, founding dates of U.S. IPOs (IPO-age.xlsx) | `ritter_ipo` | Internet Archive capture 2026-10-09 of site.warrington.ufl.edu/ritter/files/IPO-age.xlsx | Every U.S. IPO with offer date, ticker, CUSIP, founding year, VC-backed flag (1 = VC, 2 = growth capital) | 16,030 companies, 16,030 `ipo` outcomes | 1975–2025 | US listings (incl. foreign issuers) | Free for research; cite "The IPO Initiative, University of Florida" | bulk (live file regenerated with each IPO, hence the archive pin) |
| Fliar BI open data samples | `fliar` | github.com/Busineessfree/{global,us,uk,ai,india}-startup-funding, vc-investor-directory, vc-pe-fund-raises, mergers-acquisitions-2019-2026, ipo-tracker-2019-2026 (each pinned to a commit) | News-extracted funding rounds with lead investor and company domain; 8.8k-investor directory with type/HQ/domain; fund raises; M&A; IPOs | 9 CSVs, 43 MB. Staged: 18,806 firms, 42,777 companies, 23,602 lead investments, 27,697 outcomes (26,731 acquired, 966 ipo), 4,823 funds | rounds 2015/2019–2026; funds 2010–2026 | Worldwide (US, UK, India, China, Europe...) | CC BY-NC 4.0 (Fliar BI). Fixed hash-selected samples (e.g. 37% of Indian rounds) of a commercial dataset; machine-extracted, lower confidence | bulk (also on Kaggle, Hugging Face, Zenodo, Mendeley doi:10.17632/26z825m62x.1) |
| Indian Startup Funding (trak.in via Kaggle `sudalairajkumar/indian-startup-funding`) | `india_trakin` | github.com/darpana-chauhan/Indian-Startup-Funding-Analysis @ `bdad262` (byte-identical copy of the latest Kaggle version) | Deal list: date, startup, industry, city, investor names, round type, USD amount | 3,043 deals. Staged: 1,506 firms, 2,277 companies, 3,564 investments | Jan 2015–Jan 2020 | India | CC0 (Kaggle); data from trak.in | Kaggle = login; mirror = bulk |
| CB Insights Global Unicorn Club, two snapshots | `cbinsights_unicorns` | Mar 2022: github.com/kauvinlucas/maven-unicorn-challenge @ `5222eea` (Maven Analytics copy). Mid-2025: github.com/DebojyotiMishra/AskPostgreSQL @ `9d29621` | Private $1B+ companies with up to 4 "select investors", valuation, date joined, country, city, industry (2022 copy adds founded year, total funding) | 1,074 + 1,277 rows. Staged: 1,526 firms, 1,473 companies, 4,077 investments, 2,351 `operating` outcomes | 2022-03 and 2025-06 | Worldwide | CB Insights public list (CB Insights terms; research use, cite CB Insights). Maven labels its copy Public Domain | bulk (mirrors); cbinsights.com download needs an email |
| SBIR/STTR awards (sbir.gov, no-abstract file) | `sbir` | Internet Archive capture 2026-11-09 of data.www.sbir.gov/mod_awarddatapublic_no_abstract/award_data_no_abstract.csv | Every federal SBIR/STTR award: agency, branch, phase, date, amount, company UEI/DUNS, website, address | 92 MB. Staged: 43 agency "firms" (government), 34,559 companies (12,244 with domain), 219,780 grant investments | 1983–2026 | US | U.S. government data (public domain) | bulk (full file with abstracts: 367 MB; the API at api.www.sbir.gov returned 403) |
| Tech.eu Funding Explorer | `techeu` | funding.tech.eu/api/v1 (`/rounds`, `/exits`; live API, snapshot dated by fetch) | Rounds with stage, EUR and native amounts, investor names, source domain, confidence tier; exits with acquirer and value | 52.9k rounds, 39k companies, 30.8k investors, 8.9k exits. Staged counts: see note below the table | 2012–present | Europe incl. UK, Israel, Türkiye | CC BY 4.0, cite "Tech.eu Funding Explorer" | API (120/min, 600/h, 2,000/day per IP; the connector paces itself, about 1 hour) |

Helper module: `vcgraph/connectors/_dealnames.py`. It splits free-text
investor lists, removes placeholders such as "Undisclosed investors", flags
individuals (angels are left out of `firm` records), and maps written country
names to ISO alpha-3. The `fliar`, `india_trakin`, `cbinsights_unicorns` and
`techeu` connectors use it.

Tech.eu staged counts: TECHEU_COUNTS

## 2. Already covered by other connectors (not repeated here)

These are listed only so the survey is complete:

- Crunchbase Dec 2015 export: `crunchbase2015`.
- Wikidata: `wikidata`.
- Y Combinator, accelerator and VC portfolio websites: `yc`, `portfolios` and the per-firm modules.
- SEC Form D: `sec_form_d`.
- SEC Form ADV: `sec_adv`.

## 3. Other Crunchbase snapshots and derivatives

| Source | URL | Contents | Size | Span | Geo | License / terms | Access | Connector |
|---|---|---|---|---|---|---|---|---|
| Crunchbase monthly export, Oct 2013 (CSV of the Excel export: companies, rounds, investments, acquisitions) | github.com/tshenqka/crunchbase-2013-analytics `data/crunchbase-*.csv` | Investor→company rows with round type and date; company status | 52k investments, 49k companies | to 2013-10 | Worldwide | Crunchbase ToS of the time | bulk (mirror) | no. A subset of the Dec 2013 snapshot, which is ingested |
| Crunchbase 2014 export, `investments_VC.csv` (Kaggle `arindam235/startup-investments-crunchbase`) | Same repo, `data/investments_VC.csv` | Company-level: homepage, status, funding by round type. **No investor names** | 54k companies | to 2014 | Worldwide | Kaggle (unstated); Crunchbase data | Kaggle = login; mirror = bulk | no. Statuses are a subset of 2015; no links |
| Kaggle `justinas/startup-investments` (the 2013 snapshot as CSV) | kaggle.com | Same tables as the MySQL dump | 462k objects | to 2013-12 | Worldwide | Crunchbase 2013 terms | login | no. Same data ingested via the public LFS mirror |
| Kaggle `manishkc06/startup-success-prediction` | kaggle.com | 923 U.S. companies with acquired/closed status; derived from Crunchbase | 923 | to ~2013 | US | Kaggle | login | no. A subset of Crunchbase |
| Crunchbase academic/enterprise extracts redistributed on GitHub (e.g. joaomelga/innovation-networks-pipelines `data/{us,fr}/*.csv.gz`, 500 MB) | github.com | Recent US and France rounds and investments | ~200 MB investments (gz) | to ~2024 | US, FR | **Licensed Crunchbase data; no redistribution right** | bulk, but not licensed for reuse | **no, deliberately.** Treat as off-limits |
| Crunchbase Open Data Map (ODM) | (discontinued) | Organizations with domain, location, role (company/investor) | ~1M orgs | late 2010s | Worldwide | Free with registration at the time (terms not re-checked) | key, retired (survey, not opened) | no. No verified public copy found |

## 4. Deal datasets by region (investor → company)

| Source | URL | Contents | Size | Span | Geo | License / terms | Access | Connector |
|---|---|---|---|---|---|---|---|---|
| Indian startup funding v1 (trak.in) | OpenML 43310; many GitHub copies (sha256 `31602c3d…`) | Same schema as `india_trakin`; older version | 2,372 deals | 2015-01–2017-08 | India | CC0 | bulk | covered by `india_trakin` (newer version) |
| Indian startup funding 2018–2021 (`startup_funding2018..2021.csv`) | e.g. github.com/rachit901109/DataHack_1_Go-Jo `datasets/kaggle_18_21/` | Company, founded, HQ, sector, founders, investors, amount, stage. **Year only**; 2018 file has no investors | ~2,900 rows (2,350 with investors) | 2018–2021 | India | Kaggle origin and licence not identified | bulk (mirrors) | no. Licence unknown, no dates. Fliar covers the same period with dates |
| Fliar BI India sample on Mendeley | data.mendeley.com/datasets/26z825m62x/1 | Same as the `fliar` India file | 5,006 rounds | 2015–2026 | India | CC BY-NC 4.0 | bulk | covered by `fliar` |
| Fliar BI other samples: corporate events (100k: M&A, layoffs, IPO, lawsuits), layoffs, investor co-investment network (303k pairs), open company database (5M) | github.com/Busineessfree | Events and co-investor pairs; no status changes such as shutdowns | 17–45 MB each | 2019–2026 | Worldwide | CC BY-NC 4.0 | bulk | no. No investor→company links or closure events beyond the M&A and IPO files used |
| Value Add VC data | valueaddvc.com/data/valueaddvc-funding-rounds.csv; valueaddvc-fund-closes.csv | Rounds with lead investors and sources; fund closes (mostly from Form D) | 1,109 rounds (318 with a lead), 902 companies; 362 funds | 2018–2026 | Mostly US | CC BY 4.0 (survey) | bulk (live, unversioned) | no. Small, mostly well-known companies already in other sources; fund data duplicates Form D |
| China unicorns 2018 (IT Juzi / CB Insights scrape) | github.com/makcyun/web_scraping_with_python `2018 年国内外独角兽公司估值分析/` | Unicorns with investors | 326 worldwide, plus a China list | 2018 | CN, worldwide | Scraped; no licence | bulk | no. Scraped from commercial sites; superseded by the CB Insights snapshots |
| IT Juzi, 36Kr, Zero2IPO/PEdata, CVSource (China) | itjuzi.com etc. | China's main deal databases | 100k+ deals | 2000s– | China | Proprietary | paid (GitHub scrapers exist but violate terms) | no |
| Africa: The Big Deal | thebigdeal.substack.com | Deals ≥ $100k in African startups | ~5k deals | 2019– | Africa | Proprietary | paid (Gumroad, $215–1,500/yr) | no |
| Briter Bridges, Partech Africa report, Disrupt Africa report | briterbridges.com; partechpartners.com; disrupt-africa.com | Deal database (Briter); aggregate reports and PDF lists (Partech, Disrupt Africa) | Disrupt Africa 2025: 178 funded startups | 2015– | Africa | Proprietary / report PDFs | paid / PDF | no |
| LAVCA, Distrito, StartupBase (Brazil) | lavca.org; distrito.me; startupbase.com.br | LatAm deal databases / startup registry | — | — | LatAm | Members-only / proprietary / HTML | paid / HTML | no |
| CORFO venture capital programmes (Chile), 2021 report | ciperchile.cl/wp-content/uploads/CAPITALDERIESGOJUNIO2021V3.pdf | Fund → company table: programme, fund, company, UF invested, first-investment date, sector | 382 companies across 65 funds | 1998–2021 | Chile | Not stated (public report) | PDF (survey) | no. PDF table needs non-stdlib extraction. Good candidate for a one-off curated CSV |
| AlleyWatch NYC funding index | alleywatch.com | NYC rounds | 11.5k rounds | 2015– | NYC | On request to academics | request | no |
| MAGNiTT (MENA), DealStreetAsia DATA VANTAGE (SE Asia), Inc42 Datalabs / Venture Intelligence / VCCEdge (India), IVC (Israel) | — | Regional deal databases | — | — | MENA, SEA, India, Israel | Proprietary | paid | no |

## 5. Outcomes: IPOs, acquisitions, shutdowns, insolvencies

| Source | URL | Contents | Size | Span | Geo | License / terms | Access | Connector |
|---|---|---|---|---|---|---|---|---|
| Ritter IPO data, other files (IPOALL.xlsx first-day returns, VC-backed IPO stats) | site.warrington.ufl.edu/ritter/ipo-data/ | Same IPO universe | ~16k | 1975– | US | Research use with citation | bulk | founding-dates file ingested as `ritter_ipo` |
| Wikipedia acquisition lists (26 dedicated pages: Alphabet, Apple, Microsoft, Amazon, Meta, IBM, Intel, SAP, Cisco, Oracle, Adobe, HP, eBay, Yahoo, Twitter, ...) and "List of unicorn startup companies" | en.wikipedia.org, e.g. `List_of_mergers_and_acquisitions_by_Alphabet` (revision 1388035143) | Acquired company, date (`{{dts}}`), business, country, price | ~3,000 acquisitions | 1980s– | Worldwide | CC BY-SA 4.0 | `robots.txt` disallows `/w/` and `/api/` (raw wikitext and the API) for generic clients; the sanctioned bulk route is dumps.wikimedia.org | no. Not built because of robots.txt. Next step: parse the tables from a pages-articles dump, or get sign-off to use the API under Wikimedia's API etiquette, pinned by revision id |
| CB Insights startup post-mortems | cbinsights.com/research/startup-failure-post-mortem | ~480 shut-down startups with stated reasons | ~480 | 2010s– | Worldwide | CB Insights terms | HTML | no |
| Failory "Startup Cemetery", Startup Graveyard sites | failory.com/cemetery | Shut-down startups with reasons | hundreds | — | Worldwide | Site terms | HTML | no |
| loot-drop.io "Startup Graveyard" (GitHub scrape: mostafaelkabir/startup_graveyard_parser `companies_data.csv`) | github.com | 1,109 failed startups with "investors" and "year" | 1,109 | — | Worldwide | Scraped from loot-drop.io; no data licence | bulk | **no, unreliable.** Spot checks show invented founders and investors (e.g. "WorldOs") and a "year_closed" field that holds founding years |
| Florida-UCLA-LoPucki Bankruptcy Research Database | lopucki.law.ufl.edu | Chapter 11 filings by large public companies | ~1,000 | 1979– | US | Free for research | bulk (survey, not opened) | no. Public companies only, not startups |
| UK Companies House bulk data | download.companieshouse.gov.uk/en_output.html; PSC snapshot | Live companies with status (liquidation, administration); dissolved companies drop out. Beneficial-owner file shows funds holding >25% | ~5.5M companies | current | UK | Companies House terms (free reuse) | bulk | no. Large; status only for live companies; needs name/number matching. Good outcome source later |
| France BODACC | bodacc-datadila.opendatasoft.com (API) | Official insolvency, liquidation and business-sale notices | millions | 2008– | France | Licence Ouverte (survey) | API | no. Outcome source keyed by SIREN; needs SIREN on the company side |
| Norway Brønnøysund register | data.brreg.no/enhetsregisteret/api/enheter/lastned/csv | All entities with bankruptcy and winding-up flags | ~1.2M | current | Norway | NLOD (survey) | bulk | no |
| Finland PRH, Estonia business register, Estonia tax data, Singapore ACRA | avoindata.prh.fi; avaandmed.ariregister.rik.ee; emta.ee; data.gov.sg | Company status; Estonia also has shareholders (legal-entity holders give fund→company links) and quarterly turnover/employees | 0.3M–2M each; Estonia shareholders 774 MB JSON | current | FI, EE, SG | Open data licences (survey) | bulk / API | no. National registers; good for later status checks |
| GLEIF LEI golden copy | goldencopy.gleif.org/api/v2/golden-copies/publishes/latest | 3.5M legal entities with status and successor LEI; 495k parent/child relationships (acquisitions) | ~1 GB zipped | current | Worldwide | CC0 | bulk | no. Useful for `lei` ids and acquisition chains; large |

## 6. Government programmes and development finance institutions

| Source | URL | Contents | Size | Span | Geo | License / terms | Access | Connector |
|---|---|---|---|---|---|---|---|---|
| UK Future Fund equity holdings (British Business Bank) | british-business-bank.co.uk "Future Fund companies" and quarterly press releases | Companies where the COVID Future Fund converted to equity, with region | 645–711 companies | 2020–2024 | UK | Not checked | HTML, behind a Cloudflare challenge (403 to scripts) | no. Blocked to automated clients |
| Innovate UK funded projects | ukri.org/publications/innovate-uk-funded-projects-since-2004/ | Grant participants with Companies House number, award, status | 50.8k rows (2016–) plus 2004–2016 file | 2004– | UK | UKRI (usually OGL v3; survey) | bulk XLSX (file names change) | no. Grants; next after SBIR (adds Companies House numbers) |
| UKRI Gateway to Research | gtr.ukri.org/gtr/api | Organisations, projects, funds | 97k organisations | 2006– | UK | Not checked | API | no |
| CORDIS Horizon Europe / H2020 (includes EIC Accelerator and SME Instrument) | cordis.europa.eu/data/cordis-HORIZONprojects-csv.zip; cordis-h2020projects-csv.zip | EU grants and participating organisations | 38 + 55 MB zips | 2014– | EU | EC reuse policy (CC BY 4.0) | bulk | no. Grants; EIC beneficiaries are a good startup universe |
| EIC Fund invested companies | eic.ec.europa.eu/eic-fund/eic-fund-invested-companies_en | EIC Fund equity portfolio | ~300 names | 2020– | EU | EC site terms | HTML (16 pages) | no. A small HTML scrape; candidate for the portfolio-site connectors |
| EIF / EIB | eif.org; eib.org IATI activity file | EIF: fund commitments (no bulk list). EIB: 1,395 IATI activities including venture debt | — | — | EU | EIB IATI cc-by (survey) | HTML / XML | no |
| IFC investment projects (World Bank Finances One) | financesonefiles.worldbank.org/f-one/DS00499/RS00448/IFC_Investment_Services_Projects.csv | IFC loans, equity and fund commitments with company, country, dates, amounts | 7,216 projects (2,428 with equity; 484 fund commitments) | 1990s– | Emerging markets | CC BY 4.0 | bulk (regenerated daily with an "As of Date" column, so a sha256 pin breaks the next day; the only Internet Archive capture, from 2025-08, is truncated to 40 rows) | no. DFI, mostly banks and corporates. Candidate once a stable copy exists, or with a fetch-date pin like `techeu` |
| DFI portfolios via IATI XML (BII, IDB Invest, EBRD, FMO, DFC) | e.g. aidstream.s3.us-west-2.amazonaws.com/xml/bii-activities.xml (866 activities) | Investee or fund names, dates, status | 0.9k–2.9k activities each | 2000s– | Emerging markets | cc-by mostly; FMO unspecified (survey) | bulk | no |
| BNDES / BNDESPAR equity portfolio (Brazil) | dadosabertos.bndes.gov.br, dataset `renda-variavel` | Year-by-year equity stakes (mostly listed companies), fund (FIP) stakes, disbursements including "FUNDO – INOVAÇÃO" | 2,415 + 882 + 738 rows | 1990s–2026 | Brazil | ODbL | bulk (cp1252, `;`) | no. Mostly large listed companies; CNPJ key |
| SBA SBIC licensee directory | legacy.sba.gov/export/contacts/sbic | Licensed SBIC funds: manager, vintage, size, strategy, style | 376 funds (29 "Venture" style; mostly credit and mezzanine) | 1983– | US | U.S. government | bulk (regenerated on request) | no. Small and mostly credit; managers overlap Form ADV |
| Treasury SSBCI transactions | home.treasury.gov/system/files/256/SSBCI-Transactions-Dataset.csv | Programme transactions including VC programmes, **no company names** | — | 2011–2016 | US | U.S. government | bulk | no. Cannot be linked to companies |
| DFC project data | dfc.gov annual project data XLSX | Projects and sub-projects | — | FY | Emerging markets | U.S. government | bulk (survey, not opened) | no |
| Canada federal grants and contributions (includes NRC-IRAP) | open.canada.ca dataset 432527ab… `grants.csv` | Recipient business number, legal name, programme, value, dates | very large | 2017– | Canada | Open Government Licence – Canada | bulk | no. Grants; large |
| BDC Capital portfolio; HTGF and KfW Capital portfolios (Germany) | bdc.ca; htgf.de/en/portfolio; kfw-capital.de | Portfolio lists; HTGF marks exits | hundreds each | — | CA, DE | Site terms | HTML | no. Belongs with the portfolio-site connectors |
| Startup India / DPIIT, SIDBI Fund of Funds, SEBI AIF register | startupindia.gov.in; sidbi.in; sebi.gov.in | Recognised startups (state counts only on data.gov.in), AIF list | — | — | India | — | HTML only | no |
| Israel Innovation Authority | innovationisrael.org.il | Grants | — | — | Israel | — | 403 to scripts; nothing on data.gov.il | no |
| Italy innovative-startup register | startup.registroimprese.it | ~14k registered innovative startups, weekly | 14k | 2012– | Italy | — | reCAPTCHA | no |
| Australia ESVCLP / VCLP lists | business.gov.au | Registered early-stage VC partnerships | ~170 | 2007– | Australia | — | HTML table | no |

## 7. Investor firm and fund directories

| Source | URL | Contents | Size | Geo | License / terms | Access | Connector |
|---|---|---|---|---|---|---|---|
| Fliar VC investor directory (sample) | github.com/Busineessfree/vc-investor-directory | Name, domain, HQ, type (VC/PE/CVC/government/accelerator/bank), deal counts | 8,827 | Worldwide | CC BY-NC 4.0 | bulk | yes, in `fliar` |
| KVIC venture fund registry (Korea, data.go.kr 15168082) | data.go.kr (two-step file download; CP949 CSV) | GP name, fund name, registration date, size (KRW), maturity, focus | 2,534 funds, 703 GPs | Korea, 1999–2026 | Korean public data, no use restrictions ("이용허락범위 제한 없음") | bulk | no. Names are Korean only and `normalize.name_key` drops non-Latin text, so these firms could not match anything. Sizes are in KRW |
| AMF list of portfolio management companies (France) | data.gouv.fr/fr/datasets/r/2220f808-8908-4afc-98e3-cf74a25678e2 | Name, website, SIRET, LEI, authorisation date, activities | 5,925 rows | France | Licence Ouverte 2.0 | bulk | no. All asset managers, not VC-specific; good for `lei` and website enrichment |
| Spanish CNMV fund managers (Zenodo 17498042) | zenodo.org | AIF and EuVECA managers | — | Spain | CC BY-SA 4.0 | bulk (survey) | no |
| SBA SBIC directory | see §6 | — | 376 | US | — | bulk | no |
| OpenVC, Signal (NFX), Visible Connect | openvc.app; signal.nfx.com; visible.vc | Investor directories with thesis, stage, check size | 5k–20k investors | Worldwide | Site terms | login / HTML | no |
| GLEIF, PermID (LSEG), OpenCorporates | gleif.org; permid.org; opencorporates.com | Legal-entity identifiers for funds and managers | millions | Worldwide | CC0 / CC BY 4.0 (PermID, registration) / ODbL (API key) | bulk / key / key | no |

## 8. Academic replication datasets

| Source | Finding |
|---|---|
| Zenodo, Harvard Dataverse, openICPSR, Mendeley, figshare | No open deal-level investor→company data was found. Replication packages built on VentureXpert, VentureSource, PitchBook or Crunchbase replace the licensed extracts with placeholders. Zenodo 8089513 ("fate of VC-backed startups") has no files. |
| Kauffman Firm Survey | Restricted (NORC enclave). |
| Startup Cartography Project (Guzman & Stern) | Publishes aggregate entrepreneurial-quality indices; firm-level data is not public. |
| Jay Ritter IPO data | Open; ingested as `ritter_ipo`. |
| Gurdal Ertek, "Augmented Dataset of Unicorn Companies" (Mendeley jnm7f9vzpz, CC BY 4.0) | The CB Insights/Kaggle unicorn list, enriched and formatted for yEd; covered by `cbinsights_unicorns`. |

## 9. Paid sources a full "Plaid for VCs" would connect to

| Provider | What it offers | How access works |
|---|---|---|
| **Crunchbase** | ~3M+ organisations, funding rounds, investors, acquisitions, IPOs, people, company status; the successor to the 2013/2015 open snapshots | REST API v4: Basic (free key, limited org fields), Pro, and Enterprise/Data Licensing (full API and daily CSV export). Separate academic programme. Terms restrict redistribution |
| **PitchBook** (Morningstar) | Deals, valuations, cap tables, funds, fund performance, LPs, M&A, service providers; strongest on US/EU VC and PE | Desktop platform subscription, Excel plug-in, data feeds and API for enterprise licences; university site licences |
| **Dealroom** | European-first startup and VC database, government ecosystem dashboards, signals | Platform subscription; API and data feeds; free or partner access for many public agencies |
| **CB Insights** | Company profiles, financings, investors, Mosaic health scores, the unicorn list, market maps | Platform subscription; API and data feeds for enterprise |
| **Tracxn** | Global coverage, strong in India and emerging markets: companies, rounds, investors, acquisitions, shutdown flags | Platform subscription; API for enterprise |
| **Preqin** (BlackRock) | Fund-level data: fund size, vintage, performance (IRR, TVPI, DPI), LP commitments, GP profiles, deals | Subscription; API and data feeds |
| **Harmonic** | Real-time startup discovery: companies, people, headcount and web signals, funding | API and app subscription (per-seat and API tiers) |
| **LSEG (Refinitiv) VentureXpert / SDC Platinum** | Historical VC and PE rounds and funds since the 1970s, standard in academic work; M&A and IPOs | LSEG Workspace or SDC subscription; academic access through some university subscriptions |
| **S&P Capital IQ Pro** | Private-company financials, transactions, investors, ownership | Subscription; academic access via WRDS at subscribing schools; Xpressfeed for bulk |
| **Dow Jones VentureSource / Factiva** | Historical VC deals (VentureSource, 1990s–2010s) used in many papers | Legacy subscription; availability has changed over time |
| **Bloomberg** | Private-company and deal data, BQL | Terminal; Data License for bulk |
| **Mergermarket / Dealogic (ION Analytics)** | M&A and capital-markets deals, including VC-backed exits | Subscription |
| **Beauhurst** | UK private companies, equity deals, grants, Companies House-linked outcomes | Subscription with API |
| **MSCI Private Capital (Burgiss), Cambridge Associates, Carta** | Fund cash flows and benchmark returns (Burgiss, CA); aggregate private-market data from cap tables (Carta) | Subscription or licence; Carta publishes free aggregate reports only |
| **IVC (Israel), Venture Intelligence / VCCEdge / Inc42 Datalabs (India), IT Juzi / Zero2IPO / CVSource (China), MAGNiTT (MENA), LAVCA / Distrito (LatAm), Briter Bridges / Africa: The Big Deal (Africa), DealStreetAsia (SE Asia)** | Regional deal databases with better local coverage than the global vendors | Subscription; some offer API or CSV export |
| **People Data Labs, Coresignal, Diffbot** | Company firmographics, headcount over time and web signals, useful for inferring shutdowns | API key; free tiers with paid volume |

## 10. Contract notes (changes that would help these sources)

- **More id schemes.**
  - `cusip`: Ritter has it, and Fliar has tickers with exchanges.
  - `uei` / `duns`: SBIR company ids.
  - `siren`, `cnpj`, `crn`: national company numbers for registry outcome joins. Companies House numbers are partly covered by `uk_companies_house`.
  - Exchange-qualified tickers (`NASDAQ:AAPL`). Bare tickers are reused over the years. `ritter_ipo` and `crunchbase2013` work around this by emitting a ticker only when it is unique in the file, and only for U.S. exchanges.
- **Non-Latin names.** `normalize.name_key` drops non-ASCII text, so Korean (KVIC), Chinese and Japanese names get an empty key and cannot be matched. Either transliterate, or fall back to a Unicode-normalized key.
- **Native currency.** Add `round_amount` and `currency` fields alongside `round_amount_usd`. `techeu` converts EUR using the ECB rates it records on USD rounds near the same date, and leaves the amount empty otherwise. KRW fund sizes could not be stored.
- **Acquirer and LP links.**
  - `outcome.acquirer` (name or key). Today the acquirer goes into `detail` as free text.
  - A record kind for LP commitments (`lp_key → fund_key`). IFC, BNDES, EIF and KVIC fund-of-funds data are LP relationships, and the contract has nowhere to put them.
- **Confidence.** Add a per-record confidence or quality tier. Tech.eu publishes one, and Fliar is machine-extracted.
