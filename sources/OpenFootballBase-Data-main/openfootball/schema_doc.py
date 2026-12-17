"""Dictionnaire de données des fichiers Parquet publiés (joint à chaque release : `SCHEMA.md` en anglais, `SCHEMA.fr.md` en français).

Les TYPES et les nombres de lignes sont lus dans les fichiers réellement exportés ; les DESCRIPTIONS sont écrites ici.
Un test échoue si une colonne exportée n'a pas de description : la documentation ne peut pas dériver du schéma.
"""
from __future__ import annotations

from pathlib import Path

import duckdb

# table -> (rôle, clé naturelle, {colonne: description})
TABLES: dict[str, tuple[str, str, dict[str, str]]] = {
    "squad": (
        "Effectif d'un club pour une saison : **une ligne = un joueur dans l'effectif d'un club cette saison**. "
        "Un fichier par saison (`squad/<saison>.<sha8>.parquet`). Les joueurs prêtés ailleurs (`loan_out`) n'y figurent pas.",
        "(season, club, player_qid ou player)",
        {
            "season": "Saison, au format `2025/26` (= `season.label`).",
            "competition": "Code du championnat, ex. `FRA-L1` (= `competition.code`).",
            "club": "Titre de la page Wikipedia anglaise du club (= `club.wikipedia_title`).",
            "player": "Nom du joueur tel que publié sur la page source.",
            "player_qid": "QID Wikidata du joueur. **Vide si le joueur n'a pas pu être identifié** : son identité est alors son nom seul (clé de repli : `'name:' || player`).",
            "link_lang": "Langue de la page Wikipedia du joueur citée sur la page source (`en`, `it`…). Vide pour les pages sans liens (fr, es).",
            "link_title": "Titre de cette page Wikipedia du joueur.",
            "shirt_number": "Numéro de maillot (0 à 99). Vide si absent de la source.",
            "position": "Poste : `GK` gardien, `DF` défenseur, `MF` milieu, `FW` attaquant. Vide si non précisé.",
            "nationality": "Nationalité telle que publiée (texte libre, dans la langue de la page : `France`, `España`, `IRL`…).",
            "nat_flag": "Code de drapeau (flag-icons : `fr`, `gb-eng`, `ie`…) déduit de la nationalité ; vide si non reconnue.",
            "stint": "Statut dans le club : `unknown` (rien de précis), `arrived_mid` (arrivé en cours de saison), `left_mid` (parti en cours de saison : il a joué au club avant), `loan_in` (prêté **à** ce club). Les prêtés partis ailleurs (`loan_out`) ne sont pas exportés. Les mouvements viennent des tableaux « Transfers » des pages anglaises.",
            "stint_date": "Date du mouvement (`YYYY-MM-DD`) pour `arrived_mid`, `left_mid` ou un prêt ; vide si la page ne donne pas la date.",
            "stint_window": "Fenêtre de transferts (`winter`, `summer`) quand la page la dit sans date exacte.",
            "stint_other_club": "Club d'où il vient (`arrived_mid`, `loan_in`) ou où il va (`left_mid`), tel qu'écrit sur la page.",
            "confidence": "Niveau de preuve : `attested` = cité dans l'effectif publié sur la page source.",
            "source": "Origine de la ligne : `wikipedia_season` (page « saison du club »).",
            "source_section": "Titre de la section ou du tableau de la page où le joueur a été lu.",
            "source_lang": "Langue de la page source **principale** de l'effectif (`en`, `fr`, `it`, `es`) : celle du pays d'abord.",
            "source_title": "Titre de cette page principale.",
            "source_revid": "Numéro de révision Wikipedia lu (permet de retrouver la version exacte).",
            "listed_in": "Langues des pages qui listent ce joueur, par priorité (`fr,it` : cité par la page française et par l'italienne). Un joueur cité par plusieurs pages est mieux attesté.",
        },
    ),
    "club_season": (
        "Une ligne = **un club dans un championnat pour une saison** (avec ou sans effectif). Un fichier par saison "
        "(`club_season/<saison>.<sha8>.parquet`).",
        "(season, club)",
        {
            "season": "Saison, `2025/26`.",
            "competition": "Code du championnat (`competition.code`).",
            "club": "Titre de la page Wikipedia anglaise du club (`club.wikipedia_title`).",
            "source_lang": "Langue de la page **principale** dont l'effectif a été lu ; vide si aucun effectif n'a pu être établi. Les autres pages utilisées sont dans `squad_source`.",
            "source_title": "Titre de cette page principale.",
            "source_revid": "Révision Wikipedia lue.",
            "players": "Nombre de joueurs dans `squad` pour ce club et cette saison (0 = pas d'effectif).",
            "known_gap_reason": "Si l'effectif manque et que ce trou a été validé à la main : le motif. Sinon vide.",
        },
    ),
    "squad_source": (
        "Les pages « saison du club » dont l'effectif est l'**union** : un effectif est lu sur toutes les langues du pays "
        "(langue du pays d'abord, puis anglais, italien…) pour être le plus complet possible. **Une ligne = une page utilisée.**",
        "(season, club, source_lang)",
        {
            "season": "Saison, `2025/26`.",
            "competition": "Code du championnat.",
            "club": "Titre de la page Wikipedia du club.",
            "rank": "Priorité de la source : 1 = source principale (celle de `club_season.source_*`).",
            "source_lang": "Langue de la page.",
            "source_title": "Titre de la page.",
            "source_revid": "Révision Wikipedia lue.",
            "players_read": "Joueurs de l'effectif principal lus sur cette page (et retrouvés dans l'effectif fusionné).",
            "players_added": "Joueurs que cette page apporte et qu'aucune source de rang inférieur n'avait.",
        },
    ),
    "club": (
        "Tous les clubs de football connus (≈ 43 000, source : Wikidata). `has_squads` distingue les clubs dont on a les effectifs.",
        "wikidata_qid (wikipedia_title est aussi unique quand il existe)",
        {
            "wikidata_qid": "Identifiant Wikidata du club (ex. `Q483020`).",
            "wikipedia_title": "Titre de la page Wikipedia anglaise ; vide si le club n'en a pas.",
            "name_en": "Nom anglais (libellé Wikidata).",
            "name_fr": "Nom français (libellé Wikidata).",
            "name_local": "Nom dans la langue du club ; remplacé par le nom anglais s'il est en alphabet non latin.",
            "nickname": "Surnom ; masqué s'il est en alphabet non latin.",
            "category": "Catégorie Wikidata (masculin, féminin, jeunes…).",
            "country_code": "Code pays interne (`ENG`, `FRA`, `ITA`, `ESP`, `DEU`) — **seulement pour les clubs à effectifs** (= `country.code`).",
            "country_iso": "Code pays ISO 3166-1 alpha-2, en majuscules (`FR`).",
            "country": "Nom du pays tel que publié par Wikidata.",
            "city": "Ville ; libellé anglais si le nom publié est en alphabet non latin, vide s'il n'existe pas ou si le siège connu est un équipement.",
            "stadium": "Stade ; même règle que `city`.",
            "stadium_capacity": "Capacité du stade (places).",
            "division": "Niveau actuel dans la pyramide (1 = élite).",
            "league": "Championnat actuel ; même règle que `city`.",
            "founded": "Date de fondation : date ISO complète ou année seule, telle que publiée.",
            "colors": "Noms des couleurs, séparés par ` | `.",
            "colors_hex": "Couleurs en hexadécimal (`#0B61AC`), séparées par ` | ` (même ordre que `colors`).",
            "website": "Site officiel.",
            "logo_url": "Miniature du logo lue dans l'infobox de la page Wikipedia anglaise (hébergée par Wikimedia). Beaucoup sont **non libres** (usage loyal) : voir `logo_license`.",
            "logo_license": "Licence du fichier logo (`CC BY-SA`, `Public domain`, `non-free`…).",
            "logo_commons_url": "Logo libre sur Wikimedia Commons, utilisé en repli.",
            "wikipedia_en_url": "URL de la page Wikipedia anglaise.",
            "wikipedia_local_url": "URL de la page Wikipedia dans la langue du club.",
            "wikipedia_count": "Nombre de versions linguistiques de la page Wikipedia : indicateur de notoriété.",
            "lon": "Longitude (WGS 84).",
            "lat": "Latitude (WGS 84).",
            "transfermarkt_id": "Identifiant du club chez Transfermarkt (lien seulement : aucune donnée Transfermarkt n'est utilisée).",
            "fbref_id": "Identifiant FBref (lien seulement).",
            "worldfootball_id": "Identifiant WorldFootball (lien seulement).",
            "has_squads": "Vrai si le club a au moins un effectif dans `club_season`.",
        },
    ),
    "competition": (
        "Les compétitions couvertes : championnats du périmètre, championnats partiels de pays hors périmètre, et coupes d'Europe (`UEFA-CL`).", "code",
        {
            "code": "Code du championnat : `<PAYS>-<ABRÉVIATION>`, ex. `FRA-L1`.",
            "name_en": "Nom anglais.", "name_fr": "Nom français.",
            "country_code": "Pays du championnat (`country.code`).",
            "level": "Niveau dans la pyramide (1 = première division). 5 : coupe nationale ou supercoupe (aucun club ni effectif par saison, seulement un palmarès).",
            "wikipedia_title": "Titre de la page Wikipedia anglaise du championnat.",
            "logo_url": "Miniature du logo du championnat lue dans l'infobox de sa page Wikipedia (hébergée par Wikimedia). Souvent **non libre** : voir `logo_license`.",
            "logo_license": "Licence du fichier logo (`Public domain`, `Fair use`…).",
            "wikidata_qid": "QID Wikidata du championnat, s'il est renseigné.",
        },
    ),
    "country": (
        "Les pays couverts par `competition`.", "code",
        {
            "code": "Code interne à 3 lettres (`FRA`, `ENG`…).",
            "name_en": "Nom anglais.", "name_fr": "Nom français.",
            "flag": "Code de drapeau flag-icons (`fr`, `gb-eng`).",
        },
    ),
    "season": (
        "Les saisons présentes et leur état.", "label",
        {
            "label": "Saison, `2025/26`.",
            "start_year": "Année de début (2025 pour 2025/26).",
            "status": "`open` = saison en cours (peut changer à chaque release), `backfill` = terminée mais pas figée, `frozen` = figée (immuable).",
            "content_hash": "Empreinte du contenu, renseignée seulement pour une saison figée : `verify-release` refuse toute release qui la modifie.",
        },
    ),
    "competition_club": (
        "Clubs participant à une compétition, par saison : les clubs du championnat (d'après `club_season`) **et** ceux "
        "qui y participent en plus de leur championnat (Ligue des champions, table `competition_entry`).", "(season, competition, club)",
        {
            "season": "Saison, `2025/26`.",
            "competition": "Code de la compétition (`UEFA-CL`, `ENG-PL`…), clé de `competition.code`.",
            "club": "Titre de la page Wikipedia du club, clé de `club.wikipedia_title`.",
        },
    ),
    "known_gap": (
        "Effectifs introuvables dont l'absence a été **validée explicitement** (la source n'existe pas).", "(season, club)",
        {
            "season": "Saison, `2012/13`.",
            "club": "Titre de la page Wikipedia du club.",
            "reason": "Motif du trou (ex. « page absente »).",
        },
    ),
    "career": (
        "Carrière senior d'un joueur, lue dans l'infobox de sa page Wikipedia **anglaise**, complétée par les infobox de ses pages française, allemande, italienne, portugaise, espagnole, néerlandaise et turque (`careers-i18n`) : **une ligne = un passage dans un club**. L'anglaise est la base ; une autre langue ne remplace les matchs et les buts d'une ligne que par des chiffres plus élevés et plausibles (une page compte toutes les compétitions, une autre le championnat seul) et comble ceux qui manquent, sans jamais ajouter de ligne à une carrière existante. Un joueur sans carrière anglaise reçoit celle de la meilleure page étrangère.",
        "(player_qid ou player, seq)",
        {
            "player_qid": "QID Wikidata du joueur (clé de jointure avec `squad.player_qid`).",
            "player": "Nom du joueur (repli de clé : `'name:' || player` quand `player_qid` est vide).",
            "seq": "Rang du passage dans l'infobox (1, 2, 3…).",
            "start_year": "Année de début du passage.",
            "end_year": "Année de fin ; **vide = en cours ou inconnue**.",
            "years_raw": "Années telles que publiées (`2015–2021`).",
            "club_name": "Nom du club tel que publié dans l'infobox.",
            "club_link": "Titre de la page Wikipedia du club cité (peut être une redirection).",
            "club_qid": "QID Wikidata du club, résolu à partir de `club_link` (= `club.wikidata_qid`) ; vide si introuvable.",
            "loan": "Vrai si le passage est un prêt (flèche `→` ou `(loan)` dans l'infobox).",
            "apps": "Matchs, **tels que publiés par Wikipedia, non vérifiés**.",
            "goals": "Buts, **tels que publiés par Wikipedia, non vérifiés**.",
            "source_lang": "Langue de la page dont viennent les chiffres de la ligne (`en`, ou `fr`, `de`, `it`, `pt` quand cette page donnait des chiffres plus complets ou la seule carrière).",
            "source_title": "Titre de cette page.",
            "source_revid": "Révision Wikipedia lue.",
        },
    ),
    "national": (
        "Sélections en équipe nationale (jeunes comprises), lues dans l'infobox : **une ligne = une équipe**. Complétées comme `career` (`careers-i18n`) : le plus grand nombre plausible de sélections et de buts est gardé ; un joueur sans sélection anglaise reçoit les lignes de la meilleure page étrangère.",
        "(player_qid ou player, seq)",
        {
            "player_qid": "QID Wikidata du joueur.",
            "player": "Nom du joueur.",
            "seq": "Rang dans l'infobox.",
            "years_raw": "Années telles que publiées.",
            "team_name": "Équipe : `France`, `France U21`…",
            "team_link": "Titre de la page Wikipedia de l'équipe.",
            "caps": "Sélections, **telles que publiées, non vérifiées**.",
            "goals": "Buts en sélection, **tels que publiés, non vérifiés**.",
        },
    ),
    "stat_club": (
        "Statistiques de carrière **par club, saison et compétition**, lues sur la page Wikipedia anglaise complétée saison par saison par les pages italienne, espagnole et française (voir `stat_source`) "
        "du joueur (joueurs de clubs de Ligue des champions des 7 grands pays, depuis 2010), puis consolidées avec les pages « saison du club » (`club_page_stat`) : une valeur manquante est comblée, "
        "un bloc en retard avance, une saison absente est ajoutée, rien n'est abaissé. **Une ligne = un club, une saison, un groupe de compétition.** "
        "Valeurs **publiées telles quelles, non vérifiées** ; une cellule vide ou « — » est vide, pas zéro.",
        "(player_qid ou player, seq)",
        {
            "player_qid": "QID Wikidata du joueur.",
            "player": "Nom du joueur (repli de clé : `'name:' || player`).",
            "seq": "Rang dans le tableau.",
            "club": "Club, tel qu'écrit.",
            "club_link": "Titre de la page Wikipedia du club.",
            "club_qid": "QID Wikidata du club, quand il est connu.",
            "season": "Saison `2008–09`, ou l'année seule (`2022`) pour un championnat sur l'année civile.",
            "division": "Division, telle qu'écrite.",
            "competition_group": "Groupe de compétition : `League`, `National cup`, `League cup`, `Continental` (ou `Europe`), `Other`.",
            "apps": "Matchs joués.",
            "goals": "Buts.",
            "assists": "Passes décisives, quand la page les donne.",
        },
    ),
    "club_page_stat": (
        "Matchs, buts et passes par joueur lus sur les pages Wikipedia « saison du club » (en, it, fr, es, de) des cinq grands championnats, depuis 2010. "
        "Seconde source de `stat_club`, qui les consolide ; publiée ici telle que lue.",
        "(player_qid ou player, club, season, competition_group)",
        {
            "player_qid": "QID Wikidata du joueur.",
            "player": "Nom du joueur (repli de clé : `'name:' || player`).",
            "club": "Titre de la page Wikipedia anglaise du club (même clé que la table `club`).",
            "season": "Saison `2025/26`.",
            "competition_group": "`League`, `National cup`, `League cup`, `Continental` ou `Other`.",
            "apps": "Matchs joués.",
            "goals": "Buts ; vide pour un gardien (la page donne les buts encaissés) ou quand la page ne le dit pas.",
            "assists": "Passes décisives, quand la page les donne.",
            "source_lang": "Langue de la page lue.",
            "source_title": "Titre de la page lue.",
        },
    ),
    "stat_national": (
        "Statistiques en sélection **par équipe nationale et année**, lues dans la section « Career statistics » (même périmètre que `stat_club`). "
        "Valeurs **publiées telles quelles, non vérifiées**.",
        "(player_qid ou player, seq)",
        {
            "player_qid": "QID Wikidata du joueur.",
            "player": "Nom du joueur.",
            "seq": "Rang dans le tableau.",
            "team": "Équipe : `France`, `Portugal U21`…",
            "team_link": "Titre de la page Wikipedia de l'équipe.",
            "year": "Année (`2014`) ou période (`2014–15`).",
            "competition_group": "`Competitive`, `Friendly`, ou `Total` quand la page ne distingue pas.",
            "apps": "Sélections.",
            "goals": "Buts en sélection.",
        },
    ),
    "stat_source": (
        "Provenance des statistiques : les pages lues pour chaque joueur (une ligne par page qui contribue ; un joueur sans tableau garde une ligne).", "(player_qid ou player, source_lang)",
        {
            "player_qid": "QID Wikidata du joueur.",
            "player": "Nom du joueur.",
            "source_title": "Titre de la page Wikipedia lue.",
            "source_revid": "Révision lue.",
            "source_lang": "Langue de cette page (`en`, `it`, `es`, `fr`) : une ligne par page qui contribue aux statistiques du joueur.",
            "club_rows": "Lignes lues dans `stat_club`.",
            "national_rows": "Lignes lues dans `stat_national`.",
        },
    ),
    "winner": (
        "Palmarès : le vainqueur de chaque saison d'une compétition, d'après Wikidata (une ligne par vainqueur ; un co-vainqueur donne deux lignes).", "(competition, season_start, winner_qid)",
        {
            "competition": "Code de la compétition (`FRA-L1`, `UEFA-CL`…).",
            "season_start": "Année de début de la saison (`2003` pour 2003/04 ; l'année civile pour un championnat qui se joue sur l'année).",
            "winner_name": "Libellé anglais Wikidata du vainqueur.",
            "winner_qid": "QID Wikidata du vainqueur.",
            "club": "Titre de la page Wikipedia du club dans `club`, quand le vainqueur y figure ; vide sinon.",
            "season_qid": "QID Wikidata de la saison (la source de la ligne).",
        },
    ),
    "award": (
        "Distinctions individuelles : le classement de chaque édition du Ballon d'Or (depuis 1956), les lauréats (et classements quand la page les donne) des autres prix, et les « onze de l'année » (une ligne par joueur), d'après les pages Wikipedia.", "(award, year, rank, player_name)",
        {
            "award": "Distinction (`BALLON_DOR`, `FIFA_WORLD_PLAYER`, `FIFA_BEST`, `UEFA_BEST_PLAYER`, `GOLDEN_SHOE`, `AFRICAN_FOOTBALLER_FF`, `AFRICAN_FOOTBALLER_CAF`, `SOUTH_AMERICAN_EL_MUNDO`, `SOUTH_AMERICAN_EL_PAIS`, `GOLDEN_BOY`, `KOPA`, `YASHIN`, `GERD_MULLER`, `PFA_PLAYERS`, `FWA`, `UCL_PLAYER`, `UCL_YOUNG_PLAYER`, `UCL_GOALKEEPER`, `UCL_DEFENDER`, `UCL_MIDFIELDER`, `UCL_FORWARD`, `UEFA_TEAM_OF_THE_YEAR`, `FIFPRO_WORLD_XI`). Les prix « à saison » sont datés de l'année où la saison se termine.",
            "year": "Année de l'édition (de la cérémonie, ou de la fin de la saison).",
            "rank": "Rang (1 = lauréat ; plusieurs lauréats en cas d'ex æquo). Certaines éditions ne donnent que le podium. Pour un « onze », ordre de la liste : gardien, défenseurs, milieux, attaquants.",
            "player": "Nom du joueur dans la table `squad` (clé de repli `name:<nom>` quand `player_qid` est vide) ; vide si le joueur n'est pas reconnu.",
            "player_name": "Nom du joueur.",
            "player_qid": "QID Wikidata du joueur (clé de jointure avec `squad.player_qid`) ; vide si sa page n'a pas d'élément.",
            "club_name": "Club au moment de l'édition, tel qu'écrit sur la page.",
            "club": "Titre de la page Wikipedia du club dans `club`, quand il y figure ; vide sinon.",
            "points": "Points reçus ; vide quand la page ne les donne pas.",
        },
    ),
    "national_title": (
        "Titres en équipe nationale : pour chaque édition d'une compétition de sélections (Coupe du monde, Euro, Copa América, Coupe d'Afrique des nations, Coupe d'Asie, Gold Cup, Coupe des confédérations), la liste des joueurs de l'équipe victorieuse, d'après la page Wikipedia des effectifs de l'édition. Un joueur de la liste a pu ne pas jouer.", "(competition, year, player_name)",
        {
            "competition": "`WORLD_CUP`, `EURO`, `COPA_AMERICA`, `AFCON`, `ASIAN_CUP`, `GOLD_CUP` ou `CONFEDERATIONS_CUP`.",
            "year": "Année de l'édition.",
            "team": "Sélection victorieuse (nom anglais).",
            "player_name": "Nom du joueur.",
            "player_qid": "QID Wikidata du joueur (clé de jointure avec `squad.player_qid`) ; vide si sa page n'a pas d'élément.",
            "shirt_number": "Numéro de maillot dans la liste ; vide si non donné.",
            "position": "Poste écrit dans la liste (`GK`, `DF`, `MF`, `FW`).",
        },
    ),
    "coach": (
        "Entraîneurs : un mandat par ligne (entraîneur d'un club entre deux dates), d'après la propriété Wikidata « entraîneur ». Les mandats sans date de début ne sont pas publiés ; les entraîneurs intérimaires y figurent comme les autres.", "(club, coach_qid, start_date)",
        {
            "club": "Titre de la page Wikipedia du club dans `club`.",
            "coach_qid": "QID Wikidata de l'entraîneur (clé de jointure avec `squad.player_qid` quand il a aussi été joueur de notre base).",
            "coach_name": "Nom de l'entraîneur (libellé Wikidata).",
            "start_date": "Début du mandat.",
            "end_date": "Fin du mandat ; vide si le mandat est en cours ou si la fin n'est pas renseignée.",
            "flag": "Code du drapeau du pays de l'entraîneur (`fr`, `gb-eng`…), d'après Wikidata : pays pour le sport (P1532) à défaut citoyenneté (P27) ; vide si inconnu. Même valeur sur tous ses mandats.",
        },
    ),
    "coach_profile": (
        "Fiche d'un entraîneur (Wikidata) : naissance et pages Wikipedia, une ligne par entraîneur de `coach`. Publiée seulement quand `coaches` les a lues.", "(coach_qid)",
        {
            "coach_qid": "QID Wikidata de l'entraîneur (clé de jointure avec `coach.coach_qid`).",
            "birth_date": "Date de naissance, seulement quand Wikidata donne le jour.",
            "birth_year": "Année de naissance, quand Wikidata ne donne que l'année.",
            "birth_place": "Lieu de naissance (libellé anglais Wikidata).",
            "wikipedia_en": "Titre de la page Wikipedia anglaise.",
            "wikipedia_fr": "Titre de la page Wikipedia française.",
            "photo_url": "Miniature (300 px) de la photo d'infobox, licence libre seulement.",
            "photo_page": "Page du fichier (source de la photo).",
            "photo_license": "Licence du fichier.",
            "photo_author": "Auteur du fichier.",
        },
    ),
    "coach_career": (
        "Carrière d'entraîneur d'après l'infobox de sa page Wikipedia anglaise (« Teams managed ») : clubs et sélections, postes d'adjoint compris, une ligne par équipe dans l'ordre de l'infobox. Complète `coach` (mandats Wikidata des clubs à effectifs).", "(coach_qid, seq)",
        {
            "coach_qid": "QID Wikidata de l'entraîneur.",
            "seq": "Rang de la ligne dans l'infobox.",
            "start_year": "Première année.",
            "end_year": "Dernière année ; vide si en cours ou inconnue.",
            "years_raw": "Années telles qu'écrites dans l'infobox.",
            "team_name": "Équipe entraînée (clubs, sélections).",
            "team_link": "Titre de la page Wikipedia de l'équipe quand l'infobox la lie.",
            "assistant": "Vrai pour un poste d'adjoint (« (assistant) » dans l'infobox) : pas entraîneur principal.",
        },
    ),
    "match": (
        "Matchs : résultats, calendriers et détails (stade, affluence, arbitre) des championnats, de la Ligue des champions, des Coupes du monde, des Euros, de la Coupe du monde des clubs, de la Libertadores, du dépôt `world` et des sélections nationales depuis 1872. "
        "**Source : les données ouvertes du projet OpenFootball (github.com/openfootball, CC0)**, pas Wikipedia ; la couverture dépend de la compétition (depuis 2000 pour l'Angleterre, surtout les saisons récentes ailleurs). "
        "Un match sans score n'est pas encore joué.", "(match_id)",
        {
            "match_id": "Identifiant du match (clé de jointure avec `match_goal`).",
            "competition": "Code de notre compétition (`ENG-PL`…) ou `OF:<clé>` quand la compétition n'existe pas chez nous (`OF:worldcup`, `OF:euro`, `OF:en.3`…).",
            "season": "Saison (`2025/26`) ou année du tournoi (`2022`).",
            "round": "Journée ou tour tel qu'écrit par la source (`Matchday 1`, `Round of 16`).",
            "group_name": "Groupe (tournois).",
            "match_date": "Date du match.",
            "kickoff": "Heure du coup d'envoi, locale, telle qu'écrite par la source.",
            "home_name": "Équipe qui reçoit, telle qu'écrite par la source.",
            "away_name": "Équipe qui se déplace, telle qu'écrite par la source.",
            "home_club": "Titre de la page Wikipedia du club qui reçoit dans `club` ; vide si aucun club de la compétition ne porte ce nom (et pour les sélections).",
            "away_club": "Titre de la page Wikipedia du club qui se déplace dans `club` ; vide si aucun club ne correspond (et pour les sélections).",
            "ft_home": "Buts de l'équipe qui reçoit à la fin du temps réglementaire.",
            "ft_away": "Buts de l'équipe qui se déplace à la fin du temps réglementaire.",
            "ht_home": "Buts de l'équipe qui reçoit à la mi-temps.",
            "ht_away": "Buts de l'équipe qui se déplace à la mi-temps.",
            "et_home": "Buts de l'équipe qui reçoit après prolongation (cumul).",
            "et_away": "Buts de l'équipe qui se déplace après prolongation (cumul).",
            "pen_home": "Tirs au but marqués par l'équipe qui reçoit.",
            "pen_away": "Tirs au but marqués par l'équipe qui se déplace.",
            "ground": "Stade, tel qu'écrit par la source.",
            "attendance": "Affluence.",
            "referee": "Arbitre central.",
            "source_ref": "Fichier du dépôt OpenFootball d'où vient la ligne (ou page Wikipedia pour un match créé depuis sa matrice).",
            "result_source": "Provenance du score : vide = la source de matchs OpenFootball ; `wikipedia` = la matrice de résultats de la page Wikipedia de la saison (saison en cours, quand OpenFootball a du retard). En cas de désaccord, le score d'OpenFootball est gardé.",
        },
    ),
    "match_goal": (
        "Buteurs d'un match, quand la source les donne (Coupes du monde, Euros).", "(match_id, seq)",
        {
            "match_id": "Match (`match.match_id`).",
            "seq": "Rang du but dans la liste de la source.",
            "side": "`home` ou `away` : l'équipe à qui le but est compté (pour un but contre son camp, celle qui en profite).",
            "player_name": "Nom du buteur, tel qu'écrit par la source.",
            "player_qid": "QID Wikidata du joueur de notre base à qui ce nom a été rattaché (effectif du club cette saison-là, sans ambiguïté) ; vide sinon : le nom seul ne désigne personne.",
            "minute": "Minute (`37`, `90+4`).",
            "kind": "`goal`, `penalty` ou `own_goal`.",
        },
    ),
    "match_competition": (
        "Nom des compétitions `OF:*` de `match` (celles que nous n'avons pas comme championnat), lu dans l'en-tête du fichier source ; en anglais.", "(code)",
        {
            "code": "Code `OF:<clé>` tel que dans `match.competition`.",
            "name": "Nom de la compétition, sans l'année (`FIFA World Cup`, `English League One`).",
            "wikipedia_title": "Titre de la page Wikipedia anglaise de la compétition ; les qualifications reprennent la page du tournoi qu'elles préparent. Vide pour les matchs amicaux.",
            "logo_url": "Miniature du logo (champ `image` de l'infobox, hébergée par Wikimedia) ; souvent non libre : voir `logo_license`.",
            "logo_license": "Licence du fichier du logo, telle que Wikimedia la déclare.",
        },
    ),
    "match_lineup": (
        "Compositions d'un match, quand la source les donne (6 championnats : Premier League, Bundesliga, Liga, Serie A, Ligue 1, Bundesliga autrichienne, depuis 2025/26).", "(match_id, side, seq)",
        {
            "match_id": "Match (`match.match_id`).",
            "side": "`home` ou `away`.",
            "seq": "Ordre d'écriture de la source : le gardien d'abord, puis les lignes, puis les remplaçants.",
            "player_name": "Nom tel qu'écrit par la source (la casse varie : `MOHAMED SALAH`, `Hugo EKITIKE`) ; pas de clé de joueur.",
            "player_qid": "QID Wikidata du joueur de notre base à qui ce nom a été rattaché (effectif du club cette saison-là, sans ambiguïté) ; vide sinon : le nom seul ne désigne personne.",
            "role": "`start` (titulaire) ou `sub` (entré en cours de match).",
            "minute": "Minute d'entrée d'un remplaçant ; pour un titulaire remplacé, minute de sa sortie ; vide sinon.",
            "captain": "Capitaine.",
        },
    ),
    "match_card": (
        "Cartons d'un match, quand la source donne le détail.", "(match_id, seq)",
        {
            "match_id": "Match (`match.match_id`).",
            "seq": "Rang dans la liste de la source.",
            "side": "`home` ou `away` : l'équipe du joueur sanctionné.",
            "player_name": "Joueur, tel qu'écrit par la source.",
            "player_qid": "QID Wikidata du joueur de notre base à qui ce nom a été rattaché (effectif du club cette saison-là, sans ambiguïté) ; vide sinon : le nom seul ne désigne personne.",
            "minute": "Minute.",
            "kind": "`yellow` ou `red`.",
        },
    ),
    "player_openfootball": (
        "Taille et lieu de naissance venus du dépôt `players` d'OpenFootball (domaine public), **seulement là où le profil Wikipedia (`player_profile`) n'en a pas** : une valeur Wikipedia n'est jamais écrasée. "
        "Un joueur n'est relié que par son nom ET sa date de naissance exacte, jamais par le nom seul.", "(player_qid)",
        {
            "player_qid": "QID Wikidata du joueur (clé de jointure avec `player_profile.player_qid`).",
            "height_cm": "Taille en centimètres ; vide si Wikipedia en a déjà une.",
            "birth_place": "Lieu de naissance (ville) ; vide si Wikipedia en a déjà un.",
        },
    ),
    "tournament_squad": (
        "Effectifs des Coupes du monde et des Euros, un joueur par ligne, d'après la page Wikipedia « squads » de chaque édition.", "(competition, season, team, player_name)",
        {
            "competition": "`OF:worldcup` ou `OF:euro`.",
            "season": "Année de l'édition.",
            "team": "Sélection (nom anglais).",
            "shirt_number": "Numéro.",
            "position": "GK, DF, MF ou FW.",
            "player_name": "Nom du joueur.",
            "player_qid": "QID Wikidata quand le joueur a une page anglaise.",
            "birth_date": "Date de naissance.",
            "caps": "Sélections avant le tournoi.",
            "goals": "Buts en sélection avant le tournoi.",
            "club_name": "Club à l'époque.",
            "captain": "Vrai pour le capitaine.",
        },
    ),
    "tournament_edition": (
        "Éditions de la Coupe du monde et de l'Euro avec leur logo.", "(competition, season)",
        {
            "competition": "`OF:worldcup` ou `OF:euro`.",
            "season": "Année de l'édition.",
            "wikipedia_title": "Page Wikipedia anglaise de l'édition.",
            "logo_url": "Miniature du logo lue dans l'infobox (hébergée par Wikimedia) ; souvent **non libre** : voir `logo_license`.",
            "logo_license": "Licence du fichier.",
        },
    ),
    "selection_match": (
        "Matchs de l'équipe de France depuis 2000, d'après la Wikipedia française.", '(team, match_date)',
        {
            'team': 'Sélection suivie (`FRA`).',
            'match_date': 'Date du match.',
            'competition': 'Intitulé donné par la page.',
            'opponent': 'Adversaire (nom français).',
            'opponent_flag': "Code de drapeau de l'adversaire.",
            'at_home': 'Vrai si la sélection est écrite en premier.',
            'goals_for': 'Buts marqués.',
            'goals_against': 'Buts encaissés.',
            'pens_for': 'Tirs au but marqués.',
            'pens_against': 'Tirs au but encaissés.',
            'stadium': 'Stade.',
            'referee': 'Arbitre.',
            'players_source': '`sheet` (feuille de match), `table` (temps de jeu) ; vide : joueurs inconnus.',
            'source_title': 'Page Wikipedia française lue.',
        },
    ),
    "selection_goal": (
        'Buteurs de ces matchs ; ceux de la France ne sont écrits que si leur nombre redonne le score.', '(team, match_date, seq)',
        {
            'team': 'Sélection suivie.',
            'match_date': 'Date du match.',
            'seq': 'Ordre de lecture.',
            'side': '`for` ou `against`.',
            'player_name': 'Buteur.',
            'player_qid': 'QID Wikidata (buteurs de la sélection).',
            'minute': 'Minute.',
            'kind': '`goal`, `penalty` ou `own_goal`.',
        },
    ),
    "selection_appearance": (
        "Joueurs de l'équipe de France entrés en jeu ; un match sans liste sûre n'est pas détaillé.", '(team, match_date, player_title)',
        {
            'team': 'Sélection suivie.',
            'match_date': 'Date du match.',
            'player_name': 'Joueur.',
            'player_qid': 'QID Wikidata.',
            'player_title': 'Titre de sa page Wikipedia française.',
            'started': 'Vrai pour un titulaire ; vide : inconnu.',
            'minute': "Feuille de match : minute d'entrée ; tableau : minutes jouées.",
            'captain': 'Vrai pour le capitaine.',
        },
    ),
    "selection_callup": (
        'Liste de chaque rassemblement : version du modèle « Effectif actuel » au jour du premier match.', '(team, list_date, player_title)',
        {
            'team': 'Sélection suivie.',
            'list_date': 'Date du premier match du rassemblement.',
            'player_name': 'Joueur.',
            'player_qid': 'QID Wikidata.',
            'player_title': 'Titre de sa page Wikipedia française.',
            'shirt_number': 'Numéro.',
            'position': 'GK, DF, MF ou FW.',
            'caps': 'Sélections à cette date.',
            'goals': 'Buts en sélection à cette date.',
            'club_name': 'Club à cette date.',
        },
    ),
    "selection_coach": (
        "Sélectionneurs de l'équipe de France, mandat par mandat, d'après Wikidata (propriété « entraîneur »).", "(team, coach_qid, start_date)",
        {
            'team': 'Sélection suivie (`FRA`).',
            'coach_qid': 'QID Wikidata du sélectionneur.',
            'coach_name': 'Nom.',
            'start_date': 'Début du mandat.',
            'end_date': 'Fin du mandat ; vide : toujours en poste.',
        },
    ),
    "national_team": (
        "Sélections nationales masculines A : l'infobox et l'écusson de leur page Wikipedia anglaise. Les textes (surnom, records, matchs marquants) sont repris en anglais.", "(title)",
        {
            "title": "Titre de la page Wikipedia anglaise de la sélection (clé des quatre tables `national_team_*`).",
            "name": "Nom anglais du pays.",
            "fifa_code": "Code FIFA.",
            "logo_url": "Écusson (image Wikipedia) ; une valeur déjà présente n'est jamais remplacée.",
            "nickname": "Surnom.",
            "association": "Fédération.",
            "confederation": "Confédération continentale.",
            "coach": "Sélectionneur.",
            "captain": "Capitaine.",
            "most_caps": "Joueur le plus capé (nombre de sélections).",
            "top_scorer": "Meilleur buteur (nombre de buts).",
            "home_stadium": "Stade habituel.",
            "rank": "Classement FIFA actuel.",
            "rank_date": "Date du classement actuel, telle qu'écrite sur la page.",
            "rank_high": "Meilleur classement FIFA.",
            "rank_high_date": "Date du meilleur classement.",
            "rank_low": "Plus mauvais classement FIFA.",
            "rank_low_date": "Date du plus mauvais classement.",
            "first_game": "Premier match (une ligne par match).",
            "biggest_win": "Plus large victoire (une ligne par match).",
            "biggest_loss": "Plus large défaite (une ligne par match).",
            "squad_date": "Date à laquelle les sélections de `national_team_squad` sont arrêtées.",
            "revid": "Révision de la page lue.",
        },
    ),
    "national_team_record": (
        "Participations aux phases finales, d'après l'infobox.", "(title, seq)",
        {
            "title": "Sélection (`national_team.title`).",
            "seq": "Ordre d'affichage sur la page.",
            "competition": "Compétition.",
            "appearances": "Nombre de participations, avec le texte de la page.",
            "best": "Meilleur résultat.",
        },
    ),
    "national_team_honour": (
        "Palmarès, d'après la section « Honours » de la page (compétitions amicales exclues).", "(title, seq)",
        {
            "title": "Sélection (`national_team.title`).",
            "seq": "Ordre sur la page.",
            "competition": "Compétition.",
            "place": "1, 2 ou 3.",
            "years": "Années, telles qu'écrites sur la page.",
        },
    ),
    "national_team_squad": (
        "Dernier effectif connu de chaque sélection (section « Current squad » ou « Latest squad »).", "(title, seq)",
        {
            "title": "Sélection (`national_team.title`).",
            "seq": "Ordre sur la page.",
            "shirt_number": "Numéro.",
            "position": "GK, DF, MF ou FW.",
            "player_name": "Nom du joueur.",
            "player_qid": "QID Wikidata du joueur, quand il est connu de la base.",
            "birth_date": "Date de naissance.",
            "caps": "Sélections à la date `national_team.squad_date`.",
            "goals": "Buts en sélection à cette date.",
            "club_name": "Club.",
            "club": "Titre de la page Wikipedia anglaise du club.",
            "captain": "Capitaine désigné dans la liste.",
        },
    ),
    "national_team_alias": (
        "Titres sous lesquels les carrières des joueurs désignent une sélection (redirections comprises), vers sa page actuelle.", "(alias)",
        {
            "alias": "Titre écrit dans la carrière (`national.team_link`, `stat_national.team_link`).",
            "title": "Sélection (`national_team.title`).",
        },
    ),
    "competition_brand": (
        "Nom de parrainage et logo d'un championnat selon la saison (liste relevée à la main sur Wikipedia). Une saison hors de toute période garde le nom et le logo de `competition`.", "(code, from_year)",
        {
            "code": "Code de la compétition (`competition.code`).",
            "from_year": "Année de début de la première saison de la période.",
            "to_year": "Année de début de la dernière saison ; vide pour la période en cours.",
            "name": "Nom utilisé pendant la période ; vide : le nom habituel.",
            "logo_url": "Logo de la période ; vide : aucun logo connu (le site affiche alors le suivant connu).",
            "logo_license": "Licence du fichier.",
            "source_lang": "Langue du wiki qui héberge le fichier.",
            "source_file": "Nom du fichier sur ce wiki.",
        },
    ),
    "points_adjustment": (
        "Retraits de points d'un championnat (sanctions), lus sur la page Wikipedia de la saison : ils ne se déduisent pas des scores, un classement calculé d'après les matchs doit les ajouter.",
        "(competition, season, club)",
        {
            "competition": "Code de la compétition (`ENG-PL`, `ITA-SA`…).",
            "season": "Saison, par exemple `2023/24`.",
            "club": "Titre de la page Wikipedia anglaise du club (même clé que la table `club`).",
            "points": "Points retirés (nombre négatif).",
            "source_lang": "Langue de la page Wikipedia lue (`en`, ou la langue locale quand elle seule donne la sanction).",
            "source_title": "Titre de la page lue.",
        },
    ),
    "transfer": (
        "Transferts et prêts lus dans les listes de transferts de Wikipédia (une page par fenêtre et par pays : « List of English football transfers summer 2025 »). "
        "Le prix n'existe que quand la page le donne (surtout Angleterre, Espagne, Italie) ; les listes française et allemande n'en ont presque jamais. "
        "Un même mouvement lu dans deux listes (sortie d'un club, entrée dans l'autre) est fusionné.", "(season, transfer_window, country, source_title, player_name, from_club, to_club)",
        {
            "season": "Saison de la date du mouvement (1er juillet), ou de la fenêtre de la page quand la ligne n'a pas de date. Exemple `2025/26`.",
            "transfer_window": "`summer` ou `winter`, d'après le titre de la page.",
            "country": "Pays de la liste : `ENG`, `FRA`, `ESP`, `DEU`, `ITA`.",
            "kind": "`transfer` ou `loan` (prêt).",
            "moved_on": "Date du mouvement (`AAAA-MM-JJ`). Vide pour les listes par club (France, Allemagne, une partie de l'Espagne) qui ne donnent pas de date.",
            "end_on": "Fin du prêt, quand la page la donne.",
            "player_qid": "QID Wikidata du joueur, quand il est dans la base. Vide sinon.",
            "player_name": "Nom du joueur, tel qu'écrit dans la liste.",
            "player_link": "Titre de la page Wikipedia anglaise du joueur.",
            "nationality": "Code pays du drapeau de la liste, quand il y en a un.",
            "from_club": "Club de départ, tel qu'écrit (`Unattached` : sans club).",
            "from_link": "Titre de la page Wikipedia anglaise du club de départ (même clé que la table `club`).",
            "from_club_key": "Clé du club de départ dans les tables `club` et `squad` (colonne `club`) ; vide si le club n'est pas reconnu.",
            "to_club": "Club d'arrivée, tel qu'écrit.",
            "to_link": "Titre de la page Wikipedia anglaise du club d'arrivée (même clé que la table `club`).",
            "to_club_key": "Clé du club d'arrivée dans les tables `club` et `squad` (colonne `club`) ; vide si le club n'est pas reconnu.",
            "fee_text": "La cellule « Fee » de la liste, nettoyée (`£12m`, `Free`, `Undisclosed`…).",
            "fee_kind": "`fee` (montant connu), `free`, `undisclosed`, `loan`, `swap`. Vide : la liste ne dit rien du prix.",
            "fee_amount": "Montant publié, dans la monnaie de la page. Jamais pour un prêt ni une copropriété.",
            "fee_currency": "`GBP`, `EUR` ou `USD`.",
            "fee_eur": "Montant en euros, au taux moyen de l'année du transfert : APPROXIMATIF (de quoi comparer des ordres de grandeur, pas un prix exact).",
            "source_title": "Titre de la page Wikipedia d'où vient la ligne.",
        },
    ),
    "top_scorer": (
        "Classement des buteurs de chaque championnat et de chaque saison, lu dans le tableau « Top scorers » de la page Wikipedia de la saison (aucun autre calcul). "
        "Le rang est recalculé sur les buts (classement standard : 1, 2, 2, 4).", "(competition, season, rank, player_name)",
        {
            "competition": "Code de la compétition (`ENG-PL`, `FRA-L1`…).",
            "season": "Saison, par exemple `2017/18`.",
            "rank": "Rang sur les buts ; les ex æquo partagent le même rang.",
            "player_name": "Nom du joueur, tel que Wikipedia l'écrit.",
            "player_qid": "QID Wikidata du joueur quand il est connu de la base, sinon vide.",
            "club_name": "Club tel qu'écrit dans le tableau (celui de la saison).",
            "club": "Titre de la page Wikipedia du club quand il est connu, sinon vide (jointure avec `club.wikipedia_title`).",
            "goals": "Buts marqués en championnat.",
        },
    ),
    "player_external_id": (
        "Identifiants externes d'un joueur lus sur Wikidata (jamais devinés) : Transfermarkt (P2446) et FBref (P5750). Une ligne par joueur qui en a au moins un ; ils servent de liens sortants.", "(player_qid)",
        {
            "player_qid": "QID Wikidata du joueur (clé de jointure avec `player_profile.player_qid`).",
            "transfermarkt_id": "Identifiant Transfermarkt (`https://www.transfermarkt.com/-/profil/spieler/<id>`) ; vide s'il n'y en a pas.",
            "fbref_id": "Identifiant FBref (`https://fbref.com/en/players/<id>/`) ; vide s'il n'y en a pas.",
        },
    ),
    "player_profile": (
        "Profil lu dans l'infobox Wikipedia anglaise : nom complet, lieu de naissance, taille, décès et **photo** (une ligne par joueur "
        "ayant au moins une de ces informations). Valeurs **publiées telles quelles par Wikipedia, non vérifiées**.",
        "(player_qid ou player)",
        {
            "player_qid": "QID Wikidata du joueur (clé de jointure avec `squad.player_qid`).",
            "player": "Nom du joueur (repli de clé : `'name:' || player` quand `player_qid` est vide).",
            "full_name": "Nom complet (`full_name` de l'infobox).",
            "birth_place": "Lieu de naissance, en texte (ville, région, pays).",
            "height_cm": "Taille en cm (entre 140 et 220, sinon vide).",
            "death_date": "Date de décès `YYYY-MM-DD` (ou l'année seule) ; vide pour un joueur en vie.",
            "photo_caption": "Légende de la photo dans l'infobox.",
            "photo_url": "Miniature (300 px) de la photo d'infobox, pour un joueur en vie ; retirée si la licence du fichier est non libre (`enrich --what photos`).",
            "photo_page": "Page du fichier sur Wikipedia / Wikimedia Commons (attribution et licence complète).",
            "photo_license": "Licence de la photo (`CC BY-SA 4.0`…) ; vide tant qu'elle n'a pas été vérifiée.",
            "photo_author": "Auteur de la photo, tel que déclaré sur la page du fichier ; vide tant qu'il n'a pas été vérifié.",
        },
    ),
    "birth": (
        "Dates de naissance (Wikidata P569) des joueurs identifiés.", "player_qid",
        {
            "player_qid": "QID Wikidata du joueur.",
            "birth_date": "Date au format `YYYY-MM-DD` (texte).",
            "precision": "Précision Wikidata : 9 = année seule, 10 = mois, 11 = jour. **Un âge n'est calculé que si la précision est 11.**",
        },
    ),
    "entity_wiki": (
        "Page Wikipedia d'un club ou d'un joueur dans chaque langue (en, fr, it, de, es pour les clubs ; en, fr pour les joueurs).",
        "(qid, lang)",
        {
            "qid": "QID Wikidata du club ou du joueur.",
            "lang": "Code de langue Wikipedia.",
            "title": "Titre de la page dans cette langue.",
        },
    ),
}

