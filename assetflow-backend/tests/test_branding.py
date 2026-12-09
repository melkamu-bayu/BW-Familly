"""Brand spelling guard: the official name is 'BW Family Asset Manager'.

The only allowed 'familly' spellings are external identifiers that cannot be
renamed from the code: the EthioDeploy domain/project 'bw-familly' and the
GitHub repository name.
"""
import io
import re
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
SCAN = [ROOT / "assetflow-backend" / "src", ROOT / "assetflow-admin" / "src", ROOT / "assetflow-admin" / "index.html",
        ROOT / "assetflow-admin" / "functions", ROOT / "assetflow_mobile" / "lib", ROOT / "assetflow_mobile" / "android" / "app" / "src" / "main",
        ROOT / "docs"]
ALLOWED = re.compile(r"bw-familly\.ethiodeploy\.app|melkamu-bayu/BW-Familly", re.I)


def _files():
    for p in SCAN:
        if p.is_file():
            yield p
        elif p.is_dir():
            yield from (f for f in p.rglob("*") if f.is_file() and f.suffix in {".py", ".ts", ".tsx", ".html", ".dart", ".xml", ".md", ".json", ".yaml", ".yml"})


def test_no_misspelled_brand_in_source():
    offenders = []
    for f in _files():
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if re.search("familly", ALLOWED.sub("", line), re.I):
                offenders.append(f"{f.relative_to(ROOT)}:{n}")
    assert not offenders, "Use 'BW Family': " + ", ".join(offenders)


def test_generated_files_use_official_name(client, admin):
    wb = load_workbook(io.BytesIO(client.get("/api/v1/imports/templates/revenue", headers=admin).content))
    assert wb["Instructions"]["A1"].value.startswith("BW Family Asset Manager")
    r = client.get("/api/v1/imports/templates/sale?format=csv", headers=admin)
    assert 'filename="bw-family-sale-import-template.csv"' in r.headers["content-disposition"]
    ov = client.get("/api/v1/intelligence/overview", headers=admin).json()
    assert "Familly" not in str(ov)
    market = client.get("/api/v1/intelligence/market", headers=admin).json()
    assert "Familly" not in str(market) and "BW Family" in str(market)


def test_sample_files_use_official_name():
    for f in (ROOT / "docs" / "import-samples").glob("*.xlsx"):
        about = load_workbook(f)["About"]["A1"].value
        assert "BW Family Asset Manager" in about and "Familly" not in about, f.name
