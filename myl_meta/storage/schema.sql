CREATE TABLE IF NOT EXISTS raw_responses (
    entity      VARCHAR   NOT NULL,
    entity_id   VARCHAR   NOT NULL,
    payload     JSON      NOT NULL,
    fetched_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (entity, entity_id)
);

CREATE TABLE IF NOT EXISTS tournaments (
    id                INTEGER PRIMARY KEY,
    name              VARCHAR,
    start_date        TIMESTAMP,
    rounds            INTEGER,
    max_players       INTEGER,
    is_presential     BOOLEAN,
    is_private        BOOLEAN,
    status_id         INTEGER,
    status_name       VARCHAR,
    store_name        VARCHAR,
    format_name       VARCHAR,
    type_name         VARCHAR,
    game_id           INTEGER,
    game_name         VARCHAR,
    rounds_synced     BOOLEAN DEFAULT FALSE,
    standings_synced  BOOLEAN DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS players (
    id          INTEGER PRIMARY KEY,
    code        VARCHAR,
    full_name   VARCHAR,
    avatar_url  VARCHAR
);

CREATE TABLE IF NOT EXISTS races (
    id    INTEGER PRIMARY KEY,
    name  VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS rounds (
    id             INTEGER PRIMARY KEY,
    tournament_id  INTEGER NOT NULL,
    name           VARCHAR,
    sort_order     INTEGER,
    status_id      INTEGER,
    total_matches  INTEGER
);

CREATE TABLE IF NOT EXISTS matches (
    id                  INTEGER PRIMARY KEY,
    tournament_id       INTEGER NOT NULL,
    round_id            INTEGER NOT NULL,
    table_no            INTEGER,
    reported            BOOLEAN,
    draw                BOOLEAN,
    player_id           INTEGER,
    opponent_id         INTEGER,
    player_person_id    INTEGER,
    opponent_person_id  INTEGER,
    winner_id           INTEGER,
    loser_id            INTEGER,
    winner_victories    INTEGER,
    loser_victories     INTEGER,
    player_race_id      INTEGER,
    opponent_race_id    INTEGER,
    drop_player         BOOLEAN,
    drop_opponent       BOOLEAN,
    is_bye              BOOLEAN
);

-- player_id/opponent_id son el TournamentPlayer.id (id de inscripcion por
-- torneo: la misma persona tiene uno distinto en cada torneo). players.id
-- es el Person.id estable. player_person_id/opponent_person_id son los que
-- hay que usar para JOIN contra players.id, sin ellos matches no se puede
-- unir a players y no hay forma de agregar resultados por jugador real.
--
-- ALTER TABLE ... ADD COLUMN IF NOT EXISTS hace que una base creada antes
-- de que estas columnas existieran las adquiera al re-correr migrate(), sin
-- tocar las filas que ya tiene (CREATE TABLE IF NOT EXISTS no altera una
-- tabla que ya existe). Es un no-op seguro en una base recien creada, donde
-- CREATE TABLE de arriba ya las dejo.
--
-- NOTA para quien edite este archivo: migrate() (storage/db.py) separa
-- statements partiendo el texto por el caracter separador de sentencias
-- SQL de forma ingenua, asi que ningun comentario ni ningun string de
-- COMMENT ON puede contener ese caracter en medio de una frase -- usar "," o
-- " - " en su lugar.
ALTER TABLE matches ADD COLUMN IF NOT EXISTS player_person_id INTEGER;
ALTER TABLE matches ADD COLUMN IF NOT EXISTS opponent_person_id INTEGER;
ALTER TABLE matches ADD COLUMN IF NOT EXISTS is_bye BOOLEAN;

COMMENT ON COLUMN matches.player_person_id IS 'Person.id estable (join a players.id), distinto de player_id, que es el TournamentPlayer.id por torneo.';
COMMENT ON COLUMN matches.opponent_person_id IS 'Person.id estable (join a players.id), distinto de opponent_id, que es el TournamentPlayer.id por torneo.';
COMMENT ON COLUMN matches.is_bye IS 'True cuando opponent_race_id IS NULL AND reported = true AND draw = false (bye: el lado Player gana automaticamente, sin un Opponent real). Excluir estas filas antes de calcular win rates o al despivotar matches en filas por lado.';

CREATE TABLE IF NOT EXISTS standings (
    tournament_id  INTEGER NOT NULL,
    round_id       INTEGER NOT NULL,
    player_id      INTEGER NOT NULL,
    position       INTEGER,
    points         INTEGER,
    omw            DOUBLE,
    pgw            DOUBLE,
    ogw            DOUBLE,
    race_id        INTEGER,
    PRIMARY KEY (tournament_id, round_id, player_id)
);

-- Vacia en v1. Punto de entrada del orden de turnos cuando exista fuente.
-- source: 'derived' | 'live_capture' | 'client_log'
CREATE TABLE IF NOT EXISTS games (
    match_id         INTEGER NOT NULL,
    game_no          INTEGER NOT NULL,
    first_player_id  INTEGER,
    winner_id        INTEGER,
    source           VARCHAR NOT NULL,
    PRIMARY KEY (match_id, game_no)
);

CREATE TABLE IF NOT EXISTS quarantine (
    entity       VARCHAR   NOT NULL,
    entity_id    VARCHAR   NOT NULL,
    reason       VARCHAR   NOT NULL,
    payload      JSON,
    detected_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (entity, entity_id)
);

CREATE TABLE IF NOT EXISTS banlist_periods (
    id              INTEGER PRIMARY KEY,
    label           VARCHAR NOT NULL,
    post_date       DATE    NOT NULL,
    effective_from  DATE    NOT NULL,
    effective_to    DATE,
    source_url      VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS banlist_changes (
    period_id      INTEGER NOT NULL,
    card_name      VARCHAR NOT NULL,
    copies_before  INTEGER,
    copies_after   INTEGER NOT NULL,
    change_type    VARCHAR NOT NULL,
    raw_text       VARCHAR NOT NULL,
    PRIMARY KEY (period_id, card_name)
);

COMMENT ON COLUMN banlist_periods.id IS 'Es la posicion cronologica ascendente del periodo dentro del archivo curado (1..N), asignada al cargar en _insert_periods - no un id arbitrario. Cualquier consulta que ordene por id depende de este invariante.';
COMMENT ON COLUMN banlist_periods.effective_from IS 'Fecha de vigencia declarada en el post, que NO es la fecha del post - el post del 05-08-2026 declara vigencia desde el 06-08-2026. Segmentar por fecha de post correria los limites un dia.';
COMMENT ON COLUMN banlist_periods.effective_to IS 'Derivada al cargar - el dia anterior al effective_from del periodo siguiente. NULL en el periodo vigente. No se escribe a mano.';
COMMENT ON COLUMN banlist_changes.copies_before IS 'Copias permitidas antes del cambio, tal como el post lo declara entre parentesis. NULL si el post no lo declara.';
COMMENT ON COLUMN banlist_changes.raw_text IS 'Linea literal del post. Es la evidencia - cualquier duda sobre una fila se resuelve leyendola, sin volver al blog.';

CREATE OR REPLACE VIEW tournament_periods AS
SELECT t.id AS tournament_id, p.id AS period_id, p.label AS period_label
FROM tournaments t
LEFT JOIN banlist_periods p
       ON CAST(t.start_date AS DATE) >= p.effective_from
      AND (p.effective_to IS NULL OR CAST(t.start_date AS DATE) <= p.effective_to);
