"""Listes de transferts de Wikipédia : « List of English football transfers summer 2025 », « List of French football transfers winter 2024–25 »…

Deux écritures, selon le pays :

  - un tableau global (Angleterre, Italie) : `! Date !! Name !! Moving from !! Moving to !! Fee`, avec les prêts à part (`Start date`, `End date`).
    Les dates fusionnées (`rowspan`) sont reportées sur les lignes suivantes. C'est la seule écriture qui donne un prix.
  - une liste par club (France, Espagne, Allemagne) : `===Club===`, `'''In:'''` / `'''Out:'''`, puis `{{fs player|name=[[Joueur]]|other=from [[Club]]}}`.
    Sans date ni prix ; un même transfert y figure deux fois (sortie du club A, entrée au club B) : on fusionne les deux lignes.

Rien n'est deviné : une date illisible reste `None`, un prix absent reste `None`. Les retours de prêt, fins de contrat et retraites ne sont pas des transferts.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from openfootball.parse.squad import _HEADING, _name_and_link, clean, split_top_level
from openfootball.parse.transfers import _TABLE, _cells, _label, parse_date

COUNTRIES = {"English": "ENG", "French": "FRA", "Spanish": "ESP", "German": "DEU", "Italian": "ITA", "Segunda División": "ESP",
             "Belgian": "BEL", "Dutch": "NLD", "Portuguese": "PRT", "Swiss": "CHE", "Austrian": "AUT", "Scottish": "SCO", "Greek": "GRC",
             "Turkish": "TUR", "Russian": "RUS", "Ukrainian": "UKR", "Polish": "POL",
             "Qatari": "QAT", "Chinese": "CHN", "Brazilian": "BRA", "Mexican": "MEX"}
_CALENDAR = {"BRA", "CHN"}           # championnats en année civile : la saison 2019 est « 2019/20 » chez nous, et le mercato de janvier 2019 est de cette saison
_NAMES = "|".join(COUNTRIES)
# « List of French football transfers summer 2025 », « … winter 2025–26 » ; l'Écosse et la Turquie ont aussi des pages d'une saison entière (« … 2007–08 », sans fenêtre).
_TITLE = re.compile(rf"^List of ({_NAMES}) football transfers (?:(summer|winter|pre-season|mid-season) )?(\d{{4}})(?:[–-](\d{{2,4}}))?(?: \((?!co-ownership)[^)]*\))?$", re.I)
# Argentine Primera División : « (2007–08 season) », « January 2009 », « July–August 2010 », « summer 2018–19 ».
_ARG = re.compile(r"^List of Argentine Primera División transfers (?:\((\d{4})[–-]\d{2} season\)|(January) (\d{4})|July[–-]August (\d{4})|(summer|winter) (\d{4})[–-]\d{2})$")
_LIGA = re.compile(r"^List of (\d{4})[–-](\d{2}) Portuguese Liga transfers$")                  # une saison entière du championnat portugais


@dataclass(frozen=True)
class Window:
    country: str
    window: str | None   # "summer" | "winter" ; None : page d'une saison entière
    season: str          # « 2025/26 » : l'été 2025 et l'hiver 2025–26 sont de la même saison


def _season_label(start: int) -> str:
    return f"{start}/{str(start + 1)[2:]}"


def parse_title(title: str) -> Window | None:
    """Pays, fenêtre et saison d'après le titre de la page ; None si ce n'est pas une liste à lire (femmes, copropriétés, pages d'ensemble).
    La fenêtre est None pour une page de saison entière : chaque mouvement prend alors celle de sa date (`transferlists.window_of`).
    « winter 2011 » seul est le mercato de janvier 2011, de la saison 2010/11 ; « winter 2010–11 » est celui de janvier 2011 aussi.
    Les championnats en année civile (Brésil, Chine) comptent leur saison dans l'année du mercato : janvier 2019 est de la saison 2019/20."""
    t = title.replace("_", " ")
    m = _TITLE.match(t)
    if m:
        country, window, y = COUNTRIES[m.group(1).title() if m.group(1).islower() else m.group(1)], {"pre-season": "winter", "mid-season": "summer"}.get((m.group(2) or "").lower(), (m.group(2) or "").lower()) or None, int(m.group(3))
        ranged = m.group(4) is not None
        if not window and not ranged and country not in _CALENDAR:         # « … 2001 » seul : page d'index (sauf Brésil, dont les listes portent l'année)
            return None
        if window == "winter":
            start = (y + 1 if ranged else y) if country in _CALENDAR else (y if ranged else y - 1)
        else:
            start = y
        return Window(country, window, _season_label(start))
    m = _LIGA.match(t)
    if m:
        return Window("PRT", None, f"{m.group(1)}/{m.group(2)}")
    m = _ARG.match(t)
    if m:
        if m.group(1):
            return Window("ARG", None, _season_label(int(m.group(1))))                 # saison entière
        if m.group(2):
            return Window("ARG", "winter", _season_label(int(m.group(3)) - 1))         # janvier 2009 : saison 2008/09
        if m.group(4):
            return Window("ARG", "summer", _season_label(int(m.group(4))))
        return Window("ARG", m.group(5).lower(), _season_label(int(m.group(6))))
    return None


@dataclass(frozen=True)
class Fee:
    text: str | None
    kind: str | None             # fee | free | undisclosed | loan | swap
    amount: float | None = None
    currency: str | None = None


@dataclass(frozen=True)
class Listed:
    kind: str                    # transfer | loan
    moved_on: date | None
    end_on: date | None
    player: str
    player_link: str | None
    nationality: str | None
    from_club: str | None
    from_link: str | None
    to_club: str | None
    to_link: str | None
    fee: Fee


_SYMBOLS = {"£": "GBP", "€": "EUR", "$": "USD"}
_AMOUNT = re.compile(r"([£€$])\s*(\d[\d.,]*)\s*(bn|billion|m(?:illion)?|k|thousand)?(?![A-Za-z])", re.I)
_AMOUNT_AFTER = re.compile(r"(\d[\d.,]*)\s*(bn|billion|m(?:illion)?|k|thousand)?\s*([£€$])", re.I)                 # « 700.000 € »
_MULT = {"bn": 1e9, "billion": 1e9, "m": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3}


def _plain(raw: str) -> str:
    raw = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", raw, flags=re.S)
    raw = re.sub(r"\{\{\s*(?:ntsh|sort)\s*\|[^{}]*\}\}", "", raw, flags=re.I)        # clé de tri : son chiffre n'est pas toujours dans l'unité affichée (Italie : en milliers)
    raw = re.sub(r"\{\{[^{}]*\}\}|<[^>]+>|'{2,}", "", raw)
    raw = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", raw)
    return re.sub(r"\s+", " ", raw).strip()


def _ungroup(text: str) -> str:
    """« €3 000 000 », « € 150.000 », « 700.000 € » : espace ou point entre milliers. Un point suivi d'une unité (« €1.500m ») reste décimal."""
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"(\d)[ \u00a0](\d{3})(?!\d)", r"\1\2", text)
        text = re.sub(r"(\d)\.(\d{3})(?!\d|\s*(?:bn|m|k|million|billion|thousand)\b)", r"\1\2", text, flags=re.I)
    return text


