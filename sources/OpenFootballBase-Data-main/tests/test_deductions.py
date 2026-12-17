from openfootball.deductions import parse_adjustments, parse_fr, parse_it


def test_sports_table_negative_only():
    text = """|name_EVE=[[Everton F.C.|Everton]]
|name_NFO=[[Nottingham Forest F.C.|Nottingham Forest]]
|adjust_points_EVE=-8 |adjust_points_NFO=4
<!--|adjust_points_NFO=-4-->"""
    assert parse_adjustments(text) == [(("Everton F.C.", "Everton"), -8)]


def test_french_table_reads_full_season_rows_only():
    text = """{{Foot classement|1|[[Paris FC]] {{Promu}}|44|34|11|11|12|47|50}}
{{Foot classement|2|[[AC Ajaccio]]|40|34|9|15|10|1|1}}
{{Foot classement|3|[[OGC Nice]]|39|34|11|8|15|1|1}}
{{Foot classement|1|[[Paris FC]]|25|17|8|4|5|28|27}}"""
    assert parse_fr(text) == [(("AC Ajaccio", "AC Ajaccio"), -2), (("OGC Nice", "OGC Nice"), -2)]


def test_italian_table_skips_shifted_rows():
    text = """{| class="wikitable"
!Squadra!!{{Abbr|Pt|Punti}}!!{{Abbr|G|Giocate}}!!{{Abbr|V|Vinte}}!!{{Abbr|N|Nulle}}!!{{Abbr|P|Perse}}
|-
|{{Calcio Juventus}} <small>(-10)</small>||'''62'''||38||22||6||10
|-
|{{Calcio Genoa}}||38||11||8||19||1
|}"""
    assert parse_it(text) == [(("Juventus", "Juventus"), -10)]
