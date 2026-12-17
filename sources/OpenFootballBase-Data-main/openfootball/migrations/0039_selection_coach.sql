-- Sélectionneurs d'une équipe nationale (« entraîneur » de la sélection, Wikidata P286), mandat par mandat.
CREATE TABLE selection_coach (
  team       VARCHAR NOT NULL,               -- code FIFA de la sélection : « FRA »
  coach_qid  VARCHAR NOT NULL,
  coach_name VARCHAR NOT NULL,
  start_date DATE    NOT NULL,
  end_date   DATE,                            -- vide : toujours en poste
  PRIMARY KEY (team, coach_qid, start_date)
);
