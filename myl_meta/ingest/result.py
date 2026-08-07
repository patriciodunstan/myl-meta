from dataclasses import dataclass


@dataclass
class SyncResult:
    fetched: int = 0
    upserted: int = 0
    quarantined: int = 0
    failed_batches: int = 0

    def __add__(self, other: "SyncResult") -> "SyncResult":
        return SyncResult(
            fetched=self.fetched + other.fetched,
            upserted=self.upserted + other.upserted,
            quarantined=self.quarantined + other.quarantined,
            failed_batches=self.failed_batches + other.failed_batches,
        )
