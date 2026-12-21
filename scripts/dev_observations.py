"""Optional development probes. No application imports of this module."""
from collections import Counter
from contextlib import ExitStack, contextmanager, suppress
from functools import wraps
import json
import re
from unittest.mock import patch

import httpx

PREFIX = "langfuse.observation.metadata."
FIELDS = frozenset("""
    price_documents price_candidates price_historical price_promotion price_unverified
    price_future price_regular price_invalid price_conditional price_review_failed
    price_direct price_area_gap price_product_gap price_date_gap price_unit_gap price_other_gap price_reference_total
    price_no_item price_multiple_amounts price_context_risk price_context_rows
    price_b_hypothesis_groups price_b_conditional_groups
    price_grade_a price_grade_b price_grade_c price_grade_d price_listing_conflicts price_ab_coverage_bp
    price_reference_shops price_missing_shops price_any_coverage_bp
    price_identified_shops price_verified_shops price_unverified_shops price_shop_coverage_bp
    price_profile_snippets price_profile_allowed price_profile_requested price_profile_returned price_profile_recovered
    price_profile_failed price_blog_separated price_lane_menu price_lane_directory price_lane_blog
    price_reference_candidates price_plain_menu price_bad_link price_unsafe price_no_money price_long_excluded price_new_urls
    price_repeat_urls price_repeat_passages price_other_menu price_screen_kept price_ambiguous
    price_long_recovered price_review_skipped price_dated price_post_only price_missing_unit
    price_duplicates price_conflicts price_stores price_accepted
    jev_active jev_shadow matched_names aliases people input_changed input_processed
    groups selected_count executed_count selected_not_dispatched dispatched_not_selected
    tool_failed sql_reads economics_steps option_changed option_proposed
    sentences_kept sentences_changed sentences_removed sentences_added privacy_replacements
    revised_options returned_sources selected_sources not_selected_sources
    report_reused report_refreshed report_field_changes validation_passed
    fallback http_status timeout cancelled success usage_known total_tokens cached_tokens
    cost_known cost_microusd credits provider_call_number retry_after_failure
    calls elapsed_ms requested_unknown fallback_validation fallback_provider
    result_available search_failed cited_sources retained_sources candidate_sources
    fallback_deadline fallback_rate_limit fallback_configuration retry_wait_seconds
    report_title_changed report_summary_changed report_sections_changed report_actions_changed
    failed_tools completed_tools selected_not_completed completed_not_selected
    verify_scope selected_domains intent_confidence_bp output_confidence_bp action_confidence_bp need_confidence_bp
    task_confidence_bp primary_confidence_bp secondary_confidence_bp review_confidence_bp
    secondary_disagreement secondary_duplicate secondary_effective_bp
    threshold_bp proposed_count presented_count required_fields candidate_1_fields candidate_2_fields
    candidate_3_fields candidate_4_fields accepted user_selected
    routing_changed clarification_needed failure_429 failure_503
""".split())
ENDPOINTS = {
    ("api.openai.com", "/v1/responses"): ("openai", "responses"),
    ("opencode.ai", "/inference/systemone/v1/systemone"): ("opencode", "jev"),
    ("api.orcarouter.ai", "/v1/chat/completions"): ("orcarouter", "deepseek"),
    ("api.tavily.com", "/search"): ("tavily", "search"),
    ("api.tavily.com", "/extract"): ("tavily", "extract"),
    ("api.manus.ai", "/v2/task.create"): ("manus", "create"),
    ("api.manus.ai", "/v2/task.listMessages"): ("manus", "poll"),
}
PROVIDERS = {p for p, _ in ENDPOINTS.values()}
MODEL = re.compile(r"(?:gpt-[456](?:\.[0-9])?(?:-(?:luna|mini|nano|pro|turbo|chat|latest|codex|[0-9]{4}-[0-9]{2}-[0-9]{2})){0,3}|gpt-4o(?:-mini)?|jev-1\.13-free|deepseek/deepseek-v4\.1-flash(?:-[0-9]{4})?-free)")
NAMES = frozenset("""
    eatlog.dev.synthetic eatlog.dev.merchant privacy.scan privacy.input privacy.outbound
    routing.python routing.expand routing.scope routing.apply routing.question tools.dispatch db.read python.calculate economics.evaluate
    economics.finalize economics.simulate review.economics review.ranking review.report
    prices.sources prices.coverage prices.evidence prices.screen prices.benchmark prices.classify review.strategy review.other search.filter response.render response.evidence
    validation.json validation.report validation.references report.compose report.fallback
    report.save report.pdf report.docx report.json report.render report.edit manus.draft
    routing.initial routing.reverse routing.candidates routing.selection routing.jev privacy.check privacy.report
""".split()) | {p+"."+op for p, op in ENDPOINTS.values()}



