-- Notoriété d'un joueur : nombre d'éditions linguistiques de Wikipédia qui ont sa page (Wikidata, « sitelinks »). Signal de superstar pour l'estimation de valeur
-- (voir openfootball/valuation.py et scripts/calibrate_value/). Valeur du jour, sans historique.
CREATE TABLE player_sitelinks (
    qid          VARCHAR PRIMARY KEY,
    sitelinks    INTEGER NOT NULL,
    retrieved_at TIMESTAMP NOT NULL DEFAULT current_timestamp
);