ORDER = ["squad", "club_season", "squad_source", "club", "competition", "competition_brand", "country", "season", "competition_club","known_gap", "career", "national", "stat_club", "club_page_stat", "stat_national", "stat_source", "winner", "award", "national_title", "coach", "coach_profile", "coach_career", "match", "match_competition", "match_goal", "match_lineup", "match_card", "player_openfootball", "player_external_id", "top_scorer", "points_adjustment", "transfer", "tournament_squad", "tournament_edition", "selection_match", "selection_goal", "selection_appearance", "selection_callup", "selection_coach", "national_team", "national_team_record", "national_team_honour", "national_team_squad", "national_team_alias", "player_profile", "birth", "entity_wiki"]

INTRO = """# OpenFootballBase — dictionnaire de données

Effectifs de clubs de football par saison, construits **uniquement** à partir de Wikipedia (CC BY-SA 4.0) et Wikidata (CC0).
Ce fichier décrit les fichiers Parquet de cette release ; il est généré à l'export, à partir des fichiers eux-mêmes.
[English version: `SCHEMA.md`](SCHEMA.md).

## Organisation de la release

- `manifest.json` — **point d'entrée** : date, version du schéma, et pour chaque fichier son chemin, son nombre de lignes et son empreinte SHA-256.
- Un fichier **par saison** pour `squad` et `club_season` ; un fichier par table pour les autres.
- Les noms de fichiers contiennent les 8 premiers caractères de leur empreinte : `squad/2025-26.8fdfe5a8.parquet`. Un fichier dont le contenu ne change pas garde son nom (cache navigateur, comparaison entre releases).
- Les saisons `frozen` sont immuables ; la saison `open` (en cours) change à chaque release.

```json
{ "format": 1, "schema_version": 9, "generated_at": "…",
  "seasons": { "2025/26": { "status": "…", "content_hash": null,
      "coverage": { "club_seasons": 96, "with_squad": 96, "known_gaps": 0 },
      "files": { "squad": { "path": "squad/…parquet", "rows": 2956, "sha256": "…" },
                 "club_season": { "path": "club_season/…parquet", "rows": 96, "sha256": "…" } } } },
  "tables": { "club": { "path": "club/…parquet", "rows": 42857, "sha256": "…" } } }
```

## Lire les données

```sql
-- DuckDB : tous les effectifs, toutes saisons (les fichiers n'ont pas le même nom : motif *)
SELECT * FROM read_parquet('squad/*.parquet', union_by_name = true) WHERE club = 'Olympique de Marseille';
```

## Schéma relationnel (clés de jointure)

```
country.code ──< competition.country_code
competition.code ──< squad.competition, club_season.competition
club.wikipedia_title ──< squad.club, club_season.club        (club.has_squads = vrai)
club.wikidata_qid ──< career.club_qid
season.label ──< squad.season, club_season.season, known_gap.season
squad.player_qid ──< career.player_qid, national.player_qid, birth.player_qid
(club|player QID) ──< entity_wiki.qid
```

**Identité d'un joueur** : son QID Wikidata (`player_qid`). Quand il est vide (joueur non identifié), la clé de repli est
`'name:' || player` ; deux homonymes non identifiés ne sont alors pas distinguables.

## Ce qu'il faut savoir avant d'utiliser les données

- **Un effectif est l'union de plusieurs pages** : toutes les langues du pays sont lues et fusionnées (`squad_source`, `squad.listed_in`) pour être le plus complet possible ; un joueur peut venir d'une page plus ancienne ou plus récente que la principale.
- **Un effectif est un instantané** : la liste publiée sur la page Wikipedia à sa date de mise à jour, pas la liste de tous les joueurs de la saison. Un joueur arrivé ou parti en cours de saison peut manquer.
- **Mouvements en cours de saison** : `stint = arrived_mid / left_mid` (avec `stint_date`) lus dans les tableaux de transferts des pages **anglaises** ; les club-saisons dont la page anglaise n'a pas de tableau exploitable restent à `unknown`. Un joueur parti en cours de saison est dans l'effectif de son club d'origine (`left_mid`) et dans celui de son nouveau club (`arrived_mid`).
- **Les prêts** : un joueur prêté ailleurs (`loan_out`) n'est pas dans l'effectif de son club d'origine ; il est dans celui du club d'accueil (`stint = 'loan_in'`).
- **Carrière et sélections** (matchs, buts) : publiés tels quels depuis les infobox Wikipedia, **non vérifiés**, et ils peuvent différer d'une langue à l'autre.
- **Trous** : les effectifs introuvables sont listés dans `known_gap` ; les autres club-saisons sans effectif ne sont pas encore examinés (`club_season.players = 0` sans motif).
- **Alphabets** : les noms de stade, de championnat et de ville en alphabet non latin sont remplacés par leur libellé anglais Wikidata (vide s'il n'existe pas).
- **Logos** : images hébergées par Wikimedia, souvent non libres ; à utiliser à titre d'illustration.
- **Âges** : à calculer à partir de `birth` seulement si `precision = 11`.
- Licences : texte Wikipedia CC BY-SA 4.0 (attribution : la page source est donnée par `source_title` / `source_revid`), Wikidata CC0.
"""