# Only closed vocabulary. Never export raw labels, prompts, tool arguments or responses.
_TASKS = frozenset("read write chat analysis analysis_report report unclear".split())
_TOPICS = frozenset("booking queue seats visits crm sales pos menu benefit feedback staff settings operations report none".split())
_REASON = frozenset("accepted missing_task missing_primary unclear_task missing_domain task_disagreement primary_disagreement low_task low_primary low_both inconsistent_chat reverse_unavailable unresolved".split())
ENUMS = {
    "routing_variant": {"A","B","C","D"},
    "outcome_hint": {"facts","advice","document","change","conversation","unknown"},
    "intent": {"read","analysis","chat","unclear"}, "output_kind":{"file","existing","chat"},
    "action_kind":{"none","preview"}, "need_kind":{"ready","missing","ambiguous"},
    "task": _TASKS, "primary": _TOPICS, "secondary": _TOPICS, "review": {"main","critique"},
    "final_secondary": _TOPICS,
    "secondary_reason": {"absent","duplicate_primary","current","preserved_initial","below_threshold"},
    "resolution": _REASON, "clarification_reason": _REASON - {"accepted"},
    "openai_action": {"propose_choices","select_tool","forced_tool","answer","plan_groups","invalid_choices"},
    "openai_task": _TASKS, "openai_topic": _TOPICS,
    "selection_task": _TASKS, "selection_topic": _TOPICS,
}
for i in range(1, 5):
    ENUMS[f"candidate_{i}_task"] = _TASKS - {"chat","unclear"}
    ENUMS[f"candidate_{i}_topic"] = _TOPICS - {"none"}


def allowed(key, value):
    if not isinstance(value, str):
        return False
    return value in ENUMS.get(key, ())


def resolution(rows, first, hint, threshold):
    if hint is not None:
        return "accepted"
    if "purpose" in rows or "goal" in rows:
        item = rows.get("purpose") or rows.get("goal")
        if item.choice in ("unknown","unclear"):
            return "unclear_task"
        return "low_task" if item.confidence < threshold else "unresolved"
    if "intent" in rows:
        if rows["intent"].choice=="unclear":
            return "unclear_task"
        return "low_task" if rows["intent"].confidence < threshold else "unresolved"
    for key in ("task", "primary"):
        if key not in rows:
            return "missing_"+key
    task, primary = rows["task"], rows["primary"]
    if task.choice == "unclear":
        return "unclear_task"
    if task.choice in ("read","write") and primary.choice == "none":
        return "missing_domain"
    low = task.confidence < threshold, primary.confidence < threshold
    if any(low):
        if first and first["task"].choice != task.choice:
            return "task_disagreement"
        if first and task.choice in ("read","analysis") and first["primary"].choice != primary.choice:
            return "primary_disagreement"
        return "low_both" if all(low) else "low_task" if low[0] else "low_primary"
    return "inconsistent_chat" if task.choice == "chat" else "unresolved"


