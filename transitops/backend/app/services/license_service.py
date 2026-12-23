"""Driving licenses: how long each one is still valid, and which ones to renew first."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.driver import Driver


def days_left(driver: Driver) -> int:
    """0 on the last valid day. Negative once the license has expired."""
    return (driver.license_expiry_date - date.today()).days


def licenses_to_renew(db: Session, within_days: int) -> list[dict]:
    """Licenses that have expired or will expire within this many days, the most urgent first."""
    drivers = (
        db.query(Driver)
        .filter(Driver.license_expiry_date <= date.today() + timedelta(days=within_days))
        .order_by(Driver.license_expiry_date, Driver.name)
        .all()
    )
    return [
        {
            "id": driver.id,
            "name": driver.name,
            "license_number": driver.license_number,
            "license_expiry_date": driver.license_expiry_date,
            "days_left": days_left(driver),
        }
        for driver in drivers
    ]
