"""Saved workspace settings may narrow a chat's permissions, never widen them."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .network_access import ASK, MODES, needs_site_level, reaches, site_level


def revision(env: dict[str, Any]) -> str:
    # A rename is shared metadata and does not change the working context.
    fields = {k: v for k, v in env.items() if k not in ("name", "id")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def _network(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    if old == new:
        return old
    mode = min(old["mode"], new["mode"], key=MODES.index)
    domains = [
        domain
        for domain in dict.fromkeys(old["domains"] + new["domains"])
        if reaches(old, domain) and reaches(new, domain)
    ]
    if mode == "none" or (mode == "limited" and not domains):
        return {"mode": "none", "domains": []}
    network: dict[str, Any] = {"mode": mode, "domains": domains}
    previous, current = old.get("browser", {}), new.get("browser", {})
    levels = ("off", "ask", "allow")
    sites = previous.keys() | current.keys()
    if mode == "limited":
        # A permitted child may inherit a rule from outside the narrowed domain list.
        sites.update(domains)
    # Resolve parents first so children can override an inherited restriction.
    result: dict[str, str] = {}
    for site in sorted(sites, key=len):
        level = min(site_level(previous, site), site_level(current, site), key=levels.index)
        # Even if the parent's allow is pending, an explicit Ask still stops a
        # temporary grant for that parent from covering this site.
        explicit_ask = previous.get(site) == ASK or current.get(site) == ASK
        if reaches(network, site) and (explicit_ask or needs_site_level(result, site, level)):
            result[site] = level
    if result:
        network["browser"] = result
    return network


def restricted(old: dict[str, Any], saved: dict[str, Any]) -> dict[str, Any]:
    """The main folder stays attached to the chat. Other folders are revocable grants."""
    folders = old["folders"]
    return {
        "name": saved["name"],
        "folders": folders[:1] + [f for f in folders[1:] if f in saved["folders"][1:]],
        "network": _network(old["network"], saved["network"]),
        "secrets": [s for s in old["secrets"] if s in saved["secrets"]],
        "variables": {k: v for k, v in old["variables"].items() if k in saved["variables"]},
        **{k: old[k] and saved[k] for k in ("scripts", "commands", "unisolated")},
    }