def model_decision(data, payload, mark):
    fmt = (payload.get("text") or {}).get("format", {}).get("name")
    if fmt == "merchant_resolution":
        raw = "".join(p.get("text","") for item in data["output"] if item.get("type")=="message"
                      for p in item.get("content",[]) if p.get("type")=="output_text")
        plan = json.loads(raw)
        mark(openai_action="plan_groups" if plan.get("state")=="ready" else "propose_choices",
             selected_domains=len(plan.get("domains",[])), required_fields=len(plan.get("missing_fields",[])),
             clarification_needed=plan.get("state")!="ready")
        return
    if fmt == "merchant_choices":
        mark(openai_action="invalid_choices")
        raw = "".join(p.get("text","") for item in data["output"] if item.get("type")=="message"
                      for p in item.get("content",[]) if p.get("type")=="output_text")
        rows = json.loads(raw)["choices"]
        if not isinstance(rows,list):
            return
        mark(openai_action="propose_choices", proposed_count=len(rows))
        for i,row in enumerate(rows[:4],1):
            mark(**{f"candidate_{i}_task":row.get("task"), f"candidate_{i}_topic":row.get("topic"),
                    f"candidate_{i}_fields":len(row.get("fields",[]))})
        return
    calls = [x for x in data["output"] if x.get("type")=="function_call"]
    if len(calls)==1 and calls[0].get("name")=="clarify_merchant_request":
        mark(openai_action="propose_choices",clarification_needed=True)
        return
    if calls:
        forced = isinstance(payload.get("tool_choice"),dict)
        mark(openai_action="forced_tool" if forced else "select_tool")
        if len(calls)==1 and any(t.get("name")==calls[0].get("name") for t in payload.get("tools") or []):
            mark(openai_tool=calls[0].get("name"))
    elif fmt == "merchant_turn":
        raw = "".join(p.get("text","") for item in data["output"] if item.get("type")=="message"
                      for p in item.get("content",[]) if p.get("type")=="output_text")
        areas = json.loads(raw).get("areas",[])
        mark(openai_action="plan_groups" if areas else "answer")
        for i,area in enumerate(areas[:4],1):
            mark(**{f"candidate_{i}_topic":area})
    else:
        mark(openai_action="answer")


def attribute(span, key, field):
    name = PREFIX + key
    for existing in span["attributes"]:
        if existing["key"] == name:
            existing["value"] = field
            return
    span["attributes"].append({"key": name, "value": field})


def inspect_batch(spans, fields):
    """Fail closed immediately before OTLP serialization, including nested fields."""
    from eatlog_api.domains.ai import turn_graph

    def require(value):
        if not value:
            raise ValueError("Invalid telemetry shape")

    seen = set()
    required = {"name", "spanId", "traceId", "kind", "startTimeUnixNano", "endTimeUnixNano", "attributes"}
    for i, s in enumerate(spans):
        require(set(s) - {"status"} == (required | {"parentSpanId"} if i else required))
        require(s["name"] in NAMES or s["name"] in turn_graph._EDGES)
        require(s["traceId"] == spans[0]["traceId"] and re.fullmatch("[0-9a-f]{32}", s["traceId"]))
        require(re.fullmatch("[0-9a-f]{16}", s["spanId"]) and s["spanId"] not in seen)
        require(not i or s["parentSpanId"] in seen)
        seen.add(s["spanId"])
        require(s["kind"] == 1 and s.get("status", {"code": 2}) == {"code": 2})
        for k in ("startTimeUnixNano", "endTimeUnixNano"):
            require(re.fullmatch("[0-9]{19}", s[k]))
        keys = set()
        for attr in s["attributes"]:
            require(set(attr) == {"key", "value"} and attr["key"].startswith(PREFIX))
            name = attr["key"][len(PREFIX):]
            require(name not in keys)
            keys.add(name)
            value = attr["value"]
            require(len(value) == 1)
            if name in ENUMS:
                require("stringValue" in value and allowed(name, value["stringValue"]))
            elif name in ("provider", "model"):
                require("stringValue" in value)
                val = value["stringValue"]
                require(val in PROVIDERS if name == "provider" else MODEL.fullmatch(val))
            else:
                require(name in fields)
                if "boolValue" in value:
                    require(type(value["boolValue"]) is bool)
                else:
                    require(re.fullmatch("[0-9]{1,9}", value["intValue"]))


