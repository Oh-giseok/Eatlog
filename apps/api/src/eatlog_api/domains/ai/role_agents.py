"""Pydantic AI roles over EatLog's existing privacy-checked provider transports."""
import json
import re

from pydantic import TypeAdapter, BaseModel, ConfigDict, Field, ValidationError

from pydantic_ai import Agent, TextOutput, UsageLimits
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage


_LEGACY_PRICE = TypeAdapter(str, config=ConfigDict(strict=True, str_strip_whitespace=True,
                                                str_min_length=1, str_max_length=4000, hide_input_in_errors=True))


def legacy_price_lines(value):
    try:
        text = _LEGACY_PRICE.validate_python(value)
    except ValidationError:
        return ()
    return re.split(r"(?<=[.!?])\s+|\n+", text)


class Clarification(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)
    question: str = Field(min_length=2, max_length=250, pattern=r"[?？]$")


def clarification_output(items):
    """One question only. Never expand a domain or accept a tool in this response."""
    raw = "".join(p.get("text", "") for item in items if item.get("type") == "message"
                  for p in item.get("content", []) if p.get("type") == "output_text")
    try:
        question = Clarification.model_validate_json(raw).question
    except ValidationError:
        question = "어떤 업무를 도와드릴까요?"
    return [{"type":"message", "content":[{"type":"output_text", "text":question}]}]


class UnexpectedTool(ValueError):
    """A read-only model attempted to return a tool instead of its deliverable."""


async def _run(role, model, prompt, instructions, invoke, validate):
    """No execution tools here. Only the graph can dispatch a proposed action."""
    async def transport(messages, info):
        raw, usage = await invoke(messages[-1].parts[-1].content, info.instructions)
        return ModelResponse(parts=[TextPart(raw)],
                             usage=RequestUsage(input_tokens=usage.get("input_tokens") or 0,
                                                output_tokens=usage.get("output_tokens") or 0))

    async def decode(text: str):
        try:
            return validate(text)
        except ValidationError as exc:
            # Preserve provider diagnostics. Schema errors must not become model retries.
            return exc

    agent = Agent(FunctionModel(transport, model_name=model), name=role, instructions=instructions,
                  output_type=TextOutput(decode), retries=0)
    result = await agent.run(prompt, usage_limits=UsageLimits(request_limit=1))
    if isinstance(result.output, ValidationError):
        raise result.output
    return result.output


def plan_errors(exc, schema):
    """Only server-defined fields and validation codes, never arbitrary keys or values."""
    if not isinstance(exc, ValidationError):
        return ["invalid_json"]
    fields = schema.model_fields
    return [(e["loc"][0] if e["loc"] and e["loc"][0] in fields else "plan", e["type"])
            for e in exc.errors(include_input=False, include_context=False, include_url=False)[:4]]


def can_correct_plan(error, *, iteration, rounds, batch_size, remaining_tools, remaining_seconds, reserve,
                     correcting=False):
    """One plan-only correction inside the graph budget. Never replay tools or network errors."""
    return (isinstance(error, ValidationError) and not correcting and batch_size == 1
            and iteration + 2 < rounds and remaining_tools > 1 and remaining_seconds >= reserve + 2)


def correction_request(payload, instructions, *, allow_question):
    """Reopen the rejected schema only. A missing user fact is not a tool argument."""
    from .business_decision import TOOL
    from .merchant_routing import CLARIFY_FORMAT
    wire = {**payload, "instructions": instructions,
            "tools": [t for t in payload["tools"] if t["name"] == TOOL]}
    if allow_question:
        wire.update(tool_choice="auto", text=CLARIFY_FORMAT)
        wire["instructions"] += (
            " Correct the plan using available facts. If the missing information requires "
            "user input, ask one brief Korean question instead. Never request personal data, "
            "state a result or run another tool.")
    else:
        wire["tool_choice"] = {"type":"function","name":TOOL}
    return wire


async def request(role, body, send, validate, *, correction=None):
    """Keep the Responses envelope including reasoning items, IDs and strict schemas."""
    if role not in {"plan", "economics", "synthesize", "report_title", "report"}:
        raise ValueError("Unknown agent role")
    if role != "plan" and body.get("tools"):
        raise ValueError("Unexpected tools for read-only agent")

    if correction is not None:
        from .business_decision import TOOL
        if (role != "plan" or correction != TOOL
                or [t.get("name") for t in body.get("tools", [])] != [TOOL]):
            raise UnexpectedTool("Only the original planning schema may be corrected")

    async def invoke(prompt, instructions):
        request = {**body, "input": json.loads(prompt)}
        if instructions:
            request["instructions"] = instructions
        data = send(request)
        if not isinstance(data, dict):
            raise ValueError("Invalid response")
        return json.dumps(data, ensure_ascii=False), data.get("usage") or {}

    def check(text):
        data = json.loads(text)
        if data.get("status") != "completed":
            raise ValueError("Incomplete response")
        output = data.get("output", [])
        if not isinstance(output, list) or not all(isinstance(item, dict) for item in output):
            raise ValueError("Invalid role output")
        calls = [item for item in output if item.get("type") == "function_call"]
        if role != "plan" and calls:
            raise UnexpectedTool("Tool call outside planning")
        if correction is not None:
            if not calls and body.get("text", {}).get("format", {}).get("name") == "clarify_task":
                messages = [item for item in output if item.get("type") != "reasoning"]
                if len(messages) != 1 or messages[0].get("type") != "message":
                    raise UnexpectedTool("Unexpected correction response")
                return clarification_output(validate(data))
            if (len(calls) != 1 or calls[0].get("name") != correction
                    or any(item.get("type") not in {"reasoning", "function_call"} for item in output)):
                raise UnexpectedTool("Unexpected correction response")
        return validate(data)

    return await _run(role, body["model"], json.dumps(body["input"], ensure_ascii=False),
                      body.get("instructions"), invoke, check)


async def classify(state, send, parse):
    # Jev questions are a fixed, closed set on the transport, never tool names.
    async def invoke(prompt, _):
        response = await send(prompt)
        return json.dumps(response.json(), ensure_ascii=False), {}

    return await _run("classify", "jev-1.13-free", state, None, invoke,
                      lambda text: parse(json.loads(text)))


async def review(task, body, send, validate):
    if task not in {"economics", "strategy", "ranking", "report"}:
        raise ValueError("Unknown review task")

    async def invoke(prompt, instructions):
        payload = {**body, "messages": [{"role": "system", "content": instructions},
                                       {"role": "user", "content": prompt}]}
        # Empty contents are rejected by the specialist with their own diagnostic.
        return (await send(payload)) or " ", {}

    system, user = body["messages"]
    return await _run("review_" + task, body["model"], user["content"], system["content"], invoke, validate)
