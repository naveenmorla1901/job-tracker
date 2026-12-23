# app/scheduler/jobs.py
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from concurrent.futures import (
    FIRST_COMPLETED,
    ProcessPoolExecutor,
    wait,
)
# BrokenProcessPool lives in process.py; concurrent.futures only re-exports it
# on Python 3.11+. The OCI host still runs 3.8.
from concurrent.futures.process import BrokenProcessPool
from datetime import datetime, timedelta, timezone
import contextlib
import importlib
import io
import json
import logging
import multiprocessing
import os
import re
import sys
import tempfile
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import ScraperRun, Job
from app.db.crud import upsert_jobs, mark_inactive_jobs
from app.alerts import AlertFlusher
from app.job_window import filter_jobs_to_window
from app.scrapers import (
    get_all_scrapers,
    begin_scraper_run,
    end_scraper_run,
    is_workday_scraper,
    set_workday_budget,
    workday_job_key,
    workday_proxy_count,
    workday_proxy_host_slots,
    workday_zone_slots,
    workday_skipped_count,
)

logger = logging.getLogger(__name__)

# Company name mappings for proper capitalization
COMPANY_NAMES = {
    "accenture": "Accenture",
    "actalent": "Actalent",
    "acxiom": "Acxiom",
    # acxiomllc scrapes the same board as acxiom; keep one company name so the
    # globally unique job_id updates the existing row instead of colliding.
    "acxiomllc": "Acxiom",
    "abbott": "Abbott",
    "adobe": "Adobe",
    "aep": "AEP",
    "airforceone": "Air Force One",
    "allstate": "Allstate",
    # americanelectricpower scrapes the same board as aep.
    "alticeusa": "Altice USA",
    "americanelectricpower": "AEP",
    "amplify": "Amplify",
    "analytica": "Analytica",
    "andhealth": "AndHealth",
    "appliedmaterials": "Applied Materials",
    "airbus": "Airbus",
    "airliquide": "Air Liquide",
    "arcadis": "Arcadis",
    "asmglobal": "ASM Global",
    "assaabloy": "Assa Abloy",
    "assurant": "Assurant",
    "atomic": "Atomic",
    "att": "ATT",
    "autodesk": "Autodesk",
    "az":"astrazeneca",
    "bakerhughes": "Baker Hughes",
    "baptist": "Baptist Health",
    "bcg": "Boston Consulting Group",
    "bechtel": "Bechtel",
    "belron": "belron",
    "berrystreet": "Berry Street",
    "biorender": "BioRender",
    "birlasoft": "Birlasoft",
    "blueyonder": "Blue Yonder",
    "bms": "Bristol Myers Squibb",
    "bosch": "Bosch",
    "boschnorthamerica": "Bosch North America",
    "breadfinancial": "Bread Financial",
    "brellium": "Brellium",
    "brilliantearth": "Brilliant Earth",
    "broadridge": "Broadridge",
    "bah":"Booz Allen Hamilton",
    "boeing": "Boeing",
    "c3ai": "C3.ai",
    "cadence": "Cadence",
    "capitalgroup": "Capital Group",
    "card": "Card",
    "cardinal": "Cardinal",
    "caredx": "CareDx",
    "cargill": "Cargill",
    "carmax": "CarMax",
    "carrier": "Carrier",
    "cat": "Caterpillar",
    "centene": "Centene",
    "centrica": "Centrica",
    "chanel": "Chanel",
    "chartahealth": "Charta Health",
    "chevron": "Chevron",
    "chewy": "Chewy",
    "cigna": "Cigna",
    "cignahealthcare": "Cigna Healthcare",
    "circle": "Circle",
    "citi": "Citi bank",
    "citian": "Citian",
    "clevelandclinic": "Cleveland Clinic",
    "cocacola": "Coca-Cola",
    "colgate": "Colgate-Palmolive",
    "comcast": "Comcast",
    "concentrix": "Concentrix",
    "conviva": "Conviva",
    "corning": "Corning",
    "costco": "Costco",
    "covetrus": "Covetrus",
    "cox": "Cox",
    "cushmanwakefield": "Cushman & Wakefield",
    "cvshealth": "CVS Health",
    "cscc": "Columbus State Community College",
    "danaher": "Danaher",
    "davita": "Davita",
    "deeplens": "Deep Lens",
    "deluxe": "Deluxe Corporation",
    "denverhealth": "Denver Health",
    "deutsche": "Deutsche Bank",
    "dhlsupplychainnorthamerica": "DHL Supply Chain North America",
    "discover": "Capital One (Discover)",
    "disney": "Walt Disney Company",
    "dltrading": "DL Trading",
    "dominionenergy": "Dominion Energy",
    "doosan": "Doosan",
    "duolingo": "Duolingo",
    "ebay": "eBay",
    "eightsleep": "Eight Sleep",
    "elford": "Elford",
    "encova": "Encova Insurance",
    "exiger": "Exiger",
    "expedia": "Expedia",
    "experian": "Experian",
    "expressscripts": "Express Scripts",
    "exxonmobil": "ExxonMobil",
    "ey": "Ernst & Young",
    "factset": "FactSet",
    "fedex": "FedEx",
    "fidelity": "Fidelity",
    "fieldai": "FieldAI",
    "fis": "FIS",
    "flashpoint": "Flashpoint",
    "flexport": "Flexport",
    "foley": "Foley",
    "fractal": "Fractal Analytics",
    "gartner": "Gartner",
    "geaerospace": "GE Aerospace",
    "geico": "GEICO",
    "genentech": "Genentech",
    "generalelectric": "General Electric",
    "gilead": "Gilead Sciences",
    "gitlab": "GitLab",
    "globalfoundries": "GlobalFoundries",
    "gm": "General Motors",
    "greenhouse": "Greenhouse",
    "greif": "Greif",
    "grubhub": "Grubhub",
    "hartford": "Hartford Insurance",
    "hartfordfinancial": "Hartford Financial",
    "hebbia": "Hebbia",
    "heliocampus": "HelioCampus",
    "hexion": "Hexion",
    "hibu": "Hibu",
    "hikma": "Hikma Pharmaceuticals",
    "hikmapharmaceuticalsusa": "Hikma Pharmaceuticals USA",
    "hitachi": "Hitachi",
    "hiya": "Hiya",
    "hmh": "Houghton Mifflin Harcourt",
    "hmhhoughtonmifflinharcourt": "HMH (Houghton Mifflin Harcourt)",
    "homedepot": "Home Depot",
    "hometownticketing": "HomeTown Ticketing",
    "hondadevelopmentandmanufacturingofamerica": "Honda Development & Manufacturing of America",
    "hondanorthamerica": "Honda North America",
    "hondaranddamericas": "Honda R&D Americas",
    "humana": "Humana",
    "huntington": "Huntington Bank",
    "hyundai": "Hyundai Motor America",
    "ibhs": "Insurance Institute for Business & Home Safety",
    "iheart": "iHeartMedia",
    "igs": "IGS Energy",
    "illumio": "Illumio",
    "intel": "Intel",
    "intellinetics": "Intellinetics",
    "internetbrands": "Internet Brands",
    "intrinsic": "Intrinsic",
    "intuitive": "Intuitive Surgical",
    "ivy": "Ivy Tech Community College",
    "illuminate": "Illuminate USA",
    "iqvia": "IQVIA",
    "jameshardie": "James Hardie",
    "jameshardiebuildingproducts": "James Hardie Building Products",
    "jci": "Johnson Controls",
    "jll": "JLL",
    "jnj": "Johnson & Johnson",
    "jonas": "Jonas Software",
    "justappraised": "Just Appraised",
    "kbr": "KBR",
    "keystone": "Keystone",
    "kiewit": "Kiewit",
    "kikoff": "Kikoff",
    "kohls": "Kohl's",
    "kyndryl": "Kyn'dryl",
    "labcorp": "LabCorp",
    "lamresearch": "Lam Research",
    "leidos": "Leidos",
    "lilly": "Eli Lilly",
    "logitech": "Logitech",
    "loopreturns": "Loop Returns",
    "lowes": "Lowe's",
    "lpl": "LPL Financial",
    "marriott": "Marriott International",
    "mars": "Mars",
    "mastercard": "Mastercard",
    "mckesson": "Mckesson",
    "merck": "Merck",
    "merckandco": "Merck & Co",
    "meter": "Meter",
    "micron": "Micron Technology",
    "mlabs": "MLabs",
    "monticelloam": "MONTICELLOAM",
    "montrose": "Montrose Environmental",
    "morganstanley": "Morgan Stanley",
    "mountcarmel": "Mount Carmel Health System",
    "mtbank": "M&T Bank",
    "marmon": "Marmon",
    "mcgill": "McGill",
    "motorola": "Motorola Solutions",
    "msd": "Merck Sharp & Dohme",
    "nationwide": "Nationwide",
    "netjets": "NetJets",
    "nevis": "Nevis Wealth",
    "nike": "Nike",
    "nissan": "Nissan",
    "noblecorp": "Noble Corporation",
    "nordic":"nordic",
    "nordstrom": "Nordstrom",
    "novonordisk": "Novo Nordisk",
    "nrel": "National Laboratory of the Rockies (NREL)",
    "nshs": "Northwell Health",
    "nvidia": "NVIDIA",
    "ohiohealthphysiciangroup": "OhioHealth Physician Group",
    "ohiostatedentalfacultypractice": "Ohio State Dental Faculty Practice",
    "okgov": "State of Oklahoma",
    "oclc": "OCLC",
    "oliverwyman": "Oliver Wyman",
    "olsonkundig": "Olson Kundig",
    "oraclehealth": "Oracle Health",
    "oregon": "State of Oregon",
    "otis": "Otis Worldwide",
    "osu":"ohio state university",
    "ohiohealth": "Ohio Health",
    "paloaltonetworks": "Palo Alto Networks",
    "panerabread": "Panera Bread",
    "pennstate": "Penn State",
    "photon": "Photon",
    "pillartechnology": "Pillar Technology",
    "pinnaclegroup": "PTR Global / Pinnacle Group",
    "pixalate": "Pixalate",
    "pointclickcare": "PointClickCare",
    "premier": "Premier",
    "prologis": "Prologis",
    "progressiveleasing": "Progressive Leasing",
    "pros": "PROS",
    "prysmian": "Prysmian",
    "pse": "Puget Sound Energy",
    "ptrglobal": "PTR Global",
    "pwc": "PwC",
    "qualcomm": "Qualcomm",
    "raisingcanes": "Raising Cane's",
    "raisingcaneschickenfingers": "Raising Cane's Chicken Fingers",
    "redsail": "RedSail Technologies",
    "reducto": "Reducto",
    "robertbosch": "Robert Bosch",
    "rtx": "RTX",
    "rtxraytheon": "RTX (Raytheon)",
    "rwx": "RWX",
    "safelite": "Safelite Group",
    "sap": "SAP",
    "sapamerica": "SAP America",
    "scotiabank": "Scotiabank",
    "sei": "Software Engineering Institute",
    "shaw": "Shaw Industries",
    "siemenshealthineers": "Siemens Healthineers",
    "unitedhealthgroup": "UnitedHealth Group",
    "microsoft": "Microsoft",
    "wipro": "Wipro",
    "deloitte": "Deloitte",
    "slalom": "Slalom",
    "siemens": "Siemens",
    "mettlertoledo": "Mettler-Toledo",
    "globelife": "Globe Life",
    "evercommerce": "EverCommerce",
    "clevelandcliffs": "Cleveland-Cliffs",
    "whitecastle": "White Castle",
    "8451": "84.51°",
    "asm": "ASM",
    "axon": "Axon",
    "block": "Block",
    "braze": "Braze",
    "constantcontact": "Constant Contact",
    "cookunity": "CookUnity",
    "coursera": "Coursera",
    "cresta": "Cresta",
    "epicgames": "Epic Games",
    "esri": "Esri",
    "faire": "Faire",
    "fanduel": "FanDuel",
    "flatironhealth": "Flatiron Health",
    "formic": "Formic",
    "godaddy": "GoDaddy",
    "heygen": "HeyGen",
    "himarley": "Hi Marley",
    "hiddenlayer": "HiddenLayer",
    "honeycombinsurance": "Honeycomb Insurance",
    "hunterdouglas": "Hunter Douglas",
    "insurify": "Insurify",
    "intersystems": "InterSystems",
    "janestreet": "Jane Street",
    "jensenhughes": "Jensen Hughes",
    "klaviyo": "Klaviyo",
    "layerhealth": "Layer Health",
    "lightningai": "Lightning AI",
    "mavenclinic": "Maven Clinic",
    "mozilla": "Mozilla",
    "netbrain": "NetBrain",
    "neuralink": "Neuralink",
    "nuro": "Nuro",
    "offerup": "OfferUp",
    "onestream": "OneStream Software",
    "onetrust": "OneTrust",
    "oscarhealth": "Oscar Health",
    "pagerduty": "PagerDuty",
    "patientpoint": "PatientPoint",
    "prizepicks": "PrizePicks",
    "quantifind": "Quantifind",
    "robotsandpencils": "Robots and Pencils",
    "rocketlab": "Rocket Lab",
    "rockstargames": "Rockstar Games",
    "roku": "Roku",
    "scopely": "Scopely",
    "smartrent": "SmartRent",
    "stitchfix": "Stitch Fix",
    "thatch": "Thatch",
    "nytimes": "The New York Times",
    "toast": "Toast",
    "torcrobotics": "Torc Robotics",
    "trace3": "Trace3",
    "vaco": "Vaco by Highspring",
    "waymo": "Waymo",
    "worldquant": "WorldQuant",
    "ziprecruiter": "ZipRecruiter",
    "zscaler": "Zscaler",
    "armada": "Armada",
    "3redpartners": "3Red Partners",
    "aperioglobal": "Aperio Global",
    "counterpart": "Counterpart",
    "zoro": "Zoro",
    "gyde": "Gyde",
    "raft": "Raft",
    "engine": "Engine",
    "axleinformatics": "Axle Informatics",
    "arrivelogistics": "Arrive Logistics",
    "orioninnovation": "Orion Innovation",
    "aeva": "Aeva",
    "extremenetworks": "Extreme Networks",
    "kobie": "Kobie",
    "moonpay": "MoonPay",
    "simulmedia": "Simulmedia",
    "veeva": "Veeva Systems",
    "zoox": "Zoox",
    "airwallex": "Airwallex",
    "appfolio": "AppFolio",
    "clickhouse": "ClickHouse",
    "datologyai": "DatologyAI",
    "harvey": "Harvey",
    "horizon3ai": "Horizon3.ai",
    "hyperexponential": "hyperexponential",
    "mgtinsurance": "MGT Insurance",
    "nooks": "Nooks",
    "patreon": "Patreon",
    "radai": "Rad AI",
    "snyk": "Snyk",
    "whoop": "Whoop",
    "latentlabs": "Latent Labs",
    "poolside": "Poolside",
    "goodrx": "GoodRx",
    "abbvie": "AbbVie",
    "aristanetworks": "Arista Networks",
    "continental": "Continental",
    "cityofnewyork": "City of New York",
    "univar": "Univar Solutions",
    "expedient": "Expedient",
    "boardinternational": "Board International",
    "tcetra": "T-CETRA",
    "snaplogic": "SnapLogic",
    "sourcebooks": "Sourcebooks",
    "speak": "Speak",
    "spglobal": "S&P Global",
    "splunk": "Splunk",
    "stackadapt": "StackAdapt",
    "supplydynamics": "Supply Dynamics",
    "swishanalytics": "Swish Analytics",
    "synechron": "Synechron",
    "ups": "UPS",
    "radian": "Radian",
    "rakuten": "Rakuten",
    "reliaquest": "ReliaQuest",
    "relx": "Relx",
    "republic": "Republic Services",
    "rochester": "University of Rochester",
    "rockwell": "Rockwell Automation",
    "ryan": "Ryan",
    "salesforce": "Salesforce",
    "samsung": "Samsung",
    "sanofi": "Sanofi",
    "scottsmiracle": "Scotts Miracle-Gro",
    # smg / scottsmiraclegro scrape the same board as scottsmiracle.
    "smg": "Scotts Miracle-Gro",
    "scottsmiraclegro": "Scotts Miracle-Gro",
    "snc": "SNC-Lavalin",
    "snapchat": "Snap Inc.",
    "socure": "Socure",
    "statestreet": "State Street",
    "sunlife": "Sun Life",
    "takeda": "Takeda Pharmaceutical",
    "target": "Target Corporation",
    "thermofisher": "Thermo Fisher Scientific",
    "travelers": "Travelers Insurance",
    "tyson": "Tyson Foods",
    "ulse":"UL Research Institutes",
    "unhcr": "Office of the United Nations High Commissioner for Refugees",
    "umd":"University of Maryland",
    "usaa":"USAA",
    "ur":"united rentals",
    "usbank":"US Bank",
    "verily": "Verily",
    "verizon": "Verizon",
    "milwaukee":"milwaukee",
    "etsy":"etsy",
    "worldvision": "World Vision international",
    "woodward": "Woodwards",
    "walmart": "Walmart",
    "wellsfargo": "Wells Fargo & Company",
    "wellsky": "Wellsky",
    "warnerbros": "Warner Bros.",
    "workday": "Workday",
    "x": "xAI (X)",
    "xpanse": "Xpanse",
    "zillow": "Zillow",
    "zoom": "Zoom",
    "threem": "3M",
    "agilent": "Agilent Technologies",
    "aig": "AIG",
    "alteryx": "Alteryx",
    "amerilife": "AmeriLife",
    "amgen": "Amgen",
    "analogdevices": "Analog Devices",
    "bankofamerica": "Bank of America",
    "biogen": "Biogen",
    "baincapital": "Bain Capital",
    "broadcom": "Broadcom",
    "caresource": "CareSource",
    "centific": "Centific",
    "crowdstrike": "CrowdStrike",
    "draftkings": "DraftKings",
    "dukeenergy": "Duke Energy",
    "fiserv": "Fiserv",
    "fox": "Fox Corporation",
    "frostbank": "Frost Bank",
    "generac": "Generac",
    "generalmills": "General Mills",
    "gsk": "GSK",
    "guidehouse": "Guidehouse",
    "hollandknight": "Holland & Knight",
    "ibotta": "Ibotta",
    "illumina": "Illumina",
    "kiongroup": "KION Group",
    "kla": "KLA Corporation",
    "lennar": "Lennar",
    "marvell": "Marvell Semiconductor",
    "bcbsma": "Blue Cross Blue Shield of Massachusetts",
    "medtronic": "Medtronic",
    "modmed": "ModMed",
    "moderna": "Moderna",
    "morningstar": "Morningstar",
    "nxp": "NXP Semiconductors",
    "onemagnify": "OneMagnify",
    "pacificlife": "Pacific Life",
    "paper": "Paper",
    "pluralsight": "Pluralsight",
    "pnc": "PNC",
    "prodege": "Prodege",
    "radiancetech": "Radiance Technologies",
    "redhat": "Red Hat",
    "rocket": "Rocket Companies",
    # quickenloans is the Workday tenant slug for the same Rocket board.
    "quickenloans": "Rocket Companies",
    "root": "Root Insurance",
    "servicetitan": "ServiceTitan",
    "shipt": "Shipt",
    "signet": "Signet Jewelers",
    "snapfinance": "Snap Finance",
    "tiaa": "TIAA",
    "totalwine": "Total Wine & More",
    "tricorbraun": "TricorBraun",
    "turo": "Turo",
    "vertex": "Vertex Pharmaceuticals",
    "visa": "Visa",
    "vizient": "Vizient",
    "vumc": "Vanderbilt University Medical Center",
    "westernalliance": "Western Alliance Bank",
    "wework": "WeWork",
    "agilon": "Agilon Health",
    "ashland": "Ashland",
    "huron": "Huron (AXIA Consulting)",
    "epiq": "Epiq",
    "erpa": "ERP Analysts",
    "fifththird": "Fifth Third Bank",
    "genpact": "Genpact",
    "lower": "Lower",
    "nationwidechildrens": "Nationwide Children's Hospital",
    "sedgwick": "Sedgwick",
    "protiviti": "Protiviti",
    "abercrombie": "Abercrombie & Fitch",
    "roguefitness": "Rogue Fitness",
    "nisource": "NiSource",
    "brown": "Brown University",
    "bostonscientific": "Boston Scientific",
    "synopsys": "Synopsys",
    "toyota": "Toyota Motor North America",
    # ATS boards from the company sheet that were marked scrape=FALSE. They are
    # high-signal AI/data employers and are safe to poll through the shared
    # Greenhouse/Lever/Ashby/SmartRecruiters fetchers.
    "airapps": "Air Apps",
    "cantina": "Cantina",
    "deposco": "Deposco",
    "nirvana": "Nirvana Insurance",
    "ramp": "Ramp",
    "realitydefender": "Reality Defender",
    "robinhood": "Robinhood",
    "adswerveinc": "Adswerve",
    "anthropic": "Anthropic",
    "betterhelpcom": "BetterHelp",
    "blend": "Blend",
    "boxinc": "Box",
    "dataiku": "Dataiku",
    "discord": "Discord",
    "doordashusa": "DoorDash",
    "etchedai": "Etched",
    "extend": "Extend",
    "gensyn": "Gensyn",
    "gofundme": "GoFundMe",
    "imaginepediatrics": "Imagine Pediatrics",
    "lucidmotors": "Lucid Motors",
    "moloco": "Moloco",
    "newsbreak": "NewsBreak",
    "pairteam": "Pair Team",
    "point72": "Point72",
    "scaleai": "Scale AI",
    "snorkelai": "Snorkel AI",
    "tenstorrent": "Tenstorrent",
    "thetradedesk": "The Trade Desk",
    "tubitv": "Tubi",
    "upgrade": "Upgrade",
    "dnwest": "Donor Network West",
    "hatchit": "HatchIt",
    "immuta": "Immuta",
    "pingwind": "PingWind",
    "nielseniq": "NielsenIQ",
    # Oracle HCM Candidate Experience boards.
    "chase": "Chase",
    "citizens": "Citizens Bank",
    "mayoclinic": "Mayo Clinic",
    "navyfederal": "Navy Federal Credit Union",
    "oraclecloud": "Oracle",
    "perficient": "Perficient",
    "vertiv": "Vertiv",
    # Taleo, Breezy HR, and BambooHR boards.
    "altair": "Altair",
    "accrete": "Accrete",
    "reveleer": "Reveleer",
    "aicadium": "Aicadium",
    # Boards that moved from Greenhouse/Lever to Ashby.
    "notion": "Notion",
    "thumbtack": "Thumbtack",
    "wayve": "Wayve",
    # Additional Workday boards from the company sheet.
    "cardinalhealth": "Cardinal Health",
    "endeavorhealth": "Endeavor Health",
    "progleasing": "Prog Leasing",
    "rockwellautomation": "Rockwell Automation",
    "thehartford": "The Hartford",
    # Portals newly marked scrape=TRUE in the Job Portal sheet.
    "choa": "Children's Healthcare of Atlanta",
    "resmed": "ResMed",
    "jabil": "Jabil",
    "minimed": "MiniMed",
    "skechers": "Skechers",
    "dallascityhall": "City of Dallas",
    "americanfidelity": "American Fidelity",
    "northeastern": "Northeastern University",
    "freudenberg": "Freudenberg-NOK",
    "invesco": "Invesco",
    # Tech/AI boards with live public ATS APIs.
    "affirm": "Affirm",
    "airbnb": "Airbnb",
    "airtable": "Airtable",
    "asana": "Asana",
    "brex": "Brex",
    "chime": "Chime",
    "cloudflare": "Cloudflare",
    "coinbase": "Coinbase",
    "databricks": "Databricks",
    "datadog": "Datadog",
    "dropbox": "Dropbox",
    "elastic": "Elastic",
    "figma": "Figma",
    "gusto": "Gusto",
    "instacart": "Instacart",
    "lyft": "Lyft",
    "mongodb": "MongoDB",
    "okta": "Okta",
    "peloton": "Peloton",
    "pinterest": "Pinterest",
    "reddit": "Reddit",
    "roblox": "Roblox",
    "samsara": "Samsara",
    "sofi": "SoFi",
    "spacex": "SpaceX",
    "stripe": "Stripe",
    "twilio": "Twilio",
    "twitch": "Twitch",
    "vercel": "Vercel",
    "miro": "Miro",
    "openai": "OpenAI",
    "plaid": "Plaid",
    "snowflake": "Snowflake",
    "supabase": "Supabase",
    "palantir": "Palantir",
    "spotify": "Spotify",
    # Eightfold PCS boards.
    "ukg": "UKG",
    # Previously dead boards that moved to Ashby.
    "g2crowd": "G2",
    "haus": "Haus",
    "qumulo": "Qumulo",
    "sensortower": "Sensor Tower",
    # Columbus Companies tab — public ATS boards.
    "assent": "Assent",
    "branchinsurance": "Branch Insurance",
    "abinbev": "Anheuser-Busch",
    "captech": "CapTech Consulting",
    "candid": "Candid",
    "arcos": "ARCOS",
    "finitestate": "Finite State",
    "triplewhale": "Triple Whale",
    "telusdigital": "TELUS Digital",
    "smith": "Smith",
    "niobium": "Niobium Microsystems",
    "northwoods": "Northwoods",
    "fmx": "FMX",
    "irthsolutions": "Irth Solutions",
    "mihomes": "M/I Homes",
    "telligen": "Telligen Tech",
    "intelliguard": "Intelliguard",
    "lucy": "Lucy AI",
    "igsenergy": "IGS Energy",
    "scotts": "Scotts Miracle-Gro",
    "amazon": "Amazon",
    "coreweave": "CoreWeave",
    "westfield": "Westfield Insurance",
    "worthington": "Worthington Enterprises",
    "worthingtonsteel": "Worthington Steel",
    "icumedical": "ICU Medical",
    "cas": "CAS",
    "corvel": "CorVel",
    "biglots": "Big Lots",
    "dell": "Dell Technologies",
    "paradigmhealth": "Paradigm Health",
    "grange": "Grange Insurance Tech",
    "ibp": "Installed Building Products",
    "lickingmemorial": "Licking Memorial Health Systems",
    "truecommerce": "TrueCommerce",
    "firsthand": "firsthand",
    "assetwatch": "AssetWatch",
    "exl": "EXL",
    "lexisnexis": "LexisNexis",
    "ssctech": "SS&C Technologies",
    "redihealth": "Redi.Health",
    "revolutiongroup": "Revolution Group",
    "wdpartners": "WD Partners",
    "quantumhealth": "Quantum Health",
    "elevancehealth": "Elevance Health",
    "beambenefits": "Beam Benefits",
    "forgebiologics": "Forge Biologics",
    "honda": "Honda",
    "dhl": "DHL Supply Chain",
    "battelle": "Battelle",
    "nirvana": "Nirvana Insurance",
    "pathrobotics": "Path Robotics",
    "emplifi": "Emplifi",
    "mentorcliq": "MentorcliQ",
    "teamdynamix": "TeamDynamix",
    "upstart": "Upstart",
    "anduril": "Anduril Industries",
    # Job Portal tab — missing P0 Workday boards and large P1 employers.
    "capitalone": "Capital One",
    "cengage": "Cengage Group",
    "chamberlain": "Chamberlain",
    "fico": "FICO",
    "gapinc": "Gap Inc.",
    "gentex": "Gentex Corporation",
    "imh": "Intermountain Health",
    "keybank": "KeyBank",
    "oneoncology": "OneOncology",
    "raymondjames": "Raymond James",
    "xboxgaming": "Activision Blizzard",
    "adventhealth": "AdventHealth",
    "alight": "Alight",
    "adonis": "Adonis",
    "aircall": "Aircall",
    "americanexpress": "American Express",
    "hilton": "Hilton",
    "honeywell": "Honeywell",
    "bny": "BNY Mellon",
    "paypal": "PayPal",
    "mbrdna": "Mercedes-Benz R&D North America",
    "babelstreet": "Babel Street",
    "bevi": "Bevi",
    "braintrust": "Braintrust",
    "capco": "Capco",
    "carrotfertility": "Carrot Fertility",
    "chaosindustries": "CHAOS Industries",
    "definitivehc": "Definitive Healthcare",
    "algorized": "Algorized",
    "atlanticcoastmortgage": "Atlantic Coast Mortgage",
    "readme": "ReadMe",
    "bcbsmi": "Blue Cross Blue Shield of Michigan",
    "emerson": "Emerson Electric",
    "fortinet": "Fortinet",
    "centricconsulting": "Centric Consulting",
    "altentechnologyusa": "ALTEN Technology USA",
    "amway": "Amway",
    "aosmith": "A.O. Smith",
    "aqr": "AQR Capital Management",
    "arrow": "Arrow Electronics",
    "artefact": "Artefact",
    "bandwidth": "Bandwidth",
    "basf": "BASF",
    "basspro": "Bass Pro Shops",
    "bdx": "Becton Dickinson",
    "benchling": "Benchling",
    "billcom": "Bill.com",
    "clark": "Clark",
    "cribl": "Cribl",
    "cygnus": "Cygnus Professionals",
    "dandy": "Dandy",
    "datavisor": "DataVisor",
    "designedconveyorsystems": "Designed Conveyor Systems",
    "equinox": "Equinox",
    "fanatics": "Fanatics",
    "firstsolar": "First Solar",
    "fuseenergy": "Fuse Energy",
    "garnerhealth": "Garner Health",
    "gendigital": "Gen Digital",
    "ginkgobioworks": "Ginkgo Bioworks",
    "gradial": "Gradial",
    "groq": "Groq",
    "gunnisonvalleyhealth": "Gunnison Valley Health",
    "helix": "Helix",
    "highspring": "Highspring",
    "hippocraticai": "Hippocratic AI",
    "ifs": "IFS",
    "interfaceai": "Interface.ai",
    "jerryai": "Jerry.ai",
    "jobgether": "Jobgether",
    "johnsnowlabs": "John Snow Labs",
    "kavaliro": "Kavaliro",
    "laminar": "Laminar",
    "lilasciences": "Lila Sciences",
    "loop": "Loop",
    "maintainx": "MaintainX",
    "meeruai": "Meeru AI Inc",
    "mixpanel": "Mixpanel",
    "modernfamilylaw": "Modern Family Law",
    "mytra": "Mytra",
    "newreach": "NewReach",
    "ohiodas": "Ohio Department of Administrative Services",
    "onsemi": "ON Semiconductor",
    "panelmatic": "Panelmatic",
    "pathai": "PathAI",
    "pinecone": "Pinecone",
    "quizlet": "Quizlet",
    "redwoodsoftware": "Redwood Software",
    "rillet": "Rillet",
    "securebio": "SecureBio",
    "agon": "Agon",
    "avicena": "Avicena",
    "blacksemiconductor": "Black Semiconductor",
    "boltz": "Boltz",
    "cesiumastro": "CesiumAstro",
    "commitbiologics": "Commit Biologics",
    "databento": "Databento",
    "embo": "Embo",
    "galvanizetherapeutics": "Galvanize Therapeutics",
    "generaltranslation": "General Translation",
    "genesisai": "Genesis AI",
    "harbinger": "Harbinger",
    "honehealth": "Hone Health",
    "hypersonica": "Hypersonica",
    "imprint": "Imprint",
    "isomorphiclabs": "Isomorphic Labs",
    "langchain": "LangChain",
    "linq": "Linq",
    "mercor": "Mercor",
    "modernindustrials": "Modern Industrials",
    "mosaicintelligence": "Mosaic Intelligence",
    "noeri": "Noeri",
    "nominal": "Nominal",
    "northwoodspace": "Northwood Space",
    "onodrim": "Onodrim",
    "payhawk": "Payhawk",
    "pliant": "Pliant",
    "reflectorbital": "Reflect Orbital",
    "remedyrobotics": "Remedy Robotics",
    "second": "Second",
    "sentra": "Sentra",
    "spines": "Spines",
    "tractian": "Tractian",
    "traversal": "Traversal",
    "tutorintelligence": "Tutor Intelligence",
    "uforce": "UFORCE",
    "vumedi": "VuMedi",
    "zushealth": "Zus Health",
    "modelml": "Model ML",
    "science": "Science",
    "8090solutions": "8090 Solutions",
    "acuityanalytics": "Acuity Analytics",
    "altoslabs": "Altos Labs",
    "anyscale": "Anyscale",
    "applovin": "AppLovin",
    "arcade": "Arcade",
    "assorthealth": "Assort Health",
    "bishopfox": "Bishop Fox",
    "blackrockneurotech": "Blackrock Neurotech",
    "bluelabs": "BlueLabs",
    "cambridgemobiletelematics": "Cambridge Mobile Telematics",
    "carbonrobotics": "Carbon Robotics",
    "cartesia": "Cartesia",
    "caseguard": "CaseGuard",
    "ciq": "CIQ",
    "commerceiq": "CommerceIQ",
    "covar": "CoVar",
    "distylai": "Distyl AI",
    "earnin": "EarnIn",
    "enzotechgroup": "Enzo Tech Group",
    "evolver": "Evolver",
    "fanaticsbettingandgaming": "Fanatics Betting & Gaming",
    "federato": "Federato",
    "firstup": "Firstup",
    "florencehealthcare": "Florence Healthcare",
    "formationbio": "Formation Bio",
    "genscriptprobio": "GenScript/ProBio",
    "gotion": "Gotion",
    "helion": "Helion",
    "humansignal": "HumanSignal",
    "iambictherapeutics": "Iambic Therapeutics",
    "icapital": "iCapital",
    "innodata": "Innodata",
    "invisibletechnologies": "Invisible Technologies",
    "judihealthcapitalrx": "Judi Health/Capital Rx",
    "jumptrading": "Jump Trading",
    "launchdarkly": "LaunchDarkly",
    "level": "Level",
    "lhh": "LHH",
    "life360": "Life360",
    "ludorobotics": "Ludo Robotics",
    "mazetx": "Maze Tx",
    "mercury": "Mercury",
    "newtonx": "NewtonX",
    "obinai": "Obin AI",
    "ownercom": "Owner.com",
    "pagerhealth": "Pager Health",
    "pave": "Pave",
    "pendo": "Pendo",
    "percepta": "Percepta",
    "physicalintelligence": "Physical Intelligence",
    "quora": "Quora",
    "rescale": "Rescale",
    "salt": "Salt",
    "schrodinger": "Schrödinger",
    "seeq": "Seeq",
    "sekai": "Sekai",
    "sendbird": "Sendbird",
    "sevaro": "Sevaro",
    "simplestaffing": "Simple Staffing",
    "simplisafe": "SimpliSafe",
    "sixt": "SIXT",
    "skydio": "Skydio",
    "smarsh": "Smarsh",
    "stepstonegroup": "StepStone Group",
    "stratadecisiontechnology": "Strata Decision Technology",
    "tebra": "Tebra",
    "wonderfulcompany": "The Wonderful Company",
    "theetechgroup": "The E Tech Group",
    "togetherai": "Together AI",
    "tsmg": "TSMG",
    "uberfreight": "Uber Freight",
    "vaticlabs": "Vatic Labs",
    "vectra": "Vectra",
    "virtufinancial": "Virtu Financial",
    "voxel": "Voxel",
    "within": "WITHIN",
    "abridge": "Abridge",
    "aestudio": "AE Studio",
    "absentialabs": "Absentia Labs",
    "allocate": "Allocate",
    "andela": "Andela",
    "avride": "Avride",
    "baseten": "Baseten",
    "bdo": "BDO",
    "betterup": "BetterUp",
    "biohub": "Biohub",
    "canonical": "Canonical",
    "cambiareducation": "Cambiar Education",
    "cerebrassystems": "Cerebras Systems",
    "ciklum": "Ciklum",
    "coherehealth": "Cohere Health",
    "cohere": "Cohere",
    "collinearai": "Collinear AI",
    "cloudforce": "Cloudforce",
    "commure": "Commure",
    "cognite": "Cognite",
    "coramai": "Coram AI",
    "cubesoftware": "Cube Software",
    "deepintent": "DeepIntent",
    "drata": "Drata",
    "dunnhumby": "dunnhumby",
    "enova": "Enova",
    "entrata": "Entrata",
    "evelegal": "Eve Legal",
    "firecrawl": "Firecrawl",
    "fireworksai": "Fireworks AI",
    "fetchrewards": "Fetch Rewards",
    "fschumacherandco": "F. Schumacher & Co",
    "forwardnetworks": "Forward Networks",
    "grahamcapitalmanagementlp": "Graham Capital Management",
    "hackerrank": "HackerRank",
    "grantthornton": "Grant Thornton",
    "humblerobotics": "Humble Robotics",
    "intercom": "Intercom",
    "itradenetwork": "iTradeNetwork",
    "ironclad": "Ironclad",
    "kardfinancial": "Kard Financial",
    "kapitus": "Kapitus",
    "knotch": "Knotch",
    "kodiak": "Kodiak",
    "komodohealth": "Komodo Health",
    "liquidai": "Liquid AI",
    "machinify": "Machinify",
    "matchgroup": "Match Group",
    "mentimeter": "Mentimeter",
    "natera": "Natera",
    "newlimit": "NewLimit",
    "newrocket": "NewRocket",
    "normai": "Norm Ai",
    "notablehealth": "Notable Health",
    "observeai": "Observe.AI",
    "onboard": "OnBoard",
    "openx": "OpenX",
    "otterai": "Otter.ai",
    "oura": "Oura",
    "permitflow": "PermitFlow",
    "planet": "Planet",
    "podium": "Podium",
    "pomelocare": "Pomelo Care",
    "prolific": "Prolific",
    "questdiagnostics": "Quest Diagnostics",
    "quilter": "Quilter",
    "quinstreet": "QuinStreet",
    "purestorage": "Pure Storage",
    "replit": "Replit",
    "sambatv": "Samba TV",
    "sandboxaq": "SandboxAQ",
    "sayari": "Sayari",
    "prosidianconsulting": "ProSidian Consulting",
    "seamlessai": "Seamless.AI",
    "shifttechnology": "Shift Technology",
    "sovrn": "Sovrn",
    "sonyinteractiveentertainment": "Sony Interactive Entertainment",
    "speechify": "Speechify",
    "staples": "Staples",
    "spreeai": "SpreeAI",
    "striveworks": "Striveworks",
    "taktile": "Taktile",
    "tanium": "Tanium",
    "tatari": "Tatari",
    "telnyx": "Telnyx",
    "teamworks": "Teamworks",
    "thenuclearcompany": "The Nuclear Company",
    "triplelift": "Triplelift",
    "uber": "Uber",
    "ucsf": "UCSF",
    "until": "Until",
    "valence": "Valence",
    "veeam": "Veeam",
    "vectara": "Vectara",
    "varickagents": "Varick Agents",
    "via": "Via",
    "webai": "webAI",
    "wisprflow": "Wispr Flow",
    "westerndigital": "Western Digital",
    "withcoverage": "WithCoverage",
    "worthwhile": "Worthwhile",
    "xometry": "Xometry",
    "scoutmotors": "Scout Motors",
    "cornerstone": "Cornerstone",
    "starbucks": "Starbucks",
    "purdueuniversity": "Purdue University",
    "skyworkssolutions": "Skyworks Solutions",
    "sumitomomitsuibankingcorporation": "Sumitomo Mitsui Banking Corporation",
    "hcltech": "HCLTech",
    "pgande": "PG&E",
    "cdcfoundation": "CDC Foundation",
    "cliniciannexus": "Clinician Nexus",
    "columbuscollaboratory": "Columbus Collaboratory",
    "columbusmetropolitanlibrary": "Columbus Metropolitan Library",
    "communitycareofnorthcarolina": "Community Care of North Carolina",
    "cranegroupcraneplastics": "Crane Group / Crane Plastics",
    "darwill": "Darwill",
    "educationalsolutions": "Educational Solutions",
    "environmentaldesigngroup": "Environmental Design Group",
    "jenissplendidicecreams": "Jeni's Splendid Ice Creams",
    "qlarant": "Qlarant",
    "romanoffgroupofcompanies": "Romanoff Group of Companies",
    "vistageworldwide": "Vistage Worldwide",
    "cirruslogic": "Cirrus Logic",
    "abbott_careers": "Abbott",
    "adobe_careers": "Adobe",
    "alight_careers": "Alight",
    "arrow_careers": "Arrow Electronics",
    "basspro_careers": "Bass Pro Shops",
    "cvshealth_careers": "CVS Health",
    "davita_careers": "Davita",
    "evercommerce_careers": "EverCommerce",
    "fiserv_careers": "Fiserv",
    "frostbank_careers": "Frost Bank",
    "gsk_careers": "GSK",
    "humana_careers": "Humana",
    "kohls_careers": "Kohl's",
    "msd_careers": "Merck Sharp & Dohme",
    "pacificlife_careers": "Pacific Life",
    "pnc_careers": "PNC",
    "radian_careers": "Radian",
    "skechers_careers": "Skechers",
    "statestreet_careers": "State Street",
    "thermofisher_careers": "Thermo Fisher Scientific",
    "toyota_careers": "Toyota Motor North America",
    "usbank_careers": "US Bank",
    "warnerbros_careers": "Warner Bros.",
    "nvidia_careers": "NVIDIA",
    "bms_careers": "Bristol Myers Squibb",
    "appliedmaterials_careers": "Applied Materials",
    "az_careers": "astrazeneca",
    "citi_careers": "Citi bank",
    "micron_careers": "Micron Technology",
}


