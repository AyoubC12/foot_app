-- Une édition de Coupe du monde ou d'Euro : sa page anglaise et le logo de son infobox (souvent non libre).
CREATE TABLE tournament_edition (
  competition_code VARCHAR NOT NULL,          -- « OF:worldcup », « OF:euro »
  season_label     VARCHAR NOT NULL,          -- « 1998 »
  wikipedia_title  VARCHAR NOT NULL,
  logo_url         VARCHAR,
  logo_license     VARCHAR,
  PRIMARY KEY (competition_code, season_label)
);
