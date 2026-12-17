# Mettre à jour parcours, matchs, buts et sélections des joueurs

[English](../en/update-players.md)

> Pour la mise à jour **courante** (mercato, joueurs non retraités), lisez d'abord [update-current-season.md](update-current-season.md) :
> `careers --active --fresh` relit seulement les joueurs en activité et contourne le cache. Cette page détaille la lecture complète.

Source : l'**infobox** de la page Wikipedia **anglaise** de chaque joueur (`Infobox football biography`).
On y lit :
- **Carrière senior** (`years1`, `clubs1`, `caps1`, `goals1`…) → table `player_career` ;
  les prêts sont repérés par `→` ou `(loan)`.
- **Équipe nationale** (`national_team1`, `national_years1`, `national_caps1`, `national_goals1`…, équipes de
  jeunes comprises) → table `player_national`.

Ces chiffres sont **publiés tels quels, non vérifiés** (le site le dit). Une valeur non numérique donne `NULL`
(on ne devine rien). Les lignes « youth » et les totaux (« Total ») sont ignorés.

## Autres langues (`careers-i18n`)

Les chiffres d'une page ne sont pas ceux d'une autre : la page française de Pléa compte toutes les compétitions (135 matchs à Nice), l'anglaise le championnat seul (112). `careers-i18n` lit donc aussi l'infobox des pages **française, allemande, italienne, portugaise, espagnole, néerlandaise et turque** du joueur (titres par les liens Wikidata) et garde, ligne à ligne, le plus complet :

