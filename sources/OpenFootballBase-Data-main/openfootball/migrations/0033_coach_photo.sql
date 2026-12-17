-- 0033 : photo d'infobox d'un entraîneur (nom du fichier, miniature, page, licence, auteur) ; seules les licences libres sont publiées.
ALTER TABLE coach_profile ADD COLUMN image_url VARCHAR;
ALTER TABLE coach_profile ADD COLUMN image_page VARCHAR;
ALTER TABLE coach_profile ADD COLUMN image_license VARCHAR;
ALTER TABLE coach_profile ADD COLUMN image_author VARCHAR;
