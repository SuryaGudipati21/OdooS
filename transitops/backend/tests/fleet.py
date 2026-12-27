"""Fills a test database with a small fleet."""
from datetime import date, timedelta
from itertools import count

from app.models.driver import Driver, DriverStatus
from app.models.trip import Trip, TripStatus
from app.models.vehicle import Vehicle, VehicleStatus


class Fleet:
    """Adds vehicles, drivers and trips. Anything a test does not name gets a value that breaks no rule."""

    def __init__(self, db):
        self.db = db
        self.number = count(1)

    def _add(self, row):
        self.db.add(row)
        self.db.commit()
        return row

    def vehicle(self, **values):
        defaults = dict(registration_number=f"VAN-{next(self.number):02}", name_model="Transit Van", type="Van",
                        max_load_capacity=500, odometer=1000, acquisition_cost=100000,
                        status=VehicleStatus.available)
        return self._add(Vehicle(**{**defaults, **values}))

    def driver(self, **values):
        number = next(self.number)
        defaults = dict(name=f"Driver {number}", license_number=f"DL-{number}", license_category="LMV",
                        license_expiry_date=date.today() + timedelta(days=200), contact_number="9999999999",
                        status=DriverStatus.available)
        return self._add(Driver(**{**defaults, **values}))

    def trip(self, vehicle=None, driver=None, **values):
        vehicle = vehicle or self.vehicle()
        driver = driver or self.driver()
        defaults = dict(source="Pune", destination="Mumbai", cargo_weight=450, planned_distance=150,
                        status=TripStatus.draft)
        return self._add(Trip(vehicle_id=vehicle.id, driver_id=driver.id, **{**defaults, **values}))