- **toutes les langues ne sont pas lues pour tous** : le français et l'espagnol le sont pour chaque joueur, comme l'anglais ; le portugais seulement pour les Portugais, les Brésiliens et les joueurs passés par un club ou un championnat du Portugal ; l'allemand pour les Allemands, Suisses, Autrichiens et les joueurs passés par l'Allemagne ; l'italien pour les Italiens et les joueurs passés par l'Italie ; le néerlandais pour les Néerlandais, Surinamais et les joueurs passés par les Pays-Bas ; le turc pour les Turcs et les joueurs passés par la Turquie (nationalité des effectifs, pays des clubs de la carrière) ;
- **rien n'est choisi page entière** : la combinaison se fait **champ par champ et ligne par ligne** (un club depuis l'anglaise, la taille depuis la française, des sélections depuis l'italienne) ;
- **la base reste l'anglais** ; une autre langue ne retire jamais rien : elle remplace les matchs et les buts d'une ligne seulement par des chiffres **plus élevés et plausibles** (au plus le double plus une marge, sans moins de buts), et comble ceux qui manquent ;
- **une ligne se reconnaît par ses années** (et le prêt), pas par le nom du club, qui change d'une langue à l'autre ; en cas de doute (deux lignes aux mêmes années) on ne devine pas ; aucune ligne n'est ajoutée à une carrière existante ;
- **un joueur sans carrière anglaise** (page absente, ou sans infobox) reçoit celle de la page étrangère la plus fournie, avec ses sélections, les clubs reliés par leur QID Wikidata ;
- **le profil est comblé de la même façon** : nom complet, ville de naissance, taille et photo de `player_profile` ne sont renseignés par une autre langue que s'ils sont **vides** (si plusieurs langues donnent une valeur, celle sur laquelle le plus de langues s'accordent) (jamais remplacés ; la date de décès n'est pas lue). Une photo n'est reprise que si son fichier existe sur Wikipedia anglaise ou Wikimedia Commons **sous licence libre** (licence et auteur lus au passage) ; elle remplace aussi une photo non libre ;
- **la provenance est tenue ligne par ligne** : `source_lang`, `source_title` et `source_revid` de `player_career` désignent la page qui a fourni les chiffres de la ligne ;
- formats lus : `parcours senior` / `parcours pro` (fr), `vereine_tabelle` (de), `Squadre` (it), `ano` / `clubes` / `jogos(golos)` ou `ano1`… (pt), `seizoen` / `club` / `wedstr(goals)` (nl), `kulüpyıl1` / `kulüp1` / `maç1` (tr ; la page turque ne compte que le championnat, comme l'anglaise : elle comble des vides et fournit profil et sélections). L'espagnol n'a pas de tableau par club : seuls les **totaux de la sélection A** (`veces internacional`) sont lus ; un tableau mal aligné est ignoré.

```bash
openfootball careers-i18n --active --fresh   # joueurs non retraités, pages relues (passage hebdomadaire)
openfootball careers-i18n                    # tous les joueurs liés à Wikidata (premier passage, plusieurs heures la première fois)
openfootball careers-i18n --limit 300        # essai
```

Après `careers --active --fresh` (qui réécrit les lignes en anglais), relancer `careers-i18n --active --fresh` ; le passage hebdomadaire le fait.

## Meilleure photo (`best-photos`)

Un joueur a souvent plusieurs photos libres (une par infobox de langue). `best-photos` ne remplace une photo que **dans deux cas**, **sans regarder l'image**, d'après deux faits du fichier (ses pixels et sa hauteur sur largeur) :

- **la photo est mal cadrée** (une photo étroite et haute, plus d'environ 1,4 fois plus haute que large, montre le joueur en pied, donc un visage minuscule ; une photo très large montre une équipe ou une action) et une autre est nettement mieux cadrée (un portrait proche du carré ou un peu haut, qui obtient un score au moins 25 % plus élevé) ;
- **la photo est vraiment petite** (moins de 150 000 pixels, environ 390 x 390) et une autre a au moins quatre fois plus de pixels.

Une photo n'est **jamais remplacée par une photo moins bien cadrée**, et plus de pixels ne suffisent pas à eux seuls (une photo plus grande peut montrer un visage plus petit : une première version le faisait, corrigée en 1.47.2). Un joueur qui n'a qu'une photo libre, ou dont la photo est acceptable, n'est pas touché, et une photo n'est jamais retirée. Non mesuré : si le joueur regarde l'objectif, ni la netteté réelle (il faudrait analyser l'image).

```bash
openfootball best-photos --dry-run   # compte ce qui changerait, n'écrit rien
scripts/best_photos.sh               # passage ponctuel : restaure la dernière release, choisit, exporte, publie une release corrective
```

**Ponctuel, pas planifié.** Les passages quotidien et hebdomadaire ne choisissent jamais une photo : et `careers --fresh` (hebdomadaire) ne remplace plus une photo libre publiée, ni n'efface un nom complet, une ville de naissance ou une taille comblés par une autre langue. Relancez `scripts/best_photos.sh` de temps en temps (une fois par saison suffit) pour reprendre les nouvelles photos.

## Profil et photo des joueurs

La même infobox donne aussi le **nom complet**, le **lieu de naissance**, la **taille**, le **décès** et le nom du fichier de la
**photo** (table `player_profile`, exportée en `player_profile`). Ils sont lus par `careers` (nouveaux joueurs, et relecture avec
`--refresh` / `--active`) ou seuls par :

```bash
openfootball profiles --offline        # profils des joueurs qui n'en ont pas encore, depuis le cache : AUCUNE requête
```

**Photos.** Sans requête, l'export publie l'adresse Wikipedia du fichier (`Special:FilePath/<fichier>?width=300`) pour les joueurs
**en vie**, avec un lien vers la page du fichier (licence et auteur). Pour afficher l'auteur et la licence sous la photo, et retirer
toute photo non libre :

```bash
openfootball enrich --what photos      # ≈ 900 requêtes (licence, auteur, miniature) ; relit seulement les fichiers non vérifiés
```

Pas de « pied fort » : ni l'infobox anglaise ni Wikidata ne le publient de façon exploitable.

## Comment ça marche

| Étape | Commande | Effet |
|---|---|---|
| Importer les nouveaux joueurs | `openfootball careers` | ne traite que les joueurs **sans carrière** : ceux liés à une page anglaise, puis ceux retrouvés par QID Wikidata (sitelink anglais) |
| Tout relire | `openfootball careers --refresh` | efface puis réécrit carrière **et** sélections de tous les joueurs liés à une page anglaise |
| Joueurs non retraités | `openfootball careers --active --fresh` | relit, sans le cache, ceux de la saison en cours ou dont la carrière est ouverte |
| Essai | `openfootball careers --limit 50` | seulement 50 joueurs |

Un joueur n'a un parcours que s'il est **lié** : page anglaise connue (`link_lang = 'en'`) ou QID Wikidata avec
sitelink anglais. Les joueurs sans lien (`reconcile --names` n'a pas trouvé de preuve) restent sans parcours,
sans âge ni sélections : c'est visible dans `PROGRESS.md`.

## Procédure : intégrer de nouveaux effectifs

```bash
export OPENFOOTBALL_CONTACT="votre-contact"
cp data/work/openfootball.duckdb data/work/backup_$(date +%F).duckdb
openfootball reconcile            # un joueur = un QID (fusionne les doublons inter-langues)
openfootball reconcile --names    # rattache aussi les joueurs sans lien (nom + preuve de carrière)
openfootball enrich --what players   # liens wiki par langue + dates de naissance (donne l'âge)
openfootball careers              # parcours + sélections des nouveaux joueurs
openfootball progress             # PROGRESS.md : combien de joueurs sans parcours/âge
```

## Procédure : rafraîchir les chiffres (matchs, buts, sélections) d'un joueur déjà importé

**Piège : le cache ne périme jamais.** Les pages lues sont stockées dans `cache/wikipedia_en_lead/` (un fichier
par titre) et `careers --refresh` les relit **depuis ce cache**, donc sans nouveau chiffre. Pour obtenir des
données fraîches :

1. Mettez le cache de côté (ne le supprimez pas : il sert de repli) :
   ```bash
   mv cache/wikipedia_en_lead cache/wikipedia_en_lead.$(date +%F)
   ```
2. Relancez la lecture complète (long : un appel API par lot de 50 pages, comptez des dizaines de minutes
   pour des dizaines de milliers de joueurs ; reprenable, le nouveau cache se remplit au fil de l'eau) :
   ```bash
   openfootball careers --refresh
   ```
3. Si la lecture est interrompue, relancez la même commande : les pages déjà récupérées sont en cache.

Pour **un seul joueur** : supprimez uniquement son fichier de cache (le nom est un hachage du titre ; le plus
simple est de déplacer tout le dossier comme ci-dessus), ou lancez `careers --refresh --limit N` après avoir
déplacé le cache — l'ordre est celui des identifiants de joueur.

## Fréquence conseillée
- Saison en cours : après chaque `backfill --open` (mercato) → `reconcile --names` → `careers` (nouveaux joueurs).
- Mise à jour des chiffres de carrière : en fin de saison (cache déplacé puis `careers --refresh`), avant l'export.
- Une saison **figée** garde ses effectifs ; seuls les parcours/chiffres de joueurs (hors du gel) évoluent.

## Dépannage
- `N sans infobox exploitable` : page de joueur sans `Infobox football biography` (ou page de redirection) ; le
  joueur reste sans parcours. Corrigez la page sur Wikipedia ou acceptez le manque.
- `pages absentes` : titre anglais périmé ; `careers` retente ensuite par QID Wikidata.
- Parcours incomplet d'un joueur : comparez avec la page ; si l'infobox utilise un autre modèle (variante de nom),
  ajoutez son nom dans `_INFOBOX` (`openfootball/parse/infobox.py`) et un test avec un extrait réel
  dans `tests/fixtures/*.wiki` (voir `tests/test_careers.py`).
- Champ de sélections mal lu : `parse_national` accepte `national_team1` et `nationalteam1` ; ajoutez la variante
  manquante et un test.
- Export : `openfootball export --out web/public/data` écrit `career` et `national` (fichiers Parquet hachés).
