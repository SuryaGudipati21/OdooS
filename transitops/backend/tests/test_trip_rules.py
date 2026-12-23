"""The rules of a trip. Every test is named after one rule."""
from datetime import date, timedelta

import pytest

from app.models.driver import DriverStatus
from app.models.trip import Trip, TripStatus
from app.models.vehicle import VehicleStatus
from app.services.trip_service import TripRuleError, cancel_trip, complete_trip, create_trip, dispatch_trip


def new_trip(db, vehicle, driver, **values):
    details = dict(source="Pune", destination="Mumbai", cargo_weight=450, planned_distance=150)
    return create_trip(db, vehicle_id=vehicle.id, driver_id=driver.id, **{**details, **values})


# --- The order of the steps -------------------------------------------------

@pytest.mark.parametrize("step, status, message", [
    (dispatch_trip, TripStatus.dispatched, "Only Draft trips can be dispatched"),
    (dispatch_trip, TripStatus.completed, "Only Draft trips can be dispatched"),
    (dispatch_trip, TripStatus.cancelled, "Only Draft trips can be dispatched"),
    (complete_trip, TripStatus.draft, "Only Dispatched trips can be completed"),
    (complete_trip, TripStatus.completed, "Only Dispatched trips can be completed"),
    (complete_trip, TripStatus.cancelled, "Only Dispatched trips can be completed"),
    (cancel_trip, TripStatus.completed, "Only Draft or Dispatched trips can be cancelled"),
    (cancel_trip, TripStatus.cancelled, "Only Draft or Dispatched trips can be cancelled"),
])
def test_a_step_out_of_order_is_rejected(db, fleet, step, status, message):
    trip = fleet.trip(status=status)
    with pytest.raises(TripRuleError, match=message):
        step(db, trip.id)
    assert trip.status == status


# --- Starting a trip --------------------------------------------------------

def test_the_message_names_the_vehicle_and_its_limit(db, fleet):
    vehicle = fleet.vehicle(registration_number="VAN-05", max_load_capacity=500)
    with pytest.raises(TripRuleError, match=r"700 kg exceeds the 500 kg .*VAN-05"):
        new_trip(db, vehicle, fleet.driver(), cargo_weight=700)


def test_the_message_names_the_vehicle_that_is_not_free(db, fleet):
    vehicle = fleet.vehicle(registration_number="VAN-08", status=VehicleStatus.in_shop)
    with pytest.raises(TripRuleError, match="Vehicle VAN-08 is In Shop"):
        new_trip(db, vehicle, fleet.driver())


def test_the_message_names_the_driver_whose_license_expired(db, fleet):
    yesterday = date.today() - timedelta(days=1)
    driver = fleet.driver(name="Rahul Verma", license_expiry_date=yesterday)
    with pytest.raises(TripRuleError, match=f"Rahul Verma expired on {yesterday}"):
        new_trip(db, fleet.vehicle(), driver)


def test_a_license_is_valid_on_its_last_day(db, fleet):
    trip = fleet.trip(driver=fleet.driver(license_expiry_date=date.today()))
    assert dispatch_trip(db, trip.id).status == TripStatus.dispatched


def test_a_full_load_is_allowed(db, fleet):
    assert new_trip(db, fleet.vehicle(max_load_capacity=500), fleet.driver(), cargo_weight=500).id


def test_a_rejected_dispatch_changes_nothing(db, fleet):
    vehicle, driver = fleet.vehicle(), fleet.driver(status=DriverStatus.off_duty)
    trip = fleet.trip(vehicle, driver)
    with pytest.raises(TripRuleError):
        dispatch_trip(db, trip.id)
    db.expire_all()
    assert (trip.status, vehicle.status, driver.status) == (
        TripStatus.draft, VehicleStatus.available, DriverStatus.off_duty)


# --- Ending a trip ----------------------------------------------------------

def out_on_the_road(fleet, **vehicle_values):
    vehicle = fleet.vehicle(status=VehicleStatus.on_trip, **vehicle_values)
    driver = fleet.driver(status=DriverStatus.on_trip)
    return fleet.trip(vehicle, driver, status=TripStatus.dispatched), vehicle, driver


def test_the_distance_comes_from_the_odometer(db, fleet):
    """The website asks only for the odometer. Without a distance the fuel report shows 0 km."""
    trip, vehicle, _ = out_on_the_road(fleet, odometer=1000)
    complete_trip(db, trip.id, final_odometer=1155, fuel_consumed=12)
    assert trip.actual_distance == 155
    assert vehicle.odometer == 1155


