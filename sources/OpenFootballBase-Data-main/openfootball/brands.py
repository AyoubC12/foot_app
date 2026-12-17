"""Identité d'un championnat selon la saison : nom de parrainage et logo (`competition_brand`).

Aucune source ne les donne sous une forme lisible par programme : la liste ci-dessous est relevée à la main sur Wikipedia (sections « Sponsorship » des pages
des championnats, infobox des pages de saison, légendes datées des logos). Une période dure jusqu'à la suivante. `None` : le nom habituel du championnat, ou
aucun logo connu pour la période (le site affiche alors le suivant connu). L'import ne lit en ligne que l'adresse et la licence de chaque fichier.
"""
from __future__ import annotations

import duckdb

# code -> [(année de début de saison, nom, (langue du wiki, fichier))]
ERAS: dict[str, list[tuple[int, str | None, tuple[str, str] | None]]] = {
    "ENG-PL": [
        (2000, "FA Carling Premiership", ("de", "FA-premier-league-logo.svg")),
        (2001, "FA Barclaycard Premiership", ("de", "FA-premier-league-logo.svg")),
        (2004, "FA Barclays Premiership", ("de", "FA-premier-league-logo.svg")),
        (2007, "Barclays Premier League", ("de", "Logo FA Premier League.svg")),
        (2016, None, ("en", "Premier League Logo.svg")),
    ],
    "ESP-LL": [
        (2000, None, None),
        (2008, "Liga BBVA", ("en", "Liga BBVA.svg")),
        (2016, "LaLiga Santander", None),
        (2023, "LALIGA EA SPORTS", ("en", "LaLiga EA Sports 2023 Vertical Logo.svg")),
    ],
    "ITA-SA": [                                  # TIM parraine depuis 1998-99 ; « Lega Calcio » : logo de la ligue, repris par la Serie A de 1996 à 2010
        (2000, "Serie A TIM", ("it", "Logo of Lega Nazionale Professionisti (1996-2010).svg")),
        (2008, "Serie A TIM", ("it", "Serie A logo 2009.svg")),
        (2009, "Serie A TIM", ("it", "Logo of Lega Nazionale Professionisti (1996-2010).svg")),
        (2010, "Serie A TIM", ("it", "Serie A logo 2010.svg")),
        (2016, "Serie A TIM", ("it", "Serie A logo 2016.svg")),
        (2018, "Serie A TIM", ("it", "Logo Serie A TIM 2018-2019.png")),
        (2019, "Serie A TIM", ("it", "Serie A logo 2019.svg")),
        (2021, "Serie A TIM", ("it", "Logo Serie A TIM 2021.svg")),
        (2022, "Serie A TIM", ("it", "Serie A logo 2022.svg")),
        (2024, "Serie A Enilive", ("it", "Serie A ENILIVE.svg")),
        (2025, "Serie A Enilive", ("it", "Serie A Enilive 25-26.svg")),
    ],
    "DEU-BL": [
        (2000, None, None),
        (2012, None, ("en", "Bundesliga logo (2012).svg")),          # logo des 50 ans, une saison
        (2013, None, None),
        (2017, None, ("en", "Bundesliga logo (2017).svg")),
    ],
    "FRA-L1": [
        (2000, "Division 1", ("fr", "Logo Championnat France Football Division 1 - 1998.svg")),
        (2002, "Ligue 1 Orange", ("fr", "French L1.jpg")),
        (2008, None, ("fr", "Logo de la Ligue 1 (2008).svg")),
        (2012, None, ("fr", "Logo Ligue 1 (2012-2013).svg")),
        (2013, None, ("fr", "Logo de la Ligue 1 (2008).svg")),
        (2016, None, ("fr", "Logo Ligue 1 2016.png")),
        (2017, "Ligue 1 Conforama", ("fr", "Ligue 1 Conforama.svg")),
        (2020, "Ligue 1 Uber Eats", ("fr", "Logo Ligue 1 Uber Eats 2020.svg")),
        (2022, "Ligue 1 Uber Eats", ("fr", "Logo Ligue 1 Uber Eats 2022.svg")),
        (2024, "Ligue 1 McDonald's", ("fr", "Logo Ligue 1 McDonald's 2024.svg")),
    ],
    "PRT-PL": [
        (2000, None, ("pt", "Primeira Liga (1997-2002).png")),
        (2002, "SuperLiga Galp Energia", ("pt", "Primeira Liga (2002-2005) SuperLiga Galp Energia.png")),
        (2005, "Liga betandwin.com", ("pt", "Liga betandwin.png")),
        (2006, "bwin Liga", ("pt", "Bwin Liga.svg")),
        (2008, "Liga Sagres", ("pt", "Primeira Liga (2008-2010) Liga Sagres.png")),
        (2010, "Liga ZON Sagres", ("pt", "Primeira Liga Liga ZON Sagres.png")),
        (2014, "Liga NOS", ("pt", "Liga NOS logo.png")),
        (2021, "Liga Portugal Bwin", ("pt", "Símbolo da Liga Portugal bwin.png")),
        (2023, "Liga Portugal Betclic", ("pt", "Primeira Liga 204 Logo.png")),
    ],
    "TUR-SL": [
        (2000, None, None),
        (2005, "Turkcell Süper Lig", ("tr", "Turkcell Süper Lig logo.png")),
        (2010, "Spor Toto Süper Lig", ("tr", "Süper Lig logosu.png")),
        (2017, None, ("tr", "Süper Lig logo.svg")),
        (2018, "Spor Toto Süper Lig", ("tr", "Süper Lig logosu.png")),
        (2019, None, ("tr", "Süper Lig logo.svg")),
        (2021, "Spor Toto Süper Lig", ("tr", "Süper Lig logosu.png")),
        (2023, "Trendyol Süper Lig", ("tr", "Trendyol super lig logo.svg")),
    ],
    "NLD-ED": [
        (2000, "KPN Eredivisie", None),
        (2002, "Holland Casino Eredivisie", None),
        (2005, None, None),
        (2009, None, ("de", "Eredivisie-Logo.svg")),
        (2017, None, ("en", "Eredivisie nieuw logo 2017-.svg")),
        (2025, "VriendenLoterij Eredivisie", ("en", "VriendenLoterij Eredivisie Logo.png")),
    ],
    "BEL-PL": [
        (2000, "Jupiler League", ("fr", "Jupiler League 1993-2006.png")),
        (2005, "Jupiler League", None),
        (2008, "Jupiler Pro League", ("fr", "Jupilerproleague2008.png")),
        (2017, "Jupiler Pro League", ("fr", "Logo Jupiler Pro League 2017-2020.jpg")),
        (2020, "Jupiler Pro League", ("fr", "Jupiler Pro League (logo).svg")),
        (2026, "Jupiler Pro League", ("fr", "Logo Jupiler Pro League 2026.svg")),
    ],
    "RUS-L1": [
        (2000, "Russian Top Division", None),
        (2001, "Russian Top Division", ("ru", "2001 Russian Top League Logo.png")),
        (2002, None, ("ru", "2002 Russian Premier League Logo.png")),
        (2003, None, ("ru", "2003 Russian Premier League Logo.png")),
        (2004, None, ("ru", "2004 Russian Premier League Logo.png")),
        (2005, None, ("ru", "2005 Russian Premier League Logo.png")),
        (2006, "Rosgosstrakh Russian Premier League", ("ru", "2006–2010 Russian Premier League Logo.png")),
        (2011, "SOGAZ Russian Premier League", ("ru", "2011–2014 Russian Premier League Logo.png")),
        (2014, "SOGAZ Russian Premier League", ("ru", "2014–2015 Russian Premier League Logo.png")),
        (2015, "Rosgosstrakh Russian Premier League", ("ru", "2015–2018 Russian Premier League Logo.png")),
        (2018, None, ("ru", "Russian Premier League Logo.png")),
        (2019, "Tinkoff Russian Premier League", ("ru", "Tinkoff Russian Premier League Logo.png")),
        (2022, "Mir Russian Premier League", ("ru", "Mir Russian Premier League Logo.svg")),
        (2026, "Alfa-Bank Russian Premier League", ("ru", "Alfa-Bank Russian Premier League Logo.svg")),
    ],
    "GRC-L1": [
        (2000, "Alpha Ethniki", None),
        (2006, None, ("en", "Super League Greece.png")),
        (2007, "Super League OPAP", ("en", "Super League Greece 2008.png")),
        (2008, "Super League OPAP", None),
        (2017, "Super League Souroti", None),
        (2019, "Super League Interwetten", None),
        (2023, "Stoiximan Super League", ("en", "Stoiximan Super League Greece official logo 2023-24.jpg")),
        (2024, "Stoiximan Super League", None),
        (2025, "Stoiximan Super League", ("en", "Stoiximan Super League Greece logo.svg")),
        (2026, "Stoiximan Super League", ("en", "Stoiximan Super League Official New Logo.png")),
    ],
}


