# Feuille de route

[English](../en/roadmap.md)

Ce qui est fait, ce qui est décidé, ce qui reste à l'état d'idée. Les décisions de fond sont dans [spec.md](spec.md) ; ce qui a été publié, dans [changelog.md](changelog.md) ; l'état des données dans [PROGRESS.md](../../PROGRESS.md).
Dernière mise à jour : 2026-12-08. Taille : **S** (quelques heures), **M** (une à deux journées), **L** (plus, ou plusieurs chantiers).

## Fait récemment

- 21 championnats à effectifs (premières et deuxièmes divisions de 5 pays, Belgique, Portugal, Pays-Bas, Turquie, Suisse, Norvège, Russie, MLS, Arabie saoudite, Brésil, Argentine), pour la plupart depuis 2000.
- Sélections, entraîneurs, noms et logos des championnats par saison ; **carte des clubs** sur le site.
- Le site et les données sont maintenant dans deux dépôts.
- **20 pays en « liste seulement »** (championnat et clubs par saison ; effectifs pour 2026/27 seulement) : Mexique, Japon, Australie, Chine, Corée du Sud, Colombie, Équateur, Chili, Égypte, Pérou, Maroc, Afrique du Sud, Qatar, Émirats arabes unis, Paraguay, Uruguay, Bolivie, Algérie, Vietnam, Tunisie.
- Coupes d'Europe : participants et effectifs (Ligue des champions, Ligue Europa, Ligue Conférence) ; **Copa Libertadores, Ligues des champions CAF et AFC : participants** depuis 2010.
- Site : fiche club et effectif en une page, mouvements d'une saison à l'autre, tableau de bord par championnat, section Joueurs, couverture en grille de chaleur, frise de carrière, téléchargement CSV, page Compétitions par confédération.
- **Reconstituer une base DuckDB à partir d'une release** : `openfootball restore-db` ([guide](restoring-a-database.md)), avec contrôle SHA-256.
- Mise à jour de la saison en cours (mercato) : `tools/refresh.sh --fresh` ([guide](update-current-season.md)).
- **Durcissement** : CSP, empreintes d'intégrité du moteur de requêtes, déploiement par tag, actions figées, Dependabot, analyse de secrets ([security.md](security.md)).
- **Documentation bilingue** (français / anglais), releases nommées `Data X.Y.Z`.

## Décidé, dans cet ordre

1. **Palmarès : vainqueurs des compétitions, titres des clubs, palmarès sur la page de chaque compétition.** **Fait** (Data 1.15.0) : « winner » de Wikidata pour 69 compétitions, 3 730 vainqueurs ; les saisons sans vainqueur renseigné sont absentes.
2. **Titres des joueurs, dérivés des effectifs** (approximation à afficher comme telle). **Fait** (Data 1.16.0), avec les classements du Ballon d'Or depuis 2000.
3. **Statistiques par joueur, saison et compétition**, depuis les tableaux « Career statistics » des pages Wikipedia (couverture partielle). **Fait** (commande `stats`, tables `stat_club` et `stat_national`).

Détail : [spec.md](spec.md), « Palmarès et statistiques ».

## Idées

### Données

