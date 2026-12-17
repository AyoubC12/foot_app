"""Carrière senior et sélections depuis l'infobox d'une page joueur Wikipedia NON anglaise.

    fr : `parcours senior` / `parcours pro` / `sélection nationale` = {{trois colonnes| années | club | matchs (buts) | … }}
    de : `vereine_tabelle` / `nationalmannschaft_tabelle`          = suite de {{Team-Station|années|club|matchs (buts)|leihe=1}}
    it : `Squadre` / `SquadreNazionali`                            = {{Carriera sportivo| |années|club|matchs (buts)| … }}
    pt : `ano` + `clubes` + `jogos(golos)` (listes séparées par <br>) ou `ano1` + `clube1` + `jogos1` + `gols1`
    es : pas de tableau par club (une liste de clubs sans chiffres) : seulement les totaux de sélection A

Rend les mêmes `CareerSpell` / `NationalSpell` que l'infobox anglaise ; une valeur illisible donne None, on ne devine rien.
Les chiffres suivent la convention de la page (championnat seul ou toutes compétitions) : on ne les mélange pas sans le dire,
c'est `careers_i18n` qui choisit, ligne à ligne, le plus complet.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from openfootball.countries import country_of_fifa
from openfootball.parse.infobox import CareerSpell, NationalSpell, Profile, _club, _height_cm, _image_file, _plain, parse_years
from openfootball.parse.squad import _params, clean, iter_templates, split_top_level

LANGS = ("fr", "de", "it", "pt", "es", "nl", "tr")

_INFOBOX = {
    "fr": ("Infobox Footballeur",),
    "de": ("Infobox Fußballspieler",),
    "it": ("Sportivo",),
    "pt": ("Info/Futebolista", "Info/Futebol"),
    "es": ("Ficha de deportista", "Ficha de futbolista"),
    "nl": ("Infobox voetballer",),
    "tr": ("Futbolcu bilgi kutusu",),
}
_LINK_TEXT = re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]")
_NOBR = re.compile(r"\{\{\s*nobr\s*\|((?:[^{}]|\{\{[^{}]*\}\})*)\}\}", re.I)
_PADDING = re.compile(r"\{\{\s*0\s*(?:\|[^{}]*)?\}\}")
_CLUB_TEMPLATE = re.compile(r"\{\{\s*(?:Futebol|Calcio|Fútbol)\s+([^|{}]+?)\s*(?:\|[^{}]*)?\}\}", re.I)     # {{Futebol Lyon}}, {{Calcio Genoa|N}}
_LOAN = re.compile(r"→|\{\{\s*(?:prêt|seta fut|loan)\b|\(\s*(?:in\s+)?prestito|\(\s*(?:préstamo|cedido|empr[ée]stimo)", re.I)
_TOTAL = re.compile(r"^\W*(?:career\s+|carrière\s+)?(?:totals?|totaux|totale?|gesamt)\b", re.I)
_COUNTS = re.compile(r"(\d+)\s*(?:\(\s*([-−–]?\s*\d+)\s*\))?")
_NAMED = re.compile(r"^\s*[\w ./-]+=")


def _flat(raw: str | None) -> str:
    """Texte d'une cellule : liens réduits à leur libellé, `{{nobr}}` déballé, remplissage `{{0|00}}`, modèles et balises retirés."""
    t = _LINK_TEXT.sub(r"\1", raw or "")
    for _ in range(2):
        t = _NOBR.sub(r"\1", t)
    t = _PADDING.sub("", t)
    for _ in range(3):
        t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|'{2,}|&nbsp;", " ", t)).strip()


def _counts(raw: str | None) -> tuple[int | None, int | None]:
    """« 112 (36) » -> (112, 36). Des buts négatifs (gardiens : buts encaissés, « (-159) ») ne sont pas des buts marqués : None."""
    m = _COUNTS.fullmatch(_flat(raw))
    if not m:
        return None, None
    apps = int(m.group(1))
    goals = m.group(2)
    if apps > 5000:
        return None, None
    return apps, (None if goals is None or re.match(r"[-−–]", goals) else int(goals))


