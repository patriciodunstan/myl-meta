"""Queries de verificacion para docs/f1-resultado.md. Solo lectura (read_only=True)."""
import duckdb

con = duckdb.connect("data/myl_meta.duckdb", read_only=True)


def q(title, sql):
    print(f"\n--- {title} ---")
    rows = con.execute(sql).fetchall()
    cols = [d[0] for d in con.description]
    print(cols)
    for r in rows:
        print(r)
    return rows


q("row counts", """
SELECT 'tournaments', count(*) FROM tournaments
UNION ALL SELECT 'rounds', count(*) FROM rounds
UNION ALL SELECT 'matches', count(*) FROM matches
UNION ALL SELECT 'players', count(*) FROM players
UNION ALL SELECT 'standings', count(*) FROM standings
UNION ALL SELECT 'quarantine', count(*) FROM quarantine
UNION ALL SELECT 'raw_responses', count(*) FROM raw_responses
""")

q("tournament start_date window", """
SELECT min(start_date), max(start_date) FROM tournaments
""")

q("format_name breakdown", """
SELECT format_name, count(*) FROM tournaments GROUP BY 1 ORDER BY 2 DESC
""")

q("quarantine reasons", """
SELECT reason, count(*) FROM quarantine GROUP BY 1 ORDER BY 2 DESC
""")

q("quarantine entity types", """
SELECT entity, count(*) FROM quarantine GROUP BY 1 ORDER BY 2 DESC
""")

q("bo3 score distribution", """
SELECT winner_victories, loser_victories, count(*) AS total
FROM matches
WHERE winner_victories IS NOT NULL
GROUP BY 1, 2
ORDER BY total DESC
""")

q("bo3 total decisive vs all matches", """
SELECT
  (SELECT count(*) FROM matches WHERE winner_victories IS NOT NULL) AS with_score,
  (SELECT count(*) FROM matches) AS all_matches
""")

q("matches per banlist period (Racial Edicion)", """
SELECT
  CASE
    WHEN t.start_date < TIMESTAMP '2026-03-05' THEN 'earlier'
    WHEN t.start_date < TIMESTAMP '2026-04-07' THEN '2026-03'
    WHEN t.start_date < TIMESTAMP '2026-05-08' THEN '2026-04'
    WHEN t.start_date < TIMESTAMP '2026-06-04' THEN '2026-05'
    WHEN t.start_date < TIMESTAMP '2026-07-07' THEN '2026-06'
    WHEN t.start_date < TIMESTAMP '2026-08-06' THEN '2026-07'
    ELSE '2026-08'
  END AS period,
  count(*) AS matches,
  count(DISTINCT t.id) AS tournaments
FROM matches m
JOIN tournaments t ON m.tournament_id = t.id
WHERE t.format_name = 'Racial Edición'
GROUP BY 1
ORDER BY 1
""")

q("2-1 both orderings possible - sanity: winner_victories/loser_victories only, no per-game order stored", """
SELECT * FROM games LIMIT 5
""")

q("games table row count (should be 0 - v1 empty)", """
SELECT count(*) FROM games
""")

# Idempotence: duplicate key checks
for table, keycols in [
    ("tournaments", "id"),
    ("rounds", "id"),
    ("matches", "id"),
    ("players", "id"),
    ("standings", "tournament_id, round_id, player_id"),
    ("quarantine", "entity, entity_id"),
]:
    q(f"duplicate key check: {table}", f"""
    SELECT count(*) FROM (
      SELECT {keycols}, count(*) c FROM {table} GROUP BY {keycols} HAVING count(*) > 1
    )
    """)

q("race id columns - matches", """
SELECT column_name, data_type FROM information_schema.columns
WHERE table_name = 'matches' AND column_name ILIKE '%race%'
""")

q("race id columns - standings", """
SELECT column_name, data_type FROM information_schema.columns
WHERE table_name = 'standings' AND column_name ILIKE '%race%'
""")

q("any race name column anywhere?", """
SELECT table_name, column_name FROM information_schema.columns
WHERE column_name ILIKE '%race%'
""")

q("recently added tournaments (idempotence check - ids from second run)", """
SELECT id, name, start_date FROM tournaments WHERE id IN (56522, 56524)
""")

con.close()
