"""A new app with the same private state offers the edit without publishing it."""

from pathlib import Path

import pytest

from .helpers import FakeToolCallingChatModel, _client_lg


def test_private_slide_survives_restart_and_a_late_ack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    root = tmp_path / "workspace"
    root.mkdir()
    deck = root / "plan.pptx"
    deck.write_bytes(b"saved deck")
    url = "/api/threads/t_one/slides/drafts"
    path = {"path": deck.name}
    draft = {
        "id": "217b0b33-37aa-46d8-9d8b-78418a4d11c6",
        "sequence": 2,
        "version": "original",
        "edits": [{"index": 1, "text": "<section>Private text</section>"}],
    }
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.put(url, json={**path, **draft}).json() == {"accepted": True}
        assert client.put(url, json={**path, **draft, "sequence": 1, "edits": []}).json() == {
            "accepted": False
        }
        assert deck.read_bytes() == b"saved deck"
    deck.write_bytes(b"new revision")
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.get(url, params=path).json() == [draft]
        assert client.get(url.replace("t_one", "t_two"), params=path).json() == []
        assert client.put(url, json={**path, **draft, "edits": []}).json() == {"accepted": True}
        assert client.put(url, json={**path, **draft}).json() == {"accepted": False}
        assert client.get(url, params=path).json() == []
        assert deck.read_bytes() == b"new revision"


def test_acknowledging_one_object_keeps_the_other_private_draft(tmp_path: Path) -> None:
    from uuid import uuid4

    from coscribe.web.doc_drafts import read_drafts, store_draft
    from coscribe.web.schemas import SlideDraftEdit, SlideDraftSave

    db, deck = tmp_path / "drafts.db", tmp_path / "plan.pptx"

    def draft(target: int) -> SlideDraftSave:
        return SlideDraftSave(
            path=deck.name,
            id=uuid4(),
            sequence=1,
            version="v1",
            edits=[SlideDraftEdit(index=0, target=target, text=f"Object {target}")],
        )

    first, second = draft(7), draft(8)
    assert store_draft(db, deck, first)
    assert store_draft(db, deck, second)
    assert store_draft(db, deck, second.model_copy(update={"edits": []}))
    assert not store_draft(db, deck, second)
    assert read_drafts(db, deck) == [first.model_dump(mode="json", exclude={"path"})]
    assert read_drafts(db, tmp_path / "other.pptx") == []


def test_reorder_wins_and_the_other_panels_text_can_be_copied_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from uuid import uuid4

    from ..test_deck_arrange import _deck
    from .test_thread_slides import _PATH, _URL, _disk, _read

    root = tmp_path / "workspace"
    root.mkdir()
    _deck(root)
    drafts = f"{_URL}/drafts"
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        order = _read(client)
        cover = client.get(f"{_URL}/0/parts", params=_PATH).json()
        assert cover["version"] == order["slides"][0]["version"]
        pending = cover["source"].replace("第三季度经营回顾", "Pending title")
        assert "Pending title" in pending
        draft = {
            "id": str(uuid4()),
            "sequence": 1,
            "version": cover["version"],
            "edits": [{"index": 0, "text": pending}],
        }
        assert client.put(drafts, json={**_PATH, **draft}).json() == {"accepted": True}

        move = {**_PATH, "version": order["version"], "action": "move", "index": 0, "to": 1}
        assert client.post(f"{_URL}/arrange", json=move).status_code == 200
        committed = _disk(root)
        save = {**_PATH, "source": pending, "version": cover["version"]}
        conflict = client.put(f"{_URL}/0/source", json=save)
        assert conflict.status_code == 409 and conflict.json()["changed"] == "slide"
        assert _disk(root) == committed
        assert client.get(drafts, params=_PATH).json() == [draft]

    with _client_lg(tmp_path, monkeypatch, model) as reopened:
        slides = _read(reopened)["slides"]
        assert [s["slide_id"] for s in slides] == [s["slide_id"] for s in order["slides"][::-1]]
        (recovered,) = reopened.get(drafts, params=_PATH).json()
        # The panel can download this exact text, but cannot offer Apply on the new first slide.
        assert recovered["edits"][0]["text"] == pending
        assert recovered["version"] == cover["version"] != slides[0]["version"]
        assert _disk(root) == committed


