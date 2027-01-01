"""A két modell, azonos felülettel: `ask(...)` szöveget ad vissza, közben elvégzi az eszközhívásokat."""

import json
import logging

import anthropic
import openai

from .budget import Budget

log = logging.getLogger(__name__)

MAX_STEPS = 20  # ennyi modellhívás lehet egy válaszon belül
MAX_SEARCHES = 5


class ModelError(Exception):
    """A felhasználónak is megmutatható hiba."""


def run_tool(tools: dict, name: str, arguments) -> tuple[str, bool]:
    """(eredmény, hiba-e) - egy hibás eszközhívás nem állítja le az ügynököt."""
    try:
        if name not in tools:
            raise ValueError(f"Nincs ilyen eszköz: {name}")
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        return tools[name].call(arguments), False
    except Exception as e:
        log.info("Hiba a(z) %s eszközben: %s", name, e)
        return f"Hiba: {e}", True


class Opus:
    key, label = "opus", "Opus"

    def __init__(self, client: anthropic.Anthropic, model: str, budget: Budget):
        self.client, self.model, self.budget = client, model, budget

    def ask(self, system, messages, tools=(), web=False, schema=None, effort="medium") -> str:
        by_name = {t.name: t for t in tools}
        messages = list(messages)
        config = {"effort": effort}
        if schema:
            config["format"] = {"type": "json_schema", "schema": schema}
        params = {
            "model": self.model,
            "max_tokens": 64000,
            "system": system,
            "output_config": config,
            "cache_control": {"type": "ephemeral"},
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
            "tools": [t.to_dict() for t in tools],
        }
        if web:
            params["tools"].append({"type": "web_search_20260318", "name": "web_search", "max_uses": MAX_SEARCHES})
        text = ""
        for _ in range(MAX_STEPS):
            self.budget.check()
            response = self._call(params | {"messages": messages})
            usage = response.usage
            self.budget.add(
                self.model,
                usage.input_tokens,
                usage.cache_read_input_tokens or 0,
                usage.cache_creation_input_tokens or 0,
                usage.output_tokens,
            )
            if response.container:
                params["container"] = response.container.id
            text += "".join(b.text for b in response.content if b.type == "text")
            reason = response.stop_reason
            if reason == "end_turn":
                return text.strip()
            if reason == "refusal":
                raise ModelError("Az Opus nem vállalta ezt a kérést.")
            messages.append({"role": "assistant", "content": response.content})
            if reason == "pause_turn":
                continue
            if reason != "tool_use":
                raise ModelError(f"Az Opus válasza megszakadt ({reason}).")
            results = []
            for block in response.content:
                if block.type == "tool_use":
                    content, failed = run_tool(by_name, block.name, block.input)
                    results.append(
                        {"type": "tool_result", "tool_use_id": block.id, "content": content, "is_error": failed}
                    )
            messages.append({"role": "user", "content": results})
            text = ""
        raise ModelError("Az Opusnak túl sok lépés kellett volna, ezért leállt.")

    def _call(self, params):
        try:
            with self.client.beta.messages.stream(**params) as stream:
                return stream.get_final_message()
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise ModelError("A Claude elutasította a kulcsot (ANTHROPIC_API_KEY).") from e
        except anthropic.RateLimitError as e:
            raise ModelError("A Claude API most túlterhelt, vagy elérted a korlátját.") from e
        except anthropic.APIStatusError as e:
            log.error("Claude API: %s", e)
            raise ModelError(f"A Claude API hibát jelzett ({e.status_code}).") from e
        except anthropic.APIConnectionError as e:
            raise ModelError("Nem érem el a Claude API-t.") from e


class Astra:
    key, label = "astra", "Astra"

    def __init__(self, client: openai.OpenAI, model: str, budget: Budget):
        self.client, self.model, self.budget = client, model, budget

    def ask(self, system, messages, tools=(), web=False, schema=None, effort="medium") -> str:
        by_name = {t.name: t for t in tools}
        items = list(messages)
        params = {
            "model": self.model,
            "instructions": system,
            "reasoning": {"effort": effort},
            "max_output_tokens": 64000,
            # Nem tároltatjuk a beszélgetést az OpenAI-nál, ezért a gondolatmenetet titkosítva visszük tovább.
            "store": False,
            "include": ["reasoning.encrypted_content"],
            "tools": [],
        }
        for tool in tools:
            spec = tool.to_dict()
            params["tools"].append(
                {
                    "type": "function",
                    "name": spec["name"],
                    "description": spec["description"],
                    "parameters": spec["input_schema"],
                    "strict": False,
                }
            )
        if web:
            params["tools"].append({"type": "web_search"})
        if schema:
            params["text"] = {"format": {"type": "json_schema", "name": "valasz", "schema": schema, "strict": True}}
        for _ in range(MAX_STEPS):
            self.budget.check()
            response = self._call(params | {"input": items})
            if response.usage:
                cached = response.usage.input_tokens_details.cached_tokens or 0
                written = response.usage.input_tokens_details.cache_write_tokens or 0
                fresh = response.usage.input_tokens - cached - written
                self.budget.add(self.model, fresh, cached, written, response.usage.output_tokens)
            if response.status != "completed":
                raise ModelError(f"Az Astra válasza megszakadt ({response.status}).")
            calls = [item for item in response.output if item.type == "function_call"]
            if not calls:
                parts = [p for item in response.output if item.type == "message" for p in item.content]
                if any(p.type == "refusal" for p in parts):
                    raise ModelError("Az Astra nem vállalta ezt a kérést.")
                return response.output_text.strip()
            items += response.output
            for call in calls:
                output, _ = run_tool(by_name, call.name, call.arguments)
                items.append({"type": "function_call_output", "call_id": call.call_id, "output": output})
        raise ModelError("Az Astrának túl sok lépés kellett volna, ezért leállt.")

    def _call(self, params):
        try:
            # Adatfolyamként kérjük, hogy a hosszú válasz ne fusson időtúllépésbe.
            with self.client.responses.create(**params, stream=True) as stream:
                for event in stream:
                    if event.type in ("response.completed", "response.incomplete", "response.failed"):
                        return event.response
            raise ModelError("Az Astra válasza félbeszakadt.")
        except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
            raise ModelError("Az OpenAI elutasította a kulcsot (OPENAI_API_KEY).") from e
        except openai.RateLimitError as e:
            raise ModelError("Az OpenAI API most túlterhelt, vagy elfogyott az egyenleged.") from e
        except openai.APIStatusError as e:
            log.error("OpenAI API: %s", e)
            raise ModelError(f"Az OpenAI API hibát jelzett ({e.status_code}).") from e
        except openai.APIConnectionError as e:
            raise ModelError("Nem érem el az OpenAI API-t.") from e
        except openai.APIError as e:
            log.error("OpenAI API: %s", e)
            raise ModelError("Az OpenAI API hibát jelzett a válasz közben.") from e
