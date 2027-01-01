import json
import sys
from pathlib import Path

import pytest
from conftest import World

from duo import cli
from duo.budget import BudgetError, CallLimit
from duo.providers import ModelError

USER = [{"role": "user", "content": "Kérdés: ő?"}]


class Fakes:
    def __init__(self, folder):
        self.folder = folder
        for name in ("claude", "codex"):
            program = folder / name
            program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{Path(__file__).with_name("fake_cli.py")}" {name} "$@"\n')
            program.chmod(0o755)
            self.replies(name)

    def program(self, name):
        return str(self.folder / name)

    def replies(self, name, *replies):
        (self.folder / f"{name}.replies").write_text(json.dumps(replies))

    def log(self, name):
        path = self.folder / f"{name}.log"
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


@pytest.fixture
def fakes(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("FAKE_DIR", str(folder))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "titok")
    monkeypatch.setenv("OPENAI_API_KEY", "titok")
    return Fakes(folder)


@pytest.fixture(params=["claude", "codex"])
def model(request, fakes, tmp_path):
    kind = {"claude": cli.ClaudeCode, "codex": cli.Codex}[request.param]
    made = kind(fakes.program(request.param), "modell", CallLimit(tmp_path / "h.json", 100))
    made.name = request.param
    return made


def step(answer="", *calls):
    return {"answer": answer, "calls": [{"tool": t, "arguments": a} for t, a in calls]}


def test_plain_answer_without_api_keys(model, fakes):
    fakes.replies(model.name, "Válasz: ű")
    assert model.ask("RENDSZER", USER) == "Válasz: ű"
    [call] = fakes.log(model.name)
    assert "Kérdés: ő?" in call["input"] and "RENDSZER" in call["system"] + call["input"]
    assert call["keys"] == []


def test_tools_run_here_and_results_go_back(model, fakes, world):
    tools = [world.tools["write_file"], world.tools["list_files"]]
    write = json.dumps({"path": "a.txt", "content": "szöveg"})
    fakes.replies(model.name, step("", ("write_file", write), ("nincs", "{}"), ("write_file", "{")), step("Kész."))
    assert model.ask("s", USER, tools, web=True) == "Kész."
    assert (world.folder / "munka/a.txt").read_text() == "szöveg"
    second = fakes.log(model.name)[1]["input"]
    assert "Elmentve: a.txt" in second and "Nincs ilyen eszköz" in second and second.count("Hiba:") == 2


def test_own_tools_of_the_programs_are_off(model, fakes):
    fakes.replies(model.name, "a", "b")
    model.ask("s", USER)
    model.ask("s", USER, web=True)
    plain, web = (c["args"] for c in fakes.log(model.name))
    if model.name == "claude":
        assert plain[plain.index("--tools") + 1] == "" and web[web.index("--tools") + 1] == "WebSearch"
        assert "--safe-mode" in plain
    else:
        assert "shell_tool" in plain and "unified_exec" in plain and plain[plain.index("--sandbox") + 1] == "read-only"
        assert plain[plain.index("--web-search") + 1] == "disabled" and web[web.index("--web-search") + 1] == "live"


def test_errors_are_shown(model, fakes):
    with pytest.raises(ModelError, match="usage limit reached"):
        model.ask("s", USER)
    fakes.replies(model.name, {"mas": 1})
    with pytest.raises(ModelError, match="hibás formában"):
        model.ask("s", USER, [object_tool()])
    model.program = "/nincs/ilyen"
    with pytest.raises(ModelError, match="nem indítható"):
        model.ask("s", USER)


def object_tool():
    from anthropic import beta_tool

    @beta_tool
    def nothing() -> str:
        """Semmi."""
        return "x"

    return nothing


def test_endless_tool_use_stops(model, fakes):
    fakes.replies(model.name, *[step("", ("nothing", ""))] * cli.MAX_ROUNDS)
    with pytest.raises(ModelError, match="túl sok"):
        model.ask("s", USER, [object_tool()])


def test_call_limit(model, fakes, tmp_path):
    model.limit.limit = 1
    fakes.replies(model.name, "a", "b")
    model.ask("s", USER)
    with pytest.raises(BudgetError):
        model.ask("s", USER)
    assert "1 / 1" in CallLimit(tmp_path / "h.json", 1).summary()


def test_team_works_together_on_subscriptions(fakes, tmp_path):
    world = World(tmp_path)
    limit = CallLimit(tmp_path / "h.json", 100)
    world.team.models = {
        "opus": cli.ClaudeCode(fakes.program("claude"), "m", limit),
        "astra": cli.Codex(fakes.program("codex"), "m", limit),
    }
    review = {"problems": "P", "combine": "C", "lesson": "L"}
    fakes.replies("claude", {"category": "code", "hard": True}, step("OPUSTERV"), review | {"better": "2"})
    fakes.replies("codex", step("ASTRATERV"), review | {"better": "1"}, step("KÖZÖS"))
    assert world.team.handle("nehéz") == "KÖZÖS"
    assert world.team.scores == {"code": {"astra": 2}}
    assert limit.summary().startswith("Mai hívások: 6 /")


@pytest.mark.parametrize(
    "name, check, statuses",
    [
        ("claude", cli.claude_login, {'{"loggedIn": false}': "nincs", '{"loggedIn": true, "authMethod": "claude.ai"}': "ok",
                                      '{"loggedIn": true, "authMethod": "api_key"}': "kulcs", "hiba": "nincs"}),
        ("codex", cli.codex_login, {"Not logged in": "nincs", "Logged in using ChatGPT": "ok",
                                    "Logged in using an API key - sk-x": "kulcs", "": "nincs"}),
    ],
)
def test_login(fakes, name, check, statuses):
    for text, expected in statuses.items():
        (fakes.folder / f"{name}.status").write_text(text)
        assert check(fakes.program(name)) == expected
    good = next(k for k, v in statuses.items() if v == "ok")
    (fakes.folder / f"{name}.after").write_text(good)
    asked = []
    login = ["auth", "login"] if name == "claude" else ["login"]
    assert cli.ensure_login("X", fakes.program(name), check, login, asked.append) is None and asked
    (fakes.folder / f"{name}.status").write_text(next(k for k, v in statuses.items() if v == "kulcs"))
    assert "külön díjat" in cli.ensure_login("X", fakes.program(name), check, login, asked.append)