class Turn(list):
    def __init__(self, merchant):
        super().__init__()
        self.merchant = merchant
        self.reverse_only = False
        self.reason = "unresolved"
        self.selected = Counter()
        self.executed = Counter()
        self.completed = Counter()
        self.failed_tools = 0
        self.calls = Counter()
        self.failed = set()
        self.reads = 0
        self.unknown = 0

    def requested(self, data, payload):
        offered = {item.get("name") for item in payload.get("tools") or [] if isinstance(item, dict)}
        for item in data.get("output") or []:
            if isinstance(item, dict) and item.get("type") == "function_call":
                name = item.get("name")
                if name and name in offered:
                    self.selected[name] += 1
                else:
                    self.unknown += 1

    def finish(self, mark):
        mark(completed_tools=self.completed.total(), failed_tools=self.failed_tools,
             selected_not_completed=(self.selected-self.completed).total()+self.unknown,
             completed_not_selected=(self.completed-self.selected).total(),
             sql_reads=self.reads, calls=self.calls.total(), requested_unknown=self.unknown,
             selected_count=self.selected.total(), executed_count=self.executed.total(),
             selected_not_dispatched=(self.selected-self.executed).total()+self.unknown,
             dispatched_not_selected=(self.executed-self.selected).total())


def summary(result, mark):
    details = (result.get("_slots") or {}).get("analysis_trace") or {}
    for key, count in (details.get("sentence_changes") or {}).items():
        if key in ("added", "kept", "removed", "changed"):
            mark(**{"sentences_"+key: count})
    mark(privacy_replacements=(details.get("privacy_changes") or {}).get("identity"),
         returned_sources=details.get("returned"))
    if isinstance(details.get("revised_indices"), list):
        mark(revised_options=len(details["revised_indices"]))
    if details.get("search_status") not in (None, "not_run"):
        mark(search_failed=details["search_status"] != "ok")


def usage(data, mark):
    values = data.get("usage")
    values = values if isinstance(values, dict) else {}
    def count(*items):
        return next((v for v in items if type(v) is int and 0 <= v < 10**9), None)
    inp = count(values.get("input_tokens"), values.get("prompt_tokens"))
    out = count(values.get("output_tokens"), values.get("completion_tokens"))
    total = count(values.get("total_tokens"))
    if total is None and None not in (inp, out):
        total = inp + out
    details = values.get("input_tokens_details") or values.get("prompt_tokens_details") or {}
    cached = count(details.get("cached_tokens") if isinstance(details, dict) else None,
                   values.get("cache_read_input_tokens"), values.get("prompt_cache_hit_tokens"))
    cost = values.get("cost_usd")
    known = type(cost) in (float, int) and 0 <= cost < 1000
    mark(input_tokens=inp, output_tokens=out, total_tokens=total, cached_tokens=cached,
         usage_known=any(x is not None for x in (inp, out, total)),
         credits=count(values.get("credits")), cost_known=known,
         cost_microusd=round(cost*1_000_000) if known else None)


