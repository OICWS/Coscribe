"""Named environments (runtime/environments.py): what an environment holds and refuses, which
conversation uses which, and the move of each conversation's own settings into environments."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from coscribe.runtime import (
    DEFAULT_ENVIRONMENT,
    EnvironmentRefused,
    Environments,
    NetworkAccess,
    SessionEnvironments,
)
from coscribe.tools.exec import CapabilityOff, require_capability


def _refusal(
    environments: Environments, fields: dict[str, Any], known: frozenset[str] = frozenset()
) -> str:
    with pytest.raises(EnvironmentRefused) as raised:
        environments.create({"name": "E", **fields}, set(known))
    return str(raised.value)


def test_every_conversation_uses_default_until_it_chooses_another(tmp_path: Path) -> None:
    environments = Environments(tmp_path)
    reports = environments.create({"name": "Reports", "variables": {"MODE": "fast"}}, set())

    environments.assign("t1", reports["id"])

    assert environments.environment_of("t1") == reports["id"]
    assert environments.environment_of("t2") == environments.environment_of(None) == "default"
    assert SessionEnvironments(tmp_path).get("t1")["variables"] == {"MODE": "fast"}
    assert SessionEnvironments(tmp_path).get("t2") == {"variables": {}, "secrets": []}
    assert NetworkAccess(tmp_path).get("t2") == {"mode": "limited", "domains": ["*"]}
    assert [(e["name"], e["used_by"]) for e in environments.all()] == [
        ("Default", 0),
        ("Reports", 1),
    ]


def test_deleting_an_environment_moves_its_conversations_to_default_which_stays(
    tmp_path: Path,
) -> None:
    environments = Environments(tmp_path)
    doomed = environments.create({"name": "Doomed"}, set())
    environments.assign("t1", doomed["id"])

    assert environments.delete(doomed["id"]) == ["t1"]
    assert environments.environment_of("t1") == DEFAULT_ENVIRONMENT
    with pytest.raises(EnvironmentRefused, match="Default can't be deleted"):
        environments.delete(DEFAULT_ENVIRONMENT)
    with pytest.raises(KeyError):
        environments.delete(doomed["id"])
    with pytest.raises(KeyError):
        environments.assign("t1", doomed["id"])


def test_what_an_environment_refuses(tmp_path: Path) -> None:
    environments = Environments(tmp_path)
    environments.create({"name": "Taken"}, set())

    assert _refusal(environments, {"name": " "}) == (
        "Give the environment a name of up to 60 characters."
    )
    assert _refusal(environments, {"name": "taken"}) == (
        "There is already an environment named Taken."
    )
    assert _refusal(environments, {"variables": []}) == (
        "variables must be a map of names to text values."
    )
    assert _refusal(environments, {"variables": {f"V{i}": "1" for i in range(101)}}) == (
        "At most 100 variables."
    )
    assert _refusal(environments, {"variables": {"bad name": "1"}}) == (
        "'bad name' isn't a variable name: letters, digits and underscores."
    )
    assert _refusal(environments, {"variables": {"X": "y" * 4097}}) == (
        "The value of X is longer than 4096 characters."
    )
    assert _refusal(environments, {"secrets": "AB"}) == "secrets must be a list of secret names."
    assert _refusal(environments, {"secrets": ["A", "B", "C"]}, frozenset({"C"})) == (
        "No such secret: A, B."
    )
    assert _refusal(environments, {"variables": {"A": "1"}, "secrets": ["A"]}, frozenset("A")) == (
        "A is both a variable and a secret; keep one."
    )
    assert "isn't an existing folder" in _refusal(environments, {"folders": [str(tmp_path / "x")]})
    assert "Limited needs at least one domain" in _refusal(
        environments, {"network": {"mode": "limited", "domains": []}}
    )
    assert _refusal(environments, {"commands": "yes"}) == "commands must be true or false."
    assert [e["name"] for e in environments.all()] == ["Default", "Taken"]


def test_an_edit_keeps_the_fields_it_does_not_name(tmp_path: Path) -> None:
    environments = Environments(tmp_path)
    made = environments.create(
        {"name": "Mine", "folders": [str(tmp_path)], "variables": {"LABEL": "名称"}}, set()
    )

    changed = environments.update(made["id"], {"commands": False}, set())

    assert changed["folders"] == [str(tmp_path)] and changed["variables"] == {"LABEL": "名称"}
    assert changed["commands"] is False
    assert "名称" in (tmp_path / "environments.json").read_bytes().decode("utf-8")
    assert not list(tmp_path.glob("*.tmp"))


def test_an_unreadable_file_leaves_only_default(tmp_path: Path) -> None:
    (tmp_path / "environments.json").write_text("{not json", encoding="utf-8")
    assert [e["id"] for e in Environments(tmp_path).all()] == ["default"]
    (tmp_path / "environments.json").write_text(
        json.dumps(
            {"environments": {"e1": {"name": "Odd", "network": "x"}}, "threads": {"t1": "gone"}}
        ),
        encoding="utf-8",
    )
    odd = Environments(tmp_path).get("e1")
    assert odd is not None and odd["network"] == {"mode": "limited", "domains": ["*"]}
    assert Environments(tmp_path).environment_of("t1") == "default"


def test_an_environment_turns_off_what_settings_allow_but_never_turns_on_more(
    tmp_path: Path,
) -> None:
    environments = Environments(tmp_path)
    no_scripts = environments.create({"name": "No scripts", "scripts": False}, set())
    environments.assign("t1", no_scripts["id"])

    with pytest.raises(CapabilityOff, match=r"environment \(No scripts\) doesn't allow scripts"):
        require_capability(tmp_path, "scripts", "t1")
    require_capability(tmp_path, "scripts", "t2")
    with pytest.raises(CapabilityOff, match="Settings › Capabilities"):
        require_capability(tmp_path, "commands", "t2")


def test_a_folder_allowed_on_default_makes_an_environment_and_on_another_joins_it(
    tmp_path: Path,
) -> None:
    environments = Environments(tmp_path)
    environments.create({"name": "Invoices"}, set())

    environments.add_folders("t1", ["/a", "/b"], "Invoices")
    own = environments.environment_of("t1")
    environments.add_folders("t1", ["/a", "/b", "/c"], "ignored")

    assert environments.environment_of("t1") == own != DEFAULT_ENVIRONMENT
    assert environments.for_thread(None)["folders"] == []
    assert environments.for_thread("t1")["name"] == "Invoices (2)"
    assert environments.for_thread("t1")["folders"] == ["/a", "/b", "/c"]


def test_the_move_groups_conversations_with_the_same_settings_and_runs_once(
    tmp_path: Path,
) -> None:
    environments = Environments(tmp_path)
    same = {"folders": ["/shared"]}
    environments.migrate(
        {
            "t1": same,
            "t2": dict(same),
            "t3": {"network": {"mode": "none", "domains": []}},
            "t4": {"network": {"mode": "limited", "domains": ["*"]}},
        },
        {"t1": "  A   long\n title  ", "t3": "A long title"},
    )
    environments.migrate({"t5": same}, {})

    named = {e["name"]: e for e in environments.all()}
    assert sorted(named) == ["A long title", "A long title (2)", "Default"]
    assert named["A long title"]["used_by"] == 2
    assert environments.environment_of("t3") == named["A long title (2)"]["id"]
    assert environments.environment_of("t4") == environments.environment_of("t5") == "default"


def test_forgetting_a_conversation_drops_its_chat_only_folders_whatever_its_environment(
    tmp_path: Path,
) -> None:
    environments = Environments(tmp_path)
    reports = environments.create({"name": "Reports"}, set())
    environments.assign("t1", reports["id"])
    environments.allow_for_thread("t1", str(tmp_path / "Contracts"), "read")

    environments.forget_thread("t1")

    assert environments.thread_folders("t1") == {}
    assert environments.all_thread_folders() == []


def test_a_folder_that_holds_home_is_too_broad(monkeypatch: pytest.MonkeyPatch) -> None:
    home = Path("/srv/users/collins")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    assert Environments.too_broad(Path("/srv/users"))
    assert Environments.too_broad(home)
    assert Environments.too_broad(Path("/"))
    assert not Environments.too_broad(home / "Contracts")
    assert not Environments.too_broad(Path("/srv/other"))


def test_a_site_keeps_the_browser_level_chosen_for_it(tmp_path: Path) -> None:
    environments = Environments(tmp_path)
    network = {
        "mode": "limited",
        "domains": ["example.com"],
        "browser": {
            "https://www.example.com/a": "allow",
            "docs.example.com": "ask",
            "unrelated.org": "ask",
            "b.org": "off",
        },
    }
    env = environments.create({"name": "Sites", "network": network}, set())
    assert env["network"] == {
        "mode": "limited",
        "domains": ["example.com"],
        "browser": {
            "example.com": "allow",
            "docs.example.com": "ask",
            "unrelated.org": "ask",
            "b.org": "off",
        },
    }
    assert (
        "browser"
        not in environments.create(
            {"name": "Off", "network": {**network, "mode": "none", "domains": []}}, set()
        )["network"]
    )
    assert "needs a browser level" in _refusal(
        environments, {"network": {"mode": "full", "domains": [], "browser": {"a.com": "yes"}}}
    )
    assert "isn't a site" in _refusal(
        environments, {"network": {"mode": "full", "domains": [], "browser": {"*": "allow"}}}
    )


@pytest.mark.parametrize("parent", ["allow", "off"])
def test_resetting_a_site_to_ask_overrides_its_parent_in_a_pending_chat(
    tmp_path: Path, parent: str
) -> None:
    envs = Environments(tmp_path)
    rules = {"example.com": parent, "mail.example.com": "allow", "other.org": "off"}
    old = {"mode": "limited", "domains": ["example.com"], "browser": rules}
    env = envs.create({"name": "Mail", "network": old}, set())["id"]
    envs.assign("chat", env)
    new = {"mode": "full", "browser": rules}
    envs.update(env, {"network": new}, set(), chats={"chat"})
    envs.set_browser_level("chat", "mail.example.com", "ask")

    reopened = Environments(tmp_path)
    expected = {"example.com": parent, "mail.example.com": "ask"}
    assert reopened.get(env)["network"]["browser"] == {**expected, "other.org": "off"}
    assert reopened.for_thread("chat")["network"] == {**old, "browser": expected}
    with pytest.raises(EnvironmentRefused, match="outside"):
        reopened.set_browser_level("chat", "other.org", "ask")


@pytest.mark.parametrize("through", ["the workspace", "the prompt"])
def test_a_chosen_ask_holds_whatever_its_parent_is_set_to_later(
    tmp_path: Path, through: str
) -> None:
    from coscribe.runtime import NetworkGuard
    from coscribe.runtime.network_access import site_level

    envs = Environments(tmp_path)
    env = envs.create({"name": "Mail", "network": {"mode": "full"}}, set())["id"]
    envs.assign("chat", env)
    chosen = {"mail.example.com": "ask", "example.com": "allow"}
    for site, level in chosen.items():
        # Each is saved on its own, with a restart in between.
        envs = Environments(tmp_path)
        if through == "the prompt":
            envs.set_browser_level("chat", site, level)
        else:
            # The editor saves what it was given and the change.
            kept = envs.get(env)["network"].get("browser", {})
            network = {"mode": "full", "browser": {**kept, site: level}}
            envs.update(env, {"network": network}, set())

    assert Environments(tmp_path).get(env)["network"]["browser"] == chosen
    levels = NetworkGuard(tmp_path, "chat").browser_levels()
    assert levels == chosen
    assert site_level(levels, "inbox.mail.example.com") == "ask"


def test_a_site_nobody_chose_a_level_for_follows_its_parent(tmp_path: Path) -> None:
    envs = Environments(tmp_path)
    network = {"mode": "limited", "domains": ["example.com", "mail.example.com"]}
    env = envs.create({"name": "Mail", "network": network}, set())
    assert env["network"] == network
    envs.assign("chat", env["id"])
    envs.set_browser_level("chat", "example.com", "allow")
    assert envs.get(env["id"])["network"]["browser"] == {"example.com": "allow"}


def test_always_allow_adds_the_site_to_the_conversations_workspace_only(tmp_path: Path) -> None:
    environments = Environments(tmp_path)
    listed = environments.create(
        {"name": "Listed", "network": {"mode": "limited", "domains": ["example.com"]}}, set()
    )
    environments.assign("t1", listed["id"])

    assert environments.set_browser_level("t1", "https://docs.example.com/x", "allow") == (
        "docs.example.com"
    )
    with pytest.raises(EnvironmentRefused, match="outside the sites Listed may reach"):
        environments.set_browser_level("t1", "other.org", "allow")
    assert environments.for_thread("t1")["network"]["browser"] == {"docs.example.com": "allow"}
    assert "browser" not in environments.for_thread("t2")["network"]

    environments.set_browser_level("t1", "docs.example.com", "ask")
    assert environments.for_thread("t1")["network"]["browser"] == {"docs.example.com": "ask"}


def test_the_global_list_moves_into_each_workspace_that_reaches_the_site(tmp_path: Path) -> None:
    environments = Environments(tmp_path)
    environments.create(
        {
            "name": "Listed",
            "network": {
                "mode": "limited",
                "domains": ["example.com"],
                "browser": {"example.com": "off"},
            },
        },
        set(),
    )
    environments.create({"name": "Offline", "network": {"mode": "none", "domains": []}}, set())

    assert environments.import_browser_sites(["example.com", "news.org", "not a site"]) == 2
    levels = {e["name"]: e["network"].get("browser") for e in environments.all()}
    # Default reaches any site; Listed keeps its own choice and doesn't list news.org.
    assert levels == {
        "Default": {"example.com": "allow", "news.org": "allow"},
        "Listed": {"example.com": "off"},
        "Offline": None,
    }


def test_a_folder_taken_off_allowed_folders_leaves_every_workspace(tmp_path: Path) -> None:
    environments = Environments(tmp_path / "state")
    main = str(tmp_path / "main")
    environments.use_folder("t1", str(tmp_path / "gone"), main, "Work")
    environments.use_folder("t1", str(tmp_path / "kept"), main, "Work")

    # Another spelling of the same folder still takes it off; the main folder never goes.
    environments.drop_folders({str(tmp_path / "x" / ".." / "gone"), main})

    assert environments.for_thread("t1")["folders"] == [main, str(tmp_path / "kept")]


def test_using_a_folder_from_default_gives_the_conversation_its_own_workspace(
    tmp_path: Path,
) -> None:
    environments = Environments(tmp_path / "state")

    environments.use_folder("t1", str(tmp_path / "shared"), str(tmp_path / "main"), "shared")

    assert environments.environment_of("t1") != DEFAULT_ENVIRONMENT
    assert (
        environments.for_thread("t2")["folders"] == environments.get(DEFAULT_ENVIRONMENT)["folders"]
    )
    assert str(tmp_path / "shared") not in environments.for_thread("t2")["folders"]


def test_revoking_then_expanding_does_not_restore_access_until_apply(tmp_path: Path):
    first, second, extra = tmp_path / "first", tmp_path / "second", tmp_path / "extra"
    for folder in (first, second, extra):
        folder.mkdir()
    envs = Environments(tmp_path)
    chats = {"a", "b"}
    initial = {"folders": [str(first), str(extra)], "secrets": ["KEY"], "unisolated": True}
    env = envs.create({"name": "Shared", **initial}, {"KEY"})["id"]
    for chat in chats:
        envs.assign(chat, env)
    envs.update(
        env,
        {
            "folders": [str(second)],
            "scripts": False,
            "commands": False,
            "unisolated": False,
            "secrets": [],
            "network": {"mode": "none"},
        },
        set(),
        chats=chats,
    )
    envs.update(
        env,
        {
            **initial,
            "folders": [str(second), str(extra)],
            "scripts": True,
            "commands": True,
            "network": {"mode": "full"},
        },
        {"KEY"},
        chats=chats,
    )
    for chat in chats:
        old = Environments(tmp_path).for_thread(chat)
        assert old["folders"] == [str(first)]
        assert not old["scripts"] and not old["commands"] and not old["unisolated"]
        assert not old["secrets"] and old["network"]["mode"] == "none"
    envs.assign("a", env)
    assert envs.for_thread("a")["scripts"]
    assert not envs.for_thread("b")["scripts"]


def test_explicit_login_grant_leaves_unrelated_folder_change_pending(tmp_path: Path):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    envs = Environments(tmp_path)
    env = envs.create({"name": "Shared", "folders": [str(first)]}, set())["id"]
    for chat in ("a", "b"):
        envs.assign(chat, env)
    envs.update(env, {"folders": [str(second)]}, set(), chats={"a", "b"})
    envs.give_secret("a", "LOGIN")
    assert SessionEnvironments(tmp_path).get("a")["secrets"] == ["LOGIN"]
    assert SessionEnvironments(tmp_path).get("b")["secrets"] == []
    assert envs.for_thread("a")["folders"] == [str(first)]
    assert envs.get(env)["folders"] == [str(second)]


def test_explicit_browser_grant_survives_restart_without_applying_other_changes(tmp_path: Path):
    from coscribe.runtime import NetworkGuard

    envs = Environments(tmp_path)
    limited = {"mode": "limited", "domains": ["example.com"]}
    env = envs.create({"name": "Shared", "network": limited}, set())["id"]
    for chat in ("a", "b"):
        envs.assign(chat, env)
    envs.update(
        env, {"folders": [str(tmp_path)], "network": {"mode": "full"}}, set(), chats={"a", "b"}
    )
    envs.set_browser_level("a", "docs.example.com", "allow")
    assert NetworkGuard(tmp_path, "a").browser_levels() == {"docs.example.com": "allow"}
    assert NetworkGuard(tmp_path, "b").browser_levels() == {}
    assert Environments(tmp_path).for_thread("a")["folders"] == []
    with pytest.raises(EnvironmentRefused):
        envs.set_browser_level("a", "unrelated.org", "allow")
    envs.set_browser_level("a", "docs.example.com", "ask")
    assert NetworkGuard(tmp_path, "a").browser_levels() == {"docs.example.com": "ask"}


@pytest.mark.parametrize("reverse", [False, True])
def test_workspace_intersects_inherited_browser_rules(tmp_path: Path, reverse: bool):
    envs = Environments(tmp_path)
    parent = {"example.com": "allow"}
    exception = {"example.com": "off", "docs.example.com": "allow"}
    old, new = (parent, exception) if reverse else (exception, parent)
    env = envs.create({"name": "Shared", "network": {"mode": "full", "browser": old}}, set())["id"]
    envs.assign("chat", env)
    envs.update(env, {"network": {"mode": "full", "browser": new}}, set(), chats={"chat"})
    assert Environments(tmp_path).for_thread("chat")["network"]["browser"] == exception


def test_narrowed_domain_keeps_inherited_browser_restriction(tmp_path: Path):
    envs = Environments(tmp_path)
    rules = {"example.com": "off"}
    env = envs.create({"name": "Shared", "network": {"mode": "full", "browser": rules}}, set())[
        "id"
    ]
    envs.assign("chat", env)
    limited = {"mode": "limited", "domains": ["docs.example.com"], "browser": rules}
    envs.update(env, {"network": limited}, set(), chats={"chat"})
    assert envs.for_thread("chat")["network"]["browser"] == {"docs.example.com": "off"}


def test_pending_workspace_keeps_ask_when_parent_allow_is_not_applied(tmp_path: Path):
    envs = Environments(tmp_path)
    env = envs.create({"name": "Shared"}, set())["id"]
    envs.assign("chat", env)
    rules = {"example.com": "allow", "mail.example.com": "ask"}
    network = {"mode": "limited", "domains": ["*"], "browser": rules}
    envs.update(env, {"network": network}, set(), chats={"chat"})

    # Without this entry the desktop would accept a chat grant for example.com.
    pending = Environments(tmp_path).for_thread("chat")["network"]
    assert pending["browser"] == {"mail.example.com": "ask"}
    envs.assign("chat", env)
    assert envs.for_thread("chat")["network"] == network


def test_pending_workspace_keeps_ask_under_blocked_parent(tmp_path: Path):
    from coscribe.runtime import NetworkGuard

    envs = Environments(tmp_path)
    env = envs.create({"name": "Shared", "network": {"mode": "full"}}, set())["id"]
    envs.assign("chat", env)
    rules = {"example.com": "off", "docs.example.com": "allow"}
    saved = {"mode": "full", "browser": rules}
    envs.update(env, {"network": saved}, set(), chats={"chat"})
    expected = {"example.com": "off", "docs.example.com": "ask"}
    assert NetworkGuard(tmp_path, "chat").browser_levels() == expected
    envs.set_browser_level("chat", "other.org", "allow")
    assert NetworkGuard(tmp_path, "chat").browser_levels() == {**expected, "other.org": "allow"}
    envs.assign("chat", env)
    assert NetworkGuard(tmp_path, "chat").browser_levels()["docs.example.com"] == "allow"
