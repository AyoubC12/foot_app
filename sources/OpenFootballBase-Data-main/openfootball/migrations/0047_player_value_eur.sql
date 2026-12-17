-- Valeur de marché estimée en euros (voir openfootball/valuation.py et scripts/calibrate_value/). Estimation d'ordre de grandeur, pas un prix de transfert.
ALTER TABLE player_value ADD COLUMN value_eur BIGINT;
