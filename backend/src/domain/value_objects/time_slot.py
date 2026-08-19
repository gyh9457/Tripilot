from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)
class TimeSlot:
    start: time
    end: time
