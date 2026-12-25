"""Sponsorship / citizenship / clearance phrasings seen in skipped applications (Dec 2026).

Pure regex tests: they import only app.job_signals, so they run without the database stack.
"""
import pytest

from app.job_signals import detect_sponsorship


@pytest.mark.parametrize("text", [
    "This position requires U.S. citizenship.",
    "Must be a U.S. Person as defined by ITAR.",
    "Candidates must be able to obtain and maintain a security clearance.",
    "Ability to obtain a Public Trust clearance.",
    "Only US Citizens and Green Card holders will be considered.",
    "USC or GC only.",
    "USC/GC only, no C2C.",
    "Must hold an active TS/SCI with polygraph.",
    "US citizenship is a requirement for this role.",
    "Citizenship: US Citizen required.",
    "This role requires an active DoD Secret clearance.",
    "Candidates without an active Secret clearance will not be considered.",
    "Due to export control regulations, candidates must be US citizens.",
    "Eligible to work in the US without employer sponsorship now or in the future.",
    "Not open to H1B or OPT.",
])
def test_ruled_out(text):
    status, evidence = detect_sponsorship("About the role. " + text)
    assert status == "not_included", text
    assert evidence


@pytest.mark.parametrize("text", [
    "No security clearance required.",
    "Active clearance not required.",
    "This role does not require a security clearance.",
    "Clearance: None.",
    "We do not discriminate on the basis of citizenship or immigration status.",
    "Must be legally authorized to work in the United States.",
    "We consider all applicants without regard to race, citizenship status or veteran status.",
])
def test_not_ruled_out(text):
    assert detect_sponsorship("About the role. " + text)[0] != "not_included", text


def test_offer_still_detected():
    assert detect_sponsorship("We support H-1B transfers and STEM OPT.")[0] == "included"