def _init_scraper_role_maps():
    DS = "Data Science"
    DSPS = "Data Scientist python SQL"
    DA = "Data Analyst"
    DAV = "Data Analyst visualization"
    MLE = "Machine Learning Engineer python SQL"
    AI = "AI Engineer python SQL"
    AIR = "AI Research Engineer python"
    NLP = "Natural Language Processing Engineer AI python"
    CVE = "Computer Vision Engineer AI python"
    GAE = "Generative AI Engineer python"
    SQL = "SQL Developer"
    LLM = "LLM Engineer"
    PE = "Prompt Engineer"
    MLOPS = "MLOps Engineer"
    AIARCH = "AI/ML Architect"
    AIIE = "AI Infrastructure Engineer"
    DE = "Data Engineer"
    GENAI_ARCH = "Generative AI Architect"
    LLMR = "AI/LLM Researcher"
    FME = "Foundation Model Engineer"
    RAG_ENG = "RAG Engineer"
    AIAG = "AI Agent Engineer"
    default_roles = [DS, DSPS, DAV, DA, MLE, AI, AIR, NLP, CVE, GAE, SQL, LLM, PE, MLOPS, AIARCH, AIIE, DE, GENAI_ARCH, LLMR, FME, RAG_ENG, AIAG]
    base_roles = list(default_roles)
    companies_with_custom_roles = [
        "oclc", "accenture", "acxiom", "acxiomllc", "abbott", "adobe", "aep",
        "allstate", "americanelectricpower", "amplify",
        "appliedmaterials", "airliquide", "airbus", "asmglobal", "assurant",
        "att", "autodesk", "az", "baptist", "bah", "belron", "boeing",
        "broadridge", "cadence", "card", "cardinal", "carmax", "carrier", "cat",
        "centrica", "chanel", "citi", "clevelandclinic", "cocacola", "comcast",
        "covetrus", "cox", "cscc", "cushmanwakefield", "cvshealth", "davita",
        "deluxe", "denverhealth", "deutsche", "discover", "disney", "encova",
        "expedia", "etsy", "factset", "fedex", "fidelity", "fractal", "gartner",
        "geico", "gilead", "gm", "greif", "grubhub", "hartford", "hitachi",
        "homedepot", "humana", "huntington", "iheart", "igs", "intel", "iqvia",
        "illuminate", "ivy", "jll", "jonas", "leidos", "lilly", "kbr", "kohls",
        "kyndryl", "logitech", "marmon", "mcgill", "mckesson", "milwaukee",
        "montrose", "morganstanley", "motorola", "msd", "mtbank", "nationwide",
        "nissan", "noblecorp", "nordic", "nordstrom", "nrel", "nshs", "nvidia",
        "okgov", "oregon", "osu", "otis", "ohiohealth", "pennstate", "premier",
        "prologis", "progressiveleasing", "prysmian", "radian", "rakuten",
        "republic", "reliaquest", "relx", "rochester", "rockwell", "ryan",
        "salesforce", "samsung", "sanofi", "scottsmiracle", "smg", "snc",
        "socure", "statestreet", "sunlife", "takeda", "target", "thermofisher",
        "travelers", "tyson", "ulse", "umd", "unhcr", "ups", "ur", "usaa",
        "usbank", "verily", "verizon", "walmart", "warnerbros", "wellsfargo",
        "wellsky", "woodward", "workday", "worldvision", "x", "xpanse",
        "zillow", "zoom",
        "threem", "agilent", "aig", "alteryx", "amerilife", "amgen",
        "analogdevices", "bankofamerica", "biogen", "baincapital", "broadcom",
        "caresource", "centific", "crowdstrike", "draftkings", "dukeenergy",
        "fiserv", "fox", "frostbank", "generac", "generalmills", "gsk",
        "guidehouse", "hollandknight", "ibotta", "illumina", "kiongroup",
        "kla", "lennar", "marvell", "bcbsma", "medtronic", "modmed",
        "moderna", "morningstar", "nxp", "onemagnify", "pacificlife", "paper",
        "pluralsight", "pnc", "prodege", "radiancetech", "redhat", "rocket",
        "root", "servicetitan", "shipt", "signet", "snapfinance", "tiaa",
        "totalwine", "tricorbraun", "turo", "vertex", "visa", "vizient",
        "vumc", "westernalliance", "wework", "agilon", "ashland", "huron",
        "epiq", "erpa", "fifththird", "genpact", "lower",
        "nationwidechildrens", "sedgwick", "protiviti", "abercrombie",
        "roguefitness", "nisource", "brown", "bostonscientific", "synopsys",
        "toyota"
    ]
    custom_roles = {name: list(base_roles) for name in companies_with_custom_roles}
    # xAI uses "Model Engineer" for its core AI roles; the shared role list has
    # no matching phrase, so search that title only on the X/xAI board.
    custom_roles["x"].append("Model Engineer")
    return default_roles, custom_roles


