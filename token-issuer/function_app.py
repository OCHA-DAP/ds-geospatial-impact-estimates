"""chd-ds-token-issuer — shared, keyless SAS token vendor.

Mints short-lived (24h), directory-scoped, READ-ONLY user-delegation SAS for
allow-listed apps, so browsers can read PMTiles/Parquet straight from blob without
any stored secret. Authenticates as this Function App's system-assigned managed
identity (via DefaultAzureCredential) — the identity must hold `Storage Blob Data
Reader` on each target storage account (account scope, for getUserDelegationKey).

Endpoint: GET /api/token?app=<id>&tier=<staging|prod>
  Defaults: app=satellite-viewer, tier=prod  → a bare GET returns the prod token,
  matching what the existing viewer client already fetches.
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs

import azure.functions as func
from azure.identity import DefaultAzureCredential
from azure.storage.filedatalake import (
    DataLakeServiceClient,
    DirectorySasPermissions,
    generate_directory_sas,
)

app = func.FunctionApp()

# Allow-list: which apps may get tokens, and for exactly which scope. A shared issuer
# NEVER mints for a caller-supplied arbitrary path — only these. Add an app = add an
# entry here (+ a Storage Blob Data Reader grant if it's a new storage account).
ALLOWLIST = {
    "satellite-viewer": {
        "account": "imb0chd0dev",
        "container": "projects",
        "project_prefix": "ds-geospatial-impact-estimates",
        "dirs": {"staging": "platinum", "prod": "platinum-prod"},
    },
    # African regional seasonal forecasts gallery (GitHub Pages)
    # https://ocha-dap.github.io/ds-regional-forecasts/
    "regional-forecasts": {
        "account": "imb0chd0dev",
        "container": "projects",
        "project_prefix": "ds-regional-forecasts",
        "dirs": {"assets": "processed/site-assets", "raw": "raw"},
    },
    # CEMS flood label corpus viewer (GitHub Pages, pages/cems-unosat/cems-flood-labels/) ONLY — the
    # academic partner gets files directly, not via tokens. Scoped to the
    # published platinum layer (a versioned Portolan catalog: labels
    # GeoParquet + PMTiles + index); gold/silver/bronze stay internal. Same
    # account as the other apps, so the existing MI grant covers it.
    # NB: platinum/versions.json is a RECORD (semver+checksums) — update via
    # `portolan sync`, never hand-delete the directory.
    "cems-flood-labels": {
        "account": "imb0chd0dev",
        "container": "global",
        "project_prefix": "copernicus_ems/flood",
        "dirs": {"platinum": "platinum"},
    },
    # Combined flood-label corpus viewer (GitHub Pages, pages/cems-unosat/flood-labels/):
    # CEMS + UNOSAT in one Portolan catalog (pipelines/flood_labels/platinum.py).
    # Same scoping rule as cems-flood-labels: the platinum directory only.
    "flood-labels": {
        "account": "imb0chd0dev",
        "container": "global",
        "project_prefix": "flood_labels",
        "dirs": {"platinum": "platinum"},
    },
    # SEAS5 ENSO slides (GitHub Pages, ds-seas5-skill /enso/): ~730 MB of public
    # per-country SVG + PDF slides, read by the page straight from blob so the site
    # itself stays small. pipeline/sync_enso_slides.py writes the folder: one
    # <version>/ per upload (slides + _bundle.json of names, sizes, hashes) and
    # current.json. Until the site switches over it also holds the older flat
    # copy of the same slides. All of it is public. Same account, existing grant.
    "seas5-skill": {
        "account": "imb0chd0dev",
        "container": "projects",
        "project_prefix": "ds-seas5-skill",
        "dirs": {"enso-slides": "processed/enso_slides"},
    },
}

_SAS_HOURS = 24
# Reuse one credential across warm invocations (token caching handled by the SDK).
_CRED = DefaultAzureCredential()


def _mint(cfg: dict, tier: str) -> dict:
    account = cfg["account"]
    container = cfg["container"]
    platinum_dir = cfg["dirs"][tier]
    directory = f"{cfg['project_prefix']}/{platinum_dir}"

    now = datetime.now(timezone.utc)
    exp = now + timedelta(hours=_SAS_HOURS)
    svc = DataLakeServiceClient(
        f"https://{account}.dfs.core.windows.net", credential=_CRED
    )
    udk = svc.get_user_delegation_key(now, exp)
    sas = generate_directory_sas(
        account, container, directory,
        credential=udk,
        permission=DirectorySasPermissions(read=True, list=True),
        expiry=exp, start=now,
    )
    return {
        "account": account,
        "container": container,
        "base_url": f"https://{account}.blob.core.windows.net/{container}/{cfg['project_prefix']}",
        "platinum_dir": platinum_dir,
        "sas": sas,
        "mode": "delegation-platinum",
        "expires": parse_qs(sas).get("se", [None])[0],
    }


@app.route(route="token", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def token(req: func.HttpRequest) -> func.HttpResponse:
    app_id = req.params.get("app", "satellite-viewer")
    tier = req.params.get("tier", "prod")
    cfg = ALLOWLIST.get(app_id)
    if cfg is None or tier not in cfg["dirs"]:
        return func.HttpResponse(
            json.dumps({"error": "unknown app or tier", "app": app_id, "tier": tier}),
            status_code=400, mimetype="application/json",
        )
    try:
        body = _mint(cfg, tier)
    except Exception as e:  # noqa: BLE001 — surface a clean 503, log the detail
        logging.exception("user-delegation SAS mint failed")
        return func.HttpResponse(
            json.dumps({"error": "mint_failed", "detail": str(e)[:300]}),
            status_code=503, mimetype="application/json",
        )
    return func.HttpResponse(
        json.dumps(body),
        mimetype="application/json",
        headers={"Cache-Control": "no-store"},
    )
