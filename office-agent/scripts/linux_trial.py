"""Temporary, controller-only observation for the two arms of PR #2023."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

from scripts.linux_shards import STATIC, assets, digest, identity


def fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def version(*args: str) -> str:
    return subprocess.check_output([*args, "--version"], text=True).strip()


def git(*args: str) -> list[str]:
    return subprocess.check_output(["git", *args], text=True).split()


def pytest_configure(config: Any) -> None:
    if hasattr(config, "workerinput") or not config.option.numprocesses:
        return
    # Do not load the probe in child pytest invocations made by tests.
    if os.environ.get("PYTEST_PLUGINS") == __name__:
        del os.environ["PYTEST_PLUGINS"]
    config.pluginmanager.register(Recorder())


class Recorder:
    def __init__(self) -> None:
        self.collections: dict[str, str] = {}
        self.ids: list[str] = []
        self.events: list[tuple[object, ...]] = []

    def pytest_sessionstart(self, session: Any) -> None:
        subprocess.run(
            ["git", "diff", "--exit-code", "--name-only", "HEAD", "--", ".."], check=True
        )
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())["pull_request"]
        self.checkout = identity()
        self.head = event["head"]["sha"]
        self.event_base = event["base"]["sha"]
        base = self.checkout[2]
        parents = git("show", "-s", "--format=%P", "HEAD")
        print(
            f"Trial parents {parents}, event base {self.event_base}, plan base {base}", flush=True
        )
        if self.checkout[4:] != ["1", "full", ""] or event["base"]["ref"] != "main":
            raise ValueError("Wrong trial attempt, scope or target")
        if parents != [base, self.head]:
            raise ValueError("Checkout parents differ from the plan base and PR head")
        if git("rev-parse", "refs/remotes/origin/main") != [base]:
            raise ValueError("Main moved since planning")
        # The event can report the branch point. Only parent one is the coverage base.
        if self.event_base != base:
            if git("merge-base", "--all", base, self.head) != [self.event_base]:
                raise ValueError("Unexpected PR base metadata")
        packages = sorted((d.name, d.version) for d in importlib.metadata.distributions())
        self.environment = {
            "image": [os.environ[k] for k in ("ImageOS", "ImageVersion", "RUNNER_ARCH")],
            "host": [platform.release(), platform.machine(), os.cpu_count()],
            "python": sys.version,
            "packages": fingerprint(packages),
            "tools": [version(tool) for tool in ("node", "npm", "uv")],
            "locks": [
                digest(Path(p))
                for p in (
                    "uv.lock",
                    "frontend/package-lock.json",
                    "frontend/node_modules/.package-lock.json",
                )
            ],
            "static": fingerprint(assets(STATIC)),
        }
        self.sdk = os.environ.get("COSCRIBE_OPENXML_CHECK")

    def pytest_xdist_node_collection_finished(self, node: Any, ids: list[str]) -> None:
        self.collections[node.gateway.id] = fingerprint(ids)
        if not self.ids:
            self.ids = ids

    def pytest_runtest_logreport(self, report: Any) -> None:
        reason = getattr(report, "wasxfail", None)
        if report.skipped and reason is None:
            reason = report.longrepr[2]
        self.events.append(
            (
                report.nodeid,
                report.worker_id,
                report.rerun,
                report.when,
                report.outcome,
                hasattr(report, "wasxfail"),
                reason,
                report.duration,
            )
        )

    def pytest_sessionfinish(self, session: Any, exitstatus: int) -> None:
        if exitstatus:
            return
        sdk = None
        if self.sdk:
            sdk = {
                "version": version("dotnet"),
                "dll": digest(Path(self.sdk)),
                "inputs": fingerprint(
                    {
                        str(p): digest(p)
                        for p in Path("evals/runs/.fidelity-cache").glob("*/inputs/input.*")
                    }
                ),
            }
        record = {
            "identity": self.checkout,
            "head": self.head,
            "event_base": self.event_base,
            "plan": os.environ["PLAN"],
            "arm": os.environ["TRIAL_ARM"],
            "environment": self.environment,
            "sdk": sdk,
            "ids": self.ids,
            "workers": self.collections,
            "events": self.events,
        }
        with (Path(os.environ["RUNNER_TEMP"]) / "trial.json").open("x", encoding="utf-8") as f:
            json.dump(record, f)
