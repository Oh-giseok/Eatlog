"""Script the initial OpenAI area choice before an existing tool-response fixture."""
import json
from functools import wraps
from unittest.mock import patch

from eatlog_api.domains.ai import role_agents


def shadow_shortlist(test):
    """Exercise the legacy keyword shortlist in shadow mode without contacting Jev."""
    return patch.dict("os.environ", JEV_MODE="shadow", OPENCODE_API_KEY="")(test)


def openai_areas(*areas):
    def decorate(test):
        @wraps(test)
        def run(*args, **kwargs):
            request = role_agents.request

            async def scripted(role, body, send, validate, **options):
                if body.get("text", {}).get("format", {}).get("name") == "merchant_turn":
                    assert body["tools"] == [] and body["tool_choice"] == "none"

                    def send(wire):
                        quote = wire["input"][-1]["content"].splitlines()[0]
                        turn = dict(answer="", request_quote=quote, areas=areas)
                        return {"status":"completed", "output":[{"type":"message", "content":[
                            {"type":"output_text", "text":json.dumps(turn, ensure_ascii=False)}]}]}

                return await request(role, body, send, validate, **options)

            with patch.dict("os.environ", JEV_MODE="off"), patch.object(role_agents, "request", scripted):
                return test(*args, **kwargs)
        return run
    return decorate
