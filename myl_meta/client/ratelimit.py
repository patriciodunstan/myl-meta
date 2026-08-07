"""Espaciado minimo entre requests."""
import math
import time
from collections.abc import Callable


class RateLimiter:
    """Invariante: si limita, el intervalo es positivo y finito. No hay
    ningun valor de rate_per_sec (0, negativo, inf, nan) que desactive el
    limite por accidente; para eso existe unlimited=True, explicito."""

    def __init__(
        self,
        rate_per_sec: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        *,
        unlimited: bool = False,
    ) -> None:
        if unlimited:
            self._interval = 0.0
        else:
            if rate_per_sec is None or not math.isfinite(rate_per_sec) or rate_per_sec <= 0:
                raise ValueError(
                    f"rate_per_sec debe ser finito y > 0 (recibido {rate_per_sec!r});"
                    " use unlimited=True para desactivar el limite explicitamente"
                )
            self._interval = 1.0 / rate_per_sec
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is not None:
            pending = self._interval - (self._clock() - self._last)
            if pending > 0:
                self._sleep(pending)
        self._last = self._clock()
