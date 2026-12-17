-- La Coupe de l'UEFA (jusqu'en 2008-09) est la même compétition que la Ligue Europa : ses participants et ses vainqueurs la rejoignent.
-- La ligne de la compétition est retirée par la migration suivante (DuckDB refuse de supprimer dans la transaction qui déplace ses références).
UPDATE competition_entry SET competition_id = (SELECT id FROM competition WHERE code = 'UEFA-EL')
 WHERE competition_id = (SELECT id FROM competition WHERE code = 'UEFA-UC') AND (SELECT id FROM competition WHERE code = 'UEFA-EL') IS NOT NULL;
UPDATE competition_winner SET competition_id = (SELECT id FROM competition WHERE code = 'UEFA-EL')
 WHERE competition_id = (SELECT id FROM competition WHERE code = 'UEFA-UC') AND (SELECT id FROM competition WHERE code = 'UEFA-EL') IS NOT NULL;
DELETE FROM competition_wikidata WHERE competition_id = (SELECT id FROM competition WHERE code = 'UEFA-UC') AND (SELECT id FROM competition WHERE code = 'UEFA-EL') IS NOT NULL;
DELETE FROM competition_info WHERE code = 'UEFA-UC' AND (SELECT id FROM competition WHERE code = 'UEFA-EL') IS NOT NULL;
