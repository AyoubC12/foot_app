-- Nom de parrainage et logo d'un championnat par période (voir openfootball/brands.py). Saisons désignées par leur année de début.
CREATE TABLE competition_brand (
  code         VARCHAR NOT NULL,
  from_year    INTEGER NOT NULL,
  to_year      INTEGER,             -- vide : période en cours
  name         VARCHAR,             -- vide : nom habituel du championnat
  logo_url     VARCHAR,             -- vide : aucun logo connu pour la période
  logo_license VARCHAR,
  source_lang  VARCHAR,
  source_file  VARCHAR,
  PRIMARY KEY (code, from_year)
);
