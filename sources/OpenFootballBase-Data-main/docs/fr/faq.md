# FAQ : méthode, limites, licences

[English](../en/faq.md)

## D'où viennent les données ?
De trois sources ouvertes : Wikipedia en plusieurs langues (pages de saison des clubs et des championnats, pages des clubs, des joueurs et des sélections), Wikidata (identifiants, dates de naissance, libellés, fiches de clubs, palmarès, entraîneurs) et le projet [OpenFootball](https://github.com/openfootball) (résultats, buteurs et calendriers des matchs ; certaines tailles et lieux de naissance). Transfermarkt et les sites du même genre sont volontairement exclus parce que leurs données ne sont pas libres.

## Pourquoi un effectif manque-t-il parfois ?
Parce qu'aucune page Wikipedia lisible ne le liste. Le club-saison est alors affiché **« Sans effectif »** et compté dans la page Couverture. Pour certains club-saisons, l'effectif est reconstitué à partir de la saison précédente et des transferts, ou des carrières des joueurs : ces lignes sont marquées `inferred`, et le site signale comme partiel un effectif qui en est majoritairement fait. La couverture est excellente pour les grands championnats européens, partielle pour beaucoup d'autres, et beaucoup de petits pays n'ont des effectifs que pour les clubs vus en coupes continentales. Voir le [README](../../README.fr.md#couverture).

## Un effectif est-il la liste complète des joueurs de la saison ?
Non. Un effectif Wikipedia est un **instantané daté**. Un joueur parti avant cette date peut manquer, un arrivé après peut être absent. Nous fusionnons plusieurs langues pour être plus complets, sans prétendre à l'exactitude. Voir le dictionnaire de données ([data-model.md](data-model.md)).

## Comment sont gérés les prêts ?
Un joueur prêté ailleurs n'est pas dans l'effectif de son club d'origine ; il apparaît dans celui du club d'accueil avec un statut « prêt ». Les transferts ne servent qu'à trancher les prêts et les joueurs présents dans deux clubs la même saison ; ils n'ajoutent jamais un joueur.

## Pourquoi matchs et buts sont-ils « non vérifiés » ?
Ils sont recopiés tels que publiés sur Wikipedia (infoboxes et tableaux de statistiques de carrière), qui diffèrent d'une langue à l'autre et ne sont pas contrôlés. Les statistiques par saison et compétition n'existent que pour les joueurs dont la page a un tel tableau.

## Quelle est la fraîcheur des données ?
La **saison en cours** est rafraîchie avant une release ([update-current-season.md](update-current-season.md), [weekly-refresh.md](weekly-refresh.md)) ; la date de la release est dans `manifest.json`. Les saisons passées peuvent encore être complétées ou corrigées : une saison peut être figée, mais aucune ne l'est pour le moment.

## Pourquoi certains joueurs n'ont-ils ni âge ni carrière ?
L'âge demande une date de naissance connue au jour près sur Wikidata ; une carrière demande que le joueur soit relié à une page Wikipedia anglaise. Les joueurs lus sur des pages sans liens (français, espagnol, italien) ne sont rattachés par leur nom que si une carrière le prouve, sinon ils restent non identifiés.

## Que contiennent les 20 pays en « liste seulement » ?
La première division et ses clubs pour chaque saison depuis 2010, plus les effectifs 2026/27 (`complete-clubs --season 2026 --unseen`) ; les saisons antérieures n'ont pas d'effectifs. Les lire toutes, c'est une ligne dans son fichier de périmètre, puis un backfill ([adding-clubs-and-seasons.md](adding-clubs-and-seasons.md)).

## D'où viennent les résultats et les classements ?
Les résultats viennent d'OpenFootball, complétés par Wikipedia (saison en cours et histoire de certaines coupes). Les classements sont calculés à partir de ces résultats (avec les retraits de points trouvés sur Wikipedia) : ils n'existent donc que là où les résultats existent, et peuvent différer du classement officiel sur une règle de départage.

## <a id="licences"></a>Licences et attribution
- **Code** : MIT.
- **Données** : dérivées du texte de Wikipedia (**CC BY-SA 4.0**), de Wikidata (**CC0**) et d'OpenFootball (domaine public). Si vous réutilisez les données, citez « les contributeurs de Wikipedia », indiquez la page source d'une ligne (`source_title`, `source_revid`) ou ce projet, et partagez les données dérivées sous la même licence.
- **Logos de clubs et photos de joueurs** : fichiers Wikimedia, beaucoup non libres (usage loyal). Ils sont affichés à titre d'illustration et **ne sont pas** couverts par la licence des données ; ne les redistribuez pas.

## Comment citer ce projet ?
« OpenFootballBase, `Data X.Y.Z` (date), d'après Wikipedia (CC BY-SA 4.0), Wikidata (CC0) et OpenFootball (domaine public), https://github.com/florentfougeres/OpenFootballBase-Data ». Pour un fait précis, citez la page source et la révision indiquées sur l'effectif.

## Comment signaler une erreur ?
Si la page Wikipedia est fausse, corrigez-la là-bas ; la prochaine mise à jour la reprendra. Si c'est notre lecture qui est fausse (un problème d'analyseur), ouvrez une issue avec le club, la saison et la page ([contributing.md](contributing.md)).