def _positional(cells: list[str]) -> list[str]:
    return [c for c in cells if not _NAMED.match(c)]


def _spells(rows: list[tuple[str, str, str, bool]]) -> list[CareerSpell]:
    out: list[CareerSpell] = []
    for i, (years, club, counts, loan) in enumerate(rows, 1):
        name, link = _club(_CLUB_TEMPLATE.sub(r"\1", club))
        if not name or _TOTAL.match(name):
            continue
        years_raw = _flat(years)
        start, end = parse_years(years_raw)
        apps, goals = _counts(counts)
        out.append(CareerSpell(seq=i, start_year=start, end_year=end, years_raw=years_raw, club_name=name, club_link=link,
                               loan=loan or bool(_LOAN.search(club)), apps=apps, goals=goals))
    return out


_SMALL = re.compile(r"\{\{\s*(?:pequeno|small)\s*\|([^{}]*)\}\}", re.I)                 # « Portugal {{pequeno|Sub-21}} » : le niveau est écrit en petit
_COUNTRY_TEMPLATE = re.compile(r"\s*\{\{\s*([A-Za-z]{3})f?\b([^{}]*)\}\}")                  # {{ITA football juniors|âge=16}} : un modèle sans texte, son code pays


_EXTRA_COUNTRIES = {"NED": "Netherlands", "NLD": "Netherlands"}                       # absents de la table des pays (« Royaume des Pays-Bas » seul)
_NATIVE_TEAMS = (("Nederland", "Netherlands"), ("Türkiye", "Turkey"))              # noms de sélection néerlandais et turc, en anglais


@lru_cache(maxsize=None)
def _country_name(code: str) -> str:
    """Code FIFA (« ITA ») -> nom anglais du pays (« Italy »), à défaut le code."""
    return _EXTRA_COUNTRIES.get(code.upper()) or country_of_fifa(code)[1] or code.upper()


_TR_TEAM = re.compile(r"\s*\{\{\s*fbu?\s*\|\s*(?:(\d{2})\s*\|\s*)?([A-Za-z]{3})\b[^{}]*\}\}", re.I)         # {{fbu|16|TUR|name=Türkiye U-16}}, {{fb|TUR}}


def _template_team(cell: str) -> str:
    """« Italy U16 » d'un modèle de sélection sans texte : `{{ITA football juniors|âge=16}}`, `{{FRA football}}` -> « France »."""
    if t := _TR_TEAM.match(cell):
        return f"{_country_name(t.group(2))} U{t.group(1)}" if t.group(1) else _country_name(t.group(2))
    m = _COUNTRY_TEMPLATE.match(cell)
    if not m:
        return ""
    name, rest = _country_name(m.group(1)), m.group(2)
    if age := re.search(r"âge\s*=\s*(\d{2})", rest):
        return f"{name} U{age.group(1)}"
    return f"{name} U21" if re.search(r"espoirs", rest, re.I) else f"{name} Olympic" if re.search(r"ol[iy]mp", rest, re.I) else name


def _national(rows: list[tuple[str, str, str]]) -> list[NationalSpell]:
    out: list[NationalSpell] = []
    for i, (years, team, counts) in enumerate(rows, 1):
        link = _club(team)[1]
        name = _flat(_CLUB_TEMPLATE.sub(r"\1", _SMALL.sub(r" \1", team)))
        name = name or _template_team(team)
        if not name or _TOTAL.match(name):
            continue
        caps, goals = _counts(counts)
        out.append(NationalSpell(seq=i, years_raw=_flat(years), team_name=normalize_team(name), team_link=link, caps=caps, goals=goals))
    return out


