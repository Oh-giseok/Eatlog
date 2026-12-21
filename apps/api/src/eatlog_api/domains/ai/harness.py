"""Shared AI execution policy. WRITE and approval execution remain disabled."""
import json
import time
from datetime import date, datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator



class ToolType(str, Enum):
    READ = 'READ'
    UI_ACTION = 'UI_ACTION'
    WRITE = 'WRITE'


class AnswerMode(str, Enum):
    """Reserved modes; no mode changes permissions or data access."""
    AUTO = 'auto'
    DATA = 'data'
    ANALYSIS = 'analysis'
    STRATEGY = 'strategy'
    REALISTIC = 'realistic'
    BALANCED = 'balanced'
    CREATIVE = 'creative'


class UICommand(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['open_page','set_filter']
    page: Literal['home','search','store_detail','reservation','reservations','waitlist','history',
                  'dashboard','crm_customers','crm_reservations','crm_waitlist','crm_visits','crm_sales','crm_reviews','crm_settings','crm_complaints','crm_staff','crm_campaigns','crm_pos']
    filter_name: Literal['period','category','status'] | None = None
    store_id: UUID | None = None
    filter_value: Literal['today','yesterday','last_7','last_15','last_30','this_week','this_month',
                          'all','active','completed','cancelled','한식','중식','일식','양식','카페','분식','디저트'] | None = None

    @model_validator(mode='after')
    def validate_action(self):
        if self.action == 'set_filter' and (not self.filter_name or not self.filter_value):
            raise ValueError('filter required')
        values={'period':{'today','yesterday','last_7','last_15','last_30','this_week','this_month'},
                'category':{'all','한식','중식','일식','양식','카페','분식','디저트'},
                'status':{'all','active','completed','cancelled'}}
        if self.action == 'set_filter' and self.filter_value not in values[self.filter_name]:
            raise ValueError('filter value does not match filter')
        if self.action == 'open_page' and (self.filter_name is not None or self.filter_value is not None):
            raise ValueError('filter not allowed')
        if self.store_id is not None and (self.action != 'open_page' or self.page not in ('store_detail', 'reservation')):
            raise ValueError('store target not allowed')
        return self


CUSTOMER_PAGES = frozenset({'home','search','store_detail','reservation','reservations','waitlist','history'})
MERCHANT_PAGES = frozenset({'dashboard','crm_customers','crm_reservations','crm_waitlist','crm_visits','crm_sales','crm_reviews','crm_settings','crm_complaints','crm_staff','crm_campaigns','crm_pos'})

# Entries are added only after the corresponding shared service contract and
# integration tests are reviewed. Existing implementations remain available
# for isolated tests, but are not exposed to the model by default.
from . import business_decision, external_search, tools, report_commands

APPROVED_DOMAIN_TOOLS = frozenset((*tools.SPECS, *tools.MERCHANT_SPECS,
                                   *tools.CUSTOMER_DETAIL_SPECS, *tools.MERCHANT_DETAIL_SPECS))


class ScreenContext(BaseModel):
    model_config = ConfigDict(extra='forbid')
    page: Literal['home','search','store_detail','reservation','reservations','waitlist','history',
                  'dashboard','crm_customers','crm_reservations','crm_waitlist','crm_visits','crm_sales','crm_reviews','crm_settings','crm_complaints','crm_staff','crm_campaigns','crm_pos']
    period_start: date | None = None
    period_end: date | None = None
    selected_store_id: UUID | None = None
    selected_customer_ref: UUID | None = None
    selected_booking_ref: UUID | None = None
    selected_booking_kind: Literal['reservation','waitlist'] | None = None
    selected_menu_id: UUID | None = None
    reservation_step: Literal["conditions", "choose_seat", "select_table", "edit_conditions"] | None = None
    reservation_start: AwareDatetime | None = None
    party_size: int | None = Field(default=None, gt=0, le=50)
    selected_table_id: UUID | None = None
    filter_name: Literal['period', 'category', 'status'] | None = None
    filter_value: Literal['today','yesterday','last_7','last_15','last_30','this_week','this_month',
                          'all','active','completed','cancelled','한식','중식','일식','양식','카페','분식','디저트'] | None = None

    @model_validator(mode='after')
    def validate_period(self):
        if (self.period_start is None) != (self.period_end is None) or (self.period_start and self.period_start > self.period_end):
            raise ValueError('Invalid context period')
        return self


class ConfirmationProposal(BaseModel):
    """Response contract only: cannot create a valid approval or execute a write."""
    model_config = ConfigDict(extra='forbid')
    action: str = Field(max_length=80)
    target: str = Field(max_length=120)
    title: str = Field(max_length=120)
    description: str = Field(max_length=500)
    before: dict | None = None
    after: dict | None = None
    impact: str = Field(max_length=500)
    confirmation_id: str | None = None
    expires_at: datetime | None = None
    choices: tuple[Literal['yes'], Literal['no']] = ('yes','no')
    execution_available: Literal[False] = False


class ResearchTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_label: str | None = Field(default=None, max_length=32, description=(
        "Only for an explicitly quoted public product or brand label. Local evidence matching only. "
        "Also supply its separate public product category in required_entities. Never use a person or address."))
    purpose: Literal["statistics","offer","policy","event","study","case","general"] = "general"
    concepts: list[str] = Field(default_factory=list, max_length=8)
    comparisons: list[str] = Field(default_factory=list, max_length=3,
        description="Two or three distinct public comparison products verbatim in this request. Keep shared locations and other constraints in required_entities.")
    aspects: list[Literal["adoption","monthly","cost","sample","institution","premium"]] = Field(
        default_factory=list, max_length=6,
        description="Independent evidence needs, e.g. deployment and monthly fee. Never substitute purchase price for rent.")
    required_entities: list[str] = Field(default_factory=list, max_length=8, description="One atomic public subject per item, copied verbatim from this question. Keep location, product and metric separate. Put evidence requirements in aspects, not here. No inferred places, dates, task descriptions or private identifiers.")
    recent: bool = False


class PublicResearchRequest(ResearchTask):
    topic: external_search.PublicTopic = external_search.PublicTopic.PUBLIC
    tasks: list[ResearchTask] = Field(default_factory=list, max_length=3, description=(
        "For independently scoped public clauses or coordinated lists with distinct subjects, "
        "supply one task per clause in order with mandatory verbatim public subjects. "
        "For shared scope use comparisons, metrics or aspects instead. Never copy user text or private fields."))
    occasion: Literal["봄","여름","가을","겨울","연말","연초","공휴일","기념일"] | None = None


def normalize_research_arguments(args, message):
    """Discard an invented category, never use it as a query or an authority."""
    if (isinstance(args, dict) and message and isinstance(args.get("topic"), str)
            and args["topic"] not in {t.value for t in external_search.PublicTopic}
            and (args.get("required_entities") or args.get("concepts") or args.get("tasks"))):
        return {**args, "topic": external_search.PublicTopic.PUBLIC.value}
    return args


class PriorEvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["observations", "sources", "reports"]
    sources_only: bool = Field(default=False, description="True only when the user wants just the earlier source titles or links, without new analysis.")


PRIOR_EVIDENCE = "read_prior_analysis_evidence"
PLAN_REPORT = "plan_analysis_report"


def _empty_payments(views):
    """An empty currency collection is not an observed zero, nor a failed read."""
    for view in views:
        field = {"store_visit_summary":"paid_totals_by_currency",
                 "store_recorded_payments":"current"}.get(view.get("kind"))
        if field and view.get(field) == []:
            bounds = view.get("period") or view
            period = {k:bounds[k] for k in ("start","end","start_date","end_date","timezone") if k in bounds}
            yield {"source":view["kind"], "period":period, "payments":"no_records"}


def recent_evidence(history):
    """One authorized snapshot, attached to its own turn. No raw tool rows or inferred facts."""
    from . import conversation_reports as reports, report_fields
    from .tools import MERCHANT_SPECS

    for offset, turn in enumerate(reversed(history or []), 1):
        if turn.get("role") != "assistant":
            continue
        views = turn.get("read_views") or []
        if turn.get("confirmations") or turn.get("has_approval"):
            break
        if not views:
            if turn.get("tools_used") or turn.get("report_context"):
                break
            continue
        kinds = {v.get("kind") for v in views}
        used = turn.get("tools_used") or []
        if not turn.get("created_at") or (kinds | set(used)) & report_fields.PRIVATE_TOOLS:
            break
        try:
            material = reports.evidence([turn])
        except (KeyError, TypeError, ValueError, IndexError):
            # Legacy/incomplete cards must not make the following turn unusable.
            break
        entry = material["conversation"][0]
        data = {}
        missing = list(_empty_payments(views))
        if missing:
            data["empty"] = missing
        groups = {}
        metrics = [m for m in material["metrics"] if not m["conflict"]]
        for m in metrics[:12]:
            context = {k:m[k] for k in ("source","period","period_role","classification","timezone") if m.get(k)}
            if m["classification"] != "actual" or m["field"].startswith("catalog:"):
                context["basis"] = m["basis"][:140]
            group = groups.setdefault(json.dumps(context,sort_keys=True), {**context,"values":[]})
            group["values"].append([m["name"][:80],m["value"],m["unit"]])
        if groups:
            data["metrics"] = list(groups.values())
            if len(metrics) > 12:
                data["more_metrics"] = True
        for key in ("selected_action","decision_goal","catalog_notes"):
            if entry.get(key):
                data[key] = entry[key]
        if "decision_options" in kinds:
            from . import business_decision, presentation
            from typing import get_args
            trace = (turn.get("_slots") or {}).get("analysis_trace") or {}
            if advice := presentation.price_decision_codes(trace.get("final_assessment")):
                data["prior_price_advice"] = advice
            if trace.get("model_reported_review_use") in presentation.REVIEW_USE:
                data["model_reported_review_use"] = trace["model_reported_review_use"]
                if trace.get("review_basis") in presentation.REVIEW_BASIS:
                    data["review_basis"] = trace["review_basis"]
            focus = [lens for lens in trace.get("economic_focus", []) if lens in get_args(business_decision.Lens)]
            if focus:
                data["economic_focus"] = focus
            for view in views:
                if view.get("kind") == "decision_options" and entry.get("selected_action"):
                    for selected, option in business_decision.owner_options(view):
                        if selected and option.get("action") == entry["selected_action"]:
                            data["trial_conditions"] = {k:reports.clean(option[k])[:120] for k in
                                ("cost_or_risk","measure","stop_condition") if option.get(k)}
                            break
        if material["sources"]:
            data["source_count"] = len(material["sources"])
        if not data:
            break
        data.update(recorded_at=str(turn["created_at"]), historical=True)
        data["reads"] = list(dict.fromkeys(t for t in used if t in MERCHANT_SPECS))[:6]
        return offset, data
    return None


def prior_evidence(history, kind):
    """Select recent, authorized projections; never return a raw tool response."""
    from . import conversation_reports as reports
    rows = []
    for turn in reversed(history or []):
        if turn["role"] != "assistant":
            continue
        stamp = str(turn.get("created_at") or "")
        if kind == "reports":
            if turn.get("report_context"):
                rows.append({"recorded_at":stamp, **turn["report_context"]})
        else:
            material = reports.evidence([{**turn,"created_at":stamp}]) if stamp else None
            if not material:
                continue
            if kind == "sources":
                rows.extend({k:s[k] for k in ("title","url","published_date","retrieved_at","recorded_at","excerpt") if k in s}
                            for s in material["sources"])
            else:
                rows.extend({"recorded_at":stamp, **item} for item in _empty_payments(turn.get("read_views") or []))
                rows.extend({k:m[k] for k in ("name","exact_value","value","unit","period","basis","source","recorded_at") if k in m}
                            for m in material["metrics"] if not m["conflict"])
        if rows:
            break
    return {"status":"ok" if rows else "no_results", "historical":True, "entries":rows[:16], "more_results":len(rows)>16}


class ReportFormat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["pdf","docx","json"]


def registry(mode, *, research=False, report_format=None, prior=False, decision=False):
    if mode not in ('customer', 'merchant'):
        raise ValueError('Invalid role')
    specs = tools.SPECS if mode == 'customer' else tools.MERCHANT_SPECS
    result = {'ui_action': {'schema': UICommand,
            'description': 'Only for an explicit request to open or move to an allowed screen. Suggest a navigation button; do not use for status, list, count, or other factual READ questions. Never execute a write.',
            'type': ToolType.UI_ACTION, 'roles': (mode,),
            'requires_confirmation': False, 'permissions': ('server_session',), 'handler': None}}
    result.update({name: {**spec, 'type': ToolType.READ, 'roles': (mode,),
                          'requires_confirmation': False}
                   for name, spec in specs.items()})
    if decision and mode == "merchant":
        result[business_decision.TOOL] = {"schema":business_decision.EvidencePlan,
            "description":business_decision.DESCRIPTION, "type":ToolType.READ, "permissions":("server_session",)}
    if prior and mode == "merchant":
        result[PRIOR_EVIDENCE] = {"schema":PriorEvidenceRequest, "description":"Retrieve the last matching verified observations, source titles and URLs, or report formats for a follow-up. Use before a new external search for previous sources. Historical observations are not current facts.",
            "type":ToolType.READ,"permissions":("server_session",)}
    if research and mode == 'merchant':
        result[external_search.TOOL] = {'schema': PublicResearchRequest,
                                        'description': 'Plan public research in one call. Separate independent scopes into tasks, preserve common constraints and evidence needs. Skip for internal facts, generic brainstorming, copywriting or actions.',
                                        'type': ToolType.READ, 'permissions': ('reports.read',)}
    if mode=="merchant" and report_format=="plan":
        result[PLAN_REPORT] = {"schema":report_commands.SaveRequest, "description":"When the user explicitly wants fresh analysis AND a saved file in this request, choose its formats before reading data. This schedules a save only after successful observations and synthesis. Do not use for analysis alone.",
            "type":ToolType.UI_ACTION, "permissions":("reports.read",)}
    if mode == "merchant" and report_format in ("pdf","docx","json","context"):
        result[report_commands.TOOL] = {"schema": report_commands.SaveRequest if report_format == "context" else ReportFormat,
            "description":"Persist files only on a user request to save/export an analysis. Interpret references, exclusions and implicit formats from recent messages. Use current_analysis when the user wants to store findings, including the analysis in the preceding answer. Use previous_report only when the user specifically refers to an already saved file or requests its remaining formats. Use missing for its remaining formats, all for all three, explicit for specified formats, choose when format is unspecified. Do not call for questions, examples, negation, retrieval or an ambiguous target.",
            "type":ToolType.UI_ACTION, "permissions":("reports.read",)}
    return result


def definitions(mode, *, include_navigation=True, research=False, report_format=None, prior=False, decision=False):
    # Keep legacy names dispatchable for existing callers, but give the model
    # one clear tool per public search/detail/complaint intent.
    legacy_customer_aliases = {'search_stores', 'store_detail', 'my_complaints'} if mode == 'customer' else set()
    return [{'type':'function','name':name,'description':spec['description'],
             'parameters':spec['schema'].model_json_schema(),'strict':False}
            for name,spec in registry(mode, research=research, report_format=report_format, prior=prior, decision=decision).items()
            if name not in legacy_customer_aliases and (include_navigation or name != 'ui_action')]


class Budget:
    def __init__(self, max_calls=8, max_seconds=45):
        self.started = time.monotonic()
        self.deadline = self.started + max_seconds
        self.max_calls = max_calls
        self.calls = 0
        self.seen = set()

    def allow_analysis(self, mode, *, eligible):
        """Extend only an active merchant analysis from the ORIGINAL start."""
        if mode == "merchant" and eligible:
            self.check_time()
            self.deadline = self.started + 120
        return self.deadline

    def check_time(self):
        if time.monotonic() >= self.deadline:
            raise HTTPException(504,detail={'code':'AI_TIME_LIMIT','message':'AI 처리 시간이 초과되었습니다.'})

    def take(self, name, args):
        self.check_time()
        self.calls += 1
        if self.calls > self.max_calls: raise HTTPException(503,detail={'code':'AI_TOOL_LIMIT'})
        fingerprint=(name,json.dumps(args,sort_keys=True,ensure_ascii=False,default=str))
        if fingerprint in self.seen: return False
        self.seen.add(fingerprint)
        return True


def dispatch(name, arguments, account_id, mode, store_id=None, *, research_topic=None, research_terms=(), research_message=None, report_format=None, prior_history=None):
    spec=registry(mode, research="optional" if research_topic=="optional" else research_topic is not None, report_format=report_format,prior=prior_history is not None).get(name)
    if spec is None: raise ValueError('Unknown or disallowed tool')
    if name == external_search.TOOL:
        arguments = normalize_research_arguments(arguments, research_message)
    args=spec['schema'].model_validate(arguments)
    if name == PLAN_REPORT:
        if args.target != "current_analysis":
            raise ValueError("A new analysis cannot target an archived report")
        return args.model_dump()
    if name == PRIOR_EVIDENCE:
        return prior_evidence(prior_history,args.kind)
    if name == report_commands.TOOL:
        if report_format == "context":
            return {"answer":"보고서 저장 요청", "tools_used":[name], "report_request":args.model_dump(),
                    "reservation_execution_available":False}
        if args.format != report_format:
            raise ValueError("Report format mismatch")
        return {"answer":"보고서 저장 요청", "tools_used":[name], "report_command":args.format,
                "reservation_execution_available":False}
    if name == external_search.TOOL:
        if isinstance(args, PublicResearchRequest):
            if research_topic == "optional" or args.topic != external_search.PublicTopic.PUBLIC:
                research_topic = args.topic
            if args.occasion:
                research_terms = tuple(dict.fromkeys((args.occasion,*research_terms)))[:5]
            if research_message is not None:
                from .market_comparison import scoped_offer
                run = external_search.research_loop.current()
                research_terms = scoped_offer(research_message, args, research_terms, external_search.CONCEPTS,
                                              run.market_scope, run.product)
                if (run.resolve_area and research_terms.local and research_terms.purpose=="offer"
                        and not research_terms.blocked and not research_terms.parts
                        and not research_terms.comparisons and len(research_terms.must)==1
                        and not research_terms.must[0].endswith("역")):
                    run.market_scope = run.resolve_area()
                    if run.market_scope.get("area"):
                        from .market_comparison import localize
                        run.product = research_terms.must[0]
                        research_terms = localize(research_terms,run.market_scope,run.product)
                if research_terms.category_basis:
                    # 시세 표본도 매장 고유 메뉴명이 아니라 일반 메뉴 단어로 찾는다.
                    run.product = research_terms.category_basis
                run.validated_plan = research_terms
                run.record("validated_plan", purpose=research_terms.purpose, required=len(args.required_entities),
                           optional=len(args.concepts), comparisons=len(args.comparisons),
                           targets=len(research_terms.must), indicators=len(research_terms.metrics),
                           constraints=research_terms.requirements, diagnostics=research_terms.diagnostics)
                run.needs_cost_review = any(
                    part.purpose in ("case","study","general") and
                    {"adoption","cost","monthly","maintenance"}.intersection(part.requirements)
                    for part in research_terms.parts or (research_terms,))
            else:
                research_terms = external_search.plan_terms(args.concepts,args.purpose,args.recent,research_terms)
        return external_search.search(account_id, store_id, research_topic, research_terms)
    if spec['type'] == ToolType.WRITE:
        raise HTTPException(403,detail={'code':'AI_WRITE_DISABLED'})
    if spec['type'] == ToolType.UI_ACTION:
        if args.page not in (CUSTOMER_PAGES if mode == 'customer' else MERCHANT_PAGES):
            raise HTTPException(403, detail={'code': 'UI_ACTION_NOT_ALLOWED'})
        if args.store_id is not None:
            raise HTTPException(403, detail={'code': 'AI_DOMAIN_TOOL_PENDING'})
        return {'status': 'suggested', 'command': args.model_dump(mode='json', exclude_none=True)}
    if spec['type'] == ToolType.READ:
        return jsonable_encoder(tools.execute(name, args, account_id, mode, store_id))
    raise ValueError('Unknown or disallowed tool')
