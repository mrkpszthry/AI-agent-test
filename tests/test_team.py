import json

import pytest
from conftest import World

from duo.budget import BudgetError
from duo.providers import MAX_STEPS, ModelError

EASY = {"category": "writing", "hard": False}
HARD = {"category": "code", "hard": True}


def review(better, lesson=""):
    return {"better": better, "problems": "P", "combine": "C", "lesson": lesson}


def test_easy_question_uses_one_model(world):
    world.claude.replies = [EASY, "Szia!"]
    assert world.team.handle("hello") == "Szia!"
    assert world.openai.requests == []
    assert World(world.folder).team.history == world.team.history


def test_hard_question_uses_both_and_winner_finishes(world):
    # Az Opusnak az 1. a saját megoldása, az Astrának a 2. az Opusé: mindkettő az Astrát tartja jobbnak.
    world.claude.replies = [HARD, "OPUSTERV", review("2", "Előbb ellenőrizz.")]
    world.openai.replies = ["ASTRATERV", review("1"), "KÖZÖS"]
    assert world.team.handle("nehéz") == "KÖZÖS"
    final = json.dumps(world.openai.requests[-1]["input"], ensure_ascii=False)
    assert "OPUSTERV" in final and "ASTRATERV" in final
    assert world.team.scores == {"code": {"astra": 2}}
    assert world.team.lessons() == ["Előbb ellenőrizz."]
    assert "OPUSTERV" not in json.dumps(world.team.history)
    # a tanulságot mindkét modell megkapja, és a következő ilyen feladat az Astráé
    world.claude.replies, world.openai.replies = [HARD | {"hard": False}], ["ok"]
    world.team.handle("még egy")
    assert "Előbb ellenőrizz." in world.openai.requests[-1]["instructions"]
    assert "Előbb ellenőrizz." in world.team._system()


def test_drafts_cannot_change_anything(world):
    world.claude.replies = [HARD, "a", review("equal"), "vége"]
    world.openai.replies = ["b", review("equal")]
    world.team.handle("x")
    names = [{t["name"] for t in r["tools"] if "name" in t} for r in world.claude.requests]
    assert "write_file" not in names[1] and "write_file" in names[3]
    assert world.team.scores == {}


@pytest.mark.parametrize("mode", ["auto", "duo"])
def test_other_model_takes_over(world, mode):
    world.claude.replies = [EASY]  # utána 500
    world.openai.replies = ["Átvettem.", "Átvettem."]
    assert world.team.handle("x", mode) == "Átvettem."


def test_both_down_is_an_error_and_not_remembered(world):
    with pytest.raises(ModelError):
        world.team.handle("x", "duo")
    assert world.team.history == []


def test_failed_reviews_still_give_an_answer(world):
    world.claude.replies = [HARD, "a", "nem json", "vége"]
    world.openai.replies = ["b", 500]
    assert world.team.handle("x") == "vége"


@pytest.mark.parametrize("server", ["claude", "openai"])
def test_tool_loop(world, server):
    mode = "opus" if server == "claude" else "astra"
    world.claude.replies = [EASY]
    getattr(world, server).replies += [("write_file", {"path": "a/b.txt", "content": "ő"}), ("nincs", {}), "Kész."]
    assert world.team.handle("írd meg", mode) == "Kész."
    assert (world.folder / "munka/a/b.txt").read_text(encoding="utf-8") == "ő"
    last = json.dumps(getattr(world, server).requests[-1], ensure_ascii=False)
    assert "Elmentve" in last and "Nincs ilyen eszköz" in last
    if server == "openai":
        assert "TITKOS" in last and world.openai.requests[-1]["store"] is False


def test_step_limit_and_incomplete(world):
    world.openai.replies = [("list_files", {})] * MAX_STEPS
    with pytest.raises(ModelError, match="túl sok"):
        world.team.models["astra"].ask("s", [{"role": "user", "content": "x"}], [world.tools["list_files"]])
    world.openai.status, world.openai.replies = "incomplete", ["fél"]
    with pytest.raises(ModelError, match="megszakadt"):
        world.team.models["astra"].ask("s", [{"role": "user", "content": "x"}])


def test_budget_counts_and_stops(world):
    world.claude.replies, world.openai.replies = [EASY], ["ok"]
    world.team.handle("x", "astra")
    assert world.budget.spent() == pytest.approx(0.024 + 0.048)  # 1000 be + 1000 ki modellenként
    world.budget.limit = 0.01
    with pytest.raises(BudgetError):
        world.team.handle("x")
    assert World(world.folder).budget.spent() == world.budget.spent()


def test_feedback_steers_routing_once(world):
    world.claude.replies = [EASY, "a"]
    world.team.handle("x")
    assert "feljegyeztem" in world.team.feedback(False)
    assert "feljegyeztem" not in world.team.feedback(False)
    assert world.team.leader("writing") == "astra" and world.team.leader("code") == "opus"


def test_collect_asks_first_and_only_once(world):
    world.skills.refresh()
    picks = lambda *ids: {"skills": [{"id": i, "reason": "Jó."} for i in ids]}  # noqa: E731
    world.claude.replies = [picks("a/b:skills/mail", "a/b:skills/pdf", "kitalált")]
    world.openai.replies = [picks("a/b:skills/pdf")]
    assert world.team.collect_skills(world.ask) == 2
    assert "skills/pdf" in world.asked[0] and "Opus és Astra" in world.asked[0]
    assert len(world.asked) == 2
    assert world.team.collect_skills(world.ask) == 0
    assert len(world.skills.installed()) == 2
    assert "a--b--skills--pdf" in world.team._system()


def test_declined_skill_is_not_installed(world):
    world.skills.refresh()
    world.approve = False
    world.claude.replies = [{"skills": [{"id": "a/b:skills/pdf", "reason": "Jó."}]}]
    assert world.team.collect_skills(world.ask) == 0
    assert world.asked and world.skills.installed() == {}
