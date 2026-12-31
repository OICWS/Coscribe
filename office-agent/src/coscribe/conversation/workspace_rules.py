"""Edit one confirmed permission in settings.json without accepting other workspace files."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path, PureWindowsPath
from typing import Any
from uuid import uuid4

from .. import tools
from .workspace_folder import COSCRIBE_DIR, RuleSnapshot, WorkspaceTrust, rule_snapshot
from .workspace_memory import MemoryConflict
from .workspace_permissions import _MAX_RULES, _ORDER, WorkspacePermissions

_DETAILS = "coscribeRuleDetails"
_CHANGED = "Workspace rules or files changed. Review the workspace before saving."
_INVALID = "Review settings.json before editing rules."
_ALLOWED = re.compile(r"(Write|Edit|MultiEdit)(?:\(([^()]+)\))?")


def _supported(rule: str) -> bool:
    # These are the file tools which actually ask for approval. Edit is a family.
    match = _ALLOWED.fullmatch(rule)
    if not match:
        return False
    argument = match[2]
    if argument is None:
        return True
    if len(argument) > 500 or (os.name == "nt" and argument.lower() != argument):
        return False
    return all(
        re.fullmatch(r"\w[\w. -]{0,99}", part)
        and part[-1] not in ". "
        and not PureWindowsPath(part).is_reserved()
        for part in argument.removesuffix("/**").split("/")
    )


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(_INVALID)
    return result


def _settings(snapshot: RuleSnapshot) -> dict[str, Any]:
    if snapshot.settings is None:
        return {}
    data = json.loads(snapshot.settings.decode(), object_pairs_hook=_unique)
    if not isinstance(data, dict) or not isinstance(data.get(_DETAILS, {}), dict):
        raise ValueError(_INVALID)
    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict) or any(
        not isinstance(permissions.get(verdict, []), list) for verdict in _ORDER
    ):
        raise ValueError(_INVALID)
    return data


def _key(verdict: str, rule: str) -> str:
    return hashlib.sha256(f"{verdict}\0{rule}".encode()).hexdigest()


def _rows(data: dict[str, Any], folder: Path, editable: bool) -> list[dict[str, Any]]:
    # Only permissions listed by the execution engine exist here. Metadata cannot add one.
    rows = []
    seen = set()
    for verdict, rules in WorkspacePermissions(data, folder).listed().items():
        counts = Counter(rules)
        for i, rule in enumerate(rules):
            key = _key(verdict, rule)
            unique = counts[rule] == 1
            details = data.get(_DETAILS, {}).get(key, {}) if unique else {}
            if not isinstance(details, dict):
                raise ValueError(_INVALID)
            default = key[:32] if unique else _key(key, str(i))[:32]
            ident = details.get("id", default)
            description = details.get("description", "")
            if (
                not isinstance(ident, str)
                or not re.fullmatch("[0-9a-f]{32}", ident)
                or ident in seen
                or not isinstance(description, str)
            ):
                raise ValueError(_INVALID)
            seen.add(ident)
            rows.append(
                {
                    "id": ident,
                    "verdict": verdict,
                    "rule": rule,
                    "description": description,
                    "editable": editable and unique and _supported(rule),
                }
            )
    return rows


class WorkspaceRules:
    def __init__(self, state_dir: Path, folder: Path) -> None:
        self._folder = folder.resolve(strict=True)
        self._identity = self._folder.stat()
        self._trust = WorkspaceTrust(state_dir)
        self._path = self._folder / COSCRIBE_DIR / "settings.json"

    def _snapshot(self, *, settings_override: bytes | None = None) -> RuleSnapshot:
        if self._folder.resolve() != self._folder or not os.path.samestat(
            self._folder.stat(), self._identity
        ):
            raise MemoryConflict(_CHANGED)
        return rule_snapshot(self._folder, settings_override=settings_override)

    def _view(self, snapshot: RuleSnapshot, data: dict[str, Any]) -> dict[str, Any]:
        permissions = data.get("permissions", {})
        identity = f"{self._folder}\0{self._identity.st_dev}:{self._identity.st_ino}"
        accepted = self._trust.trusted(self._folder, snapshot.current)
        # Rules that outlived their file (0108) are not replaced by one saved here unseen.
        unused = not snapshot.current and not self._trust.limits(self._folder)
        # A removal from an overfull list could activate a previously ignored permission.
        editable = (
            (accepted or unused)
            and all(len(permissions.get(key, [])) <= _MAX_RULES for key in ("ask", "allow"))
            and os.access(
                self._path.parent if self._path.parent.exists() else self._folder, os.W_OK | os.X_OK
            )
        )
        return {
            "revision": _key(identity, snapshot.current),
            "editable": editable,
            "windows": os.name == "nt",
            "rules": _rows(data, self._folder, editable),
        }

    def view(self) -> dict[str, Any]:
        snapshot = self._snapshot()
        return self._view(snapshot, _settings(snapshot))

    def save(
        self, expected_revision: str, id: str | None, rule: str, verdict: str, description: str
    ) -> dict[str, Any]:
        if not _supported(rule) or verdict not in _ORDER:
            raise ValueError("Choose a supported file tool and a relative file or folder scope.")
        if len(description) > 500:
            raise ValueError("Keep the description within 500 characters.")
        return self._change(expected_revision, id, (rule, verdict, description))

    def remove(self, expected_revision: str, id: str) -> dict[str, Any]:
        return self._change(expected_revision, id, None)

    def _change(
        self, expected: str, ident: str | None, change: tuple[str, str, str] | None
    ) -> dict[str, Any]:
        with tools.document_files.reserve_files(self._path):
            before = self._snapshot()
            data = _settings(before)
            view = self._view(before, data)
            if view["revision"] != expected:
                raise MemoryConflict(_CHANGED)
            if not view["editable"]:
                raise PermissionError("Review the workspace settings before editing rules.")
            permissions = data.setdefault("permissions", {})
            details = data.setdefault(_DETAILS, {})
            metadata = {}
            same_list = False
            position = 0
            if ident is not None:
                old = next((row for row in view["rules"] if row["id"] == ident), None)
                if not old or not old["editable"]:
                    raise ValueError("This rule cannot be edited here.")
                group = permissions[old["verdict"]]
                position = next(
                    i
                    for i, item in enumerate(group)
                    if isinstance(item, str) and item.strip() == old["rule"]
                )
                del group[position]
                same_list = change is not None and old["verdict"] == change[1]
                metadata = details.pop(_key(old["verdict"], old["rule"]), {})
            if change is not None:
                rule, verdict, description = change
                group = permissions.setdefault(verdict, [])
                key = _key(verdict, rule)
                if key in details or any(isinstance(r, str) and r.strip() == rule for r in group):
                    raise ValueError("This rule already exists.")
                if verdict != "deny" and len(group) >= _MAX_RULES:
                    raise ValueError("This list has reached its rule limit.")
                group.insert(position if same_list else len(group), rule)
                details[key] = {**metadata, "id": ident or uuid4().hex, "description": description}
            updated = (
                json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
            ).encode()
            self._commit(before, updated)
            return self.view()

    def _commit(self, before: RuleSnapshot, updated: bytes) -> None:
        plan = self._snapshot(settings_override=updated)
        if plan.current != before.current or plan.settings != before.settings:
            raise MemoryConflict(_CHANGED)

        def fill(stage: Path) -> None:
            stage.write_bytes(updated)
            if self._snapshot(settings_override=updated) != plan:
                raise MemoryConflict(_CHANGED)

        self._path.parent.mkdir(exist_ok=True)
        try:
            tools.document_files.publish_file(
                tools.document_files.state_path(self._folder, self._path),
                fill,
                expected=hashlib.sha256(before.settings).digest()
                if before.settings is not None
                else None,
                create_only=before.settings is None,
            )
            after = self._snapshot()
            if after.current != plan.proposed or after.settings != updated:
                raise MemoryConflict(_CHANGED)
            self._trust.accept(self._folder, expected=plan.proposed)
            if self._snapshot() != after:
                raise MemoryConflict(_CHANGED)
        except ValueError as exc:
            raise MemoryConflict(_CHANGED) from exc