# ------------------------------------------------------------------------------------------------ niveau d'une sélection
_YOUTH = re.compile(r"\b(?:U|Sub|Under)[\s-]*(\d{2})\b|\b(\d{2})\s*ans\b|\bmoins[- ]de[- ](\d{2})\b|\s[–-]\s*(\d{2})\s*$", re.I)


def national_level(name: str) -> str:
    """'A', 'U21', 'OLY' : le niveau d'une sélection d'après son nom, dans la langue de la page (« France -18 ans », « Frankreich U18 », « França Sub-21 »)."""
    if m := _YOUTH.search(name):
        return "U" + next(g for g in m.groups() if g)
    if re.search(r"espoirs?\b", name, re.I):
        return "U21"
    return "OLY" if re.search(r"ol[iy]m|olimp", name, re.I) else "A"


def normalize_team(name: str) -> str:
    """« France -18 ans » / « França Sub-18 » -> « France U18 » ; « France espoirs » -> « France U21 » ; les autres noms restent tels quels."""
    for native, english in _NATIVE_TEAMS:
        if re.match(re.escape(native) + r"\b", name):
            name = english + name[len(native):]
    level = national_level(name)
    if level in ("A", "OLY"):
        return name
    base = re.sub(r"\s*[-–]?\s*(?:(?:U|Sub|Under)[\s-]*\d{2}|\d{2}\s*ans|moins[- ]de[- ]\d{2}\s*ans|espoirs?)\b.*$|\s[–-]\s*\d{2}\s*$", "", name, flags=re.I).strip()
    return f"{base} {level}".strip()


# ------------------------------------------------------------------------------------------------ une langue à la fois
def _fr(p: dict) -> tuple[list[CareerSpell], list[NationalSpell]]:
    def table(*keys: str) -> list[list[str]]:
        rows: list[list[str]] = []
        for key in keys:
            for _, body in iter_templates(p.get(key, ""), ("trois colonnes", "3 colonnes", "parcours pro", "parcours senior", "parcours amateur")):
                cells = split_top_level(body.lstrip("|"))
                rows += [cells[i:i + 3] for i in range(0, len(cells) - 2, 3)]
        return rows
    career = [(y, c, n, False) for y, c, n in table("parcours amateur", "parcours senior", "parcours pro")]
    return _spells(career), _national([(y, c, n) for y, c, n in table("sélection nationale")])


def _de(p: dict) -> tuple[list[CareerSpell], list[NationalSpell]]:
    def table(key: str) -> list[tuple[str, str, str, bool]]:
        rows = []
        for _, body in iter_templates(p.get(key, ""), ("Team-Station",)):
            cells = split_top_level(body.lstrip("|"))
            pos = _positional(cells) + ["", "", ""]
            loan = any(re.match(r"\s*leihe\s*=\s*(?!0|nein|\s*$)", c, re.I) for c in cells)
            rows.append((pos[0], pos[1], pos[2], loan))
        return rows
    return _spells(table("vereine_tabelle")), _national([r[:3] for r in table("nationalmannschaft_tabelle")])


_NAZ = re.compile(r"\{\{\s*Naz(U)?\s*\|[^|}]*\|\s*(\w+)\s*\|([^}]*)\}\}", re.I)


def _it(p: dict) -> tuple[list[CareerSpell], list[NationalSpell]]:
    def table(key: str) -> list[list[str]]:
        for _, body in iter_templates(p.get(key, ""), ("Carriera sportivo",)):
            cells = _positional(split_top_level(body.lstrip("|")))
            return [cells[i:i + 3] for i in range(0, len(cells) - 2, 3)]
        return []

    def team(cell: str) -> str:
        """{{NazU|CA|FRA|M|18}} -> « France U18 » ; {{Naz|CA|ITA||olimpica}} -> « Italy Olympic » ; {{Naz|CA|FRA|M}} -> « France »."""
        m = _NAZ.search(cell)
        if not m:
            return cell
        name, args = _country_name(m.group(2)), [a.strip() for a in m.group(3).split("|")]
        if m.group(1) and args and args[-1].isdigit():
            return f"{name} U{args[-1]}"
        return f"{name} Olympic" if "olimpic" in m.group(3).lower() else name
    return (_spells([(y, c, n, False) for y, c, n in table("squadre")]),
            _national([(y, team(c), n) for y, c, n in table("squadrenazionali")]))


