# FAQ: method, limits, licences

[Français](../fr/faq.md)

## Where does the data come from?
From three open sources: Wikipedia in several languages (club and league season pages, club, player and national team pages), Wikidata (identifiers, birth dates, labels, club records, honours, coaches) and the [OpenFootball](https://github.com/openfootball) project (match results, scorers and calendars; some heights and birthplaces). Transfermarkt and similar sites are deliberately excluded because their data is not free.

## Why is a squad sometimes missing?
Because no readable Wikipedia page lists it. The club-season is then shown as **"Without squad"** and counted on the Coverage page. For some club-seasons the squad is rebuilt from the previous season and the transfers, or from player careers: those rows are marked `inferred`, and the site flags a squad that is mostly made of them as partial. Coverage is excellent for the big European leagues, partial for many others, and many small countries only have squads for clubs seen in continental cups. See [README](../../README.md#coverage).

## Is a squad the full list of players of the season?
No. A Wikipedia squad is a **dated snapshot**. A player who left before that date may be missing, and one who joined later may be absent. We merge several language pages to be more complete, but we do not claim exactness. See the data dictionary ([data-model.md](data-model.md)).

## How are loans handled?
A player loaned out is not listed in his parent club's squad; he appears in the host club's squad with a "loan" status. Transfers are used only to settle loans and players present in two clubs the same season; they never add a player.

## Why are appearances and goals "unverified"?
They are copied as published from Wikipedia (infoboxes and career statistics tables), which differ between languages and are not audited. Statistics per season and competition exist only for players whose page has such a table.

## How fresh is the data?
The **current season** is refreshed before a release ([update-current-season.md](update-current-season.md), [weekly-refresh.md](weekly-refresh.md)); the release date is in `manifest.json`. Past seasons can still be completed or corrected: a season can be frozen, but none is at the moment.

## Why do some players have no age or career?
Age needs a birth date known to the day on Wikidata; a career needs the player to be linked to an English Wikipedia page. Players read from pages without links (French, Spanish, Italian) are matched by name only when a career proves it, otherwise they stay unidentified.

## What do the 20 "list only" countries contain?
The first division and its clubs for each season since 2010, plus the 2026/27 squads (`complete-clubs --season 2026 --unseen`); earlier seasons have no squads. Reading them all is a one-line change in its scope file, followed by a backfill ([adding-clubs-and-seasons.md](adding-clubs-and-seasons.md)).

## Where do results and standings come from?
Results come from OpenFootball, completed by Wikipedia (current season and the history of some cups). Standings are computed from those results (with the points deductions found on Wikipedia), so they exist only where the results do and can differ from the official table on a tie-break rule.

## <a id="licences"></a>Licences and attribution
- **Code**: MIT.
- **Data**: derived from Wikipedia text (**CC BY-SA 4.0**), Wikidata (**CC0**) and OpenFootball (public domain). If you reuse the data, credit "Wikipedia contributors", link to the source page of a row (`source_title`, `source_revid`) or to this project, and share derived data under the same licence.
- **Club logos and player photos** are Wikimedia files, many non-free (fair use). They are displayed for illustration and are **not** covered by the data licence; do not redistribute them.

## How do I cite this?
"OpenFootballBase, `Data X.Y.Z` (date), from Wikipedia (CC BY-SA 4.0), Wikidata (CC0) and OpenFootball (public domain), https://github.com/florentfougeres/OpenFootballBase-Data". For a single fact, cite the source page and revision given on the squad.

## How do I report a mistake?
If the Wikipedia page is wrong, correct it there; the next update picks it up. If our reading is wrong (a parser issue), open an issue with the club, season and page ([contributing.md](contributing.md)).