def test_the_odometer_moves_on_by_the_distance(db, fleet):
    trip, vehicle, _ = out_on_the_road(fleet, odometer=1000)
    complete_trip(db, trip.id, actual_distance=155)
    assert vehicle.odometer == 1155
    assert trip.final_odometer == 1155


def test_a_trip_can_be_completed_without_readings(db, fleet):
    trip, vehicle, _ = out_on_the_road(fleet, odometer=1000)
    complete_trip(db, trip.id)
    assert trip.actual_distance is None
    assert vehicle.odometer == 1000


def test_the_distance_has_no_rounding_noise(db, fleet):
    """1155.3 - 1000.1 is 155.19999999999993 for a computer."""
    trip, _, _ = out_on_the_road(fleet, odometer=1000.1)
    complete_trip(db, trip.id, final_odometer=1155.3)
    assert trip.actual_distance == 155.2


def test_a_long_odometer_is_written_in_full(db, fleet):
    trip, _, _ = out_on_the_road(fleet, odometer=1234567)
    with pytest.raises(TripRuleError, match=r"\(1234567 km\)"):
        complete_trip(db, trip.id, final_odometer=999)


def test_an_odometer_cannot_run_backwards(db, fleet):
    trip, vehicle, _ = out_on_the_road(fleet, odometer=1000)
    with pytest.raises(TripRuleError, match="odometer"):
        complete_trip(db, trip.id, final_odometer=999)
    db.expire_all()
    assert trip.status == TripStatus.dispatched
    assert vehicle.status == VehicleStatus.on_trip


@pytest.mark.parametrize("end_trip", [complete_trip, cancel_trip])
def test_a_driver_suspended_during_the_trip_stays_suspended(db, fleet, end_trip):
    trip, _, driver = out_on_the_road(fleet)
    driver.status = DriverStatus.suspended
    db.commit()
    end_trip(db, trip.id)
    assert driver.status == DriverStatus.suspended


@pytest.mark.parametrize("end_trip", [complete_trip, cancel_trip])
def test_a_vehicle_retired_during_the_trip_stays_retired(db, fleet, end_trip):
    trip, vehicle, _ = out_on_the_road(fleet)
    vehicle.status = VehicleStatus.retired
    db.commit()
    end_trip(db, trip.id)
    assert vehicle.status == VehicleStatus.retired


def test_cancelling_a_draft_does_not_free_a_vehicle_that_is_out(db, fleet):
    _, vehicle, driver = out_on_the_road(fleet)
    draft = fleet.trip(vehicle, driver)
    cancel_trip(db, draft.id)
    assert vehicle.status == VehicleStatus.on_trip
    assert driver.status == DriverStatus.on_trip


# --- Through the API --------------------------------------------------------

def test_the_whole_way_through_the_api(api, db, fleet, signed_in):
    manager, driver_user = signed_in("fleet_manager"), signed_in("driver")
    vehicle, driver = fleet.vehicle(odometer=1000), fleet.driver()

    trip = api.post("/trips", headers=manager, json={
        "source": "Pune", "destination": "Mumbai", "vehicle_id": vehicle.id, "driver_id": driver.id,
        "cargo_weight": 450, "planned_distance": 150}).json()
    assert trip["status"] == "Draft"

    assert api.put(f"/trips/{trip['id']}/dispatch", headers=manager).json()["status"] == "Dispatched"

    done = api.put(f"/trips/{trip['id']}/complete", headers=driver_user,
                   json={"final_odometer": 1155, "fuel_consumed": 12}).json()
    assert (done["status"], done["actual_distance"]) == ("Completed", 155)


def test_a_broken_rule_is_explained_to_the_user(api, fleet, signed_in):
    trip = fleet.trip(status=TripStatus.completed)
    answer = api.put(f"/trips/{trip.id}/dispatch", headers=signed_in("fleet_manager"))
    assert answer.status_code == 422
    assert answer.json()["detail"] == "Only Draft trips can be dispatched"


@pytest.mark.parametrize("step", ["dispatch", "complete", "cancel"])
def test_a_trip_that_does_not_exist_is_not_found(api, signed_in, step):
    answer = api.put(f"/trips/999/{step}", headers=signed_in("fleet_manager"), json={})
    assert answer.status_code == 404
    assert answer.json()["detail"] == "Trip not found"


@pytest.mark.parametrize("role", ["driver", "safety_officer", "financial_analyst"])
def test_only_a_fleet_manager_dispatches(api, db, fleet, signed_in, role):
    trip = fleet.trip()
    assert api.put(f"/trips/{trip.id}/dispatch", headers=signed_in(role)).status_code == 403
    assert db.get(Trip, trip.id).status == TripStatus.draft