def _br_table(p: dict, years: str, teams: str, counts: str) -> list[list[str]]:
    """Trois colonnes en listes séparées par `<br>` (années, équipes, « matchs (buts) ») -> lignes ; un tableau décalé est ignoré, jamais deviné."""
    def listed(key: str) -> list[str]:
        return re.split(r"<br\s*/?>", p[key], flags=re.I) if p.get(key) else []
    cols = [listed(years), listed(teams), listed(counts)]
    for col in cols:
        while col and not re.sub(r"<[^>]+>|\s+|&nbsp;", "", col[-1]):   # « …<br>» final
            col.pop()
    n = len(cols[0])                                                   # les années font foi : une ligne « Total » en fin de liste est écartée, un décalage au milieu rend le tableau illisible
    if not n or {len(cols[1]), len(cols[2])} - {n, n + 1} or (len(cols[1]) > n and not _TOTAL.match(_flat(cols[1][-1]))):
        return []
    return [list(r) for r in zip(*(c[:n] for c in cols))]


def _numbered(p: dict, years: str, team: str, apps: str, goals: str) -> list[list[str]]:
    """Paramètres numérotés (`ano1`, `clube1`, `jogos1`, `gols1`) -> lignes (années, équipe, « matchs (buts) »)."""
    idx = sorted({int(m.group(1)) for k in p if (m := re.fullmatch(re.escape(years) + r"(\d+)", k))})
    rows = []
    for i in idx:
        a, g = _flat(p.get(f"{apps}{i}")), _flat(p.get(f"{goals}{i}"))
        rows.append([p.get(f"{years}{i}", ""), p.get(f"{team}{i}", ""), f"{a} ({g})" if a and g else a])
    return rows


def _pt(p: dict) -> tuple[list[CareerSpell], list[NationalSpell]]:
    career = _br_table(p, "ano", "clubes", "jogos(golos)") or _numbered(p, "ano", "clube", "jogos", "gols")
    nat = _br_table(p, "anoselecao", "selecaonacional", "partidasselecao") or _numbered(p, "seleção-ano", "seleção", "seleção-jogos", "seleção-gols")
    return _spells([(y, c, n, False) for y, c, n in career]), _national([(y, c, n) for y, c, n in nat])


def _nl(p: dict) -> tuple[list[CareerSpell], list[NationalSpell]]:
    career = _br_table(p, "seizoen", "club", "wedstr(goals)")
    nat = _br_table(p, "interlandjaren", "interlandteam", "interlandwedstrijden(goals)")
    return _spells([(y, c, n, False) for y, c, n in career]), _national([(y, c, n) for y, c, n in nat])


def _tr(p: dict) -> tuple[list[CareerSpell], list[NationalSpell]]:
    career = _numbered(p, "kulüpyıl", "kulüp", "maç", "gol")                       # la page turque ne compte que le championnat, comme l'anglaise
    nat = _numbered(p, "milliyıl", "millitakım", "millimaç", "milligol")
    return _spells([(y, c, n, False) for y, c, n in career]), _national([(y, c, n) for y, c, n in nat])


def _es(p: dict) -> tuple[list[CareerSpell], list[NationalSpell]]:
    caps, _ = _counts(p.get("veces internacional") or p.get("partidosinternacionales"))
    goals, _ = _counts(p.get("goles internacional") or p.get("golesinternacionales"))
    if caps is None:
        return [], []
    return [], [NationalSpell(seq=1, years_raw="", team_name="", team_link=None, caps=caps, goals=goals)]          # totaux de la sélection A seulement