def parse_fee(cell: str) -> Fee:
    """« £12m », « €3.75M », « €1,112,000 », « €3 000 000 », « 700.000 € », « Free », « Undisclosed », « Loan », « Swap »."""
    text = _ungroup(re.sub(r"(\d),\s+(\d{3})\b", r"\1,\2", _plain(cell)))                    # « €117, 000 »
    if not text or text in ("—", "-", "–", "N/A", "n/a", "&mdash;") or re.fullmatch(r"n/?a\d*", text, re.I):
        return Fee(None, None)
    low = text.lower()
    if text in ("L", "F", "U"):                                         # légende des listes brésiliennes : L prêt, F libre, U non communiqué (R et LR : retours, écartés)
        return Fee(text, {"L": "loan", "F": "free", "U": "undisclosed"}[text])
    if re.search(r"co-?ownership|compropriet", low):
        return Fee(text, None)                                          # moitié de droits : pas un prix de joueur
    if re.search(r"\bloan\b", low):
        return Fee(text, "loan")                                        # le loyer d'un prêt n'est pas un prix de transfert
    m = _AMOUNT.search(text)
    sym, num, unit = (m.group(1), m.group(2), m.group(3)) if m else (None, None, None)
    if not m and (m2 := _AMOUNT_AFTER.search(text)):
        num, unit, sym = m2.group(1), m2.group(2), m2.group(3)
    if num:
        raw, unit = num.rstrip(".,"), (unit or "").lower()
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?|\d+(\.\d+)?", raw) and (unit or float(raw.replace(",", "")) >= 1000):      # « €9.75 » sans unité : un « m » manque
            return Fee(text, "fee", float(raw.replace(",", "")) * _MULT.get(unit, 1), _SYMBOLS[sym])
    if re.match(r"free|released|end of contract|contract (expired|ended|termination)|non-contract|mutual|bosman", low):
        return Fee(text, "free")
    if re.search(r"undisclosed|not disclosed|unknown|\bn/?d\b|tbc", low) or re.match(r"und?[a-z]{0,4}cl[a-z]*$", low) or re.fullmatch(r"transfer|compensation|nominal( fee)?", low):
        return Fee(text, "undisclosed")                                 # y compris les fautes de frappe (« Undsiclosed ») et « Transfer » : un transfert payant sans montant
    if re.search(r"swap|exchange", low):
        return Fee(text, "swap")
    return Fee(text, None)


