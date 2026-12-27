"""Licenses that need renewing: who is on the list, and in which order."""
from datetime import date, timedelta

import pytest

from app.models.trip import TripStatus
from app.services.trip_service import dispatch_trip


def in_days(days):
    return date.today() + timedelta(days=days)


@pytest.fixture()
def ask(api, signed_in):
    headers = signed_in("safety_officer")
    return lambda query="": api.get(f"/drivers/license-expiry{query}", headers=headers)


def test_the_most_urgent_license_comes_first(ask, fleet):
    fleet.driver(name="Later", license_expiry_date=in_days(20))
    fleet.driver(name="Expired", license_expiry_date=in_days(-10))
    fleet.driver(name="Soon", license_expiry_date=in_days(3))
    fleet.driver(name="Next year", license_expiry_date=in_days(300))
    assert [(driver["name"], driver["days_left"]) for driver in ask().json()] == [
        ("Expired", -10), ("Soon", 3), ("Later", 20)]


def test_the_list_looks_thirty_days_ahead(ask, fleet):
    fleet.driver(name="Day 30", license_expiry_date=in_days(30))
    fleet.driver(name="Day 31", license_expiry_date=in_days(31))
    assert [driver["name"] for driver in ask().json()] == ["Day 30"]


def test_another_number_of_days_can_be_asked_for(ask, fleet):
    fleet.driver(name="Day 31", license_expiry_date=in_days(31))
    assert ask("?days=7").json() == []
    assert [driver["name"] for driver in ask("?days=60").json()] == ["Day 31"]
    assert ask("?days=-1").status_code == 422


def test_on_the_last_day_a_driver_is_on_the_list_and_may_still_drive(ask, db, fleet):
    driver = fleet.driver(license_expiry_date=in_days(0))
    assert ask().json()[0]["days_left"] == 0
    assert dispatch_trip(db, fleet.trip(driver=driver).id).status == TripStatus.dispatched


def test_the_list_is_only_for_people_who_are_signed_in(api):
    assert api.get("/drivers/license-expiry").status_code in (401, 403)


def test_a_driver_can_still_be_opened_by_number(api, fleet, signed_in):
    """The new address must not hide /drivers/{driver_id}."""
    driver = fleet.driver()
    answer = api.get(f"/drivers/{driver.id}", headers=signed_in("driver"))
    assert answer.json()["license_number"] == driver.license_number