_PARSERS = {"fr": _fr, "de": _de, "it": _it, "pt": _pt, "es": _es, "nl": _nl, "tr": _tr}


def parse_player_infobox(wikitext: str, lang: str) -> tuple[list[CareerSpell], list[NationalSpell]]:
    """(carrière senior, sélections) de l'infobox d'une page `lang` ; deux listes vides sans infobox exploitable."""
    for _, body in iter_templates(clean(wikitext), _INFOBOX[lang]):
        return _PARSERS[lang](_params(body))
    return [], []


# Paramètres du profil par langue : nom complet, lieu de naissance, taille, photo. Le décès n'est pas lu : une date de mort à tort ferait passer
# un joueur vivant pour mort (la photo n'est publiée que pour les vivants).
_PROFILE = {
    "fr": {"full": ("nom de naissance",), "place": ("lieu de naissance",), "height": ("taille",), "image": ("image",)},
    "de": {"full": ("langname",), "place": ("geburtsort",), "height": ("größe", "groesse"), "image": ("bildname",)},
    "it": {"full": (), "place": ("luogonascita", "luogo nascita"), "height": ("altezza",), "image": ("immagine",)},
    "pt": {"full": ("nomecompleto", "nome completo"), "place": ("cidadenatal",), "height": ("altura",), "image": ("imagem",)},
    "es": {"full": ("nombrecompleto", "nombre completo"), "place": ("lugar nacimiento", "lugar de nacimiento"), "height": ("altura",), "image": ("imagen",)},
    "nl": {"full": ("volledigenaam",), "place": ("geboortestad",), "height": ("lengte",), "image": ("afbeelding",)},
    "tr": {"full": ("tamadı",), "place": ("doğumyeri",), "height": ("boyu",), "image": ("resim",)},
}
_HEIGHT_TEMPLATE = re.compile(r"\{\{\s*(?:altura|estatura|taille|boy)\s*\|\s*(?:m\s*=\s*)?([\d.,]+)[^{}]*\}\}", re.I)


def _lookup(p: dict, keys: tuple[str, ...]) -> str | None:
    folded = {re.sub(r"[_\s]+", " ", k).strip().lower(): v for k, v in p.items()}
    return next((folded[k] for k in keys if folded.get(k)), None)


def _city(raw: str | None) -> str | None:
    """« Lille ([[France]]) » / « Lille, Francia » -> « Lille » : la ville seule (le pays serait dans la langue de la page)."""
    text = _plain(raw)
    return (re.split(r"\s*[(,]", text, maxsplit=1)[0].strip() or None) if text else None


def parse_player_profile(wikitext: str, lang: str) -> Profile | None:
    """Nom complet, ville de naissance, taille (cm) et fichier photo de l'infobox d'une page `lang` ; None sans infobox. Rien n'est deviné."""
    for _, body in iter_templates(clean(wikitext), _INFOBOX[lang]):
        p, keys = _params(body), _PROFILE[lang]
        height = _lookup(p, keys["height"])
        if height:
            height = _HEIGHT_TEMPLATE.sub(lambda m: f"{m.group(1)} m", height)
            if re.fullmatch(r"\s*\d{3}\s*", height):
                height += " cm"
        full = _plain(_lookup(p, keys["full"])) if keys["full"] else None
        return Profile(full_name=full if full and " " in full else None, birth_place=_city(_lookup(p, keys["place"])), height_cm=_height_cm(height),
                       image_file=_image_file(_lookup(p, keys["image"])), image_caption=None, death_date=None)
    return None


def club_key(name: str) -> str:
    """Nom de club réduit pour comparer deux langues : sans accents, sans ponctuation, sans mots génériques."""
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\b(?:a?fc|cf|sc|ac|as|cd|ud|sv|club|calcio|futbol|football|de|del|the)\b|[^a-z0-9]", "", t)
