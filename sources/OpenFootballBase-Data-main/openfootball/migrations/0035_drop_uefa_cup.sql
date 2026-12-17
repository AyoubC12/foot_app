-- Suite de la 0034 : la compétition vidée disparaît.
DELETE FROM competition WHERE code = 'UEFA-UC' AND NOT EXISTS (SELECT 1 FROM competition_entry e JOIN competition c ON c.id = e.competition_id WHERE c.code = 'UEFA-UC');
