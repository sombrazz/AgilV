from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class DriveFeedback:
    timestamp: float
    overloaded: bool


class DriveFeedbackReader(Protocol):
    def read(self) -> DriveFeedback: ...