def _describe(path: Path) -> list[tuple[str, str]]:
    rows = duckdb.sql(f"DESCRIBE SELECT * FROM read_parquet('{path.as_posix()}')").fetchall()
    return [(r[0], r[1]) for r in rows]


LABELS_FR = {"tables": "Tables", "files": "Fichiers", "rows": "lignes", "key": "Clé", "col": "Colonne", "type": "Type",
             "desc": "Description", "undoc": "**(non documentée)**", "perseason": "fichiers (un par saison), ex."}


WORK_FR = ("Tables de travail (`work`)",
           "Fichiers `work_*/` du manifeste (clé `work`) : ce que la base de travail garde en plus du Parquet lu par le site. Ils servent à reconstruire une base COMPLÈTE "
           "(`openfootball restore-db`) et ne sont pas lus par le site. Ils portent des clés naturelles (titre du club, saison, QID du joueur ou son nom), jamais de numéro interne.",
           {"squad_movement": "mouvements de joueurs : date, fenêtre de transferts, club d'origine ou de destination, prêt ou transfert",
            "loan_out": "joueurs prêtés ailleurs (absents de l'effectif de leur club d'origine, donc de `squad`)",
            "entity_label": "libellés anglais et français des entités Wikidata (villes, stades, championnats, clubs)",
            "player_alias": "rustines de noms de joueurs vers leur page Wikipedia",
            "amendment_log": "journal des corrections apportées à des saisons ou à des clubs-saisons",
            "competition_wikidata": "identifiant Wikidata des compétitions",
            "club_work": "identifiants Wikidata des clubs (pays, ville, stade, championnat) dont les libellés sont dans `entity_label`"})