_DEFAULT_ROLES, _CUSTOM_ROLES = _init_scraper_role_maps()


# Workday caps each search at its top 20 results and rate-limits every tenant
# from shared hosts, so Workday boards get a short list of broad, high-signal
# queries instead of the 22-role default. Seven searches cut Workday request
# volume by ~3x while still covering data science, ML, AI, and MLOps titles;
# splitting AI across four queries recovers results the 20-hit cap would hide.
WORKDAY_ROLE_QUERIES = [
    "Data Scientist",
    "Machine Learning Engineer",
    "AI Engineer",
    "AI Researcher",
    "Generative AI",
    "LLM Engineer",
    "MLOps Engineer",
]


def resolve_roles_for_scraper(scraper_name, roles=None):
    """Return the role query list for a scraper (same rules as run_scraper when roles is None)."""
    if roles is not None:
        return roles
    if is_workday_scraper(scraper_name):
        # Keep board-specific extras (e.g. xAI's "Model Engineer") without
        # pulling back the full default list.
        extras = [
            role for role in _CUSTOM_ROLES.get(scraper_name, [])
            if role not in _DEFAULT_ROLES
        ]
        return WORKDAY_ROLE_QUERIES + extras
    return _CUSTOM_ROLES.get(scraper_name, _DEFAULT_ROLES)


