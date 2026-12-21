"""Request-local, bounded public research. No raw prompts or provider bodies in logs."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from hashlib import sha256
import logging
from time import monotonic
from typing import Callable
from uuid import uuid4

from . import research_evidence as evidence


POLICY = "public-v10-scoped-evidence"
MAX_SEARCHES = 3
SYNTHESIS_RESERVE = 10
_current = ContextVar("public_research", default=None)
_log = logging.getLogger(__name__)


@dataclass
class Run:
    request: str
    session: object = None
    limit: int = 1  # Standalone adapter calls outside a merchant scope do not retry.
    deadline: float = float("inf")
    calls: int = 0
    extracts: int = 0
    public_links: set[str] = field(default_factory=set, repr=False)
    credits: int = 0
    returned: int = 0
    total_returned: int = 0
    filter_stage: str = ""
    region_missing: bool = False
    needs_cost_review: bool = False
    strategy: bool = False
    market_scope: dict = field(default_factory=dict)
    resolve_area: Callable | None = field(default=None,repr=False)
    product: str | None = None
    signature: frozenset | None = None
    reasons: dict | None = None
    rejected: dict = field(default_factory=dict)
    undated_or_stale: set = field(default_factory=set, repr=False)
    # 날짜 미확인 참고 가격 발췌(최대 3건). 인용·시세 계산에는 쓰지 않는다.
    undated_references: list = field(default_factory=list, repr=False)
    validated_plan: evidence.Plan | None = None
    offer_status: dict = field(default_factory=dict, repr=False)
    listing_review: dict = field(default_factory=dict, repr=False)
    listing_reviewer: Callable | None = field(default=None, repr=False)
    listing_candidates: dict = field(default_factory=dict, repr=False)
    price_grades: dict = field(default_factory=dict, repr=False)
    offer_shops: set = field(default_factory=set, repr=False)
    offer_own: str = field(default="",repr=False)
    price_urls: set = field(default_factory=set, repr=False)
    price_passages: set = field(default_factory=set, repr=False)
    price_reviewer: Callable | None = field(default=None, repr=False)
    refinement_advisor: Callable | None = None
    refined_by_advisor: bool = False

    def gaps(self, missing=None):
        """Only server reason codes leave this boundary, never rejected snippets or links."""
        grades = {}
        for task, reasons in (self.reasons or {}).items():
            if missing is not None and task not in missing:
                continue
            for reason in sorted(reasons):
                grade = evidence.classify(reason)
                if grade in ("직접 근거", "무관 자료", "확인 불가") or reason == "광고 또는 외부 지시":
                    continue
                grades.setdefault(grade, set()).add(reason)
        return {key: sorted(values)[:5] for key, values in grades.items()}

    def remaining(self):
        return self.deadline - monotonic()

    def can_request(self):
        return self.calls < min(self.limit, MAX_SEARCHES) and self.remaining() >= SYNTHESIS_RESERVE + 3

    def record(self, event, **fields):
        _log.info("public_research request=%s calls=%d event=%s %s",
                  self.request, self.calls, event, fields)


@contextmanager
def scope(session=None, deadline=float("inf"), *, limit=MAX_SEARCHES, request_id=None, strategy=False):
    run = Run(str(request_id or uuid4()), session, max(0, min(MAX_SEARCHES, limit)),
              deadline, strategy=strategy)
    token = _current.set(run)
    try:
        yield run
    finally:
        _current.reset(token)


def current():
    return _current.get() or Run(uuid4().hex)


def fingerprint(url):
    return sha256(url.encode()).hexdigest()[:16]


def tasks(plan):
    """Keep all shared constraints. Separate measures may have different primary sources."""
    if plan.parts:
        return {f"{index}/{name}": goal for index, part in zip(plan.part_ids, plan.parts, strict=True)
                for name, goal in tasks(part).items()}
    if plan.baseline:
        # Compare against a different method within the same application/region.
        shared = tuple(w for w in plan.must if evidence.NAMES.get(w)!="technology")
        return {**tasks(replace(plan, baseline="")),
                plan.baseline: replace(plan, baseline="", must=shared+(plan.baseline,))}
    if plan.comparisons:
        shared = tuple(w for w in plan.must if w not in plan.comparisons)
        return {w: replace(plan, must=shared+(w,), comparisons=()) for w in plan.comparisons}
    if plan.metrics:
        bindings = dict(plan.publisher_targets)
        return {m: replace(plan, metrics=(m,), publishers=tuple(
            p for p in plan.publishers if p not in bindings or m in bindings[p]))
            for m in plan.metrics}
    separate = {"adoption", "cost", "monthly", "maintenance"}.intersection(plan.requirements)
    if len(separate) > 1:
        shared = tuple(k for k in plan.requirements if k not in separate and k not in ("purchase","contract"))
        dependencies = {"cost":"purchase","monthly":"contract"}
        return {k: replace(plan, requirements=shared+(k,)+tuple(
            r for r in plan.requirements if r == dependencies.get(k))) for k in sorted(separate)}
    return {"subject": plan}


def coverage(plan, sources, today, run=None):
    found = {}
    for index, (name, task) in enumerate(tasks(plan).items()):
        for source in sources:
            reason, _ = evidence.assess(task, source, today)
            if run:
                if run.reasons is not None:
                    run.reasons.setdefault(name, set()).add(reason)
                run.record("candidate", task_index=index, source=fingerprint(source["url"]),
                           grade=evidence.classify(reason), reason=reason)
            if reason == "직접 근거":
                found.setdefault(name, set()).add(source["url"])
    urls = set().union(*found.values())
    return [s for s in sources if s["url"] in urls], sorted(tasks(plan).keys()-found.keys())


def refine(task, attempt, reasons):
    terms = tuple(dict.fromkeys((*task.must, *task.publishers, *task.metrics, *task.comparisons)))
    if "monthly" in task.requirements:
        labels = ("요금표", "렌탈료 약정") if "월 요금 귀속 미확인" in reasons else ("렌탈료 약정", "요금표")
    elif task.metrics:
        labels = ("공식 발표", "기준월 단위")
    elif task.local and task.purpose == "offer" and set(reasons).intersection({"판매 단위 미확인", "가격·기준월 미확인"}):
        labels = ("메뉴판 판매가", "공식 메뉴판 주소")
    elif task.local:
        labels = ("공식 메뉴판 주소", "메뉴판 판매가") if task.purpose=="offer" else ("상호 주소", "공식 자료")
    elif "최근 기준월 미확인" in reasons:
        labels = ("최신 공표 자료", "원문")
    elif "cost" in task.requirements:
        labels = ("비용 견적", "원문")
    else:
        labels = ("세부 내역", "원문")
    return replace(task, terms=terms, refinement=labels[min(attempt-1, 1)])


def gather(plan, today, query_for, fetch, error, run):
    goals = tasks(plan)
    # Outside the merchant turn scope, direct single-fetch clients stay single-shot.
    complex_query = run.strategy or plan.local or len(goals)>1 or plan.comparisons
    limit = min(run.limit, MAX_SEARCHES if complex_query else 2)
    seen, previous, pool = set(), set(), {}
    pending = list(goals)
    targeted = set()
    valid = []
    candidate = plan.parts[0] if plan.parts else plan
    unvisited = list(zip(plan.part_ids[1:], plan.parts[1:], strict=True))
    distinct_scope = plan.publisher_targets or plan.comparisons or "monthly" in plan.requirements
    if not plan.parts and 1 < len(goals) <= limit and (len(goals) == MAX_SEARCHES or distinct_scope):
        # Do not join different publishers, products or fee bases into one query.
        focused = [replace(goal, terms=tuple(dict.fromkeys(
            goal.must + goal.metrics + goal.publishers + goal.comparisons)))
                   for goal in goals.values()]
        if all(query_for(part) for part in focused):
            candidate, *remaining = focused
            unvisited = list(enumerate(remaining, 2))
    part_index = plan.part_ids[0] if plan.parts else 1
    independent = bool(plan.parts or unvisited)
    official_only = all(goal.purpose in ("statistics","policy") for goal in goals.values())
    cause = "no_official" if official_only else "insufficient"
    started = monotonic()
    stop = "budget"
    def outstanding(index):
        if plan.parts:
            return any(k.startswith(f"{index}/") for k in pending)
        return list(goals)[index-1] in pending

    while run.calls < limit and len(seen) < limit:
        query = query_for(candidate)
        if not query:
            stop = cause = "missing_public_subject"
            break
        if query in seen:
            stop = "duplicate_query"
            break
        if not run.can_request():
            stop = cause = "budget"
            break
        seen.add(query)
        run.record("query", task_count=len(pending), query_length=len(query), reason="missing" if run.calls else "initial")
        run.signature = None
        run.rejected.clear()
        try:
            rows = fetch(candidate)
        except error as exc:
            cause = exc.category
            if cause != "empty":
                stop = cause
                break
            rows = []
        # Different rejected documents must not look like the same empty response.
        signature = run.signature
        if signature is None:
            signature = frozenset((s["url"], s["excerpt"]) for s in rows)
        # A repeated document may support a different metric or a distinct period.
        identity = (part_index if independent else 0, signature)
        # Repeated empty pages for one indicator must not starve another
        # independent indicator that has not yet had a targeted search.
        untouched = len(plan.metrics)>1 and not independent and any(k not in targeted for k in pending)
        if identity in previous and not unvisited and not untouched:
            stop = "duplicate_response"
            break
        previous.add(identity)
        if rows:
            cause = "no_official" if official_only else "insufficient"
        run.record("filtered", count=len(rows))
        for row in rows:
            # The same document can yield a better excerpt for a narrower query.
            old = pool.get(row["url"])
            if not old:
                pool[row["url"]] = row
            else:
                old_missing = coverage(plan, [old], today)[1]
                new_missing = coverage(plan, [row], today)[1]
                if set(new_missing) < set(old_missing):
                    pool[row["url"]] = row
        previous_reasons = run.reasons or {}
        run.reasons = {key: previous_reasons.get(key, set()) | run.rejected.get(task, set())
                       for key, task in goals.items()}
        valid, pending = coverage(plan, pool.values(), today, run)
        if not pending and run.product and plan.purpose=="offer" and not plan.parts:
            from .market_comparison import quotes
            sample = quotes(valid,run.market_scope.get("area"),run.product,today,run.offer_own)
            sample = [row for row in sample if row.get("comparable",True)]
            if len(sample)<2:
                pending = list(goals)
                run.record("sample_shortfall", count=len(sample))
        if not pending:
            stop = "fulfilled"
            break
        # First collect independent subjects, then spend any surplus on refinements.
        while unvisited and not outstanding(unvisited[0][0]):
            unvisited.pop(0)
        if unvisited:
            part_index, candidate = unvisited.pop(0)
            continue
        target = next((name for name in pending if name not in targeted), pending[0])
        attempt = 2 if target in targeted else 1
        if run.refinement_advisor and len(seen) < limit and run.can_request():
            # Only choose among existing validated refinements, never accept generated query text.
            variants = {key: [refine(goals[key], n, run.reasons.get(key, set())).refinement
                              for n in (1, 2)] for key in pending}
            suggestion = run.refinement_advisor(pending, goals, run.reasons, variants)
            run.refinement_advisor = None
            if suggestion:
                key, n = suggestion
                alternative = query_for(refine(goals[key], n, run.reasons.get(key, set())))
                if alternative and alternative not in seen:
                    target, attempt = key, n
                    run.refined_by_advisor = True
        candidate = refine(goals[target], attempt, run.reasons.get(target, set()))
        if query_for(candidate) in seen | {None}:
            for key in dict.fromkeys([target, *pending]):
                choices = (refine(goals[key], n, run.reasons.get(key, set())) for n in (1, 2))
                unused = next((p for p in choices if query_for(p) not in seen | {None}), None)
                if unused:
                    target, candidate = key, unused
                    break
        targeted.add(target)
        if plan.parts:
            part_index = int(target.split("/", 1)[0])
        elif independent:
            part_index = list(goals).index(target) + 1
    if run.product and plan.local and plan.purpose=="offer" and not plan.parts and not plan.period:
        from . import menu_sources
        menu_sources.coverage(run, valid, today)
    # Only classify counters, never log document text, queries or rejected identifiers.
    run.filter_stage = ("coverage_passed" if valid else "before_http" if not run.calls else
                        "coverage" if pool else "filtered" if run.total_returned else
                        "empty_response" if cause == "empty" else "provider_or_budget")
    run.record("stop", reason=stop, missing_count=len(pending), retained=len(valid),
               returned=run.total_returned, candidates=len(pool), stage=run.filter_stage,
               elapsed_ms=int((monotonic()-started)*1000))
    if not valid:
        raise error(cause if seen or cause=="missing_public_subject" else "budget")
    # One document per fulfilled task before supplementary results.
    chosen = {}
    if run.product and plan.purpose=="offer" and not plan.parts:
        from .market_comparison import benchmark_rows
        sample, stats = benchmark_rows(valid,run.market_scope.get("area"),run.product,today,run.offer_own)
        # Resolve duplicates and conflicts before the five-link limit. Truncating
        # first could accidentally make a disputed seller look uncontested.
        if sample or stats["price_conflicts"]:
            sample.sort(key=lambda q: not q.get("comparable",True))
            urls = [q["url"] for q in sample]
            if not urls:
                raise error("insufficient")
            indexed = {s["url"]:s for s in valid}
            return [indexed[url] for url in urls[:5]]
    if plan.purpose=="offer" and not plan.parts:
        from .external_search import same_offer
        unique = []
        for row in valid:
            if not any(same_offer(old,row) for old in unique):
                unique.append(row)
        valid = unique
    for task in goals.values():
        for row in valid:
            if evidence.assess(task, row, today)[0] == "직접 근거":
                chosen.setdefault(row["url"], row)
                break
    for row in valid:
        chosen.setdefault(row["url"], row)
    return list(chosen.values())[:5]
