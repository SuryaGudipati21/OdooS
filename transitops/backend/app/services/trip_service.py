"""What can happen to a trip, and what that does to its vehicle and its driver.

    Draft ----> Dispatched ----> Completed
      |             |
      +-------------+----------> Cancelled

Every action works the same way: lock the rows, check the rules, change the statuses, and save
it all with one commit. A broken rule raises TripRuleError, and then nothing is saved.
"""
from typing import Optional

from sqlalchemy.orm import Session

from app.models.driver import Driver, DriverStatus
from app.models.trip import Trip, TripStatus
from app.models.vehicle import Vehicle, VehicleStatus
from app.services.license_service import days_left
from app.services.transactions import all_or_nothing, get_locked

# Where a trip can go next. Completed and Cancelled are final, so they are not listed.
NEXT_STEPS = {
    TripStatus.draft: (TripStatus.dispatched, TripStatus.cancelled),
    TripStatus.dispatched: (TripStatus.completed, TripStatus.cancelled),
}


class TripRuleError(ValueError):
    """The action breaks a transport rule. The text is shown to the user."""


class TripNotFoundError(TripRuleError):
    """There is no trip with this number."""


def create_trip(
    db: Session, *, source: str, destination: str, vehicle_id: int, driver_id: int,
    cargo_weight: float, planned_distance: float,
) -> Trip:
    """Save a draft. It does not reserve anything, so dispatch_trip checks the same rules again."""
    if planned_distance <= 0:
        raise TripRuleError("Planned distance must be greater than zero")
    vehicle = db.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise TripRuleError("Vehicle not found")
    driver = db.get(Driver, driver_id)
    if driver is None:
        raise TripRuleError("Driver not found")
    _check_ready(vehicle, driver, cargo_weight)

    trip = Trip(source=source, destination=destination, vehicle_id=vehicle_id, driver_id=driver_id,
                cargo_weight=cargo_weight, planned_distance=planned_distance, status=TripStatus.draft)
    with all_or_nothing(db):
        db.add(trip)
    db.refresh(trip)
    return trip


def dispatch_trip(db: Session, trip_id: int) -> Trip:
    """Send the vehicle and the driver out. From now on nobody else can use them."""
    with all_or_nothing(db):
        trip, vehicle, driver = _lock_trip(db, trip_id)
        _move(trip, TripStatus.dispatched)
        _check_ready(vehicle, driver, trip.cargo_weight)
        vehicle.status = VehicleStatus.on_trip
        driver.status = DriverStatus.on_trip
    db.refresh(trip)
    return trip


def complete_trip(
    db: Session, trip_id: int, *, actual_distance: Optional[float] = None,
    final_odometer: Optional[float] = None, fuel_consumed: Optional[float] = None,
) -> Trip:
    """Write down how the trip went and free the vehicle and the driver.

    The distance and the final odometer say the same thing, so one is worked out from the other.
    """
    with all_or_nothing(db):
        trip, vehicle, driver = _lock_trip(db, trip_id)
        _move(trip, TripStatus.completed)
        if actual_distance is not None and actual_distance < 0:
            raise TripRuleError("Actual distance cannot be negative")
        if fuel_consumed is not None and fuel_consumed < 0:
            raise TripRuleError("Fuel consumed cannot be negative")

        odometer = vehicle.odometer or 0
        if final_odometer is not None and final_odometer < odometer:
            raise TripRuleError(f"Final odometer cannot be lower than the current odometer ({_number(odometer)} km)")
        if final_odometer is None and actual_distance is not None:
            final_odometer = round(odometer + actual_distance, 2)
        if actual_distance is None and final_odometer is not None:
            actual_distance = round(final_odometer - odometer, 2)

        trip.actual_distance = actual_distance
        trip.final_odometer = final_odometer
        trip.fuel_consumed = fuel_consumed
        if final_odometer is not None:
            vehicle.odometer = final_odometer
        _release(vehicle, driver)
    db.refresh(trip)
    return trip


def cancel_trip(db: Session, trip_id: int) -> Trip:
    """Call the trip off. Only a dispatched trip has a vehicle and a driver to give back."""
    with all_or_nothing(db):
        trip, vehicle, driver = _lock_trip(db, trip_id)
        was_dispatched = trip.status == TripStatus.dispatched
        _move(trip, TripStatus.cancelled)
        if was_dispatched:
            _release(vehicle, driver)
    db.refresh(trip)
    return trip


def _lock_trip(db: Session, trip_id: int) -> tuple[Trip, Vehicle, Driver]:
    trip = get_locked(db, Trip, trip_id)
    if trip is None:
        raise TripNotFoundError("Trip not found")
    return trip, get_locked(db, Vehicle, trip.vehicle_id), get_locked(db, Driver, trip.driver_id)


def _move(trip: Trip, step: TripStatus) -> None:
    """Take the next step, if NEXT_STEPS allows it from where the trip is now."""
    allowed_from = [status for status, steps in NEXT_STEPS.items() if step in steps]
    if trip.status not in allowed_from:
        names = " or ".join(status.value for status in allowed_from)
        raise TripRuleError(f"Only {names} trips can be {step.value.lower()}")
    trip.status = step


def _check_ready(vehicle: Vehicle, driver: Driver, cargo_weight: float) -> None:
    """The vehicle can carry the cargo, both are free, and the driver is allowed to drive today."""
    if cargo_weight <= 0:
        raise TripRuleError("Cargo weight must be greater than zero")
    if cargo_weight > vehicle.max_load_capacity:
        raise TripRuleError(f"Cargo of {_number(cargo_weight)} kg exceeds the {_number(vehicle.max_load_capacity)} kg "
                            f"that vehicle {vehicle.registration_number} can carry")
    if vehicle.status != VehicleStatus.available:
        raise TripRuleError(f"Vehicle {vehicle.registration_number} is {vehicle.status.value}. "
                            "Only an Available vehicle can take a trip.")
    if driver.status != DriverStatus.available:
        raise TripRuleError(f"Driver {driver.name} is {driver.status.value}. "
                            "Only an Available driver can take a trip.")
    if days_left(driver) < 0:
        raise TripRuleError(f"The license of driver {driver.name} expired on {driver.license_expiry_date}")


def _release(vehicle: Vehicle, driver: Driver) -> None:
    """Free both for the next trip. A vehicle retired or a driver suspended meanwhile stays that way."""
    if vehicle.status == VehicleStatus.on_trip:
        vehicle.status = VehicleStatus.available
    if driver.status == DriverStatus.on_trip:
        driver.status = DriverStatus.available


def _number(value: float) -> str:
    """500.0 as "500" and 1234567.5 as "1234567.5"."""
    return f"{value:.10g}"
