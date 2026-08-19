from dataclasses import dataclass


@dataclass(frozen=True)
class Destination:
    city: str
    country: str
    region: str | None = None