def fetch_scraper_jobs_raw(scraper_name, roles=None, days_back=7):
    """
    Run get_{scraper_name}_jobs with the same role resolution as the scheduler,
    without writing to the database.
    """
    resolved = resolve_roles_for_scraper(scraper_name, roles)
    scraper_module = importlib.import_module(f"app.scrapers.{scraper_name}")
    get_jobs_func = getattr(scraper_module, f"get_{scraper_name}_jobs")
    jobs_data = get_jobs_func(roles=resolved, days=days_back + 1) or {}
    return filter_jobs_to_window(jobs_data, days_back)


# Running statistics
global_stats = {
    "total_jobs_added": 0,
    "total_jobs_updated": 0,
    "total_jobs_expired": 0,
    "scrapers_run": 0,
    "scraper_errors": 0
}

def reset_global_stats():
    """Reset the global statistics counters"""
    global global_stats
    global_stats = {
        "total_jobs_added": 0,
        "total_jobs_updated": 0,
        "total_jobs_expired": 0,
        "scrapers_run": 0,
        "scraper_errors": 0
    }

# Scrapers catch their own request errors and print() them instead of raising,
# so a run that failed every request still "completes". We tee stdout while a
# scraper runs and count those printed errors to judge the run honestly.
_ERROR_LINE = re.compile(r"\b(error|exception|traceback|failed)\b", re.IGNORECASE)
# A scraper that finds its ATS down prints this marker instead of per-role
# errors. The run is recorded as "unavailable" (upstream outage), not "failure".
_UNAVAILABLE_MARKER = "SCRAPER_UNAVAILABLE:"
STALE_RUN_AFTER = timedelta(hours=2)