@contextmanager
def transport(turn, req, span, mark):
    endpoint = ENDPOINTS.get((req.url.host, req.url.path)) if turn is not None else None
    if not endpoint:
        yield None
        return
    provider, operation = endpoint
    name = provider+"."+operation
    with span(turn, name) as entry:
        turn.calls[name] += 1
        attribute(entry, "provider", {"stringValue": provider})
        mark(provider_call_number=turn.calls[name], usage_known=False, cost_known=False)
        if name in turn.failed:
            mark(retry_after_failure=True)
        if provider in ("openai", "opencode", "orcarouter"):
            with suppress(Exception):
                payload = json.loads(req.content)
                model = payload.get("model")
                if provider == "openai":
                    for item in reversed(payload.get("input") or []):
                        if not isinstance(item,dict) or item.get("type") != "function_call_output":
                            continue
                        raw = item.get("output")
                        if not isinstance(raw,str) or '"grade_b_signals"' not in raw:
                            continue
                        data = json.loads(raw)
                        groups = data.get("economic_decision",data).get("grade_b_signals",[])
                        if groups:
                            mark(price_b_hypothesis_groups=sum(g["use"]=="hypothesis_only" for g in groups),
                                 price_b_conditional_groups=sum(g["use"]=="conditional_check" for g in groups))
                            break
                if isinstance(model, str) and MODEL.fullmatch(model):
                    attribute(entry, "model", {"stringValue": model})
        result = []
        try:
            yield result
        except BaseException as exc:
            turn.failed.add(name)
            mark(success=False, timeout=isinstance(exc, (httpx.TimeoutException, TimeoutError)),
                 cancelled=type(exc).__name__ == "CancelledError")
            raise
        else:
            with suppress(Exception):
                response = result[0]
                ok = response.is_success
                mark(http_status=response.status_code, success=ok, failure_429=response.status_code == 429,
                     failure_503=response.status_code == 503)
                if not ok:
                    entry["status"] = {"code": 2}
                    turn.failed.add(name)
                else:
                    turn.failed.discard(name)
                if response.is_stream_consumed and len(response.content) <= 4_000_000:
                    usage(response.json(), mark)


