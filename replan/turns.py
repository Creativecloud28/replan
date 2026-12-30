"""A short queue for the solver.

Each repair option gets a fixed number of seconds. When repairs share a processor core, each
one gets less done in that time, and the later options are lost. So repairs take turns, and
the clock starts only when a repair's turn comes.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager


class Turns:
    """First come, first served, with `at_once` places."""

    def __init__(self, at_once: int = 1) -> None:
        self._free = at_once
        self._queue: deque[object] = deque()
        self._changed = threading.Condition()

    @contextmanager
    def take(self, tell: Callable[[int], None] = lambda ahead: None) -> Iterator[None]:
        """Wait for a place. `tell` hears how many repairs are ahead, then 0 when it starts."""
        me = object()
        with self._changed:
            self._queue.append(me)
            try:
                while self._queue[0] is not me or not self._free:
                    tell(self._queue.index(me) + (0 if self._free else 1))
                    self._changed.wait()
            except BaseException:
                self._queue.remove(me)
                self._changed.notify_all()
                raise
            self._queue.popleft()
            self._free -= 1
            self._changed.notify_all()  # everyone behind has moved up
        try:
            tell(0)
            yield
        finally:
            with self._changed:
                self._free += 1
                self._changed.notify_all()