- **Résultats de matchs, classements par saison et par journée.** *Données et page en place* (commande `matches`, tables `match`, `match_goal`, `match_lineup`, `match_card`, 164 000 matchs : 26 championnats depuis 2010, Ligue des champions, Coupes du monde, Euros, Coupe du monde des clubs, Libertadores, `world`, sélections depuis 1872 ; onglet « Résultats » avec classement calculé ; contrôle d'audit champion calculé contre palmarès) ; vue « Équipes nationales » et page des compétitions `OF:*` dans Compétitions (rubrique « Monde » pour l'intercontinental), Coupe du monde des clubs et Libertadores rattachées à leurs compétitions, alias de clubs (`CLUB_ALIASES`, 463 matchs de nos championnats restent sans club : clubs absents de notre base) et rattachement des buteurs, compositions et cartons aux joueurs de l'effectif du club (nom unique seulement : ≈ 90 % des compositions) sont faits ; *Saison en cours : scores complétés chaque lundi depuis Wikipedia (9 premières divisions, 3 formats de matrice : en « Sports table », es « football results », fr « Foot résultat »).* **reste** : dépôts `players` et `leagues` (non importés : rattachement par nom, risque d'homonymes), compositions des sélections (pas d'effectif de sélection chez nous), rattachement des joueurs sans QID après restauration d'une release. Rappel de la première rédaction : Source envisagée : les dépôts ouverts [openfootball](https://github.com/openfootball) (domaine public, CC0). **Décision à prendre avant tout** : le produit n'a, jusqu'ici, qu'une règle de source (Wikipedia + Wikidata) ; ajouter une troisième source la change et doit être inscrite dans la SPEC (attribution, vérification de la licence de chaque dépôt). Travail : lecteur du format texte, rapprochement des noms de clubs avec les nôtres, calcul des classements (points, différence de buts, règles de départage propres à chaque championnat), page « Classement » avec choix de la journée. Couverture à mesurer (grands championnats surtout). **L.**
- **Effectifs des 20 pays en « liste seulement »** : passer `squads = true` pays par pays et lancer `backfill` (la disponibilité des pages varie beaucoup). **M** par groupe de pays. *Sondage (16/11/2026) : des pages anglaises de saison de club n'existent que pour 2 trous sur 80 tirés entre 2000 et 2010, le rendement attendu est donc faible ; les autres trous sont des clubs de pays hors périmètre.*
- **Site sans DuckDB-WASM** (JSON statiques pré-calculés) : voir [spec.md](spec.md), « Pistes ultérieures ». Utile aussi à l'application iOS, et supprime le téléchargement du moteur (35 Mo). **L.**

### Site

- **Jeu : deviner un joueur d'après son parcours.** La frise de carrière existe déjà : on montre les clubs (logos, années, prêts) sans le nom, et on devine, avec des indices progressifs (poste, nationalité, âge, numéro) et six essais. Un joueur par jour, tiré de façon déterministe de la date (aucun serveur), résultat partageable sans compte. Points d'attention : choisir un ensemble de joueurs assez connus (nombre de langues Wikipedia, ≥ 5 clubs), ne pas laisser fuiter le nom dans la page avant la réponse, saisie avec suggestions limitées aux joueurs de la base. **M.**

- **Mise en ligne publique : référencement Google et statistiques de visite.** Les adresses actuelles sont de la forme `/#/fr/player/…`, et les moteurs de recherche ignorent tout ce qui suit le `#` : seule l'accueil serait indexé. À faire : de vraies adresses (routage sans `#`), des pages pré-générées pour les principaux clubs, compétitions, pays et joueurs populaires, un `sitemap.xml`, et l'inscription dans Google Search Console (gratuit, il donne aussi les requêtes qui amènent les visiteurs). Statistiques : GitHub Pages n'en fournit pas ; un compteur sans cookies (GoatCounter, Plausible, Umami ou Cloudflare Web Analytics) évite un bandeau de consentement, et son script doit être autorisé dans la politique de sécurité injectée au build. Hébergement : GitHub Pages suffit pour lancer (environ 1 Go de site, 100 Go de trafic par mois) ; un nom de domaine à nous garde la liberté de changer plus tard, par exemple vers Cloudflare Pages si le trafic décolle. **M–L.**
- **Démarrage plus rapide** : la première visite télécharge le moteur de requêtes (≈ 5 Mo) et lit les métadonnées d'une quarantaine de fichiers Parquet ; moins de fichiers, plus gros, ou un fichier d'index, réduiraient le nombre de requêtes. **M.**

### Projet

- **Application iOS.** Probablement en SwiftUI, lisant un fichier de données léger publié avec chaque release (par exemple un export SQLite, plus simple à embarquer que du Parquet) : hors ligne, recherche, fiches club et joueur. Dépend de la séparation en deux dépôts et du choix du format de données. **L.**
- **Mise à jour hebdomadaire sur un serveur (script et cron faits, voir [weekly-refresh.md](weekly-refresh.md) ; un minuteur `systemd` reste à faire).** Un minuteur `systemd` sur un serveur Ubuntu qui, une fois par semaine, restaure la base depuis la dernière release de données, relit les pages des joueurs des effectifs en cours (carrières des infobox et tableaux « Career statistics », seulement si la révision de la page a changé), réconcilie, exporte et prépare une nouvelle release (en brouillon d'abord, automatique ensuite). À traiter : options de rafraîchissement ciblé pour `careers` et `stats`, un verrou contre les exécutions simultanées, une sauvegarde avant chaque passage, un contrôle de cohérence avant publication (`--previous`), un jeton GitHub aux droits minimaux gardé hors du dépôt. **M.**
- **Cette feuille de route** : ce fichier en est le premier jet ; à tenir à jour à chaque jalon.