class _TeeStdout(io.TextIOBase):
    """Write to the real stdout and keep a copy for error counting."""

    def __init__(self, original):
        self.original = original
        self.buffer_text = io.StringIO()

    def write(self, text):
        self.buffer_text.write(text)
        try:
            return self.original.write(text)
        except Exception:
            return len(text)

    def flush(self):
        try:
            self.original.flush()
        except Exception:
            pass


def classify_run(jobs_found, error_lines, unavailable_reason=None, skipped=0):
    """Return (status, message) for a finished scraper run.

    success      jobs returned and no errors printed
    partial      jobs returned but some requests errored or were skipped
    skipped      no jobs, and Workday requests were never sent (proxies busy)
    empty        ran cleanly, nothing matched the searched roles
    unavailable  the company's ATS is down; retry on a later cycle
    failure      no jobs and errors printed (blocked, bad URL, API change)
    """
    sample = "\n".join(error_lines[:5])
    if skipped:
        note = "{} Workday request(s) skipped: every proxy was cooling down".format(skipped)
        if jobs_found > 0:
            return "partial", "{} jobs returned; {}\n{}".format(jobs_found, note, sample).strip()
        if not unavailable_reason:
            return "skipped", "{}\n{}".format(note, sample).strip()
    if jobs_found > 0 and not error_lines:
        return "success", None
    if jobs_found > 0:
        return "partial", f"{jobs_found} jobs returned; {len(error_lines)} error line(s):\n{sample}"
    if unavailable_reason:
        return "unavailable", unavailable_reason
    if not error_lines:
        return "empty", "Ran without errors but returned 0 jobs for the searched roles"
    return "failure", f"Returned 0 jobs; {len(error_lines)} error line(s):\n{sample}"


