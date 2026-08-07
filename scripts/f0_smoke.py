"""Verifica acceso real a api2.myl.cl. No escribe nada en la base."""
import json
import os

from myl_meta.client.graphql import MylClient

TOURNAMENTS = """
query TournamentListV2($TournamentListInputV2: TournamentListInputV2!) {
  TournamentListV2(input: $TournamentListInputV2) {
    status { success name detail }
    total
    pages
    Tournaments {
      id name startDate rounds statusId
      Format { name }
      TournamentStatus { name }
      Game { id name }
      Store { name }
    }
  }
}
"""


def main() -> None:
    client = MylClient(token=os.environ.get("MYL_TOKEN"), rate_per_sec=1.0)
    # gameId=4 es "Primer Bloque", el juego objetivo del proyecto. gameId=1
    # fue la suposicion original del brief ("Mitos y Leyendas"); el propio
    # gate F0 la descarto con evidencia real (docs/f0-resultado.md, S2):
    # gameId=1 resulta ser "Imperio", no el formato que este proyecto
    # analiza. No "corregir" esto de vuelta a 1.
    data = client.execute(
        TOURNAMENTS,
        {"TournamentListInputV2": {"gameId": 4, "page": 1, "limit": 20, "date": "DESC"}},
    )
    block = data["TournamentListV2"]
    print("status:", block["status"])
    print("total:", block["total"], "pages:", block["pages"])
    for tournament in block["Tournaments"]:
        print(
            tournament["id"],
            tournament["name"],
            "| formato:", (tournament.get("Format") or {}).get("name"),
            "| estado:", (tournament.get("TournamentStatus") or {}).get("name"),
            "| juego:", (tournament.get("Game") or {}).get("name"),
        )
    print(json.dumps(block["Tournaments"][0], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
