"""Reporte de avance de las ingestas largas.

Existe porque una corrida de sync_rounds no imprimia nada hasta terminar. Una
ingesta llego a correr 9,5 horas procesando torneos de un año que no servia
para el analisis, y no habia forma de notarlo mientras pasaba.

Un comando `status` aparte no es una alternativa: DuckDB admite un escritor o
varios lectores, nunca ambos, asi que mientras la ingesta corre nadie mas puede
abrir la base. El avance tiene que salir del proceso que esta trabajando.
"""
from collections.abc import Callable
from dataclasses import dataclass

ProgressCallback = Callable[["Progress"], None]


@dataclass(frozen=True)
class Progress:
    done: int
    total: int
    rows: int
    elapsed_seconds: float
    batch: int | None = None
    batches: int | None = None

    @property
    def eta_seconds(self) -> float | None:
        """None cuando no hay base para estimar: sin nada procesado no hay
        ritmo del cual extrapolar, y con todo procesado ya no queda nada que
        esperar. Inventar un numero seria peor que no mostrarlo."""
        if self.done <= 0 or self.total <= 0 or self.done >= self.total:
            return None
        return self.elapsed_seconds / self.done * (self.total - self.done)


def format_duration(seconds: float) -> str:
    """Compacta y de ancho parejo, para que las lineas sucesivas se lean como
    una columna y no como texto corrido."""
    total = int(seconds)
    if total < 60:
        return f"{total}s"
    if total < 3600:
        return f"{total // 60:02d}m{total % 60:02d}s"
    return f"{total // 3600}h{total % 3600 // 60:02d}m"


def format_progress(progress: Progress, rows_label: str = "matches") -> str:
    partes = []
    if progress.batch is not None and progress.batches is not None:
        partes.append(f"lote {progress.batch:>3d}/{progress.batches}")
    partes.append(f"torneos {progress.done}/{progress.total}")
    partes.append(f"{rows_label} {progress.rows}")
    partes.append(format_duration(progress.elapsed_seconds))
    eta = progress.eta_seconds
    if eta is not None:
        partes.append(f"ETA ~{format_duration(eta)}")
    return " | ".join(partes)
