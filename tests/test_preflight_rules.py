import datetime as dt
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "preflight"))
from preflight import judge, CITIZEN, NO_SPONSOR, CLOSED
T = dt.date(2026, 12, 26)
hist_urls = {"https://job-boards.greenhouse.io/dataiku/jobs/6281810004"}
hist_ct = {("google", "x1"): ("google", dt.date(2026, 12, 9)), ("google", "x2"): ("google", dt.date(2026, 12, 23)), ("google", "x3"): ("google", dt.date(2026, 12, 24)),
           ("capitalone", "seniorassociatedatascientistappliedai"): ("capitalone", dt.date(2026, 12, 24))}
long = "We build ML systems. " * 30
cases = [
 ({"url": "https://jobs.ashbyhq.com/x/1", "notes": "ML Engineer · X · Remote"}, long + "Applicants must be U.S. citizens only due to contract requirements.", 200, "SKIP"),
 ({"url": "https://jobs.ashbyhq.com/x/2", "notes": "ML Engineer · X · Remote"}, long + "Candidates must hold an active Secret clearance.", 200, "SKIP"),
 ({"url": "https://x.wd1.myworkdayjobs.com/ext/job/A/B_R1", "notes": "AI Engineer · X · OH"}, long + "We are unable to provide visa sponsorship for this role now or in the future.", 200, "SKIP"),
 ({"url": "https://x.wd1.myworkdayjobs.com/ext/job/A/B_R2", "notes": "AI Engineer · X · OH"}, long + "Candidates must be authorized to work without the need for current or future sponsorship.", 200, "SKIP"),
 ({"url": "https://x.wd1.myworkdayjobs.com/ext/job/A/B_R3", "notes": "AI Engineer · X · OH"}, long + "OPT and STEM OPT candidates are welcome to apply.", 200, "GO"),
 ({"url": "https://job-boards.greenhouse.io/x/jobs/9", "notes": "DS · X · NY"}, "Sorry, this job is no longer available.", 200, "SKIP"),
 ({"url": "https://job-boards.greenhouse.io/x/jobs/10", "notes": "DS · X · NY"}, "", 404, "SKIP"),
 ({"url": "https://job-boards.greenhouse.io/dataiku/jobs/6281810004?gh_src=a", "notes": "Sr Data Scientist · Dataiku · Remote"}, long, 200, "SKIP"),
 ({"url": "https://www.google.com/about/careers/applications/jobs/results/1-ds", "notes": "Research Data Scientist · Google · NY"}, long, 200, "SKIP"),
 ({"url": "https://www.linkedin.com/jobs/view/1/", "notes": "AI/ML EngineerApplied 12-01 ? · Starr · NY"}, "", 200, "SKIP"),
 ({"url": "https://capitalone.wd12.myworkdayjobs.com/c/job/M/Senior-Associate_R1", "notes": "Senior Associate, Data Scientist - Applied AI · Capital One · VA"}, long, 200, "SKIP"),
 ({"url": "https://www.amazon.jobs/en/jobs/1/as", "notes": "Applied Scientist · Amazon · WA"}, long, 200, "CHECK"),
 ({"url": "https://jobs.lever.co/x/abc", "notes": "AI Engineer · X · Remote"}, long + "We sponsor H-1B transfers.", 200, "GO"),
 ({"url": "https://www.linkedin.com/jobs/view/2/", "notes": "AI Engineer · X · Remote"}, "", 999, "CHECK"),
 # tricky: mentions citizenship in EEO boilerplate only
 ({"url": "https://jobs.lever.co/x/eeo", "notes": "AI Engineer · X · Remote"}, long + "We do not discriminate on the basis of race, religion, citizenship status or national origin.", 200, "GO"),
 # tricky: "does not sponsor" phrased differently
 ({"url": "https://jobs.lever.co/x/ns", "notes": "AI Engineer · X · Remote"}, long + "This position is not eligible for visa sponsorship.", 200, "SKIP"),
]
ok = 0
for row, text, status, want in cases:
    v, why = judge(row, text, status, hist_urls, hist_ct, T)
    ok += v == want
    print(("OK  " if v == want else "BAD ") + f"{want:5} got {v:5} | {row['url'][:50]} | {why}")
print(f"{ok}/{len(cases)}")
assert ok == len(cases), "pre-flight rule tests failed"
