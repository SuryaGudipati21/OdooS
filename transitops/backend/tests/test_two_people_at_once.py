"""Two people press a button at the same moment.

SQLite lets only one connection write at a time, so it cannot show this problem.
These tests need PostgreSQL and are skipped without it:

    TEST_DATABASE_URL=postgresql://transitops:transitops@localhost:5432/transitops python -m pytest

They work in a schema of their own and remove it afterwards. Other tables are not touched.
"""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor, wait

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.driver import Driver, DriverStatus
from app.models.maintenance import MaintenanceLog
from app.models.trip import Trip, TripStatus
from app.models.vehicle import Vehicle, VehicleStatus
from app.services.maintenance_service import MaintenanceRuleError, close_maintenance, create_maintenance
from app.services.trip_service import TripRuleError, cancel_trip, complete_trip, dispatch_trip
from tests.fleet import Fleet

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="needs PostgreSQL: set TEST_DATABASE_URL")


@pytest.fixture()
def new_session():
    schema = f"test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(URL)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_engine(URL, connect_args={"options": f"-csearch_path={schema}"}, pool_size=10)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()
    with admin.begin() as connection:
        connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    admin.dispose()


@pytest.fixture()
def db(new_session):
    with new_session() as session:
        yield session


def in_own_session(new_session, action, *args, **values):
    """Run an action the way the API does: every request has a session of its own."""
    with new_session() as session:
        action(session, *args, **values)
        return "done"


def results(futures):
    wait(futures, timeout=20)
    return [str(future.exception()) if future.exception() else future.result() for future in futures]


def second_person(new_session, first_changes, action, *args, **values):
    """Person 1 has changed rows but not saved yet. Person 2 starts, then person 1 saves."""
    with new_session() as first, ThreadPoolExecutor() as pool:
        for model, row_id, status in first_changes:
            first.get(model, row_id, with_for_update=True).status = status
            first.flush()
        second = pool.submit(in_own_session, new_session, action, *args, **values)
        wait([second], timeout=0.5)  # time enough to read everything that can be read
        first.commit()
        return results([second])[0]


def test_a_vehicle_taken_a_moment_ago_is_not_sent_out_again(new_session, db):
    trip = Fleet(db).trip()
    answer = second_person(new_session, [(Vehicle, trip.vehicle_id, VehicleStatus.on_trip)], dispatch_trip, trip.id)
    assert "is On Trip" in answer
    db.expire_all()
    assert trip.status == TripStatus.draft


def test_a_driver_taken_a_moment_ago_is_not_sent_out_again(new_session, db):
    trip = Fleet(db).trip()
    answer = second_person(new_session, [(Driver, trip.driver_id, DriverStatus.on_trip)], dispatch_trip, trip.id)
    assert "is On Trip" in answer


def test_a_vehicle_that_just_went_to_the_shop_is_not_sent_out(new_session, db):
    trip = Fleet(db).trip()
    answer = second_person(new_session, [(Vehicle, trip.vehicle_id, VehicleStatus.in_shop)], dispatch_trip, trip.id)
    assert "is In Shop" in answer


def test_a_vehicle_that_just_left_does_not_go_to_the_shop(new_session, db):
    vehicle = Fleet(db).vehicle()
    answer = second_person(new_session, [(Vehicle, vehicle.id, VehicleStatus.on_trip)],
                           create_maintenance, vehicle_id=vehicle.id, description="Oil change")
    assert answer == "Only Available vehicles can enter maintenance"
    db.expire_all()
    assert vehicle.status == VehicleStatus.on_trip
    assert db.query(MaintenanceLog).count() == 0


def test_a_trip_completed_a_moment_ago_is_not_cancelled(new_session, db):
    fleet = Fleet(db)
    trip = fleet.trip(fleet.vehicle(status=VehicleStatus.on_trip), fleet.driver(status=DriverStatus.on_trip),
                      status=TripStatus.dispatched)
    answer = second_person(new_session, [(Trip, trip.id, TripStatus.completed)], cancel_trip, trip.id)
    assert answer == "Only Draft or Dispatched trips can be cancelled"


def test_of_eight_dispatches_for_one_vehicle_one_succeeds(new_session, db):
    fleet = Fleet(db)
    vehicle = fleet.vehicle()
    trips = [fleet.trip(vehicle).id for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        answers = results([pool.submit(in_own_session, new_session, dispatch_trip, trip) for trip in trips])
    assert answers.count("done") == 1
    assert db.query(Trip).filter(Trip.status == TripStatus.dispatched).count() == 1
    assert db.query(Driver).filter(Driver.status == DriverStatus.on_trip).count() == 1


def test_people_working_on_different_things_do_not_block_each_other(new_session, db):
    """Every action locks its rows in the same order, so none of these may end in a deadlock."""
    fleet = Fleet(db)
    vehicles = [fleet.vehicle() for _ in range(3)]
    drivers = [fleet.driver() for _ in range(3)]
    trips = [fleet.trip(vehicle, driver).id for vehicle in vehicles for driver in drivers]
    work = [(dispatch_trip, trip) for trip in trips] + [(cancel_trip, trip) for trip in trips[::2]]
    work += [(complete_trip, trip) for trip in trips[1::2]]
    with ThreadPoolExecutor(8) as pool:
        answers = results([pool.submit(in_own_session, new_session, action, trip) for action, trip in work])
    assert not [answer for answer in answers if "deadlock" in answer.lower()]
    for status in (Trip.vehicle_id, Trip.driver_id):
        out = [row[0] for row in db.query(status).filter(Trip.status == TripStatus.dispatched)]
        assert len(out) == len(set(out))
