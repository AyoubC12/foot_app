import duckdb, sys
sys.path.insert(0,'/Users/florent/projet/OpenFootballBase-Data')
from openfootball.valuation import compute_values
import os
S = os.environ['VALUE_CALIBRATION_DIR']      # dossier de travail : tm/players.csv et tm/player_valuations.csv (Transfermarkt, non versionnés) ; sorties cal.parquet, beta.json
con=duckdb.connect('/Users/florent/projet/OpenFootballBase-Data/data/work/openfootball.duckdb')
compute_values(con, log=lambda *_: None)          # laisse _feat (variables) en table temporaire de cette connexion
N=lambda x: f"regexp_replace(lower(strip_accents({x})), '[^a-z0-9]', '', 'g')"
con.execute(f"""CREATE TEMP TABLE tm AS SELECT p.player_id AS tm_id, {N('p.name')} AS nm, CAST(p.date_of_birth AS DATE) AS dob
    FROM read_csv('{S}/tm/players.csv', header=true, all_varchar=true) p WHERE p.date_of_birth IS NOT NULL""")
con.execute(f"""CREATE TEMP TABLE ours AS SELECT p.id AS player_id, {N('p.name')} AS nm, b.birth_date AS dob FROM player p JOIN player_birth b ON b.player_id = p.id""")
con.execute("""CREATE TEMP TABLE map AS SELECT o.player_id, t.tm_id FROM ours o JOIN tm t ON t.nm = o.nm AND t.dob = o.dob
    QUALIFY count(*) OVER (PARTITION BY o.player_id) = 1 AND count(*) OVER (PARTITION BY t.tm_id) = 1""")
print('mapped players', con.execute("select count(*), (select count(*) from ours) from map").fetchone())
con.execute(f"""CREATE TEMP TABLE val AS SELECT CAST(player_id AS VARCHAR) tm_id, CAST(date AS DATE) d, CAST(market_value_in_eur AS DOUBLE) v
    FROM read_csv('{S}/tm/player_valuations.csv', header=true, all_varchar=true)""")
# valeur Transfermarkt la plus proche de la fin de saison (30 juin t+1), à 150 jours au plus ; variables : la table _fx laissée par compute_values
con.execute("""CREATE TEMP TABLE cal AS
  SELECT f.*, v.v AS tm_value, v.d AS tm_date
  FROM _fx f JOIN map m ON m.player_id = f.player_id JOIN val v ON v.tm_id = CAST(m.tm_id AS VARCHAR)
  WHERE abs(date_diff('day', v.d, make_date(f.t + 1, 6, 30))) <= 150 AND v.v > 0
  QUALIFY row_number() OVER (PARTITION BY f.player_id, f.t ORDER BY abs(date_diff('day', v.d, make_date(f.t + 1, 6, 30)))) = 1""")
print('calibration rows', con.execute("select count(*), count(distinct player_id), min(t), max(t) from cal").fetchone())
print(con.execute("select t, count(*), round(median(tm_value)/1e6,2) from cal group by 1 order by 1").fetchall())
con.execute(f"COPY cal TO '{S}/cal.parquet' (FORMAT parquet)")