def close_stale_runs(db):
    """Mark runs stuck in 'running' (process restarted mid-run) as interrupted."""
    cutoff = datetime.now(timezone.utc) - STALE_RUN_AFTER
    stale = db.query(ScraperRun).filter(
        ScraperRun.status == "running",
        ScraperRun.start_time < cutoff.replace(tzinfo=None),
    ).all()
    for run in stale:
        run.status = "interrupted"
        run.error_message = "Process stopped before this run finished (restart or deploy)"
    if stale:
        db.commit()
    return len(stale)


def _company_for_scraper(scraper_name):
    return COMPANY_NAMES.get(scraper_name, scraper_name.capitalize())


def _load_known_workday_jobs(db, company=None, days_back=8):
    """Recent active jobs keyed by Workday URL, for detail-page cache hits.

    Workday bills every tenant from a shared host and rate-limits by client IP,
    so re-downloading a detail page we already have is what exhausts the proxy
    pool. The adapter turns these entries into synthetic detail pages, leaving
    proxy requests for searches and genuinely new jobs.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    query = db.query(
        Job.company,
        Job.job_url,
        Job.date_posted,
        Job.employment_type,
        Job.description,
    ).filter(
        Job.is_active.is_(True),
        Job.date_posted >= cutoff.replace(tzinfo=None),
    )
    if company:
        query = query.filter(Job.company == company)
    known = {}
    for row_company, job_url, date_posted, employment_type, description in query:
        key = workday_job_key(job_url)
        if not key or not date_posted:
            continue
        # A previous 429 may have stored a placeholder; keep retrying those
        # pages until a real description is saved.
        if not description or description.strip().upper() in ("N/A", "NONE"):
            continue
        known.setdefault(row_company, {})[key] = {
            "datePosted": date_posted.strftime("%Y-%m-%d"),
            "employmentType": employment_type or "",
        }
    return known


def known_jobs_for_scraper(scraper_name):
    """Cached Workday detail data for one scraper (None for non-Workday boards)."""
    if not is_workday_scraper(scraper_name):
        return None
    db = next(get_db())
    try:
        company = _company_for_scraper(scraper_name)
        return _load_known_workday_jobs(db, company=company).get(company, {})
    finally:
        db.close()


def fetch_scraper_output(scraper_name, roles, days_back=7, known_jobs=None):
    """Run one scraper and capture its printed errors. No database access.

    Runs inside a worker process during a full cycle, so it only returns plain
    data: the jobs (JSON-normalised so they always pickle), the error lines the
    scraper printed, and a crash message if it raised.
    """
    start_time = datetime.now(timezone.utc)
    tee = _TeeStdout(sys.stdout)
    crash = None
    jobs_data = {}
    begin_scraper_run(days_back, known_jobs)
    try:
        scraper_module = importlib.import_module(f"app.scrapers.{scraper_name}")
        get_jobs_func = getattr(scraper_module, f"get_{scraper_name}_jobs")
        with contextlib.redirect_stdout(tee):
            # One extra day covers date-only postings on the window boundary;
            # filter_jobs_to_window trims the result back to `days_back`.
            jobs_data = get_jobs_func(roles=roles, days=days_back + 1) or {}
        jobs_data = filter_jobs_to_window(jobs_data, days_back)
        jobs_data = json.loads(json.dumps(jobs_data, default=str))
    except Exception as e:
        crash = f"{type(e).__name__}: {e}"
    finally:
        skipped = workday_skipped_count()
        end_scraper_run()
    output_lines = tee.buffer_text.getvalue().splitlines()
    unavailable_reason = next(
        (
            line.strip()[len(_UNAVAILABLE_MARKER):].strip()
            for line in output_lines
            if line.strip().startswith(_UNAVAILABLE_MARKER)
        ),
        None,
    )
    error_lines = [
        line.strip() for line in output_lines
        if _ERROR_LINE.search(line)
    ]
    return {
        "scraper_name": scraper_name,
        "jobs_data": jobs_data,
        "error_lines": error_lines,
        "unavailable": unavailable_reason,
        "skipped": skipped,
        "crash": crash,
        "start_time": start_time,
        "end_time": datetime.now(timezone.utc),
    }


def record_scraper_result(result):
    """Write one scraper's jobs and its ScraperRun row. Returns the run status."""
    scraper_name = result["scraper_name"]
    company_display_name = COMPANY_NAMES.get(scraper_name, scraper_name.capitalize())
    jobs_data = result["jobs_data"]
    error_lines = result["error_lines"]

    db = next(get_db())
    scraper_run = ScraperRun(
        scraper_name=scraper_name,
        start_time=result["start_time"],
        end_time=result["end_time"],
        status="running",
    )
    db.add(scraper_run)
    db.commit()

    try:
        if result["crash"]:
            raise RuntimeError(result["crash"])

        total_jobs_found = sum(len(jobs) for jobs in jobs_data.values())
        jobs_added, jobs_updated = upsert_jobs(db, jobs_data, company=company_display_name)

        active_job_ids = [
            job["job_id"] for role_jobs in jobs_data.values() for job in role_jobs if job.get("job_id")
        ]
        # A run that printed errors only saw part of the board: a 429 on a role
        # search, or one failed detail page, says nothing about the jobs it
        # never fetched. Treating that sample as the whole board deactivated
        # entire companies during a throttled Workday cycle, so only trust
        # absence from a clean, complete run. Workday boards are also searched
        # with 7 broad role queries rather than their full catalog, so even a
        # clean run is a sample and absence is never proof a posting closed.
        run_complete = not (
            error_lines or result.get("unavailable") or result.get("skipped")
        )
        trust_absence = run_complete and not is_workday_scraper(scraper_name)
        expired_count = 0
        if active_job_ids and trust_absence:
            expired_count = mark_inactive_jobs(db, company_display_name, active_job_ids)

        global_stats["total_jobs_added"] += jobs_added
        global_stats["total_jobs_updated"] += jobs_updated
        global_stats["total_jobs_expired"] += expired_count

        status, message = classify_run(
            total_jobs_found,
            error_lines,
            result.get("unavailable"),
            result.get("skipped", 0),
        )
        scraper_run.status = status
        scraper_run.error_message = message
        scraper_run.jobs_added = jobs_added
        scraper_run.jobs_updated = jobs_updated
        logger.info(
            f"Scraper {scraper_name} {status}: {total_jobs_found} found, {jobs_added} added, "
            f"{jobs_updated} updated, {expired_count} expired, {len(error_lines)} error line(s)"
        )
    except Exception as e:
        logger.error(f"SCRAPER FAILURE: {scraper_name} | Error: {e}")
        db.rollback()
        scraper_run.status = "failure"
        scraper_run.error_message = str(e)
        status = "failure"

    if status == "failure":
        global_stats["scraper_errors"] += 1
    global_stats["scrapers_run"] += 1
    db.add(scraper_run)
    db.commit()
    db.close()
    return status


