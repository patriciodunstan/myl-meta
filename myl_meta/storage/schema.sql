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
    id                INTEGER PRIMARY KEY,
    tournament_id     INTEGER NOT NULL,
    round_id          INTEGER NOT NULL,
    table_no          INTEGER,
    reported          BOOLEAN,
    draw              BOOLEAN,
    player_id         INTEGER,
    opponent_id       INTEGER,
    winner_id         INTEGER,
    loser_id          INTEGER,
    winner_victories  INTEGER,
    loser_victories   INTEGER,
    player_race_id    INTEGER,
    opponent_race_id  INTEGER,
    drop_player       BOOLEAN,
    drop_opponent     BOOLEAN
);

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