def _flag(cell: str) -> str | None:
    m = re.search(r"\|\s*([A-Z]{3})\s*\}\}", cell) or re.search(r"flag\w*\s*\|\s*([A-Z]{3})\b", cell, re.I)
    return m.group(1).upper() if m else None


# ----------------------------------------------------------------------------------------------- tableaux (ENG, ITA)
def _columns(labels: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for i, l in enumerate(labels):
        if "co owner" in l or "passive" in l or "mother" in l:
            return {}                                                    # copropriété : autre sens des colonnes
        if "end" in l and "date" in l:
            cols.setdefault("end", i)
        elif "date" in l:
            cols.setdefault("date", i)
        elif "player" in l or l == "name":
            cols.setdefault("player", i)
        elif re.search(r"\bfrom\b", l):
            cols.setdefault("from", i)
        elif re.search(r"\bto\b", l):
            cols.setdefault("to", i)
        elif "fee" in l:
            cols.setdefault("fee", i)
        elif l == "type":
            cols.setdefault("type", i)
    return cols


def _club(cell: str) -> tuple[str | None, str | None]:
    return _name_and_link(re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", cell, flags=re.S))


_NOT_A_CLUB = re.compile(r"^(?:in|out|transfers?|loans?|arrivals?|departures?|incoming|outgoing|players? (?:in|out))$", re.I)
_RETURN = re.compile(r"(?:^|\s)L?R$|loan return|return(?:ed)? from loan|end of (?:the )?loan|loan (?:expired|ended)|recalled|retire|released|contract (?:expired|terminated)", re.I)


def _enclosing_club(heads: list[tuple[int, str]], pos: int) -> str | None:
    """Le club d'un tableau « In » ou « Out » : le dernier titre qui n'est pas « In », « Out », « Transfers »…"""
    for at, title in reversed(heads):
        if at < pos and not _NOT_A_CLUB.match(title.strip()):
            return title.strip()
    return None


def _parse_tables(text: str, heads: list[tuple[int, str]]) -> list[Listed]:
    out: list[Listed] = []
    for tm in _TABLE.finditer(text):
        block = tm.group(0)
        rows = re.split(r"\n\|-+[^\n]*", block)
        header = next((r for r in rows if any(ln.strip().startswith("!") for ln in r.splitlines())), None)
        if header is None:
            continue
        labels = [_label(c) for c, _ in _cells(header)]
        cols = _columns(labels)
        if "player" not in cols or not ({"from", "to"} & cols.keys()):
            continue
        heading = next((h[1] for h in reversed(heads) if h[0] < tm.start()), "")
        club = _enclosing_club(heads, tm.start()) if not {"from", "to"} <= cols.keys() else None
        loan_table = "end" in cols or "loan" in heading.lower()
        pending: dict[int, tuple[str, int]] = {}
        for r in rows:
            if r is header:
                continue
            cells = _cells(r)
            if not cells:
                continue
            full: list[str] = []
            it = iter(cells)
            for col in range(len(labels)):
                if col in pending and pending[col][1] > 0:
                    val, left = pending[col]
                    full.append(val)
                    pending[col] = (val, left - 1)
                    continue
                try:
                    content, span = next(it)
                except StopIteration:
                    full.append("")
                    continue
                full.append(content)
                if span > 1:
                    pending[col] = (content, span - 1)
            name, link = _name_and_link(full[cols["player"]], full=True)
            if not name:
                continue
            kind_text = _plain(full[cols["type"]]) if "type" in cols else ""
            fee = parse_fee(full[cols["fee"]]) if "fee" in cols else Fee(None, None)
            if fee.text is None and kind_text:
                fee = parse_fee(kind_text)
            if _RETURN.search(f"{kind_text} {fee.text or ''}"):
                continue                                                # retour de prêt, fin de contrat : pas un transfert
            kind = "loan" if loan_table or fee.kind == "loan" or re.search(r"\bloan\b", kind_text, re.I) else "transfer"
            if kind == "loan" and fee.kind is None:
                fee = Fee(fee.text, "loan")
            f_name, f_link = _club(full[cols["from"]]) if "from" in cols else (club, None)
            t_name, t_link = _club(full[cols["to"]]) if "to" in cols else (club, None)
            out.append(Listed(kind, parse_date(full[cols["date"]]) if "date" in cols else None,
                              parse_date(full[cols["end"]]) if "end" in cols else None,
                              name, link, _flag(full[cols["player"]]), f_name, f_link, t_name, t_link, fee))
    return out


# ----------------------------------------------------------------------------------------------- listes par club (FRA, ESP, DEU)
_MARK = re.compile(r"'''\s*(In|Out)\s*:?\s*'''", re.I)
_H3 = re.compile(r"^(={2,4})\s*([^=\n]+?)\s*\1\s*$", re.M)
_NOT_A_MOVE = re.compile(r"(?:loan return|returned? from loan|released|retired|contract (?:expired|terminated)|end of (?:contract|loan)|"
                         r"unattached|free agent|promoted|demoted|died|deceased)", re.I)


def _templates(text: str):
    """(position, contenu) de chaque `{{fs player|…}}`, accolades imbriquées respectées."""
    for m in re.finditer(r"\{\{\s*(?:fs|football squad) player(?: unlink)?\s*\|", text, re.I):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            two = text[i:i + 2]
            if two == "{{":
                depth += 1; i += 2
            elif two == "}}":
                depth -= 1; i += 2
            else:
                i += 1
        yield m.start(), text[m.end():i - 2]


_LEAD = r"(?:on loan from|on loan to|loaned? to|loaned? from|from|to)"


def _split_other(other: str) -> tuple[str, str, str | None, str | None, Fee | None] | None:
    """`from [[X|Y]]`, `to X`, `on loan from X`, `€650,000, from X`, `free, from X` -> (sens, nature, club, lien, prix) ; None pour tout ce qui n'est pas un transfert."""
    o = re.sub(r"\{\{[^{}]*\}\}", "", other).strip()                        # modèles drapeau
    if _NOT_A_MOVE.search(o.split("[[")[0]):
        return None
    o = re.sub(r",?\s*(?:previously|later)\b.*$", "", o, flags=re.I)        # « to X, previously on loan at Y » : le mouvement est « to X »
    fee: Fee | None = None
    pre = re.match(rf"(?P<fee>[^\[]*?),\s*(?P<rest>{_LEAD}\s+.+)$", o, re.I)      # le prix, puis le club : « free, from [[X]] »
    if pre and not re.match(_LEAD + r"\b", o, re.I):
        fee, o = parse_fee(pre.group("fee")), pre.group("rest")
    m = re.match(rf"({_LEAD})\s+(.+)$", o, re.I)
    if not m:
        return None
    lead = m.group(1).lower()
    name, link = _name_and_link(m.group(2))
    if not name:
        return None
    return ("in" if lead.endswith("from") else "out", "loan" if "loan" in lead or (fee and fee.kind == "loan") else "transfer", name, link, fee)


_STOP = {"fc", "cf", "afc", "sc", "ac", "as", "us", "ss", "sv", "fk", "de", "the", "club", "calcio", "football", "sad", "b", "ii"}


def _tokens(name: str | None) -> frozenset[str]:
    ascii_ = unicodedata.normalize("NFD", name or "").encode("ascii", "ignore").decode().lower()
    return frozenset(t for t in re.findall(r"[a-z]+", ascii_) if t not in _STOP and len(t) > 1)


def _same_club(a: str | None, b: str | None) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    return bool(ta and tb and (ta & tb))


def _fee_of(*entries: dict) -> Fee:
    """Le prix écrit dans l'une des entrées (l'entrée ou la sortie du même transfert) ; à défaut, la nature du mouvement (prêt)."""
    for e in entries:
        if e.get("fee") and e["fee"].kind:
            return e["fee"]
    return Fee(None, "loan" if entries[0]["kind"] == "loan" else None)


def _parse_club_lists(text: str) -> list[Listed]:
    events: list[tuple[int, str, str]] = []
    events += [(m.start(), "club", m.group(2)) for m in _H3.finditer(text)]
    events += [(m.start(), "dir", m.group(1).lower()) for m in _MARK.finditer(text)]
    events += [(pos, "player", body) for pos, body in _templates(text)]
    events.sort(key=lambda e: e[0])
    club, direction = "", ""
    singles: list[dict] = []
    for _, what, val in events:
        if what == "club":
            club, direction = val, ""
        elif what == "dir":
            direction = val
        elif club:
            params: dict[str, str] = {}
            for part in split_top_level(val, "|"):
                k, sep, v = part.partition("=")
                if sep:
                    params[k.strip().lower()] = v.strip()
            moved = _split_other(params.get("other", ""))
            name, link = _name_and_link(params.get("name", ""), full=True)
            if not moved or not name or _NOT_A_CLUB.match(club.strip()):
                continue
            singles.append(dict(dir=moved[0], kind=moved[1], club=club, name=name, link=link, nat=params.get("nat") or None,
                                other=moved[2], other_link=moved[3], fee=moved[4]))
    # Un transfert entre deux clubs de la liste y figure deux fois : on apparie la sortie et l'entrée du même joueur.
    key = lambda s: (s["link"] or " ".join(sorted(_tokens(s["name"]))), s["kind"])
    used: set[int] = set()
    out: list[Listed] = []
    for i, a in enumerate(singles):
        if a["dir"] != "in":
            continue
        for j, b in enumerate(singles):
            if b["dir"] != "out" or j in used or key(a) != key(b):
                continue
            if _same_club(a["other"], b["club"]) and _same_club(b["other"], a["club"]):
                used.update((i, j))
                out.append(Listed(a["kind"], None, None, a["name"], a["link"] or b["link"], a["nat"] or b["nat"],
                                  b["club"], a["other_link"], a["club"], b["other_link"], _fee_of(a, b)))
                break
    for i, s in enumerate(singles):
        if i in used:
            continue
        fee = _fee_of(s)
        if s["dir"] == "in":
            out.append(Listed(s["kind"], None, None, s["name"], s["link"], s["nat"], s["other"], s["other_link"], s["club"], None, fee))
        else:
            out.append(Listed(s["kind"], None, None, s["name"], s["link"], s["nat"], s["club"], None, s["other"], s["other_link"], fee))
    return out


# ----------------------------------------------------------------------------------------------- puces par club (Argentine 2007-09, Mexique 2006-07)
_CLUB_BULLET = re.compile(r"^\*\s*(?P<player>.+?)\s*[-–—]?\s*(?:transferred|loaned|loan|return(?:ed)?|sold|bought)?\s*\b(?P<lead>from|to)\b\s*(?P<rest>.+)$", re.I)


def _parse_club_bullets(text: str) -> list[Listed]:
    """`=== Club ===`, `'''In'''`, puis `*{{flagicon|ARG}} [[Joueur]] from [[Autre club]] (loan)` : un côté du mouvement par ligne, l'autre est le club du titre."""
    out: list[Listed] = []
    marks = sorted([(m.start(), m) for m in _H3.finditer(text)] + [(m.start(), m) for m in _MARK.finditer(text)], key=lambda e: e[0])
    club: tuple[str | None, str | None] = (None, None)
    direction = ""
    for (_, m), nxt in zip(marks, [at for at, _ in marks[1:]] + [len(text)]):
        if m.re is _H3:
            club, direction = _name_and_link(m.group(2)), ""
        else:
            direction = m.group(1).lower()
        if not (club[0] and direction) or _NOT_A_CLUB.match(club[0].strip()):
            continue
        for raw in text[m.end():nxt].splitlines():
            line = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->|\[\[(?:Image|File):[^\]]*\]\]", "", raw, flags=re.S)
            b = _CLUB_BULLET.match(line.replace("'''", "").replace("''", "").strip())
            if not b:
                continue
            rest, note = b.group("rest"), ""
            nm = re.search(r"\(([^()]*)\)\s*$", rest)
            if nm:
                rest, note = rest[:nm.start()], nm.group(1)
            before = b.group(0)[:b.start("lead")]                           # « Transferred », « Loaned », « Return » avant from / to
            if (direction == "in") != (b.group("lead").lower() == "from") or _RETURN.search(note) or _NOT_A_MOVE.search(note) or re.search(r"\breturn", before, re.I):
                continue                                                    # sens contradictoire, retour de prêt, fin de contrat : pas un transfert
            name, link = _name_and_link(b.group("player"), full=True)
            other, other_link = _club(rest)
            if not name or not other:
                continue
            fee = parse_fee(note) if note else Fee(None, None)
            loan = fee.kind == "loan" or bool(re.search(r"\bloan", before + " " + note, re.I))
            if loan and fee.kind is None:
                fee = Fee(fee.text, "loan")
            here, here_link = club
            ends = (other, other_link, here, here_link) if direction == "in" else (here, here_link, other, other_link)
            out.append(Listed("loan" if loan else "transfer", None, None, name, link, _flag(b.group("player")), *ends, fee))
    return out


# ----------------------------------------------------------------------------------------------- puces datées (Angleterre, avant 2005)
_BULLET = re.compile(r"^\*\s*(?P<player>.+?)\s+from\s+(?P<from>.+?)\s+to\s+(?P<to>.+?)\s*$")


def _parse_bullets(text: str) -> list[Listed]:
    """`;3 June 2004` puis `*{{flagicon|ARG}}[[Joueur]] from [[A]] to [[B]], £12m`."""
    out: list[Listed] = []
    day: date | None = None
    for line in text.splitlines():
        if line.startswith(";"):
            day = parse_date(line[1:])
            continue
        m = _BULLET.match(line)
        if not m:
            continue
        to_part, fee_text = m.group("to"), ""
        tail = re.search(r",\s*([^,\[\]]*)$", to_part)
        if tail:
            to_part, fee_text = to_part[:tail.start()], tail.group(1)
        name, link = _name_and_link(m.group("player"), full=True)
        if not name:
            continue
        f_name, f_link = _club(m.group("from"))
        t_name, t_link = _club(to_part)
        fee = parse_fee(fee_text)
        if _RETURN.search(fee_text):
            continue
        kind = "loan" if fee.kind == "loan" else "transfer"
        out.append(Listed(kind, day, None, name, link, _flag(m.group("player")), f_name, f_link, t_name, t_link, fee))
    return out


# ----------------------------------------------------------------------------------------------- puces à tirets (Portugal 2009-10)
_LIGA_LINE = re.compile(r"^\*\s*(\d{1,2})/(\d{1,2})/(\d{4})\s+(?P<player>.+?)\s+—\s+(?P<from>.+?)\s+→\s+(?P<to>.+?)\s+—\s+(?P<fee>.+?)\s*$")


def _parse_liga_lines(text: str) -> list[Listed]:
    """`*1/7/2009 {{flagicon|Brazil}} [[Joueur]] — [[A]] → [[B]] — €3 million`."""
    out: list[Listed] = []
    for line in text.splitlines():
        m = _LIGA_LINE.match(line)
        if not m:
            continue
        try:
            day = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
        name, link = _name_and_link(m.group("player"), full=True)
        if not name:
            continue
        f_name, f_link = _club(m.group("from"))
        t_name, t_link = _club(m.group("to"))
        fee = parse_fee(m.group("fee"))
        out.append(Listed("loan" if fee.kind == "loan" else "transfer", day, None, name, link, _flag(m.group("player")), f_name, f_link, t_name, t_link, fee))
    return out


def parse_transfer_list(wikitext: str) -> list[Listed]:
    text = clean(wikitext)
    heads = [(m.start(), m.group(2)) for m in _HEADING.finditer(text)]
    return _parse_tables(text, heads) + _parse_club_lists(text) + _parse_bullets(text) + _parse_liga_lines(text) + _parse_club_bullets(text)
