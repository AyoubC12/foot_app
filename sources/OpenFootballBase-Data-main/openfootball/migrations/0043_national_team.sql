-- Fiches des sélections masculines A (Wikipedia anglaise), clé : titre de la page.
CREATE TABLE national_team (
  title          VARCHAR PRIMARY KEY,
  name           VARCHAR NOT NULL,          -- nom anglais du pays
  fifa_code      VARCHAR,
  logo_url       VARCHAR,
  nickname       VARCHAR,
  association    VARCHAR,
  confederation  VARCHAR,
  coach          VARCHAR,
  captain        VARCHAR,
  most_caps      VARCHAR,
  top_scorer     VARCHAR,
  home_stadium   VARCHAR,
  rank           INTEGER,
  rank_date      VARCHAR,
  rank_high      INTEGER,
  rank_high_date VARCHAR,
  rank_low       INTEGER,
  rank_low_date  VARCHAR,
  first_game     VARCHAR,                   -- une ligne par match
  biggest_win    VARCHAR,
  biggest_loss   VARCHAR,
  squad_date     DATE,                      -- sélections de l'effectif arrêtées à cette date
  revid          BIGINT,
  retrieved_at   TIMESTAMP
);
CREATE TABLE national_team_record (title VARCHAR NOT NULL, seq INTEGER NOT NULL, competition VARCHAR NOT NULL, appearances VARCHAR, best VARCHAR, PRIMARY KEY (title, seq));
CREATE TABLE national_team_honour (title VARCHAR NOT NULL, seq INTEGER NOT NULL, competition VARCHAR NOT NULL, place INTEGER NOT NULL, years VARCHAR NOT NULL, PRIMARY KEY (title, seq));
CREATE TABLE national_team_squad (
  title VARCHAR NOT NULL, seq INTEGER NOT NULL, shirt_number INTEGER, position VARCHAR, player_name VARCHAR NOT NULL, player_link VARCHAR, player_qid VARCHAR,
  birth_date DATE, caps INTEGER, goals INTEGER, club_name VARCHAR, club_link VARCHAR, captain BOOLEAN NOT NULL DEFAULT FALSE, PRIMARY KEY (title, seq)
);
CREATE TABLE national_team_alias (alias VARCHAR PRIMARY KEY, title VARCHAR NOT NULL);       -- liens écrits dans les carrières -> page actuelle
