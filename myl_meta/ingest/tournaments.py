"""Ingesta del listado de torneos. Trae todos los formatos: es barato y sirve
para medir cuanto pesa PBR sobre el total."""
from myl_meta.ingest.queries import TOURNAMENT_LIST
from myl_meta.ingest.result import SyncResult
from myl_meta.ingest.schemas import parse_tournament
from myl_meta.storage.repositories import save_raw, upsert


def sync_tournaments(
    client,
    con,
    game_id: int = 4,
    limit: int = 50,
    max_pages: int | None = None,
) -> SyncResult:
    result = SyncResult()
    page = 1
    pages = 1
    while page <= pages and (max_pages is None or page <= max_pages):
        variables = {
            "TournamentListInputV2": {
                "gameId": game_id,
                "page": page,
                "limit": limit,
                "date": "DESC",
            }
        }
        data = client.execute(TOURNAMENT_LIST, variables)
        block = data["TournamentListV2"]
        pages = block.get("pages") or 1
        raw_tournaments = block.get("Tournaments") or []
        save_raw(con, "tournament_list", f"{game_id}:{page}", block)
        rows = [parse_tournament(raw).model_dump() for raw in raw_tournaments]
        result = result + SyncResult(
            fetched=len(rows),
            upserted=upsert(con, "tournaments", rows, keys=["id"]),
        )
        page += 1
    return result
