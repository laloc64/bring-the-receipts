"""Random choices that are the same on every system and every version of Python.

``random.Random`` only promises that for ``random()``, not for ``choice``, ``sample`` or
``shuffle``. This generator uses SHA-256 in counter mode and gives only whole numbers.
"""

from __future__ import annotations

import hashlib
from collections.abc import MutableSequence, Sequence
from typing import TypeVar

T = TypeVar("T")
_RANGE = 2**64


class Rng:
    def __init__(self, *key: object) -> None:
        self._key = hashlib.sha256("\n".join(str(part) for part in key).encode()).digest()
        self._counter = 0

    def _next(self) -> int:
        block = self._key + self._counter.to_bytes(8, "big")
        self._counter += 1
        return int.from_bytes(hashlib.sha256(block).digest()[:8], "big")

    def integer(self, low: int, high: int) -> int:
        """A whole number from ``low`` to ``high``, both included, all equally likely."""
        size = high - low + 1
        if size < 1:
            raise ValueError(f"empty range: {low} to {high}")
        limit = _RANGE - _RANGE % size
        while (number := self._next()) >= limit:
            pass
        return low + number % size

    def chance(self, percent: int) -> bool:
        return self.integer(1, 100) <= percent

    def choice(self, options: Sequence[T]) -> T:
        return options[self.integer(0, len(options) - 1)]

    def bytes(self, count: int) -> bytes:
        """Many bytes at once, for the noise of an image."""
        return hashlib.shake_256(self._next().to_bytes(8, "big") + self._key).digest(count)

    def shuffle(self, items: MutableSequence[T]) -> None:
        for i in range(len(items) - 1, 0, -1):
            j = self.integer(0, i)
            items[i], items[j] = items[j], items[i]

    def sample(self, options: Sequence[T], count: int) -> list[T]:
        if count > len(options):
            raise ValueError(f"cannot take {count} of {len(options)}")
        items = list(options)
        self.shuffle(items)
        return items[:count]
