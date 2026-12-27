"""Shared by the tests: an empty database, a small fleet to put in it, and people who can sign in."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.models.user import User
from tests.fleet import Fleet


@pytest.fixture()
def db():
    # One shared connection: the test client answers requests in another thread and must see the same data.
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture()
def fleet(db):
    return Fleet(db)


@pytest.fixture()
def api(db):
    """The real API with the real sign-in check. Only the database is replaced."""
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def signed_in(db):
    """signed_in("driver") gives the headers a signed-in driver would send."""
    def headers(role):
        user = User(email=f"{role}@example.com", hashed_password="not used here", role=role)
        db.add(user)
        db.commit()
        return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}
    return headers
