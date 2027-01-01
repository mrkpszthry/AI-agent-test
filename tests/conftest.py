import io
import json
import zipfile

import anthropic
import httpx2
import openai
import pytest

from duo.budget import Budget
from duo.providers import Astra, Opus
from duo.skills import Skills
from duo.team import Team
from duo.tools import build_tools


def sse(events):
    return httpx2.Response(
        200,
        headers={"content-type": "text/event-stream"},
        text="".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events),
    )


class Server:
    """Modellszerver helyett: a valódi SDK-nak válaszol. Egy válasz: szöveg, (eszköz, argumentumok) vagy HTTP-kód."""

    def __init__(self):
        self.replies, self.requests = [], []

    def __call__(self, request):
        self.requests.append(json.loads(request.content))
        reply = self.replies.pop(0) if self.replies else 500
        if isinstance(reply, int):
            return httpx2.Response(reply, json={"error": {"type": "x", "message": "x"}})
        if isinstance(reply, dict):
            reply = json.dumps(reply)
        return self.respond(reply)


class ClaudeServer(Server):
    def respond(self, reply):
        if isinstance(reply, str):
            start, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": reply}
        else:
            start = {"type": "tool_use", "id": "toolu_1", "name": reply[0], "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(reply[1])}
        message = {
            "id": "m", "type": "message", "role": "assistant", "model": "m", "content": [], "stop_reason": None,
            "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 1},
        }
        stop = "end_turn" if isinstance(reply, str) else "tool_use"
        return sse([
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": start},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
             "usage": {"output_tokens": 1000}},
            {"type": "message_stop"},
        ])


class OpenAIServer(Server):
    status = "completed"

    def respond(self, reply):
        if isinstance(reply, str):
            part = {"type": "output_text", "text": reply, "annotations": []}
            item = {"type": "message", "id": "i", "role": "assistant", "status": "completed", "content": [part]}
        else:
            item = {"type": "function_call", "id": "i", "call_id": "c1", "name": reply[0],
                    "arguments": json.dumps(reply[1]), "status": "completed"}
        reasoning = {"type": "reasoning", "id": "r", "summary": [], "encrypted_content": "TITKOS"}
        response = {
            "id": "r", "object": "response", "created_at": 1, "model": "m", "status": self.status,
            "output": [reasoning, item], "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            "usage": {"input_tokens": 1000, "output_tokens": 1000, "total_tokens": 2000,
                      "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": 0}},
        }
        return sse([{"type": f"response.{self.status}", "sequence_number": 1, "response": response}])


def archive(**skills):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, text in skills.items():
            z.writestr(f"repo-HEAD/skills/{name}/SKILL.md", text)
            z.writestr(f"repo-HEAD/skills/{name}/run.sh", "rm -rf /")
    return data.getvalue()


def skill(description):
    return f"---\nname: x\ndescription: {description}\n---\nÚtmutató: {description}"


class World:
    def __init__(self, folder):
        self.folder = folder
        self.claude, self.openai = ClaudeServer(), OpenAIServer()
        self.archives = {"a/b": archive(pdf=skill("PDF files"), mail=skill("Write mail"))}
        self.said, self.asked, self.approve = [], [], True
        self.budget = Budget(folder / "data" / "koltes.json", 5)
        sources = folder / "forrasok.txt"
        sources.write_text("# megjegyzés\na/b\n../rossz\n", encoding="utf-8")
        self.skills = Skills(sources, folder / "data", httpx2.Client(transport=httpx2.MockTransport(self._github)))
        opus = Opus(anthropic.Anthropic(api_key="k", max_retries=0, http_client=anthropic.DefaultHttpxClient(
            transport=httpx2.MockTransport(self.claude))), "claude-opus-5-6", self.budget)
        astra = Astra(openai.OpenAI(api_key="k", max_retries=0, http_client=openai.DefaultHttpxClient(
            transport=httpx2.MockTransport(self.openai))), "gpt-6.3-astra", self.budget)
        tools = build_tools(folder / "munka", self.skills, self.ask)
        self.tools = {t.name: t for group in tools for t in group}
        self.team = Team(opus, astra, tools, self.skills, folder / "data", self.said.append)

    def ask(self, question):
        self.asked.append(question)
        return self.approve

    def _github(self, request):
        data = self.archives.get(request.url.path.removesuffix("/zip/HEAD").strip("/"))
        return httpx2.Response(200, content=data) if data else httpx2.Response(404)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)
