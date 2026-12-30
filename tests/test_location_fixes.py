"""Location fixes (Dec 27 review). These change what the fast watcher queues
in New Jobs too, so they ship separately, on Naveen's yes."""
import pytest

from app.job_signals import NON_US, UNCLEAR, US, classify_location


# 3. Locations: non-US cities that boards list without a country were
#    "unclear", and the default view (US + unclear) showed them; "Paris, TX"
#    style US towns that share a name with a city abroad were dropped as non-US.
@pytest.mark.parametrize("text", [
    "Zagreb", "Auckland", "Cairo", "Lagos", "Nairobi", "Belgrade", "Kyiv", "Istanbul",
    "Taipei", "Hanoi", "Ho Chi Minh City", "Jakarta", "Bangkok", "Karachi", "Lahore",
    "Dhaka", "Colombo", "Medellín", "CDMX", "Cebu", "Remote, EU", "Cape Town",
    "Vilnius", "Tallinn", "Riga", "Milan", "Rome", "Chandigarh", "Kochi", "Jaipur",
])
def test_more_cities_abroad_are_non_us(text):
    assert classify_location(text) == NON_US


@pytest.mark.parametrize("text", [
    "Paris, TX", "London, KY", "Berlin, NH", "Manchester, NH", "Toronto, OH", "Rome, GA",
    "Milan, TN", "Cairo, IL".replace("IL", "GA"),
])
def test_us_towns_named_like_cities_abroad_stay_us(text):
    assert classify_location(text) == US


@pytest.mark.parametrize("text, expected", [
    ("Hyderabad, IN", NON_US),      # IN is India here, not Indiana
    ("Toronto, CA", NON_US),        # CA is Canada here
    ("Berlin, DE", NON_US),
    ("Bengaluru, KA", NON_US),
    ("Columbus, OH", US),
    ("Remote", UNCLEAR),
    ("Dublin, OH", US),
])
def test_country_codes_that_look_like_states_still_win(text, expected):
    assert classify_location(text) == expected




def test_kathmandu_and_tunis_are_outside_us():
    from app.job_signals import NON_US, classify_location
    for place in ("Kathmandu", "Lalitpur", "Pokhara", "Tunis", "Sfax", "Remote - Kathmandu"):
        assert classify_location(place) == NON_US, place
    assert classify_location("Columbus, OH") == "us"