def build_schema_doc(data_dir: str | Path, manifest: dict, lang: str = "fr") -> str:
    """Markdown du dictionnaire (`lang` : `fr` ou `en`) : types et volumes lus dans les fichiers exportés, descriptions tirées de TABLES."""
    from openfootball.schema_doc_en import INTRO_EN, LABELS_EN, TABLES_EN
    tables, intro, lab = (TABLES_EN, INTRO_EN, LABELS_EN) if lang == "en" else (TABLES, INTRO, LABELS_FR)
    root = Path(data_dir)
    out = [intro, f"\n## {lab['tables']}\n"]
    for name in ORDER:
        role, key, cols = tables[name]
        if name in ("squad", "club_season"):
            files = [s["files"][name] for s in manifest["seasons"].values()]
            example = files[-1]["path"] if files else ""
            rows = sum(f["rows"] for f in files)
            where = f"{len(files)} {lab['perseason']} `{example}`"
        else:
            entry = manifest["tables"].get(name)
            if not entry:
                continue
            example, rows, where = entry["path"], entry["rows"], f"`{entry['path']}`"
        nb = f"{rows:,}".replace(",", "\u202f")                      # séparateur de milliers (espace fine insécable)
        out.append(f"### `{name}`\n\n{role}\n\n- {lab['files']} : {where} — **{nb} {lab['rows']}**")
        out.append(f"- {lab['key']} : {key}\n")
        out.append(f"| {lab['col']} | {lab['type']} | {lab['desc']} |\n|---|---|---|")
        for col, typ in _describe(root / example):
            out.append(f"| `{col}` | {typ} | {cols.get(col, lab['undoc'])} |")
        out.append("")
    if manifest.get("work"):
        from openfootball.schema_doc_en import WORK_EN
        title, text, parts = WORK_EN if lang == "en" else WORK_FR
        out.append(f"\n## {title}\n\n{text}\n")
        out.append(f"| {lab['files']} | {lab['rows']} | {lab['desc']} |\n|---|---|---|")
        for name, entry in manifest["work"].items():
            nb = f"{entry['rows']:,}".replace(",", "\u202f")
            out.append(f"| `{entry['path']}` | {nb} | {parts.get(name, '')} |")
        out.append("")
    return "\n".join(out) + "\n"
