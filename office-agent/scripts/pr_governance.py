"""Report GitHub ownership and closing links. Run from office-agent with gh authenticated."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import tomllib
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, cast

from scripts import pr_format

Record = dict[str, Any]
POLICY = Path(__file__).with_name("pr_labels.toml")
QUERY = """
query($owner:String!, $name:String!, $pr:Int!) {
  repository(owner:$owner, name:$name) {
    nameWithOwner defaultBranchRef { name }
    pullRequest(number:$pr) {
      number state author { __typename } body headRefOid baseRefName baseRefOid
      baseRef { target { oid } }
      labels(first:100) { totalCount nodes { name } }
      files(first:100) { totalCount nodes { path } }
      reviews(last:100) { totalCount nodes { id state updatedAt commit { oid } } }
      closingIssuesReferences(first:25) {
        totalCount nodes {
          repository { nameWithOwner } number state updatedAt subIssuesSummary { total completed }
          labels(first:100) { totalCount nodes { name } }
        }
      }
    }
    TARGETS
  }
}
"""


class Incomplete(Exception):
    """The observation needs a manual check or another read."""


def github(repo: str, number: int, targets: set[int]) -> Record:
    owner, name = repo.split("/")
    # Only bounded integers enter the document. No PR text or paths reach the shell or logs.
    fields = "\n".join(
        f"i{n}: issueOrPullRequest(number:{n}) {{ __typename ... on Issue {{ state updatedAt }} }}"
        for n in sorted(targets)
    )
    payload = {
        "query": QUERY.replace("TARGETS", fields),
        "variables": {"owner": owner, "name": name, "pr": number},
    }
    result = subprocess.run(
        ["gh", "api", "graphql", "--input", "-"],
        input=json.dumps(payload).encode(),
        capture_output=True,
        timeout=30,
    )
    data = json.loads(result.stdout)
    # A missing target can be private. Preserve the rest of the evidence if GitHub
    # returned a partial response with only these lookups missing.
    errors = data.get("errors", [])
    if (result.returncode and not errors) or any(
        e.get("type") != "NOT_FOUND"
        or e.get("path") not in [["repository", f"i{n}"] for n in targets]
        for e in errors
    ):
        raise Incomplete("Check gh authentication and GraphQL issue and PR read access.")
    return cast(Record, data["data"]["repository"])


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def nodes(connection: Record) -> list[Record]:
    rows: list[Record] = connection["nodes"]
    if len(rows) != connection["totalCount"] or None in rows:
        raise Incomplete("Incomplete API page. Inspect all pages and private links on GitHub.")
    return rows


def labels(item: Record) -> set[str]:
    return {row["name"].lower() for row in nodes(item["labels"])}


class Report:
    def __init__(self, number: int):
        self.data: Record = {"pr": number, "findings": []}

    def note(self, rule: str, repair: str) -> None:
        self.data["findings"].append({"rule": rule, "repair": repair})

    def declarations(self, issue: str, repo: str, bot: bool) -> tuple[set[int], set[int]]:
        closing: set[int] = set()
        related: set[int] = set()
        exception = False
        for match in pr_format.ISSUE_LINK.finditer(issue):
            if not match[1]:
                exception = True
                continue
            if match[2] and match[2].lower() != repo.lower():
                self.note("SCOPE", "Check cross-repository issue references manually.")
                continue
            digits = match[0].split("#")[-1]
            if len(digits) > 10 or not 0 < int(digits) < 2**31:
                self.note("TARGET", "Use a valid local issue number.")
                continue
            (closing if match[1].lower() == "closes" else related).add(int(digits))
        if exception and (closing or related):
            self.note("ISSUE", "Remove the conflicting none: declaration.")
        if not bot and not pr_format.ISSUE_LINK.search(issue):
            self.note(
                "ISSUE", "Name a task in Issue or explain a small exception with none: <why>."
            )
        if related and not closing and not re.search(r"\w", pr_format.ISSUE_LINK.sub("", issue)):
            self.note("PARTIAL", "Explain what remains open after this intermediate change.")
        self.data.update(declared=sorted(closing), related=sorted(related))
        return closing, related

    def classify(self, pr: Record, policy: Record, area: str) -> None:
        tags = labels(pr)
        owners = tags.intersection(policy["owners"])
        kinds = tags.intersection(policy["kinds"])
        bot = pr["author"]["__typename"] == "Bot"
        human = re.search(r"(?im)^contributor:[ \t]*human[ \t]*\r?$", area)
        contributor = "agent" if owners else "undeclared"
        self.data.update(
            owners=sorted(owners),
            kinds=sorted(kinds),
            contributor="bot" if bot else "human" if human else contributor,
        )
        if bot:
            return
        if len(owners) != (0 if human else 1):
            self.note(
                "OWNER", "Use one registered owner or Contributor: human in Area without one."
            )
        if not kinds:
            self.note("KIND", "Add a change label from " + ", ".join(policy["kinds"]) + ".")

    def check_topics(self, pr: Record, policy: Record) -> None:
        paths = [row["path"] for row in nodes(pr["files"])]
        topics = {
            t
            for t, patterns in policy["topics"].items()
            if any(fnmatchcase(p, pattern) for p in paths for pattern in patterns)
        }
        self.data["topics"] = sorted(labels(pr) & topics)
        if self.data["contributor"] != "bot" and topics and not self.data["topics"]:
            self.note("TOPIC", "Add a matching topic from " + ", ".join(sorted(topics)) + ".")

    def verify_links(
        self, data: Record, policy: Record, closing: set[int], missing: set[int]
    ) -> None:
        for n in sorted(missing):
            target = data[f"i{n}"]
            if not target:
                self.note("UNKNOWN", f"Cannot see #{n}. Check its number and issue read access.")
                continue
            if target["__typename"] != "Issue" or target["state"] != "OPEN":
                self.note("TARGET", f"#{n} is not an open issue. Choose the active scoped task.")
            if n in closing:
                self.note(
                    "LINK", f"#{n} is absent from closure. Check Development and the keyword."
                )
        for item in nodes(data["pullRequest"]["closingIssuesReferences"]):
            n = item["number"]
            if item["repository"]["nameWithOwner"].lower() != data["nameWithOwner"].lower():
                self.note("SCOPE", f"Verify cross-repository closure of #{n} in Development.")
                continue
            if n not in closing:
                self.note("EXTRA", f"GitHub lists #{n} for closure. Remove or declare it in Issue.")
            if item["state"] != "OPEN":
                self.note("TARGET", f"#{n} is already closed. Verify the intended task.")
            children = item["subIssuesSummary"]
            if children["total"] > children["completed"]:
                self.note("PARENT", f"#{n} has open children. Close the scoped child instead.")
            owners = set(self.data["owners"])
            if owners and labels(item).intersection(policy["owners"]) != owners:
                self.note("CLAIM", f"Reconcile the PR and #{n} owner labels with the planner.")

    def observe(self, repo: str, head: str, base: str) -> None:
        policy = tomllib.loads(POLICY.read_text(encoding="utf-8"))
        sources = [Path(p).read_text(encoding="utf-8") for p in (__file__, pr_format.__file__)]
        self.data["policy"] = digest([policy, *sources])
        number = self.data["pr"]
        data = github(repo, number, set())
        pr = data["pullRequest"]
        self.data.update(
            head=pr["headRefOid"],
            base=pr["baseRef"]["target"]["oid"],
            recorded_base=pr["baseRefOid"],
        )
        if (head and head != self.data["head"]) or (base and base != self.data["base"]):
            self.note("STALE", "The event head or base moved. Run again against current revisions.")
        if self.data["recorded_base"] != self.data["base"]:
            self.note("BASE", "The recorded base differs from the live branch. Check integration.")
        if pr["state"] != "OPEN" or pr["baseRefName"] != data["defaultBranchRef"]["name"]:
            self.note("SCOPE", "Check manually outside an open PR to the default branch.")
        section = pr_format.sections(pr["body"])
        self.classify(pr, policy, section.get("area", ""))
        closing, related = self.declarations(
            section.get("issue", ""), repo, self.data["contributor"] == "bot"
        )
        local = {
            i["number"]
            for i in nodes(pr["closingIssuesReferences"])
            if i["repository"]["nameWithOwner"].lower() == repo.lower()
        }
        self.data["closing"] = sorted(local)
        missing = (closing | related) - local
        if len(missing) > 15:
            raise Incomplete("Check more than 15 additional issue references manually.")
        if missing:
            # Fetch the PR alongside the targets so a concurrent edit cannot mix one
            # description with another set of closing relationships.
            data = github(repo, number, missing)
            if data["pullRequest"] != pr:
                self.note("STALE", "PR metadata changed during the read. Run the report again.")
                return
        # A long file or review list must not hide an unexpected parent closure.
        self.verify_links(data, policy, closing, missing)
        self.check_topics(pr, policy)
        nodes(pr["reviews"])
        self.data["metadata"] = digest(data)


def report(repo: str, number: int, head: str = "", base: str = "") -> Record:
    result = Report(number)
    try:
        result.observe(repo, head, base)
    except Incomplete as exc:
        result.note("UNKNOWN", str(exc))
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, AttributeError):
        result.note("UNKNOWN", "Incomplete inputs. Check gh access, the policy and API response.")
    rules = {row["rule"] for row in result.data["findings"]}
    result.data["status"] = (
        "unknown" if rules & {"STALE", "UNKNOWN", "SCOPE"} else "attention" if rules else "observed"
    )
    return result.data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    parser.add_argument("--repo", default="OICWS/Coscribe")
    parser.add_argument("--head", default="")
    parser.add_argument("--base", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = report(args.repo, args.pr, args.head, args.base)
    if args.json:
        print(json.dumps(result, sort_keys=True))
        return
    print(f"### PR #{args.pr} advisory report · {result['status']}\n")
    for key, value in result.items():
        if key not in {"findings", "pr", "status"}:
            print(f"- {key} `{value}`")
    for finding in result["findings"]:
        print(f"- **{finding['rule']}** {finding['repair']}")
    if not result["findings"]:
        print("- No advisory findings in this observation.")
    print("\nRecheck live metadata and integration before acceptance. See docs/workflow.md.")


if __name__ == "__main__":
    main()
