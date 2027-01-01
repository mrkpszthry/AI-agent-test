import pytest
from conftest import archive, skill

from duo import __main__ as app
from duo.skills import parse


def test_refresh_keeps_old_entries_when_source_is_down(world):
    assert world.skills.sources() == ["a/b"]
    assert world.skills.refresh() == []
    world.archives.clear()
    assert world.skills.refresh() == []  # ma már megvolt
    assert world.skills.refresh(force=True) == ["a/b"]
    assert len(world.skills.catalog["skills"]) == 2


def test_only_text_of_valid_skills_is_taken(world):
    world.archives["a/b"] = archive(jo=skill("Good"), rossz="nincs fejléc", nagy=skill("x" * 200_000))
    world.skills.refresh()
    assert [s["id"] for s in world.skills.catalog["skills"]] == ["a/b:skills/jo"]
    world.skills.install(world.skills.catalog["skills"][0])
    assert [p.name for p in world.skills.folder.iterdir()] == ["a--b--skills--jo.md"]


@pytest.mark.parametrize("text", ["", "---\n: : [\n---\n", "---\n- a\n---\n", "---\nname: x\n---\n"])
def test_invalid_headers(text):
    assert parse(text) is None


def test_skill_tools(world):
    world.skills.refresh()
    assert "skills/pdf" in world.tools["search_skills"].call({"query": "pdf"})
    world.approve = False
    world.tools["install_skill"].call({"id": "a/b:skills/pdf", "reason": "r"})
    assert world.skills.installed() == {}
    world.approve = True
    world.tools["install_skill"].call({"id": "a/b:skills/pdf", "reason": "r"})
    assert "Útmutató" in world.tools["read_skill"].call({"name": "a--b--skills--pdf"})
    with pytest.raises(ValueError):
        world.tools["read_skill"].call({"name": "../katalogus"})


@pytest.mark.parametrize("path", ["../ki.txt", "/etc/x", ".", "a/../../x"])
def test_files_stay_in_workspace(world, path):
    for name, extra in (("read_file", {}), ("write_file", {"content": "x"})):
        with pytest.raises(ValueError):
            world.tools[name].call({"path": path} | extra)


def test_symlink_cannot_escape(world):
    (world.folder / "titok.txt").write_text("x")
    (world.folder / "munka/link").symlink_to(world.folder / "titok.txt")
    with pytest.raises(ValueError):
        world.tools["read_file"].call({"path": "link"})


def test_overwrite_needs_approval(world):
    write = lambda text: world.tools["write_file"].call({"path": "a.txt", "content": text})  # noqa: E731
    write("egy")
    assert world.asked == []
    world.approve = False
    write("kettő")
    assert world.tools["read_file"].call({"path": "a.txt"}) == "egy"


def test_commands(world, capsys, monkeypatch):
    easy = {"category": "other", "hard": False}
    world.claude.replies = [easy, "első", easy, "második"]
    run = lambda line: app.process(line, world.team, world.budget)  # noqa: E731
    run("szia")
    lines = iter(["több", "sor", "."])
    monkeypatch.setattr("builtins.input", lambda *a: next(lines))
    run("/hosszu")
    assert "több\nsor" in world.team.history[-2]["content"]
    run("/jo")
    run("/allapot")
    run("/duo")
    run("/ismeretlen")
    out = capsys.readouterr().out
    assert all(x in out for x in ("első", "második", "Opus 2", "Írd a kérést", "/gyujtes"))
    run("/uj")
    assert world.team.history == []
