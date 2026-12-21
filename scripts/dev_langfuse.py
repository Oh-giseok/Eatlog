"""Local-only Uvicorn launcher. Export merchant graph metadata, never chat content."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import logging
import json
import os
from secrets import token_hex
from threading import BoundedSemaphore
from time import time_ns

import httpx

_log = logging.getLogger(__name__)
_current = ContextVar("merchant_span", default=None)
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="merchant-trace")
_slots = BoundedSemaphore(32)
_fields = frozenset("""
    jev_accepted offered_tools requested_tools used_tools confirmations plan_correction
    input_tokens output_tokens review_http searches verified_sources
    render_changed evidence_changed finalization_changed text_changed
    rejected_count bound_answer final_option review_use_reported appraisal_accepted
    review_in_request envelope_valid transport_failed
""".split())


def mark(**values):
    span = _current.get()
    if span is None:
        return
    for key, value in values.items():
        if key not in _fields or type(value) not in (bool, int):
            continue
        field = {"boolValue": value} if type(value) is bool else {"intValue": str(value)}
        span["attributes"].append({"key": "langfuse.observation.metadata." + key, "value": field})


def _connection():
    base, public, secret = (os.getenv("LANGFUSE_" + key, "").strip()
                            for key in ("BASE_URL", "PUBLIC_KEY", "SECRET_KEY"))
    if not (base and public and secret):
        return None
    url = httpx.URL(base)
    if (not url.host or url.userinfo or url.query or url.fragment
            or not (url.scheme == "https" or (url.scheme == "http" and url.host in
                    {"localhost", "127.0.0.1", "::1"}))):
        return None
    return base.rstrip("/") + "/api/public/otel/v1/traces", (public, secret)


def _send(connection, spans):
    url, auth = connection
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": "eatlog-api"}}]}
    body = {"resourceSpans": [{"resource": resource, "scopeSpans": [
        {"scope": {"name": "eatlog.merchant"}, "spans": spans}]}]}
    response = httpx.post(url, auth=auth, json=body, timeout=8, follow_redirects=False, trust_env=False)
    response.raise_for_status()
    if response.content and int(response.json().get("partialSuccess", {}).get("rejectedSpans", 0)):
        raise ValueError("Spans rejected")
    return response.status_code


def _export(connection, spans):
    try:
        _send(connection, spans)
    except Exception as error:
        _log.warning("Merchant trace export failed (%s)", type(error).__name__)
    finally:
        _slots.release()


@contextmanager
def _span(spans, name):
    entry = dict(name=name, spanId=token_hex(8), startTimeUnixNano=str(time_ns()),
                 kind=1, attributes=[])
    if spans:
        entry.update(traceId=spans[0]["traceId"], parentSpanId=spans[0]["spanId"])
    else:
        entry.update(traceId=token_hex(16))
    spans.append(entry)
    token = _current.set(entry)
    try:
        yield
    except BaseException:
        entry["status"] = {"code": 2}
        raise
    finally:
        entry["endTimeUnixNano"] = str(time_ns())
        _current.reset(token)


def _enqueue(connection, spans):
    if _slots.acquire(blocking=False):
        try:
            _pool.submit(_export, connection, spans)
        except RuntimeError:
            _slots.release()
    else:
        _log.warning("Merchant trace queue full")


@contextmanager
def instrument(connection, export=_enqueue):
    """Patch only this development process. Restore all bindings on shutdown."""
    from unittest.mock import patch
    from eatlog_api.domains.ai import audit, jev, role_agents, turn_graph

    active = ContextVar("dev_trace", default=None)
    run, graph, request, classify = audit.run, turn_graph.run, role_agents.request, jev.classify

    def traced_run(respond, message, history, mode, *args, **kwargs):
        if mode != "merchant":
            return run(respond, message, history, mode, *args, **kwargs)
        spans = []
        token = active.set(spans)
        try:
            with _span(spans, "eatlog.dev.merchant"):
                result = run(respond, message, history, mode, *args, **kwargs)
                if isinstance(result, dict):
                    _summary(result)
                return result
        finally:
            active.reset(token)
            export(connection, spans)

    def traced_graph(rounds, **handlers):
        spans = active.get()
        if spans is None:
            return graph(rounds, **handlers)

        def wrap(name, handler):
            async def model(*args):
                with _span(spans, name):
                    return await handler(*args)

            def step(*args):
                with _span(spans, name):
                    return handler(*args)
            return model if name in turn_graph._MODEL else step

        return graph(rounds, **{name: wrap(name, fn) if name in turn_graph._EDGES else fn
                                for name, fn in handlers.items()})

    def traced_classify(*args, **kwargs):
        hint = classify(*args, **kwargs)
        mark(jev_accepted=bool(hint))
        return hint

    async def traced_request(role, body, send, validate, **kwargs):
        if active.get() is None:
            return await request(role, body, send, validate, **kwargs)
        if role == "plan":
            mark(plan_correction=bool(kwargs.get("correction")))
        mark(offered_tools=len(body.get("tools") or []))

        received = False

        def transport(payload):
            nonlocal received
            if role == "synthesize":
                mark(review_in_request=_has_review(payload.get("input")))
            try:
                data = send(payload)
            except Exception:
                mark(transport_failed=True)
                raise
            received = True
            if isinstance(data, dict):
                usage = data.get("usage")
                if isinstance(usage, dict):
                    mark(input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))
                if isinstance(data.get("output"), list):
                    mark(requested_tools=sum(isinstance(i, dict) and i.get("type") == "function_call"
                                             for i in data["output"]))
            return data
        try:
            result = await request(role, body, transport, validate, **kwargs)
        except Exception:
            if received:
                mark(envelope_valid=False)
            raise
        mark(envelope_valid=result is not None)
        return result

    with (patch.object(audit, "run", traced_run), patch.object(turn_graph, "run", traced_graph),
          patch.object(role_agents, "request", traced_request), patch.object(jev, "classify", traced_classify)):
        yield


def _has_review(items):
    for item in items if isinstance(items, list) else ():
        if not isinstance(item, dict) or item.get("type") != "function_call_output":
            continue
        try:
            data = json.loads(item.get("output"))
        except (ValueError, TypeError, RecursionError):
            continue
        if isinstance(data, dict):
            state = data.get("economic_decision", data)
            if isinstance(state, dict) and state.get("economic_analysis") and state.get("specialist_review"):
                return True
    return False


def _summary(result):
    for key, metric in (("tools_used", "used_tools"), ("confirmations", "confirmations")):
        if isinstance(result.get(key), list):
            mark(**{metric: len(result[key])})
    slots = result.get("_slots")
    trace = slots.get("analysis_trace") if isinstance(slots, dict) else None
    if not isinstance(trace, dict):
        return
    mark(**{k: trace.get(k) for k in ("bound_answer", "render_changed", "evidence_changed",
                                      "finalization_changed", "text_changed", "final_option",
                                      "searches", "verified_sources")})
    if isinstance(trace.get("rejected_fields"), list):
        mark(rejected_count=len(trace["rejected_fields"]))
    if isinstance(trace.get("specialist"), dict):
        mark(review_http=trace["specialist"].get("http"))
    if trace.get("appraisal_status") in ("accepted", "invalid", "request_failed"):
        mark(appraisal_accepted=trace["appraisal_status"] == "accepted")
    mark(review_use_reported=bool(trace.get("model_reported_review_use")))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    for line in (Path(__file__).resolve().parents[1] / ".env").read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.isidentifier() and (not args.check or key.startswith("LANGFUSE_")):
            os.environ.setdefault(key, value.strip().strip("'\""))
    connection = _connection()
    if not connection:
        raise SystemExit("Check LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL")
    if args.check:
        _check(connection)
        return
    import uvicorn
    from eatlog_api.main import app
    with instrument(connection):
        uvicorn.run(app, host="127.0.0.1", port=args.port)


def _check(connection):
    """Trace a synthetic graph through the same entry point, without DB or inference."""
    from time import sleep
    from unittest.mock import patch
    from eatlog_api.domains.ai import audit, role_agents, turn_graph

    async def plan(role):
        return await role_agents.request(
            role, {"model": "synthetic", "input": []},
            lambda _: {"status": "completed", "output": []},
            lambda _: "validate", correction=None,
        )

    def replay(*args):
        return turn_graph.run(1, classify=lambda: "prepare", prepare=lambda _: "compose",
                              compose=lambda: "plan", plan=plan, validate=lambda: "publish",
                              publish=lambda: {"answer": "synthetic", "tools_used": []})

    spans = []
    with patch.object(audit, "ExecutionAudit"), instrument(connection, lambda _, batch: spans.extend(batch)):
        audit.run(replay, "", [], "merchant", None)
    spans[0]["name"] = "eatlog.dev.synthetic"
    base, auth = connection
    url = base.removesuffix("/otel/v1/traces") + "/v2/observations"
    httpx.get(base.removesuffix("/otel/v1/traces") + "/projects", auth=auth,
              trust_env=False, timeout=8).raise_for_status()
    print("OTLP", _send(connection, spans), "trace", spans[0]["traceId"], flush=True)
    for delay in (2, 4, 8, 12):
        sleep(delay)
        response = httpx.get(url, params={"traceId": spans[0]["traceId"], "fields": "core,basic"},
                             auth=auth, trust_env=False, timeout=8)
        response.raise_for_status()
        received = {(o.get("id"), o.get("name")) for o in response.json().get("data", [])
                    if o.get("traceId") == spans[0]["traceId"]}
        if all((s["spanId"], s["name"]) in received for s in spans):
            print("Verified", len(spans), "observations")
            return
    raise SystemExit("Trace not fully visible yet")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPStatusError as exc:
        raise SystemExit(f"Langfuse HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise SystemExit(f"Langfuse {type(exc).__name__}") from None
