"""Kilometers per liter: distance and fuel must come from the same trips."""
from datetime import date

from app.models.fuel_expense import FuelLog
from app.models.trip import TripStatus
from app.services.kpi_service import get_fuel_efficiency_by_vehicle


def completed(fleet, vehicle, km, liters):
    return fleet.trip(vehicle, status=TripStatus.completed, actual_distance=km, fuel_consumed=liters)


def test_the_fuel_of_the_trips_counts_and_not_the_fuel_bought(db, fleet):
    vehicle = fleet.vehicle()
    completed(fleet, vehicle, 125, 15)
    completed(fleet, vehicle, 81.5, 6.5)
    db.add(FuelLog(vehicle_id=vehicle.id, liters=60, cost=6000, date=date.today()))
    db.commit()
    [report] = get_fuel_efficiency_by_vehicle(db)
    assert (report["total_distance_km"], report["total_fuel_liters"]) == (206.5, 21.5)
    assert report["km_per_liter"] == 9.6


def test_a_trip_without_a_fuel_reading_is_left_out(db, fleet):
    vehicle = fleet.vehicle()
    completed(fleet, vehicle, 125, 15)
    completed(fleet, vehicle, 300, None)
    [report] = get_fuel_efficiency_by_vehicle(db)
    assert report["km_per_liter"] == 8.33


def test_a_vehicle_without_completed_trips_has_no_figure(db, fleet):
    vehicle = fleet.vehicle()
    fleet.trip(vehicle)
    db.add(FuelLog(vehicle_id=vehicle.id, liters=60, cost=6000, date=date.today()))
    db.commit()
    [report] = get_fuel_efficiency_by_vehicle(db)
    assert report["km_per_liter"] is None
