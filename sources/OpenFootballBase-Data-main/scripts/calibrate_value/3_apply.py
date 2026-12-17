"""Reporte beta_<jeu>_<alpha>.json dans openfootball/valuation.py (VALUE_COEF, _VALUE_FEATURES, YEAR_EFFECT, STAGE2). Usage : python 3_apply.py ALPHA JEU."""
import json, os, re, sys

S = os.environ["VALUE_CALIBRATION_DIR"]
alpha, jeu = sys.argv[1], sys.argv[2]
b = json.load(open(f"{S}/beta_{jeu}_{alpha}.json"))
beta, st = b["beta"], b["stage2"]
src = open(os.path.join(os.path.dirname(__file__), "2_fit.py"), encoding="utf-8").read()
ns: dict = {}
exec(f"SET = '{jeu}'\n" + src[src.index("FEATS = {"):src.index("names = list(FEATS)")], ns)
F = ns["FEATS"]
coef = "VALUE_COEF = {\n" + "".join(f'    "{k}": {beta[k]:.4f},\n' for k in F) + "}"
feat = "_VALUE_FEATURES = {\n" + "".join(f'    "{k}": "{v}",\n' for k, v in F.items()) + "}"
yrs = {int(k[1:]): v for k, v in beta.items() if re.fullmatch(r"y\d{4}", k)}
ye = "YEAR_EFFECT = {" + ", ".join(f"{y}: {v:.3f}" for y, v in sorted(yrs.items())) + "}"
p = os.path.join(os.path.dirname(__file__), "..", "..", "openfootball", "valuation.py")
s = open(p, encoding="utf-8").read()
s = re.sub(r"^VALUE_COEF = \{.*?^\}", coef, s, flags=re.M | re.S)
s = re.sub(r"^_VALUE_FEATURES = \{.*?^\}", feat, s, flags=re.M | re.S)
s = re.sub(r"^YEAR_EFFECT = .*$", ye, s, flags=re.M)
s = re.sub(r"^STAGE2 = \(.*?\)", "STAGE2 = (" + ", ".join(f"{v:.4f}" for v in st) + ")", s, flags=re.M)
open(p, "w").write(s)
print("valuation.py mis à jour")
