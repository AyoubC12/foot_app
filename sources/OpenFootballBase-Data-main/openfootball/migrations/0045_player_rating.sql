-- Carte d'un joueur : niveau et note, calculés par `ratings` (voir openfootball/ratings.py). Recalculés à chaque passage, jamais saisis.
CREATE TABLE player_rating (
  player_id    BIGINT PRIMARY KEY,
  tier         VARCHAR NOT NULL,    -- bleu, bronze, argent, or, platine
  rating       INTEGER NOT NULL,    -- 45 à 99
  position     VARCHAR,             -- poste le plus fréquent (GK, DF, MF, FW)
  apps         INTEGER,
  goals        INTEGER,
  assists      INTEGER,
  caps         INTEGER,             -- sélections A
  titles       INTEGER,             -- titres comptés : clubs (effectif listé) et sélection
  stats_pts    DOUBLE,              -- 0 à 40
  caps_pts     DOUBLE,              -- 0 à 15 : sélections, pondérées par la force de la sélection (rang FIFA)
  titles_pts   DOUBLE,              -- 0 à 40 : titres de club (au plus 30) et de sélection
  awards_pts   DOUBLE               -- distinctions individuelles, sans plafond
);
