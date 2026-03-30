"""Base agent interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseAgent(ABC):
    name: str = "agent"

    @abstractmethod
    def run(self, prompt: str, **kwargs: Any) -> str: ...

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r})"
