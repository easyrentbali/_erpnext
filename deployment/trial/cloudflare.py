"""Provision only the approved trial resources; never print provider secrets."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

from common import STATE, DEPLOYMENT_ENV, read_env, private_json, private_write, update_deployment, remove_deployment

NAME = "it03-accounting-trial"
PUBLIC_HOSTS = frozenset({"erpnext-trial.easyrentbali.com", "odoo-trial.easyrentbali.com", "itsaplan-trial.easyrentbali.com"})
HOSTS = {
    "erpnext-trial.easyrentbali.com": 18080,
    "odoo-trial.easyrentbali.com": 18069,
    "itsaplan-trial.easyrentbali.com": 18081,
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Cloudflare:
    def __init__(self):
        self.config = read_env(Path.home() / ".env")
        self.env = read_env(DEPLOYMENT_ENV, deployment=True)
        self.account = self.config["CLOUDFLARE_ACCOUNT_ID"]
        self.zone = self.config["CLOUDFLARE_ZONE_ID"]
        self.opener = urllib.request.build_opener(NoRedirect)
        self.receipt_path = STATE / "cloudflare/receipt.json"
        self.receipt = json.loads(self.receipt_path.read_text()) if self.receipt_path.exists() else {}

    def api(self, method: str, path: str, data=None):
        request = urllib.request.Request(
            "https://api.cloudflare.com/client/v4/" + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Authorization": "Bearer " + self.config["CLOUDFLARE_API_TOKEN"],
                     "Content-Type": "application/json"}, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Cloudflare {method} HTTP {exc.code}; response withheld") from None
        if not result.get("success"):
            codes = [item.get("code") for item in result.get("errors", [])]
            raise RuntimeError(f"Cloudflare {method} rejected, codes {codes}")
        return result.get("result")

    def save(self):
        private_json(self.receipt_path, {**self.receipt, "updated_at": datetime.now(timezone.utc).isoformat()})

    def publicize(self):
        """Remove Access only from this trial's three hosts.

        The named tunnel and DNS records remain intact. Other account Access
        applications are never enumerated for mutation beyond a readback.
        """
        root = f"accounts/{self.account}"
        apps = self.api("GET", root + "/access/apps?per_page=100")
        owned = [app for app in apps if app.get("domain") in PUBLIC_HOSTS and
                 app.get("name") == NAME + "-" + app["domain"].split(".")[0]]
        if len(owned) != 3:
            raise RuntimeError("Expected exactly the three owned trial Access applications")
        removed = []
        for app in owned:
            self.api("DELETE", root + "/access/apps/" + app["id"])
            removed.append({"id": app["id"], "domain": app["domain"], "name": app["name"]})
        tokens = self.api("GET", root + "/access/service_tokens")
        trial = [token for token in tokens if token.get("name") == NAME + "-acceptance"]
        for token in trial:
            self.api("DELETE", root + "/access/service_tokens/" + token["id"])
        remove_deployment({"CF_ACCESS_CLIENT_ID", "CF_ACCESS_CLIENT_SECRET", "ACCESS_ALLOWED_EMAIL"})
        self.receipt["public_mode"] = {"access_apps_removed": removed,
            "service_tokens_removed": [{"id": t["id"], "name": t["name"]} for t in trial],
            "tunnel_preserved": True, "dns_preserved": True}
        self.save()
        print(json.dumps({"public_hosts": sorted(PUBLIC_HOSTS), "access_apps_removed": len(removed),
                          "service_tokens_removed": len(trial), "tunnel_preserved": True}))

    def provision(self):
        zone = self.api("GET", f"zones/{self.zone}")
        if zone["name"] != "easyrentbali.com" or zone["account"]["id"] != self.account:
            raise RuntimeError("Cloudflare zone/account identity mismatch")
        self.receipt.update({"account_id": self.account, "zone_id": self.zone})
        root = f"accounts/{self.account}"
        tokens = self.api("GET", root + "/access/service_tokens")
        token = next((x for x in tokens if x["name"] == NAME + "-acceptance"), None)
        if token and not self.env.get("CF_ACCESS_CLIENT_SECRET"):
            raise RuntimeError("Existing automation token secret unavailable; preserve token and resolve ownership")
        if not token:
            token = self.api("POST", root + "/access/service_tokens",
                             {"name": NAME + "-acceptance", "duration": "720h"})
            update_deployment({"CF_ACCESS_CLIENT_ID": token["client_id"],
                               "CF_ACCESS_CLIENT_SECRET": token["client_secret"]})
        self.receipt["service_token_id"] = token["id"]
        self.save()

        providers = self.api("GET", root + "/access/identity_providers")
        otp = next((x["id"] for x in providers if x["type"] == "onetimepin"), None)
        if not otp:
            raise RuntimeError("Existing one-time-pin identity provider unavailable")
        apps = self.api("GET", root + "/access/apps?per_page=100")
        app_ids = dict(self.receipt.get("access_apps", {}))
        for hostname in HOSTS:
            app = next((x for x in apps if x.get("domain") == hostname), None)
            if app and app["name"] != NAME + "-" + hostname.split(".")[0]:
                raise RuntimeError("Hostname already belongs to another Access application")
            if not app:
                app = self.api("POST", root + "/access/apps", {
                    "name": NAME + "-" + hostname.split(".")[0], "domain": hostname,
                    "type": "self_hosted", "session_duration": "12h", "allowed_idps": [otp]})
            app_ids[hostname] = app["id"]
            self.receipt["access_apps"] = app_ids
            self.save()
            prefix = root + f"/access/apps/{app['id']}/policies"
            policies = self.api("GET", prefix)
            desired = [
                {"name": NAME + "-owner", "decision": "allow", "precedence": 1,
                 "include": [{"email": {"email": self.env["ACCESS_ALLOWED_EMAIL"]}}]},
                {"name": NAME + "-acceptance", "decision": "non_identity", "precedence": 2,
                 "include": [{"service_token": {"token_id": token["id"]}}]},
            ]
            for policy in desired:
                existing = next((x for x in policies if x["name"] == policy["name"]), None)
                if existing:
                    if existing["decision"] != policy["decision"] or existing["include"] != policy["include"]:
                        raise RuntimeError("Existing Access policy differs; preserve and inspect")
                else:
                    self.api("POST", prefix, policy)
            if any(x["name"] not in {p["name"] for p in desired} for x in policies):
                raise RuntimeError("Unexpected extra Access policy; preserve and inspect before DNS")

        tunnels = self.api("GET", root + "/cfd_tunnel?is_deleted=false&per_page=100")
        tunnel = next((x for x in tunnels if x["name"] == NAME), None)
        if not tunnel:
            tunnel = self.api("POST", root + "/cfd_tunnel", {"name": NAME, "config_src": "cloudflare"})
        self.receipt["tunnel_id"] = tunnel["id"]
        self.save()
        tunnel_root = root + f"/cfd_tunnel/{tunnel['id']}"
        token_value = self.api("GET", tunnel_root + "/token")
        private_write(STATE / "cloudflare/tunnel.token", token_value + "\n")
        update_deployment({"CF_TUNNEL_ID": tunnel["id"], "CF_TUNNEL_TOKEN": token_value})
        ingress = [{"hostname": host, "service": f"http://127.0.0.1:{port}"} for host, port in HOSTS.items()]
        self.api("PUT", tunnel_root + "/configurations", {"config": {"ingress": ingress + [{"service": "http_status:404"}]}})
        for host in HOSTS:
            path = f"zones/{self.zone}/dns_records"
            records = self.api("GET", path + "?name=" + urllib.parse.quote(host))
            desired = {"type": "CNAME", "name": host, "content": tunnel["id"] + ".cfargotunnel.com", "proxied": True, "ttl": 1}
            if records:
                if len(records) != 1 or any(records[0].get(k) != desired[k] for k in ["type", "content", "proxied"]):
                    raise RuntimeError("Existing DNS differs; preserve and inspect")
                record = records[0]
            else:
                record = self.api("POST", path, desired)
            self.receipt.setdefault("dns_records", {})[host] = record["id"]
            self.save()
        self.receipt["configuration_readback"] = self.api("GET", tunnel_root + "/configurations")
        self.save()
        print(json.dumps({"access_protected_hosts": list(HOSTS), "tunnel_name": NAME,
                          "receipt": str(self.receipt_path), "credentials": "private deployment env"}))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Manage the owned accounting trial tunnel")
    parser.add_argument("--access", action="store_true", help="explicitly provision owner-only Access; public mode is the default")
    args = parser.parse_args()
    if args.access:
        Cloudflare().provision()
    else:
        Cloudflare().publicize()
