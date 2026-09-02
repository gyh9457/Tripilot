from uuid import uuid4

from src.domain.entities.trip import Trip, TripStatus
from src.domain.interfaces.auth import PasswordHasher, TokenService
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.interfaces.user_repository import UserRepository
from src.domain.services.itinerary_planner import ItineraryPlanner


def test_repository_interfaces_are_abstract():
    assert TripRepository.__abstractmethods__
    assert UserRepository.__abstractmethods__


def test_itinerary_planner_is_abstract():
    assert ItineraryPlanner.__abstractmethods__


def test_protocols_have_expected_methods():
    assert hasattr(PasswordHasher, "hash")
    assert hasattr(TokenService, "create_access_token")


def test_subclass_requires_implementation():
    class Partial(TripRepository):
        pass

    import pytest
    with pytest.raises(TypeError):
        Partial()  # type: ignore[abstract]
