# Sentences copied (via the fetch tool) from real postings on Dec 29 2026, plus what the agent's own notes said.
import datetime as dt
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "preflight"))
from preflight import judge
T = dt.date(2026, 12, 29); pad = "We build production ML systems for our customers. " * 12
real = [
 ("Grainger Senior MLE (agent skipped: no sponsorship)", "Position is not eligible for visa sponsorship. We are an equal opportunity employer and do not discriminate based on sexual orientation, age, citizenship, marital status, disability.", "SKIP"),
 ("Bechtel Senior AI Engineer (agent skipped: US citizenship)", "US citizenship required. Bechtel is an equal opportunity employer regardless of citizenship status (except as authorized by law).", "SKIP"),
 ("Nebius Senior Customer AI Engineer (no ban, form question)", "Applicants must be authorized to work in the country in which they apply and will be required to provide proof of employment eligibility as a condition of hire. Are you currently authorized to work in the country where this position is located, without requiring sponsorship now or in the future?", "GO"),
 ("Form question, common wording", "Will you now or in the future require sponsorship for employment visa status? Are you legally authorized to work in the United States without the need for sponsorship?", "GO"),
 ("UnitedHealth Lead AI/ML Engineer (no wording)", "The posting may come down early due to volume of applicants.", "GO"),
 ("City of New York Data Scientist (no wording)", "The Taxi and Limousine Commission seeks a data scientist.", "GO"),
]
ok = 0
for name, sent, want in real:
    v, why = judge({"url": "https://jobs.lever.co/x/y", "notes": "Role · Co"}, pad + sent, 200, set(), {}, T)
    ok += v == want; print(("OK  " if v == want else "BAD ") + f"{want} got {v} | {name} | {why}")
# Pages that only show a JavaScript shell to a plain fetch must come back CHECK, never GO
for name, url in [("Ashby page HTML", "https://jobs.ashbyhq.com/Clera/x"), ("Oracle HCM page HTML", "https://jpmc.fa.oraclecloud.com/x"), ("Bridgeway gh_jid page", "https://www.bridgewaybentech.com/job-posting?gh_jid=1")]:
    v, why = judge({"url": url, "notes": "Role · Co"}, "You need to enable JavaScript to run this app.", 200, set(), {}, T)
    ok += v == "CHECK"; print(("OK  " if v == "CHECK" else "BAD ") + f"CHECK got {v} | {name} | {why}")
print(f"{ok}/{len(real)+3}")
assert ok == len(real) + 3, "pre-flight real-text tests failed"