def run_scraper(scraper_name, roles=None, days_back=7):
    """Run a single scraper in this process and record the result."""
    if roles is None:
        roles = resolve_roles_for_scraper(scraper_name)
    return record_scraper_result(
        fetch_scraper_output(
            scraper_name, roles, days_back, known_jobs=known_jobs_for_scraper(scraper_name)
        )
    )


def _log_cycle_summary(total, started):
    errors = global_stats["scraper_errors"]
    minutes = (datetime.now(timezone.utc) - started).total_seconds() / 60
    logger.info("=" * 50)
    logger.info(f"SCRAPER RUN SUMMARY ({datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC, {minutes:.1f} min)")
    logger.info(f"Scrapers run: {global_stats['scrapers_run']}/{total}")
    logger.info(f"Failed: {errors}")
    logger.info(f"Total jobs added: {global_stats['total_jobs_added']}")
    logger.info(f"Total jobs updated: {global_stats['total_jobs_updated']}")
    logger.info(f"Total jobs expired: {global_stats['total_jobs_expired']}")
    logger.info("=" * 50)


def _crash_result(name, exc):
    """Build the same result dict a dead worker would have returned."""
    now = datetime.now(timezone.utc)
    return {
        "scraper_name": name,
        "jobs_data": {},
        "error_lines": [],
        "crash": f"worker failed: {type(exc).__name__}: {exc}",
        "start_time": now,
        "end_time": now,
    }


_CYCLE_LOCK_PATH = os.path.join(
    tempfile.gettempdir(), "job_tracker_scraper_cycle.lock"
)


def _acquire_cycle_lock():
    """Take the cross-process "one scraper cycle at a time" lock.

    max_instances=1 only covers a single scheduler. A deploy can leave the old
    cycle running while the new API process starts another, and manual
    ``python -c "from app.scheduler.jobs import run_all_scrapers; ..."`` runs add
    more. Each extra cycle doubles Workday requests from the same client IP and
    doubles pool memory, which shows up as a 429 storm and BrokenProcessPool.
    flock is released by the kernel when the process exits, so a crash cannot
    leave a stale lock behind. Returns the open handle, or None when busy.
    """
    try:
        import fcntl
    except ImportError:  # Windows dev/tests: no flock, keep running
        return True
    try:
        handle = open(_CYCLE_LOCK_PATH, "w")
    except OSError as exc:  # unwritable temp dir must not stop scraping
        logger.warning("Could not open scraper cycle lock %s: %s", _CYCLE_LOCK_PATH, exc)
        return True
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _release_cycle_lock(handle):
    if handle is True:
        return
    try:
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def run_all_scrapers(days_back=7, include_workday=True):
    """Run every scraper, several at once, and record each result as it lands.

    Only one cycle runs at a time across the whole host: a second caller (cron,
    manual kick, or a scheduler that survived a deploy) skips this trigger
    instead of doubling the Workday request rate.

    Scrapers run in worker processes (each with its own stdout, so printed
    errors stay attributed to the right scraper). Results come back here and
    are written to the database one at a time. Each scraper talks to a
    different company's site, so parallelism doesn't raise per-site load.
    SCRAPER_WORKERS sets the pool size (default 6, about 75 MB each; mostly
    network-bound). Workday rate-limits by client IP across all tenants, so
    every worker shares one budget: WORKDAY_MAX_CONCURRENCY (default 2)
    in-flight requests, WORKDAY_REQUESTS_PER_SECOND (default 0.3) pacing, and
    one shared view of which proxies are cooling down after a 429.
    Workers are recycled periodically so a slow memory leak in one scraper
    cannot take down the whole pool.

    Futures are kept to at most ``workers`` in flight. Submitting all ~400
    scrapers up front meant one OOM/killed worker (BrokenProcessPool) marked
    every still-queued scraper as failed. On pool death we recreate the pool
    and continue with whatever is left.
    """
    lock = _acquire_cycle_lock()
    if lock is None:
        logger.warning(
            "Another scraper cycle is already running; skipping this trigger"
        )
        return
    try:
        _run_scraper_cycle(days_back, include_workday)
    finally:
        _release_cycle_lock(lock)