@contextmanager
def hooks(active, root, span, mark):
    """Scope probes to the current merchant turn, including the SSE worker."""
    import fastapi.routing as routing
    import psycopg
    from eatlog_api.domains.ai import (
        agent, audit, business_decision, contacts, conversation_reports, economic_analysis,
        external_search, harness, jev, manus_report, merchant_routing, merchant_choices, presentation,
        price_context, menu_sources, market_comparison, privacy, report_artifacts, report_content, report_files, research_loop,
        router, sessions, specialist,
    )
    endpoint = routing.run_endpoint_function
    send_message = sessions.send_message
    load_session = sessions.load_session
    sync_send, async_send = httpx.Client.send, httpx.AsyncClient.send
    execute = psycopg.Cursor.execute

    @wraps(endpoint)
    async def enter(*args, **kw):
        dep = kw.get("dependant")
        fn = getattr(dep, "call", None)
        if fn is send_message or fn is router.chat:
            merchant = getattr(kw.get("values", {}).get("data"), "mode", None) == "merchant"
            with root(merchant):
                return await endpoint(*args, **kw)
        return await endpoint(*args, **kw)

    @wraps(send_message)
    def stream(*args, **kw):
        with root():
            return send_message(*args, **kw)

    @wraps(load_session)
    def loaded(*args, **kw):
        result = load_session(*args, **kw)
        turn = active.get()
        if turn is not None and isinstance(result, dict) and result.get("mode") == "merchant":
            turn.merchant = True
        return result

    @wraps(sync_send)
    def send(self, request, *args, **kw):
        with transport(active.get(), request, span, mark) as responses:
            response = sync_send(self, request, *args, **kw)
            if responses is not None:
                responses.append(response)
            return response

    @wraps(async_send)
    async def asend(self, request, *args, **kw):
        with transport(active.get(), request, span, mark) as responses:
            response = await async_send(self, request, *args, **kw)
            if responses is not None:
                responses.append(response)
            return response

    @wraps(execute)
    def query(self, query, *args, **kw):
        turn = active.get()
        if turn is None or not isinstance(query, str) or not query.lstrip()[:7].upper().startswith("SELECT"):
            return execute(self, query, *args, **kw)
        turn.reads += 1
        # Keep a total even on turns with hundreds of reads.
        if turn.reads > 64:
            return execute(self, query, *args, **kw)
        with span(turn, "db.read"):
            return execute(self, query, *args, **kw)

    audit_tool = audit.ExecutionAudit.tool
    record = research_loop.Run.record

    @wraps(audit_tool)
    def tool(self, name, status, *args, **kw):
        turn = active.get()
        if turn is not None and isinstance(name, str):
            if status == "completed":
                turn.completed[name] += 1
            elif status == "failed":
                turn.failed_tools += 1
        return audit_tool(self, name, status, *args, **kw)

    @wraps(record)
    def evidence(self, event, **fields):
        if active.get() is not None:
            with suppress(Exception):
                if event == "answer" and isinstance(fields.get("sources"), list):
                    mark(cited_sources=len(fields["sources"]))
                elif event == "stop":
                    mark(retained_sources=fields.get("retained"), candidate_sources=fields.get("candidates"))
        return record(self, event, **fields)

    def probe(obj, method, label):
        original = getattr(obj, method)

        @wraps(original)
        def wrapped(*args, **kw):
            turn = active.get()
            if turn is None or (label == "privacy.input" and not kw.get("query")):
                return original(*args, **kw)
            name = label
            before = None
            with suppress(Exception):
                if label == "routing.jev":
                    turn.reverse_only = isinstance(args[0], jev.ClarifiedRequest)
                elif label == "routing.initial" and (turn.reverse_only or len(args)>1 or kw.get("first")):
                    name = "routing.reverse"
                elif label == "report.render":
                    fmt = args[1] if len(args) > 1 else kw.get("fmt")
                    if fmt in ("pdf", "docx", "json"):
                        name = "report."+fmt
                elif label == "review.other":
                    task = args[1] if len(args) > 1 else kw.get("task")
                    if task in ("economics", "report", "strategy", "ranking"):
                        name = "review."+task
                elif label == "report.edit" and isinstance(args[0], dict):
                    # Only compare known field boundaries in memory. No content leaves the frame.
                    before = {k: hash(str(v)) for k, v in args[0].items()}
                elif label == "tools.dispatch":
                    tool = args[0] if args else kw.get("name")
                    if isinstance(tool, str):
                        turn.executed[tool] += 1
            with span(turn, name):
                try:
                    result = original(*args, **kw)
                except Exception as exc:
                    if label.startswith("validation."):
                        mark(validation_passed=False)
                    if label == "tools.dispatch":
                        mark(tool_failed=True)
                    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
                        mark(timeout=True)
                    raise
                with suppress(Exception):
                    if label in ("prices.evidence","prices.coverage"):
                        mark(**result)
                    elif label in ("prices.screen", "prices.benchmark","prices.sources"):
                        mark(**result[1])
                    elif label == "routing.initial":
                        rows = args[0]
                        first = args[1] if len(args)>1 else kw.get("first")
                        turn.reason = resolution(rows, first, result, jev.RECHECK_BELOW)
                        mark(resolution=turn.reason, accepted=result is not None,
                             threshold_bp=round(jev.RECHECK_BELOW*10000))
                        if "purpose" in rows:
                            mark(task=rows["purpose"].choice,task_confidence_bp=round(rows["purpose"].confidence*10000))
                        if "focus" in rows:
                            mark(primary=rows["focus"].choice,primary_confidence_bp=round(rows["focus"].confidence*10000))
                        if "goal" in rows:
                            mark(outcome_hint=rows["goal"].choice,task_confidence_bp=round(rows["goal"].confidence*10000))
                        if "intent" in rows:
                            mark(selected_domains=sum(k.startswith("d_") and v.choice=="yes" and v.confidence>=jev.RECHECK_BELOW for k,v in rows.items()))
                            for k in ("intent","output","action","need"):
                                if k in rows:
                                    mark(**{k if k=="intent" else k+"_kind":rows[k].choice, k+"_confidence_bp":round(rows[k].confidence*10000)})
                        for key in ("task","primary","secondary","review"):
                            if key in rows:
                                mark(**{key:rows[key].choice, key+"_confidence_bp":round(rows[key].confidence*10000)})
                        if isinstance(first,dict) and "secondary" in first and "secondary" in rows:
                            mark(secondary_disagreement=first["secondary"].choice != rows["secondary"].choice)
                        if result is not None:
                            mark(final_secondary=result.secondary, secondary_reason=result.secondary_reason,
                                 secondary_duplicate=result.secondary_reason == "duplicate_primary")
                            if result.secondary != "none":
                                source = first if result.secondary_reason == "preserved_initial" else rows
                                mark(secondary_effective_bp=round(source["secondary"].confidence*10000))
                    elif label == "routing.candidates":
                        mark(clarification_reason=turn.reason, presented_count=len(result),
                             required_fields=sum(len(row["fields"]) for row in result.values()))
                    elif label == "routing.selection":
                        mark(user_selected=bool(result))
                        if result:
                            mark(selection_task=result["task"], selection_topic=result["topic"])
                    elif label == "privacy.scan":
                        mark(matched_names=len(result.names))
                    elif label in ("privacy.input", "privacy.outbound", "privacy.report"):
                        mark(people=len(args[0]._people), aliases=len(args[0]._aliases))
                        if label == "privacy.input":
                            mark(input_processed=True, input_changed=args[1] != result)
                    elif label in ("routing.python", "routing.apply", "routing.expand"):
                        mark(groups=len(result.topics), clarification_needed=result.clarify)
                        if label == "routing.expand":
                            mark(routing_changed=result.topics != args[0].topics)
                    elif label == "routing.scope":
                        mark(groups=len(args[0].topics), offered_tools=len(result.get("tools") or []))
                    elif label == "routing.jev":
                        if jev.active_mode():
                            mark(routing_variant=jev.strategy())
                        mark(verify_scope=bool(result and result.verify))
                        if result and result.task == "unclear" and not result.can_clarify:
                            if (turn.reverse_only or turn.calls["opencode.jev"] > 1) and not any(
                                    s["name"]=="routing.reverse" for s in turn):
                                turn.reason = "reverse_unavailable"
                            mark(clarification_reason=turn.reason)
                        mark(result_available=result is not None)
                    elif label == "economics.evaluate":
                        mark(economics_steps=len(result["economic_analysis"]))
                    elif label == "economics.finalize":
                        choice = args[1]
                        option = args[0]["validation"].get("selected_index")
                        if choice and type(choice[0]) is int and type(option) is int:
                            mark(option_proposed=choice[0], option_changed=choice[0] != option)
                    elif label == "search.filter":
                        run = args[5] if len(args) > 5 else kw["run"]
                        mark(returned_sources=run.total_returned, selected_sources=len(result))
                        if run.total_returned >= len(result):
                            mark(not_selected_sources=run.total_returned-len(result))
                    elif label.startswith("response."):
                        mark(text_changed=args[0] != result)
                    elif label.startswith("validation."):
                        mark(validation_passed=True)
                    elif label == "review.other":
                        event = args[0].trace
                        reason = event.get("reason")
                        mark(fallback_deadline=reason == "insufficient_time",
                             fallback_rate_limit=reason == "provider_retry_after" or event.get("http") == 429,
                             fallback_configuration=reason == "invalid_configuration",
                             retry_wait_seconds=event.get("retry_after"),
                             result_available=result is not None, fallback=event.get("fallback"),
                             timeout=event.get("status") == "timeout",
                             fallback_validation=event.get("status") in ("invalid_json", "invalid_schema", "invalid_semantics"),
                             fallback_provider=bool(event.get("http") and event["http"] >= 400))
                    elif label == "report.fallback":
                        mark(fallback=True)
                    elif label == "report.save" and isinstance(result, dict):
                        mark(report_reused=result.get("reused"), report_refreshed=result.get("refreshed"))
                    elif label == "report.edit" and before is not None:
                        after = result if isinstance(result, dict) else args[0]
                        keys = before.keys() | after.keys()
                        for key, field in (("report_title", "report_title_changed"), ("summary", "report_summary_changed"),
                                           ("analysis_sections", "report_sections_changed"), ("strategies", "report_actions_changed")):
                            if key in keys:
                                mark(**{field: key not in before or key not in after or before[key] != hash(str(after[key]))})
                        mark(report_field_changes=sum(k not in before or k not in after or
                             before[k] != hash(str(after[k])) for k in keys))
                return result
        stack.enter_context(patch.object(obj, method, wrapped))

    with ExitStack() as stack:
        for obj, method, replacement in (
            (research_loop.Run, "record", evidence), (audit.ExecutionAudit, "tool", tool),
            (routing, "run_endpoint_function", enter), (sessions, "send_message", stream),
            (sessions, "load_session", loaded), (psycopg.Cursor, "execute", query),
            (httpx.Client, "send", send), (httpx.AsyncClient, "send", asend)
        ):
            stack.enter_context(patch.object(obj, method, replacement))
        for obj, method, label in (
            (contacts, "prepare", "privacy.scan"),
            (privacy, "check_merchant_input", "privacy.check"),
            (privacy.ModelBoundary, "minimize_text", "privacy.input"),
            (privacy.ModelBoundary, "responses", "privacy.outbound"),
            (privacy.ModelBoundary, "report_input", "privacy.report"),
            (agent, "classify_question", "routing.question"),
            (jev.Hint, "apply", "routing.apply"),
            (merchant_routing.Plan, "request", "routing.scope"),
            (merchant_routing, "route", "routing.python"),
            (merchant_routing.Plan, "extend", "routing.expand"),
            (jev, "classify", "routing.jev"),
            (jev, "_resolve", "routing.initial"),
            (jev, "_goal_hint", "routing.initial"),
            (merchant_choices, "options", "routing.candidates"),
            (merchant_choices, "selection", "routing.selection"),
            (harness, "dispatch", "tools.dispatch"),
            (agent, "checked_output", "validation.json"),
            (business_decision.Decision, "evaluate", "economics.evaluate"),
            (business_decision, "simulate_options", "economics.simulate"),
            (economic_analysis.PromotionAnalysis, "evaluate", "python.calculate"),
            (agent, "_finalize_decision", "economics.finalize"),
            (specialist.Specialist, "_ask", "review.other"),
            (menu_sources, "prepare", "prices.sources"),
            (menu_sources, "coverage", "prices.coverage"),
            (price_context, "evidence_counts", "prices.evidence"),
            (price_context, "screen", "prices.screen"),
            (price_context, "classify", "prices.classify"),
            (market_comparison, "benchmark_rows", "prices.benchmark"),
            (research_loop, "gather", "search.filter"),
            (presentation, "render_decision", "response.render"),
            (presentation, "public_answer", "response.render"),
            (external_search, "retain_cited_lines", "response.evidence"),
            (conversation_reports, "compose", "report.compose"),
            (conversation_reports, "saved_evidence_outline", "report.fallback"),
            (conversation_reports, "parse_outline", "validation.json"),
            (conversation_reports, "_check_references", "validation.references"),
            (conversation_reports, "refresh_saved", "report.edit"),
            (report_content, "validate", "validation.report"),
            (report_content, "structure", "report.edit"),
            (manus_report, "draft", "manus.draft"),
            (report_files, "render", "report.render"),
            (report_artifacts, "save", "report.save"),
        ):
            probe(obj, method, label)
        yield
