from uuid import UUID

from src.domain.entities.trip import Trip, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.interfaces.job_queue import JobQueue
from src.domain.interfaces.status_publisher import StatusPublisher
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences


class TripUseCases:
    def __init__(
        self,
        trips: TripRepository,
        planner: ItineraryPlanner,
        queue: JobQueue | None = None,
        events: StatusPublisher | None = None,
    ) -> None:
        self.trips = trips
        self.planner = planner
        self.queue = queue
        self.events = events

    async def create_trip(
        self,
        user_id: UUID,
        destination: Destination,
        date_range: DateRange,
        preferences: TravelPreferences,
    ) -> Trip:
        trip = Trip(
            user_id=user_id,
            destination=destination,
            date_range=date_range,
            preferences=preferences,
        )
        await self.trips.save(trip)  # status = generating
        if self.queue is not None:
            await self.queue.enqueue_trip_generation(trip.id, user_id)
        return trip

    async def complete_generation(self, trip_id: UUID, user_id: UUID) -> None:
        trip = await self.trips.get_by_id(trip_id, user_id)
        if trip is None or trip.status != TripStatus.GENERATING:
            return
        try:
            trip = await self.planner.generate(trip)
            trip.status = TripStatus.DRAFT
        except Exception:
            trip.status = TripStatus.FAILED
            await self.trips.save(trip)
            await self._publish(trip.id, trip.status)
            return
        await self.trips.save(trip)
        await self._publish(trip.id, trip.status)

    async def list_trips(self, user_id: UUID) -> list[Trip]:
        return await self.trips.list_by_user(user_id)

    async def get_trip(self, trip_id: UUID, user_id: UUID) -> Trip:
        trip = await self.trips.get_by_id(trip_id, user_id)
        if trip is None:
            raise TripNotFoundError("trip not found")
        return trip

    async def update_trip(self, trip: Trip) -> Trip:
        return await self.trips.update(trip)

    async def delete_trip(self, trip_id: UUID, user_id: UUID) -> None:
        await self.trips.delete(trip_id, user_id)

    async def _publish(self, trip_id: UUID, status: TripStatus) -> None:
        if self.events is not None:
            await self.events.publish(trip_id, status)
