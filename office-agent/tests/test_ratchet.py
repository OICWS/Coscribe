"""scripts/ratchet.py: what counts as worse, and that each metric measures what it says."""

from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ratchet.py"


@pytest.fixture(scope="module")
def ratchet() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ratchet", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ratchet"] = module
    spec.loader.exec_module(module)
    return module


def test_a_new_name_or_a_bigger_number_is_worse_and_a_smaller_one_is_better(
    ratchet: ModuleType,
) -> None:
    baseline = {"file_lines": {"a.py": 900, "b.py": 1000, "c.py": 850}}
    measured = {"file_lines": {"a.py": 950, "b.py": 900, "d.py": 801}}

    worse, better = ratchet.compare(baseline, measured)

    assert worse == ["file_lines: a.py grew 900 -> 950", "file_lines: new  d.py = 801"]
    assert better == ["file_lines: b.py 1000 -> 900", "file_lines: c.py is gone (was 850)"]


def test_an_unchanged_measurement_is_neither(ratchet: ModuleType) -> None:
    both = {"suppressions": {"noqa": 3}}

    assert ratchet.compare(both, both) == ([], [])


def test_only_files_above_the_limit_are_listed(ratchet: ModuleType, tmp_path: Path) -> None:
    package = tmp_path / "src" / "coscribe"
    package.mkdir(parents=True)
    (package / "big.py").write_text("x = 1\n" * 12, encoding="utf-8")
    (package / "small.py").write_text("x = 1\n" * 3, encoding="utf-8")
    ratchet.ROOT = tmp_path

    sizes = ratchet.file_lines(package, listed=10)

    assert sizes == {"src/coscribe/big.py": 12}


def test_a_long_function_is_named_with_its_class(ratchet: ModuleType, tmp_path: Path) -> None:
    package = tmp_path / "src" / "coscribe"
    package.mkdir(parents=True)
    body = "".join(f"        y{i} = {i}\n" for i in range(8))
    (package / "m.py").write_text(
        f"class A:\n    def long(self):\n{body}\n    def short(self):\n        return 1\n",
        encoding="utf-8",
    )
    ratchet.ROOT = tmp_path

    found = ratchet.long_functions(package, listed=5)

    assert list(found) == ["src/coscribe/m.py::A.long"]


def test_suppressions_are_counted_by_kind(ratchet: ModuleType, tmp_path: Path) -> None:
    package = tmp_path / "src" / "coscribe"
    package.mkdir(parents=True)
    (package / "m.py").write_text(
        "a = 1  # noqa: E501\nb = 2  # type: ignore[x]\nc = 3  # noqa\n", encoding="utf-8"
    )

    assert ratchet.suppressions(package) == {"type_ignore": 1, "noqa": 2, "pragma_no_cover": 0}


