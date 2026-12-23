"""Publish the dashboard to the Power BI service (Microsoft Fabric) without Power BI Desktop.

1. Rebuilds the cloud copy of the project (powerbi_project.write_service_build): the same semantic model
   with its rows embedded in the Power Query code, so the service refreshes it with no gateway and no data
   source credentials, and the same report.
2. Signs in with a browser window (azure-identity InteractiveBrowserCredential, as in Microsoft's
   "Deploy Power BI projects" guide). Use a work or school account that can open app.powerbi.com.
3. Creates the semantic model and the report in the workspace, or updates them if they exist (Fabric REST
   API item definitions), binds the report to the model, refreshes the model and prints the report's address.

Nothing is stored unless --remember-sign-in is given (then the sign-in is cached, encrypted, in your Windows
profile). Use --dry-run to build and check the upload without signing in.

For layout-only changes use --report-only: it updates the report pages against the model already in the service,
with no model upload and no refresh. On a standard (shared capacity) license the service allows eight refreshes
of a model a day, API refreshes included. --check-data shows the model's row count and latest refresh without
starting one.

Usage, from the project root, after risk_model.py and forecast.py:
    .venv\\Scripts\\python.exe -I python\\deploy_service.py --dry-run
    .venv\\Scripts\\python.exe -I python\\deploy_service.py --workspace "My workspace"
    .venv\\Scripts\\python.exe -I python\\deploy_service.py --report-only --check-data
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import powerbi_project as pp  # noqa: E402

FABRIC = "https://api.fabric.microsoft.com/v1"
POWERBI = "https://api.powerbi.com/v1.0/myorg"
FABRIC_SCOPE = "https://api.fabric.microsoft.com/.default"
POWERBI_SCOPE = "https://analysis.windows.net/powerbi/api/.default"
DISPLAY_NAME = "SBA Credit Risk"


# ------------------------------------------------------------------ definition parts
def _parts(folder: Path, replace: dict[str, bytes] | None = None) -> list[dict]:
    """Every file of an item folder as an InlineBase64 definition part, with some files replaced."""
    replace = replace or {}
    parts = []
    for f in sorted(folder.rglob("*")):
        rel = f.relative_to(folder).as_posix()
        if f.is_dir() or rel.startswith(".pbi/") or rel.endswith("diagramLayout.json"):
            continue
        data = replace.get(rel, f.read_bytes())
        parts.append({"path": rel, "payload": base64.b64encode(data).decode("ascii"), "payloadType": "InlineBase64"})
    return parts


def _report_binding(model_id: str) -> bytes:
    """definition.pbir bound to the semantic model in the service (byConnection, as the API requires)."""
    return json.dumps({"$schema": pp.PBIR["definitionProperties"], "version": "4.0",
                       "datasetReference": {"byConnection": {"connectionString": f"semanticmodelid={model_id}"}}},
                      indent=2).encode("utf-8")


def build() -> tuple[Path, Path]:
    schema = {table: pp.column_types(csv_name) for table, csv_name, *_ in pp.TABLES}
    pp.write_parameter_tables()
    pp.check(schema)
    root = pp.write_service_build(schema)
    return root / f"{pp.NAME}.SemanticModel", root / f"{pp.NAME}.Report"


# ------------------------------------------------------------------ REST calls
class Service:
    def __init__(self, remember: bool):
        from azure.identity import InteractiveBrowserCredential, TokenCachePersistenceOptions
        options = {"cache_persistence_options": TokenCachePersistenceOptions(name="sba-credit-risk-deploy")} \
            if remember else {}
        # up to 15 minutes to finish signing in, multi-factor approval included
        self.credential = InteractiveBrowserCredential(timeout=900, **options)

    def _headers(self, scope: str) -> dict:
        return {"Authorization": f"Bearer {self.credential.get_token(scope).token}",
                "Content-Type": "application/json"}

    def call(self, method: str, url: str, body: dict | None = None, scope: str = FABRIC_SCOPE) -> dict | None:
        """One REST call; waits for long-running operations and returns the result body, if any."""
        r = requests.request(method, url, headers=self._headers(scope), json=body, timeout=300)
        if r.status_code == 202 and "Location" in r.headers and scope == FABRIC_SCOPE:
            return self._wait(r)
        if r.status_code >= 400:
            raise SystemExit(f"{method} {url} failed ({r.status_code}): {r.text[:2000]}")
        return r.json() if r.content and "json" in r.headers.get("Content-Type", "") else None

    def _wait(self, r: requests.Response) -> dict | None:
        location = r.headers["Location"]
        while True:
            time.sleep(int(r.headers.get("Retry-After", 3)))
            r = requests.get(location, headers=self._headers(FABRIC_SCOPE), timeout=120)
            state = r.json() if r.content else {}
            status = state.get("status")
            if status == "Succeeded":
                result = requests.get(location.rstrip("/") + "/result", headers=self._headers(FABRIC_SCOPE),
                                      timeout=120)
                return result.json() if result.status_code == 200 and result.content else None
            if status in ("Failed", "Undefined"):
                raise SystemExit(f"Operation failed: {json.dumps(state.get('error', state))[:2000]}")

    def pages(self, url: str) -> list[dict]:
        items = []
        while url:
            body = self.call("GET", url) or {}
            items += body.get("value", [])
            url = body.get("continuationUri")
        return items


def find_workspace(svc: Service, name: str) -> dict:
    spaces = svc.pages(f"{FABRIC}/workspaces")
    personal = name.strip().lower() in ("my workspace", "me")
    for ws in spaces:
        if (personal and ws.get("type") == "Personal") or ws.get("displayName") == name:
            return ws
    names = ", ".join(sorted(w.get("displayName", "?") for w in spaces)) or "none"
    raise SystemExit(f"Workspace {name!r} not found. Workspaces you can use: {names}.")


def upsert(svc: Service, ws: str, kind: str, parts: list[dict]) -> str:
    """Create the item, or update its definition if one with the same name exists; return its id."""
    collection = {"SemanticModel": "semanticModels", "Report": "reports"}[kind]
    existing = [i for i in svc.pages(f"{FABRIC}/workspaces/{ws}/{collection}") if i.get("displayName") == DISPLAY_NAME]
    if existing:
        item_id = existing[0]["id"]
        svc.call("POST", f"{FABRIC}/workspaces/{ws}/{collection}/{item_id}/updateDefinition",
                 {"definition": {"parts": parts}})
        print(f"  updated {kind} {DISPLAY_NAME!r} ({item_id})")
        return item_id
    created = svc.call("POST", f"{FABRIC}/workspaces/{ws}/{collection}",
                       {"displayName": DISPLAY_NAME, "definition": {"parts": parts}}) or {}
    item_id = created.get("id") or next(i["id"] for i in svc.pages(f"{FABRIC}/workspaces/{ws}/{collection}")
                                         if i.get("displayName") == DISPLAY_NAME)
    print(f"  created {kind} {DISPLAY_NAME!r} ({item_id})")
    return item_id


def find_item(svc: Service, ws: str, kind: str) -> str:
    """The id of an existing item named DISPLAY_NAME; stops if there is none."""
    collection = {"SemanticModel": "semanticModels", "Report": "reports"}[kind]
    for item in svc.pages(f"{FABRIC}/workspaces/{ws}/{collection}"):
        if item.get("displayName") == DISPLAY_NAME:
            return item["id"]
    raise SystemExit(f"{kind} {DISPLAY_NAME!r} is not in the workspace yet; run a full deploy first.")


def _powerbi_base(workspace: dict) -> str:
    return POWERBI if workspace.get("type") == "Personal" else f"{POWERBI}/groups/{workspace['id']}"


def check_data(svc: Service, workspace: dict, model_id: str) -> None:
    """Print the latest refresh and the LoanRisk row count (a DAX query); starts no refresh."""
    base = _powerbi_base(workspace)
    runs = (svc.call("GET", f"{base}/datasets/{model_id}/refreshes?$top=1", scope=POWERBI_SCOPE) or {}).get("value")
    if runs:
        print(f"  latest refresh: {runs[0].get('status')}, {runs[0].get('endTime') or runs[0].get('startTime')}")
    query = {"queries": [{"query": "EVALUATE ROW(\"rows\", COUNTROWS('LoanRisk'))"}],
             "serializerSettings": {"includeNulls": True}}
    r = requests.post(f"{base}/datasets/{model_id}/executeQueries", headers=svc._headers(POWERBI_SCOPE), json=query,
                      timeout=120)
    if r.status_code >= 400:
        print(f"  data check failed ({r.status_code}): {r.text[:500]}")
        return
    rows = r.json()["results"][0]["tables"][0]["rows"][0].get("[rows]")
    print(f"  data check: LoanRisk has {rows} rows" + ("" if rows else " (the model needs a refresh)"))


def refresh(svc: Service, workspace: dict, model_id: str) -> None:
    base = _powerbi_base(workspace)
    svc.call("POST", f"{base}/datasets/{model_id}/refreshes", {"notifyOption": "NoNotification"}, scope=POWERBI_SCOPE)
    while True:
        time.sleep(5)
        runs = (svc.call("GET", f"{base}/datasets/{model_id}/refreshes?$top=1", scope=POWERBI_SCOPE) or {}).get("value")
        status = runs[0].get("status") if runs else "Unknown"
        if status == "Completed":
            print("  refreshed the semantic model")
            return
        if status in ("Failed", "Disabled", "Cancelled"):
            raise SystemExit(f"Refresh {status.lower()}: {runs[0].get('serviceExceptionJson', '')[:2000]}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish the dashboard to the Power BI service.")
    parser.add_argument("--workspace", default="My workspace", help="workspace name (default: My workspace)")
    parser.add_argument("--dry-run", action="store_true", help="build and check the upload, without signing in")
    parser.add_argument("--remember-sign-in", action="store_true",
                        help="cache the sign-in (encrypted, in your Windows profile) for later deploys")
    parser.add_argument("--report-only", action="store_true",
                        help="update only the report pages: no model upload and no refresh (layout changes)")
    parser.add_argument("--check-data", action="store_true",
                        help="show the model's row count and latest refresh, without refreshing")
    args = parser.parse_args()
    model_dir, report_dir = build()
    model_parts = _parts(model_dir)
    report_parts = _parts(report_dir, {"definition.pbir": _report_binding("00000000-0000-0000-0000-000000000000")})
    size = sum(len(p["payload"]) for p in model_parts + report_parts) / 1e6
    print(f"cloud copy: semantic model {len(model_parts)} files, report {len(report_parts)} files, {size:.1f} MB to upload")
    if args.dry_run:
        return 0
    svc = Service(args.remember_sign_in)
    workspace = find_workspace(svc, args.workspace)
    print(f"workspace: {workspace.get('displayName')} ({workspace.get('type')})")
    if args.report_only:
        model_id = find_item(svc, workspace["id"], "SemanticModel")
        print(f"  using SemanticModel {DISPLAY_NAME!r} ({model_id}) as it is: not uploaded, not refreshed")
    else:
        model_id = upsert(svc, workspace["id"], "SemanticModel", model_parts)
        refresh(svc, workspace, model_id)
    if args.check_data:
        check_data(svc, workspace, model_id)
    report_id = upsert(svc, workspace["id"], "Report",
                       _parts(report_dir, {"definition.pbir": _report_binding(model_id)}))
    group = "me" if workspace.get("type") == "Personal" else workspace["id"]
    print(f"report: https://app.powerbi.com/groups/{group}/reports/{report_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