def _run_scraper_cycle(days_back=7, include_workday=True):
    """One scraper cycle; the caller holds the cross-process cycle lock."""
    if include_workday:
        from app.workday_lane import lane_is_active

        if lane_is_active():
            # The Workday lane visits those boards one at a time all day;
            # a burst from this cycle is exactly what gets the server refused.
            logger.info("Workday lane is running; this cycle skips Workday boards")
            include_workday = False
    started = datetime.now(timezone.utc)
    reset_global_stats()

    db = next(get_db())
    try:
        stale = close_stale_runs(db)
        if stale:
            logger.info(f"Marked {stale} stale scraper run(s) as interrupted")
        known_workday_jobs = _load_known_workday_jobs(db)
    finally:
        db.close()

    pending = [
        name for name in get_all_scrapers()
        if include_workday or not is_workday_scraper(name)
    ]
    total = len(pending)
    workday_total = sum(1 for name in pending if is_workday_scraper(name))
    workers = max(1, int(os.getenv("SCRAPER_WORKERS", "6")))
    workday_limit = max(1, int(os.getenv("WORKDAY_MAX_CONCURRENCY", "2")))
    # The probe measured roughly 2-3 searches per minute on the proxies that
    # recover quickly, so 1.5/s (90/min) kept the whole pool at 429. Pace at
    # ~18/min (one request every 5.5s, each proxy every ~45s); adaptive
    # per-proxy cooldowns handle the rest.
    workday_rate = max(0.0, float(os.getenv("WORKDAY_REQUESTS_PER_SECOND", "0.3")))
    logger.info(
        "Running %s scrapers (%s Workday, %s role queries each) with %s workers, "
        "Workday budget %s/s...",
        total,
        workday_total,
        len(WORKDAY_ROLE_QUERIES),
        workers,
        workday_rate or "unlimited",
    )

    # New-job alerts go out as results land (throttled), and once more at the
    # end of the cycle. Off unless JOB_ALERTS_CHANNEL is configured.
    alerts = AlertFlusher(started)

    # spawn, not fork: the API process has live threads and DB connections
    context = multiprocessing.get_context("spawn")
    pool_restarts = 0
    max_pool_restarts = 3

    while pending:
        workday_slots = context.BoundedSemaphore(workday_limit)
        workday_next = context.Value("d", 0.0, lock=False)
        workday_lock = context.Lock()
        # Shared proxy health: a 429 seen by one worker should park that proxy
        # for every worker instead of each of them spending a request to learn
        # the same thing. Counts is [429 strikes..., failure strikes...].
        proxy_count = workday_proxy_count()
        proxy_until = (
            context.Array("d", proxy_count, lock=False) if proxy_count else None
        )
        proxy_counts = (
            context.Array("i", proxy_count * 2, lock=False)
            if proxy_count
            else None
        )
        proxy_hosts = (
            context.Array("q", workday_proxy_host_slots(), lock=False)
            if proxy_count
            else None
        )
        zone_slots = workday_zone_slots()
        zone_until = (
            context.Array("d", zone_slots, lock=False) if zone_slots else None
        )
        in_flight = {}
        try:
            # max_tasks_per_child needs Python 3.11+; the OCI host is still 3.8.
            pool_kwargs = dict(
                max_workers=workers,
                mp_context=context,
                initializer=set_workday_budget,
                initargs=(
                    workday_slots,
                    workday_rate,
                    workday_next,
                    workday_lock,
                    proxy_until,
                    proxy_counts,
                    proxy_hosts,
                    zone_until,
                ),
            )
            if sys.version_info >= (3, 11):
                pool_kwargs["max_tasks_per_child"] = 8
            with ProcessPoolExecutor(**pool_kwargs) as pool:
                def _submit(name):
                    known = None
                    if is_workday_scraper(name):
                        known = known_workday_jobs.get(_company_for_scraper(name), {})
                    return pool.submit(
                        fetch_scraper_output,
                        name,
                        resolve_roles_for_scraper(name),
                        days_back,
                        known,
                    )

                def _requeue_inflight():
                    for leftover in in_flight.values():
                        pending.insert(0, leftover)
                    in_flight.clear()

                while pending and len(in_flight) < workers:
                    name = pending.pop(0)
                    try:
                        in_flight[_submit(name)] = name
                    except BrokenProcessPool:
                        pending.insert(0, name)
                        _requeue_inflight()
                        raise

                while in_flight:
                    done, _ = wait(in_flight, return_when=FIRST_COMPLETED)
                    for future in done:
                        name = in_flight.pop(future)
                        try:
                            result = future.result()
                        except BrokenProcessPool as exc:
                            record_scraper_result(_crash_result(name, exc))
                            # Re-queue scrapers that never finished in this pool.
                            _requeue_inflight()
                            raise
                        except Exception as exc:  # worker died (e.g. out of memory)
                            result = _crash_result(name, exc)
                        record_scraper_result(result)
                        alerts.maybe_flush()
                        if pending:
                            name = pending.pop(0)
                            try:
                                in_flight[_submit(name)] = name
                            except BrokenProcessPool:
                                pending.insert(0, name)
                                _requeue_inflight()
                                raise
        except BrokenProcessPool:
            pool_restarts += 1
            logger.warning(
                "Process pool broke; restart %s/%s with %s scrapers left",
                pool_restarts,
                max_pool_restarts,
                len(pending),
            )
            if pool_restarts > max_pool_restarts:
                # Leave the backlog alone so a dead pool does not overwrite
                # earlier good runs with fake "pool restart limit" failures.
                logger.error(
                    "Process pool kept dying; leaving %s scrapers for the next cycle",
                    len(pending),
                )
                pending.clear()
                break

    alerts.flush()
    _log_cycle_summary(total, started)

def check_for_expired_jobs():
    """Check for and mark expired jobs"""
    logger.info("Checking for expired jobs...")
    
    db = next(get_db())
    try:
        # Count active jobs
        active_count = db.query(Job).filter(Job.is_active == True).count()
        
        # Count inactive jobs
        inactive_count = db.query(Job).filter(Job.is_active == False).count()
        
        logger.info(f"Job status: {active_count} active, {inactive_count} inactive")
        
    except Exception as e:
        logger.error(f"Error checking job status: {str(e)}")
    finally:
        db.close()

# The scraper schedule follows the wall clock in the user's timezone (US
# Eastern), not UTC: 4 AM, 7 AM, 10 AM, and 1 PM on weekdays. APScheduler
# converts each trigger to UTC and follows EST/EDT automatically.
SCRAPER_SCHEDULE_TZ = os.getenv("SCRAPER_SCHEDULE_TZ", "America/New_York")
SCRAPER_SCHEDULE_HOURS = os.getenv("SCRAPER_SCHEDULE_HOURS", "4,7,10,13")
SCRAPER_SCHEDULE_DAYS = os.getenv("SCRAPER_SCHEDULE_DAYS", "mon-fri")
# A cycle that includes the Workday boards takes hours (shared request budget),
# so only these hours scrape them; the other triggers run everything else.
WORKDAY_SCHEDULE_HOURS = os.getenv("WORKDAY_SCHEDULE_HOURS", "4,13")


def _split_schedule_hours():
    """(hours that scrape everything, hours that skip Workday) as cron strings."""
    hours = [h.strip() for h in SCRAPER_SCHEDULE_HOURS.split(",") if h.strip()]
    workday = {h.strip() for h in WORKDAY_SCHEDULE_HOURS.split(",")}
    full = [h for h in hours if h in workday]
    if not full:  # never drop Workday silently on a misconfigured list
        return ",".join(hours), ""
    return ",".join(full), ",".join(h for h in hours if h not in workday)


def setup_scheduler():
    """Configure and start the background scheduler"""
    scheduler = BackgroundScheduler(timezone="UTC")
    available_scrapers = get_all_scrapers()

    full_hours, other_hours = _split_schedule_hours()

    # Weekday mornings only: postings mostly land during the US workday, so
    # overnight and weekend cycles re-read the same boards and burn the shared
    # Workday request budget. If a cycle overruns the next trigger is skipped
    # rather than stacked (max_instances=1 per job, plus the cycle lock).
    cycles = [("run_all_scrapers", full_hours, True)]
    if other_hours:
        cycles.append(("run_non_workday_scrapers", other_hours, False))
    for job_id, hours, include_workday in cycles:
        scheduler.add_job(
            run_all_scrapers,
            CronTrigger(
                day_of_week=SCRAPER_SCHEDULE_DAYS,
                hour=hours,
                minute=0,
                timezone=SCRAPER_SCHEDULE_TZ,
            ),
            kwargs={"include_workday": include_workday},
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=600,
        )

    scheduler.add_job(
        check_for_expired_jobs,
        CronTrigger(hour=18, minute=0),
        id="check_for_expired_jobs",
        replace_existing=True,
    )

    scheduler.start()
    logger.info(
        "Scheduler started: %s scrapers, %s at %s %s (Workday at %s), %s Workday proxies",
        len(available_scrapers),
        SCRAPER_SCHEDULE_DAYS,
        SCRAPER_SCHEDULE_HOURS,
        SCRAPER_SCHEDULE_TZ,
        full_hours,
        workday_proxy_count(),
    )

    return scheduler