def test_deep_and_private_cross_package_imports_are_found_and_own_package_ones_are_not(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    package = tmp_path / "src" / "coscribe"
    for name in ("web", "tools"):
        (package / name).mkdir(parents=True)
        (package / name / "__init__.py").write_text("", encoding="utf-8")
    (package / "tools" / "documents.py").write_text("", encoding="utf-8")
    (package / "tools" / "other.py").write_text(
        "from coscribe.tools.documents import X\n", encoding="utf-8"
    )
    (package / "web" / "app.py").write_text(
        "from coscribe.tools.documents import _helper, Public\nfrom coscribe.tools import Fine\n",
        encoding="utf-8",
    )

    found = ratchet.deep_imports(package)

    assert found == {
        "coscribe.web.app -> coscribe.tools.documents": 1,
        "coscribe.web.app -> coscribe.tools.documents:_helper": 1,
    }


def test_a_component_nested_in_another_package_is_entered_through_its_own_package(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    package = tmp_path / "src" / "coscribe"
    (package / "web").mkdir(parents=True)
    (package / "web" / "app.py").write_text(
        "from coscribe.runtime.models import model_info\n"
        "from coscribe.runtime.models.catalog import trim\n",
        encoding="utf-8",
    )

    found = ratchet.deep_imports(package)

    # runtime.models is its own component in components.toml; its submodules are still deep.
    assert found == {"coscribe.web.app -> coscribe.runtime.models.catalog": 1}


def test_a_heavy_library_imported_at_the_top_of_a_startup_module_is_listed(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    package = tmp_path / "startupfixture"
    package.mkdir()
    (package / "__init__.py").write_text("from . import tool\n", encoding="utf-8")
    (package / "tool.py").write_text(
        "import colorsys\n\ndef run():\n    import wave\n    return wave\n", encoding="utf-8"
    )

    found = ratchet.startup_imports("startupfixture", ("colorsys", "wave"), tmp_path)

    assert found == {"colorsys": 1}


def test_a_package_interface_over_the_limit_is_listed_by_its_size(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    src = tmp_path / "coscribe"
    (src / "big").mkdir(parents=True)
    (src / "big" / "__init__.py").write_text(
        "__all__ = [{}]\n".format(", ".join(f'"n{i}"' for i in range(5))), encoding="utf-8"
    )
    (src / "small").mkdir()
    (src / "small" / "__init__.py").write_text('__all__ = ["a", "b"]\n', encoding="utf-8")

    assert ratchet.interface_size(src, listed=3) == {"coscribe.big": 5}


def test_a_test_with_no_assert_is_listed_and_one_with_raises_is_not(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / "test_a.py").write_text(
        "import pytest\n"
        "def test_crash_only():\n    run()\n"
        "def test_asserts():\n    assert run()\n"
        "def test_raises():\n    with pytest.raises(ValueError):\n        run()\n"
        "def test_mock(m):\n    m.assert_called_once()\n",
        encoding="utf-8",
    )
    ratchet.ROOT = tmp_path

    assert list(ratchet.tests_without_a_check(tmp_path)) == ["test_a.py::test_crash_only"]


def test_patching_a_dotted_name_by_string_is_counted_per_file(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / "test_a.py").write_text(
        'def test_x(monkeypatch):\n    monkeypatch.setattr("' + "coscribe" + '.x.y", 1)\n'
        '    monkeypatch.setattr(obj, "attr", 1)\n',
        encoding="utf-8",
    )
    ratchet.ROOT = tmp_path

    assert ratchet.patch_by_string(tmp_path) == {"test_a.py": 1}


def _package(root: Path, name: str, files: dict[str, str]) -> Path:
    package = root / name
    for rel, text in files.items():
        path = package / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return package


def test_a_module_over_the_fan_out_limit_is_listed_with_its_distinct_imports(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    package = _package(
        tmp_path,
        "fanout_a",
        {
            "__init__.py": "",
            # a package's __init__ is one module however many names come from it, a repeated
            # import is one, and an external package is none
            "hub.py": (
                "import json\n"
                "from fanout_a import one\n"
                "from fanout_a.sub import x, y\n"
                "from fanout_a.sub import z\n"
                "from . import two\n"
                "from .three import t\n"
            ),
            "quiet.py": "from fanout_a import one\n",
            "one.py": "",
            "two.py": "",
            "three.py": "t = 1\n",
            "sub/__init__.py": "x = y = z = 1\n",
        },
    )

    assert ratchet.fan_out(package, listed=3) == {"fanout_a.hub": 4}
    assert ratchet.fan_out(package, listed=4) == {}


def test_fan_out_refuses_to_read_a_different_copy_of_the_package(
    ratchet: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = _package(tmp_path / "installed", "fanout_b", {"__init__.py": ""})
    checkout = _package(tmp_path / "checkout", "fanout_b", {"__init__.py": ""})
    monkeypatch.syspath_prepend(str(elsewhere.parent))
    monkeypatch.delitem(sys.modules, "fanout_b", raising=False)
    try:
        importlib.import_module("fanout_b")  # the other copy is already loaded

        with pytest.raises(RuntimeError, match="fanout_b resolves to"):
            ratchet.fan_out(checkout)
    finally:
        sys.modules.pop("fanout_b", None)


def test_more_fan_out_than_the_baseline_allows_is_worse_and_less_is_better(
    ratchet: ModuleType,
) -> None:
    baseline = {"fan_out": {"pkg.a": 30, "pkg.b": 28}}

    worse, _ = ratchet.compare(baseline, {"fan_out": {"pkg.a": 31, "pkg.b": 28}})
    assert worse == ["fan_out: pkg.a grew 30 -> 31"]

    worse, _ = ratchet.compare(baseline, {"fan_out": {"pkg.a": 30, "pkg.b": 28, "pkg.c": 26}})
    assert worse == ["fan_out: new  pkg.c = 26"]

    worse, better = ratchet.compare(baseline, {"fan_out": {"pkg.a": 27}})
    assert worse == []
    assert better == ["fan_out: pkg.a 30 -> 27", "fan_out: pkg.b is gone (was 28)"]


def test_fan_out_is_a_registered_metric_and_an_increase_fails_enforce(
    ratchet: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ratchet.METRICS["fan_out"] is ratchet.fan_out
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"fan_out": {"pkg.a": 30}}), encoding="utf-8")
    monkeypatch.setattr(ratchet, "BASELINE", baseline)

    monkeypatch.setattr(ratchet, "measure", lambda: {"fan_out": {"pkg.a": 31}})
    assert ratchet.main(["--enforce"]) == 1
    assert ratchet.main(["--update"]) == 1

    monkeypatch.setattr(ratchet, "measure", lambda: {"fan_out": {"pkg.a": 29}})
    assert ratchet.main(["--enforce"]) == 0
    assert ratchet.main(["--update"]) == 0
    assert json.loads(baseline.read_text(encoding="utf-8")) == {"fan_out": {"pkg.a": 29}}


def test_a_name_nothing_references_is_dead_code_and_a_used_one_is_not(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    package = _package(
        tmp_path,
        "dead_a",
        {
            "__init__.py": "",
            "mod.py": (
                "def used():\n    return 1\n"
                "def unused():\n    return 2\n"
                "class Box:\n    def spare(self):\n        return used()\n"
            ),
            "other.py": "from dead_a.mod import used\n\n\ndef run():\n    return used()\n",
        },
    )

    found = ratchet.dead_code(package)

    assert found == {
        "dead_a/mod.py::function unused": 1,
        "dead_a/mod.py::method spare": 1,
        "dead_a/mod.py::class Box": 1,
        "dead_a/other.py::function run": 1,
    }


def test_dead_code_is_a_registered_metric_and_a_new_unreferenced_name_is_worse(
    ratchet: ModuleType,
) -> None:
    assert ratchet.METRICS["dead_code"] is ratchet.dead_code

    worse, better = ratchet.compare(
        {"dead_code": {"p/a.py::function old": 1}},
        {"dead_code": {"p/a.py::function old": 1, "p/a.py::function fresh": 1}},
    )

    assert worse == ["dead_code: new  p/a.py::function fresh = 1"]
    assert better == []


def test_the_committed_baseline_has_every_metric(ratchet: ModuleType) -> None:
    """Report only for now: the baseline must exist and name every metric, but a number
    that got worse does not fail the tests until the ratchet is enforced."""
    baseline = ratchet.json.loads(ratchet.BASELINE.read_text(encoding="utf-8"))

    assert set(baseline) == set(ratchet.METRICS)


def _baseline_with(
    ratchet: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **kw: int
) -> Path:
    """A baseline file in tmp_path, and a measurement the test chooses."""
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"file_lines": {"a.py": 900, "b.py": 900}}), encoding="utf-8")
    monkeypatch.setattr(ratchet, "BASELINE", baseline)
    monkeypatch.setattr(ratchet, "measure", lambda: {"file_lines": kw})
    return baseline


def test_update_refuses_to_write_a_number_that_got_worse(
    ratchet: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    baseline = _baseline_with(ratchet, tmp_path, monkeypatch, **{"a.py": 850, "b.py": 950})
    before = baseline.read_text(encoding="utf-8")

    assert ratchet.main(["--update"]) == 1
    assert baseline.read_text(encoding="utf-8") == before


def test_update_with_accept_worse_writes_it(
    ratchet: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    baseline = _baseline_with(ratchet, tmp_path, monkeypatch, **{"a.py": 850, "b.py": 950})

    assert ratchet.main(["--update", "--accept-worse"]) == 0
    assert json.loads(baseline.read_text(encoding="utf-8")) == {
        "file_lines": {"a.py": 850, "b.py": 950}
    }


def test_update_writes_when_every_number_only_improved(
    ratchet: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    baseline = _baseline_with(ratchet, tmp_path, monkeypatch, **{"a.py": 850})

    assert ratchet.main(["--update"]) == 0
    assert json.loads(baseline.read_text(encoding="utf-8")) == {"file_lines": {"a.py": 850}}


def test_enforce_fails_only_when_something_got_worse(
    ratchet: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _baseline_with(ratchet, tmp_path, monkeypatch, **{"a.py": 900, "b.py": 901})
    assert ratchet.main(["--enforce"]) == 1

    monkeypatch.setattr(ratchet, "measure", lambda: {"file_lines": {"a.py": 900, "b.py": 800}})
    assert ratchet.main(["--enforce"]) == 0


def test_the_checks_every_pull_request_runs_enforce_the_ratchet() -> None:
    """The ratchet only counts if a worse number stops the merge: `check.sh` is what CI and a
    contributor both run, and the Windows job has its own copy of the step."""
    root = Path(__file__).resolve().parents[2]
    assert "python scripts/ratchet.py --enforce" in (
        root / "office-agent/scripts/check.sh"
    ).read_text(encoding="utf-8")
    ci = (root / ".github/workflows/office-agent-ci.yml").read_text(encoding="utf-8")
    assert "run: bash scripts/check.sh" in ci
    windows = (root / ".github/workflows/windows-checks.yml").read_text(encoding="utf-8")
    assert "python scripts/ratchet.py --enforce" in windows


def _frontend_installed() -> bool:
    return (
        Path(__file__).resolve().parents[1] / "frontend" / "node_modules" / "typescript"
    ).is_dir()


@pytest.mark.skipif(not _frontend_installed(), reason="needs `npm ci` in frontend/")
def test_a_long_typescript_function_and_file_are_listed_by_name(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    src = tmp_path / "web" / "src"
    src.mkdir(parents=True)
    body = "".join(f"  const y{i} = {i};\n" for i in range(8))
    (src / "big.tsx").write_text(
        f"export function Panel() {{\n{body}}}\n"
        f"export const Row = () => {{\n{body}}};\n"
        "export const small = () => 1;\n",
        encoding="utf-8",
    )
    ratchet._ts_sizes.cache_clear()

    files = ratchet.frontend_file_lines(tmp_path, ("web/src",), listed=10)
    functions = ratchet.frontend_long_functions(tmp_path, ("web/src",), listed=5)

    assert files == {"web/src/big.tsx": 21}
    assert functions == {"web/src/big.tsx::Panel": 10, "web/src/big.tsx::Row": 10}


@pytest.mark.skipif(not _frontend_installed(), reason="needs `npm ci` in frontend/")
def test_an_export_nothing_imports_is_listed_per_file(ratchet: ModuleType, tmp_path: Path) -> None:
    frontend = tmp_path / "office-agent" / "frontend"
    (frontend / "src").mkdir(parents=True)
    real = Path(__file__).resolve().parents[1] / "frontend"
    (frontend / "node_modules").symlink_to(real / "node_modules", target_is_directory=True)
    (frontend / "knip.json").write_text(
        json.dumps({"entry": ["src/main.ts"], "project": ["src/**/*.ts"]}), encoding="utf-8"
    )
    (frontend / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    (frontend / "src" / "main.ts").write_text(
        'import { used } from "./lib";\nconsole.log(used);\n', encoding="utf-8"
    )
    (frontend / "src" / "lib.ts").write_text(
        "export const used = 1;\nexport const unused = 2;\nexport type Gone = string;\n",
        encoding="utf-8",
    )

    found = ratchet.frontend_unused_exports(tmp_path)

    assert found == {"office-agent/frontend/src/lib.ts": 2}


def test_an_import_into_another_frontend_features_files_is_counted_unless_through_its_index(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    files = {
        "components/slides/index.ts": "export { Deck } from './Deck';\n",
        "components/slides/Deck.tsx": "export const Deck = 1;\n",
        "components/slides/Notes.tsx": "import { Deck } from './Deck';\n",
        "components/doc/Doc.tsx": (
            "import { Deck } from '../slides/Deck';\n"
            "import { Notes } from '../slides/Notes.tsx';\n"
            "import { Deck as D } from '../slides';\n"
            "const lazy = import('../slides/Deck');\n"
        ),
        "components/Shell.tsx": "import { Doc } from './doc/Doc';\nimport React from 'react';\n",
        "lib/util.ts": "export * from '../components/doc/Doc';\n",
        "components/doc/Doc.test.tsx": "import { Deck } from '../slides/Deck';\n",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")

    assert ratchet.frontend_feature_imports(tmp_path) == {
        "components/doc -> components/slides": 3,
        "components -> components/doc": 1,
        "lib -> components/doc": 1,
    }


def test_the_core_and_each_component_must_stay_inside_their_budgets(ratchet: ModuleType) -> None:
    budgets = {"core_lines": 100, "component_lines": 60}
    sizes = {"web": 50, "conversation": 55, "tools": 61}
    assert ratchet.budget_problems(budgets, sizes, frozenset({"web", "conversation"})) == [
        "core_lines: 105 over the budget of 100",
        "component_lines: tools has 61, over the budget of 60",
    ]
    assert ratchet.budget_problems(budgets, {"web": 60}, frozenset({"web"})) == []


def test_the_frontend_frame_has_its_own_budget_and_its_features_the_component_one(
    ratchet: ModuleType,
) -> None:
    budgets = {"core_lines": 100, "component_lines": 60, "frontend_shell_lines": 80}
    sizes = {"frontend": 80, "frontend.slides": 61}
    assert ratchet.budget_problems(budgets, sizes, frozenset()) == [
        "component_lines: frontend.slides has 61, over the budget of 60"
    ]
    assert ratchet.budget_problems(budgets, {"frontend": 81}, frozenset()) == [
        "frontend_shell_lines: 81 over the budget of 80"
    ]


def test_a_components_lines_leave_out_the_components_nested_in_it(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    src = tmp_path / "office-agent" / "src" / "coscribe"
    (src / "tools" / "office" / "pptx").mkdir(parents=True)
    (src / "tools" / "a.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    (src / "tools" / "office" / "pptx" / "b.py").write_text("z = 3\n", encoding="utf-8")
    (src / "cli.py").write_text("print()\n", encoding="utf-8")
    front = tmp_path / "office-agent" / "frontend"
    (front / "src" / "components" / "slides").mkdir(parents=True)
    (front / "src" / "App.tsx").write_text("a\nb\n", encoding="utf-8")
    (front / "src" / "App.test.tsx").write_text("t\n", encoding="utf-8")
    (front / "src" / "components" / "slides" / "Deck.ts").write_text("d\n", encoding="utf-8")
    (front / "vite.config.ts").write_text("v\n", encoding="utf-8")
    toml = tmp_path / "components.toml"
    toml.write_text(
        '[[component]]\nname = "tools"\npath = "office-agent/src/coscribe/tools"\n'
        '[[component]]\nname = "tools.office.pptx"\n'
        'path = "office-agent/src/coscribe/tools/office/pptx"\n'
        '[[component]]\nname = "cli"\npath = "office-agent/src/coscribe/cli.py"\ncore = true\n'
        '[[component]]\nname = "frontend"\npath = "office-agent/frontend"\n'
        '[[component]]\nname = "frontend.slides"\n'
        'path = "office-agent/frontend/src/components/slides"\n',
        encoding="utf-8",
    )
    assert ratchet.component_lines(toml) == {
        "tools": 2,
        "tools.office.pptx": 1,
        "cli": 1,
        "frontend": 2,
        "frontend.slides": 1,
    }
    assert ratchet.core_components(toml) == frozenset({"cli"})


def test_the_real_tree_is_inside_its_budgets(ratchet: ModuleType) -> None:
    budgets = json.loads(ratchet.BUDGETS.read_text(encoding="utf-8"))
    assert (
        ratchet.budget_problems(budgets, ratchet.component_lines(), ratchet.core_components()) == []
    )


@pytest.mark.skipif(not _frontend_installed(), reason="needs `npm ci` in frontend/")
def test_untranslated_jsx_only_counts_user_facing_literals(
    ratchet: ModuleType, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "card.tsx").write_text(
        """
        const text = "Not rendered here";
        const card = <section aria-expanded="true" aria-labelledby="header" id="card">
          {/* not copy */}
          <header id="header">Your files</header>
          <input title={t("name")} placeholder="File name" aria-label={"Choose"} />
          <p>{open ? "Close" : t("open")}</p>
          <p>{error && "Try again"}</p>
          <div title={`Edit ${name}`} aria-description={help}>{userText}</div>
          <div aria-valuetext={progress ?? "Waiting"}>{`当前：${value}`}</div>
          <span>{label("key")} · {count}</span>
        </section>;
        """,
        encoding="utf-8",
    )
    for path in ("card.test.tsx", "card.spec.tsx", "__tests__/card.tsx"):
        file = src / path
        file.parent.mkdir(exist_ok=True)
        file.write_text("const sample = <span>Test</span>;", encoding="utf-8")
    (src / "clean.tsx").write_text('const view = <b>{t("title")}</b>;', encoding="utf-8")

    name = "frontend_untranslated_jsx"
    found = ratchet.METRICS[name](tmp_path, ("src",))

    assert found == {"src/card.tsx": 8}
    worse, _ = ratchet.compare({name: {"src/card.tsx": 7}}, {name: found})
    assert worse == [f"{name}: src/card.tsx grew 7 -> 8"]
    worse, better = ratchet.compare({name: found}, {name: {}})
    assert not worse and better