def _files(wp, titles: list[str]) -> dict[str, tuple[str, str]]:
    """Fichier -> (adresse de la vignette, licence) ; un fichier introuvable est absent."""
    q = wp._call({"action": "query", "titles": "|".join("File:" + t for t in titles), "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 200})["query"]
    asked = {n["to"]: n["from"] for n in q.get("normalized", [])}
    out = {}
    for page in q.get("pages", []):
        info = (page.get("imageinfo") or [{}])[0]
        url = (info.get("thumburl") or "").split("?")[0]
        if url:
            meta = info.get("extmetadata", {})
            licence = (meta.get("LicenseShortName") or {}).get("value") or ("non-free" if (meta.get("NonFree") or {}).get("value") else "unknown")
            out[asked.get(page["title"], page["title"]).split(":", 1)[1]] = (url, licence)
    return out


def import_brands(con: duckdb.DuckDBPyConnection, client, *, log=print) -> int:
    """Réécrit `competition_brand` d'après `ERAS`. `client(langue)` donne le client Wikipedia de la langue. Un fichier devenu introuvable arrête l'import
    avant toute écriture : on ne remplace pas des logos publiés par des vides."""
    by_lang: dict[str, set[str]] = {}
    for eras in ERAS.values():
        for _, _, logo in eras:
            if logo:
                by_lang.setdefault(logo[0], set()).add(logo[1])
    found = {(lang, f): v for lang, files in by_lang.items() for f, v in _files(client(lang), sorted(files)).items()}
    missing = sorted((lang, f) for lang, files in by_lang.items() for f in files if (lang, f) not in found)
    if missing:
        raise SystemExit("fichiers introuvables sur Wikipedia : " + ", ".join(f"{lang}:{f}" for lang, f in missing))
    rows = []
    for code, eras in ERAS.items():
        for i, (start, name, logo) in enumerate(eras):
            end = eras[i + 1][0] - 1 if i + 1 < len(eras) else None
            url, licence = found[logo] if logo else (None, None)
            rows.append((code, start, end, name, url, licence, logo[0] if logo else None, logo[1] if logo else None))
    con.execute("DELETE FROM competition_brand")
    con.executemany("INSERT INTO competition_brand VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    log(f"identités de championnats : {len(rows)} périodes, {len(found)} logos, {len(ERAS)} championnats")
    return len(rows)
