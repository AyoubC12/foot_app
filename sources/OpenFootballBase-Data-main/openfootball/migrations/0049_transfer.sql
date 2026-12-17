-- 0049 : transferts lus dans les listes de transferts de Wikipédia (une page par fenêtre et par pays : « List of English football transfers summer 2025 »…).
-- Contrairement à `squad_movement` (mouvements d'UN club, lus sur la page « saison du club »), cette table couvre les mouvements entre tous les clubs listés,
-- avec le prix quand la page le donne (Angleterre, Italie ; les listes française, espagnole et allemande n'en ont presque jamais).
CREATE TABLE transfer (
  id            INTEGER PRIMARY KEY,
  season        VARCHAR NOT NULL,          -- saison de la fenêtre : « 2025/26 » pour l'été 2025 comme pour l'hiver 2025–26
  transfer_window VARCHAR NOT NULL CHECK (transfer_window IN ('summer', 'winter')),
  country       VARCHAR NOT NULL,          -- pays de la liste : ENG, FRA, ESP, DEU, ITA
  kind          VARCHAR NOT NULL CHECK (kind IN ('transfer', 'loan')),
  moved_on      DATE,                      -- NULL : les listes par club (FRA, ESP, DEU) ne donnent pas de date
  end_on        DATE,                      -- fin du prêt, quand la page la donne
  player_name   VARCHAR NOT NULL,
  player_link   VARCHAR,                   -- titre de la page Wikipédia anglaise du joueur
  player_id     INTEGER,                   -- NULL : joueur absent de la base (ou introuvable)
  nationality   VARCHAR,
  from_club     VARCHAR,                   -- tel qu'écrit (« Unattached » : sans club)
  from_link     VARCHAR,
  from_club_id  INTEGER,
  to_club       VARCHAR,
  to_link       VARCHAR,
  to_club_id    INTEGER,
  fee_text      VARCHAR,                   -- la cellule « Fee », sans note ni modèle
  fee_kind      VARCHAR CHECK (fee_kind IN ('fee', 'free', 'undisclosed', 'loan', 'swap')),
  fee_amount    DOUBLE,                    -- montant dans la monnaie de la page
  fee_currency  VARCHAR,                   -- GBP, EUR, USD
  fee_eur       DOUBLE,                    -- en euros, au taux moyen de l'année (approximatif : voir transferlists.EUR_PER)
  source_title  VARCHAR NOT NULL           -- page Wikipédia d'où vient la ligne
);
CREATE INDEX transfer_player ON transfer (player_id);
CREATE INDEX transfer_season ON transfer (season, country);