@pytest.mark.parametrize(
    "fault", ["other_page", "fill", "position", "extra", "chart", "workbook", "notes"]
)
def test_collateral_slide_change_keeps_the_draft_replayable_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from uuid import uuid4

    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE

    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    from ..test_deck_edit import _deck
    from ..test_deck_engine_native import _CHART
    from ..test_deck_view_template import _page
    from ..test_panel_receipts import damage_dependency
    from ..tools.office.pptx.test_verified_edits import _change_member
    from .test_thread_slides import _PATH, _URL, _disk

    root = tmp_path / "workspace"
    root.mkdir()
    accent = '<rect id="accent" x="42" y="200" width="180" height="30" fill="#2244CC"/>'
    dependencies = ""
    if fault in {"chart", "workbook", "notes"}:
        dependencies = _CHART + '<desc id="notes">Sales note</desc>'
    deck = _deck(
        root,
        ("01.svg", _page(body=dependencies + accent)),
        ("02.svg", _page().replace("第三季度汇报", "区域表现")),
    )
    original = PanelCheck.capture

    def corrupted(check, prs):
        slide = prs.slides[0]
        shape = slide.shapes[-1]
        assert shape.name == "accent" and str(shape.fill.fore_color.rgb) == "2244CC"
        if fault == "extra":
            surplus = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 300000, 500000, 800000, 400000)
            surplus.name = "not-in-submitted-plan"
        elif fault in {"chart", "workbook", "notes"}:
            damage_dependency(slide, fault)
        elif fault == "fill":
            shape.fill.fore_color.rgb = RGBColor.from_string("CC2244")
        else:
            shape.left += 10000
        original(check, prs)

    drafts = f"{_URL}/drafts"
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        cover = client.get(f"{_URL}/0/parts", params=_PATH).json()
        pending = cover["source"].replace("第三季度汇报", "Pending title")
        assert "Pending title" in pending
        draft = {
            "id": str(uuid4()),
            "sequence": 1,
            "version": cover["version"],
            "edits": [{"index": 0, "text": pending}],
        }
        assert client.put(drafts, json={**_PATH, **draft}).json() == {"accepted": True}
        before = _disk(root)
        with monkeypatch.context() as patch:
            if fault == "other_page":
                _change_member(patch, "ppt/slides/slide2.xml", "区域表现".encode(), b"Lost")
            else:
                patch.setattr(PanelCheck, "capture", corrupted)
            refused = client.put(
                f"{_URL}/0/source", json={**_PATH, "version": cover["version"], "source": pending}
            )
        assert refused.is_error
        assert "Change not saved" in refused.json()["error"]
        assert "changed" not in refused.json()
        assert _disk(root) == before

    with _client_lg(tmp_path, monkeypatch, model) as reopened:
        (recovered,) = reopened.get(drafts, params=_PATH).json()
        assert recovered == draft
        edit = recovered["edits"][0]
        saved = reopened.put(
            f"{_URL}/{edit['index']}/source",
            json={**_PATH, "version": recovered["version"], "source": edit["text"]},
        )
        assert saved.status_code == 200
        assert saved.json()["receipt"]["requested"] == ["text slide 1 object title"]
        slide = Presentation(deck).slides[0]
        assert len(slide.shapes) == (3 if dependencies else 2)
        if dependencies:
            assert slide.notes_slide.notes_text_frame.text == "Sales note"
            assert slide.shapes[1].chart.series[0].values[0] == 5410
        shape = slide.shapes[-1]
        assert str(shape.fill.fore_color.rgb) == "2244CC"
        assert shape.left == 42 * 9525
        assert "Pending title" in reopened.get(f"{_URL}/0/parts", params=_PATH).json()["source"]
        assert "区域表现" in reopened.get(f"{_URL}/1/parts", params=_PATH).json()["source"]


