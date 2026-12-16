"""Saved workspace settings may narrow a chat's permissions, never widen them."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .network_access import MODES, reaches


def revision(env: dict[str, Any]) -> str:
    # A rename is shared metadata and does not change the working context.
    fields = {k: v for k, v in env.items() if k not in ("name", "id")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def _site_level(rules: dict[str, str], site: str) -> str:
    """Match the desktop browser's most specific domain before intersecting."""
    while site:
        if site in rules:
            return rules[site]
        site = site.partition(".")[2]
    return "ask"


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
    # Resolve parents first. An explicit ask below a blocked parent is an
    # exception, even though a top-level ask is just the default.
    result: dict[str, str] = {}
    for site in sorted(sites, key=len):
        level = min(_site_level(previous, site), _site_level(current, site), key=levels.index)
        if reaches(network, site) and (level != "ask" or _site_level(result, site) != "ask"):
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