def test_draft_proof_tracks_only_its_page_and_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PIL import Image

    from ..test_deck_edit import _deck
    from ..test_deck_sections import SECTION

    root = tmp_path / "workspace"
    title = (
        '<section><p id="title" style="left:160px;top:140px;'
        'width:900px;height:120px;font-size:32px">Page 1</p></section>'
    )
    deck = _deck(root, ("01.html", title), ("02.html", SECTION))
    url = "/api/threads/t_one/slides"
    path = {"path": deck.name}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        before = client.get(url, params=path).json()["slides"]
        draft = dict(
            id="217b0b33-37aa-46d8-9d8b-78418a4d11c6",
            sequence=2,
            version=before[1]["version"],
            fingerprint=before[1]["draftFingerprint"],
            edits=[{"index": 1, "text": SECTION}],
        )
        assert client.put(url + "/drafts", json={**path, **draft}).json()["accepted"]
        assert (
            client.put(
                url + "/0/source",
                json={
                    **path,
                    "source": title.replace("Page 1", "Updated"),
                    "version": before[0]["version"],
                },
            ).status_code
            == 200
        )
    original = deck.read_bytes()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        after = client.get(url, params=path).json()["slides"]
        assert before[0]["draftFingerprint"] != after[0]["draftFingerprint"]
        assert before[1]["version"] != after[1]["version"]
        assert before[1]["draftFingerprint"] == after[1]["draftFingerprint"]
        Image.new("RGB", (96, 44), (201, 63, 23)).save(root / "pages/assets/photo.png")
        changed = client.get(url, params=path).json()["slides"][1]
        assert changed["version"] == after[1]["version"]
        assert changed["draftFingerprint"] != after[1]["draftFingerprint"]
        parts = client.get(url + "/1/parts", params=path).json()
        assert parts["version"] == after[1]["version"]
        assert parts["draftFingerprint"] == changed["draftFingerprint"]
        assert client.get(url + "/drafts", params=path).json() == [draft]
        assert deck.read_bytes() == original


def test_native_draft_requires_the_original_page_even_with_reused_shape_ids(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    from coscribe.tools import ImportedSlides, SlideChanged
    from coscribe.tools.office.pptx.engine.native_edit import capabilities

    path = tmp_path / "native.pptx"
    prs = Presentation()
    for title in ("First", "Second", "Third"):
        page = prs.slides.add_slide(prs.slide_layouts[6])
        page.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text = title
    prs.save(path)

    def read() -> dict:
        deck = capabilities(path, "owner", Presentation(path), path.read_bytes())
        assert deck
        return deck

    old = read()
    one, two, three = old["slides"]
    assert {s["objects"][0]["id"] for s in old["slides"]} == {2}
    ImportedSlides.edit(path, "owner", old["version"], one["id"], 2, "text", "Updated")
    current = read()
    assert current["slides"][1]["draftFingerprint"] == two["draftFingerprint"]
    assert current["slides"][0]["draftFingerprint"] != one["draftFingerprint"]
    before = path.read_bytes()
    with pytest.raises(SlideChanged):
        ImportedSlides.edit(path, "owner", old["version"], two["id"], 2, "text", "Draft")
    assert path.read_bytes() == before
    ImportedSlides.edit(path, "owner", current["version"], two["id"], 2, "text", "Draft")
    saved = read()["slides"]
    assert saved[1]["draftFingerprint"] != two["draftFingerprint"]
    assert saved[2] == three
    assert [s["objects"][0]["text"] for s in saved] == ["Updated", "Draft", "Third"]


def test_single_native_page_has_a_draft_proof(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    from coscribe.tools.office.pptx.engine.native_edit import capabilities

    deck = tmp_path / "single.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text = "Single"
    prs.save(deck)
    preview = capabilities(deck, "owner", Presentation(deck), deck.read_bytes())
    assert preview and preview["slides"][0].get("draftFingerprint")


@pytest.mark.parametrize("count", [1, 2])
def test_move_receipt_carries_updated_draft_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, count: int
) -> None:
    from ..test_deck_edit import _deck
    from ..test_deck_sections import SECTION

    root = tmp_path / "workspace"
    page = (
        '<section><p id="word" style="left:160px;top:140px;'
        'width:900px;height:120px;font-size:32px">Title</p></section>'
    )
    deck = _deck(root, *(("01.html", page), ("02.html", SECTION))[:count])
    url = "/api/threads/t_one/slides"
    path = {"path": deck.name}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        before = client.get(url + "/0/parts", params=path).json()
        assert before.get("draftFingerprint")
        saved = client.put(
            url + "/0/source",
            json={
                **path,
                "version": before["version"],
                "source": before["source"].replace("160px", "161px"),
            },
        ).json()
        after = client.get(url + "/0/parts", params=path).json()
        preview = client.get(url, params=path).json()["slides"][0]
        assert before["version"] != saved["version"] == after["version"]
        assert (
            before["draftFingerprint"] != after["draftFingerprint"] == preview["draftFingerprint"]
        )
        assert saved.get("draftFingerprint") == after["draftFingerprint"]
        assert saved["draftPictures"] == before["draftPictures"] == after["draftPictures"]
