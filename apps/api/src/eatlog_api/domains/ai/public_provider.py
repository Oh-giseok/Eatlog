"""Public search transport. Adapters return the same small, untrusted candidate schema."""
from dataclasses import dataclass
import logging
import re
from urllib.parse import urlsplit
import os
import time
from typing import TypedDict

import httpx

from .research_loop import SYNTHESIS_RESERVE


_log = logging.getLogger(__name__)


class Candidate(TypedDict):
    url: str | None
    title: str | None
    content: str | None
    published_date: str | None
    score: float | None


class SearchUnavailable(Exception):
    """No provider credentials, response body or user data in the error message."""

    def __init__(self, category="unavailable"):
        super().__init__()
        self.category = category


def configured():
    return bool(os.environ.get("TAVILY_API_KEY", "").strip())


@dataclass(frozen=True)
class Options:
    depth: str = "basic"
    count: int = 5
    domains: tuple = ()
    exact: bool = False


def options(plan, run):
    if not plan:
        return Options()
    from .menu_sources import route, MENU_SITES, BLOG_SITES
    lane = route(plan,run)
    if lane=="directory":
        return Options(count=10,domains=MENU_SITES)
    if lane=="blog":
        return Options(count=10,domains=BLOG_SITES)
    # Locality was the one task where a deeper pass recovered missing anchors.
    if plan.local and plan.refinement == "공식 메뉴판 주소" and any(w.endswith("역") for w in plan.must):
        return Options(count=10, exact=True)
    if plan.local and run.region_missing and run.returned >= 5 and run.calls in (1, 2):
        return Options("advanced", 10)
    # An explicitly bound publisher is already mandatory at evidence review.
    if (plan.refinement or plan.publishers) and plan.purpose in ("statistics", "policy"):
        from .research_evidence import domains_for
        return Options("basic", 10, domains_for(plan))
    broad = (run.strategy or plan.local or plan.metrics or plan.comparisons or
             plan.requirements or plan.refinement or plan.baseline or plan.purpose != "general")
    return Options(count=10 if broad else 5)


def request(query, *, run, transport=None, structured=True, selection=Options()) -> list[Candidate]:
    payload = {"query": query, "search_depth": selection.depth, "max_results": selection.count,
               "include_answer": False, "include_raw_content": False, "auto_parameters": False}
    if structured:
        payload.update(include_usage=True, include_published_date=True)
    if selection.exact:
        payload["exact_match"] = True
    if selection.domains:
        payload["include_domains"] = list(selection.domains)
    rows = _post("search", payload, run, transport, structured)
    run.returned = len(rows)
    run.total_returned += len(rows)
    # Only a URL returned in this authenticated research turn may be extracted.
    run.public_links = {r["url"] for r in rows[:selection.count]
                        if isinstance(r, dict) and isinstance(r.get("url"), str)
                        and _safe_link(r["url"])}
    if structured and not rows:
        raise SearchUnavailable("empty")
    return [Candidate(url=row.get("url"), title=row.get("title"), content=row.get("content"),
                      published_date=row.get("published_date"), score=row.get("score"))
            for row in rows[:selection.count] if isinstance(row, dict)]


def extract(urls, *, run, transport=None):
    urls = list(dict.fromkeys(url for url in urls if isinstance(url, str)
                              and url in run.public_links and _safe_link(url)))[:3]
    if not urls or not run.calls or run.extracts or run.remaining() < SYNTHESIS_RESERVE + 3:
        return {}
    rows = _post("extract", {"urls": urls, "extract_depth": "basic", "format": "text",
                             "include_usage": True}, run, transport, True)
    return {r["url"]: r["raw_content"][:80000] for r in rows if isinstance(r, dict)
            and r.get("url") in urls and isinstance(r.get("raw_content"), str)}


def _safe_link(url):
    from .research_evidence import extractable
    from .menu_sources import public_profile
    from .privacy import contains_sensitive_scalar
    # Reject ambiguous representations before urlsplit can discard controls.
    if (not isinstance(url, str) or not 0 < len(url) <= 2048 or not url.isascii()
            or not url.isprintable() or " " in url or not (extractable(url) or public_profile(url))
            or contains_sensitive_scalar(url)):
        return False
    address = urlsplit(url)
    if any(part in (".", "..") for part in address.path.split("/")):
        return False
    return not re.search(r"(?i)(?:^|[/._-])(?:invite|token|secret|private|password|users?|accounts?|"
                         r"customers?|staff|reservations?|auth|login|session|orders?)(?:$|[/._-])"
                         r"|[A-Za-z0-9_-]{24,}|\d{10,}", address.netloc + "/" + address.path + "?" + address.query)


def _public_query(query):
    from . import external_search as public, research_evidence as evidence
    from .privacy import canonical_text, contains_sensitive_scalar
    if not isinstance(query, str) or not 0 < len(query) <= 350:
        return False
    if canonical_text(query) != query or not query.isprintable():
        return False
    from . import contacts
    scan = contacts.current() or contacts.Contacts()
    if contains_sensitive_scalar(query) or scan.spans(query):
        return False
    # Reconstruct the allowed grammar independently of model and planner state.
    labels = " ".join([*(topic.value for topic in public.PublicTopic), *public.PURPOSES.values(),
                       *evidence._PUBLIC_EN.values(), "cost comparison capital study 원문 세부 내역 주소 판매가",
                       "기준월 단위 공표 상호 견적 렌탈료 약정 기간 요금표 전년동월대비"]).split()
    places = evidence.offer_places(query.replace('"',"")) if "메뉴 가격" in query else ()
    for token in query.split(" "):
        if re.fullmatch(r"20[0-9]{2}년|(?:0?[1-9]|1[0-2])월", token):
            continue
        if token.startswith('"') and token.endswith('"') and token.count('"') == 2:
            token = token[1:-1]
        if not token or (token not in labels and token not in places and not evidence.public_word(token, public.CONCEPTS)):
            return False
    return True


def _validate(operation, body, run):
    from .research_evidence import PUBLIC_DOMAINS, CATALOG
    valid = False
    if operation == "search":
        domains = body.get("include_domains", [])
        from .menu_sources import MENU_SITES, BLOG_SITES
        approved = set(PUBLIC_DOMAINS) | {urlsplit(u).hostname.removeprefix("www.") for u in CATALOG}
        valid = (set(body) <= {"query","search_depth","max_results","include_answer","include_raw_content",
                               "auto_parameters","include_usage","include_published_date","exact_match","include_domains"}
                 and body.get("search_depth") in ("basic","advanced")
                 and type(body.get("max_results")) is int and 1 <= body["max_results"] <= 20
                 and all(body.get(k) is False for k in ("include_answer","include_raw_content","auto_parameters"))
                 and all(body.get(k, True) is True for k in ("include_usage","include_published_date","exact_match"))
                 and isinstance(domains, list) and (all(isinstance(d,str) and d in approved for d in domains)
                      or (run.product and run.market_scope.get("area") and tuple(domains) in (MENU_SITES,BLOG_SITES)))
                 and _public_query(body.get("query")))
    elif operation == "extract":
        urls = body.get("urls")
        valid = (set(body) == {"urls","format","extract_depth","include_usage"}
                 and body["format"] == "text" and body["extract_depth"] == "basic"
                 and body["include_usage"] is True and isinstance(urls, list) and 1 <= len(urls) <= 3
                 and run.calls > 0 and not run.extracts
                 and all(isinstance(url,str) and url in run.public_links and _safe_link(url) for url in urls))
    if not valid:
        run.record("blocked", reason="outbound_policy")
        raise SearchUnavailable("missing_public_subject")


def _post(operation, payload, run, transport, structured):
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not key:
        raise SearchUnavailable("not_run")
    available = run.remaining() - SYNTHESIS_RESERVE
    if operation == "search" and not run.can_request():
        raise SearchUnavailable("budget")
    charge = 2 if payload.get("search_depth") == "advanced" else 1
    try:
        timeout = httpx.Timeout(min(8, available * .65), connect=min(3, available * .2),
                                write=min(1, available * .1), pool=min(1, available * .05))
        with httpx.Client(timeout=timeout, transport=transport,
                          follow_redirects=False) as client:
            _validate(operation, payload, run)
            started = time.monotonic()
            _log.info("ai_provider_request provider=tavily operation=%s phase=start", operation)
            if operation == "search":
                run.calls += 1
            else:
                run.extracts += 1
            run.credits += charge
            response = client.post("https://api.tavily.com/" + operation,
                                   headers={"Authorization": f"Bearer {key}"}, json=payload)
            _log.info("ai_provider_response provider=tavily operation=%s status=%d elapsed_ms=%d", operation,
                      response.status_code, int((time.monotonic()-started)*1000))
            # 432 = plan limit. 433 = PAYG limit. Provider detail.error is internal.
            if structured and response.status_code in (401,403):
                raise SearchUnavailable("authentication")
            if response.status_code in (432, 433, 429):
                raise SearchUnavailable("plan_limit")
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        raise SearchUnavailable("timeout") from None
    except httpx.NetworkError:
        raise SearchUnavailable("network") from None
    except (httpx.HTTPError, ValueError):
        raise SearchUnavailable("provider_error") from None
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise SearchUnavailable()
    usage = data.get("usage")
    actual = usage.get("credits") if isinstance(usage, dict) else None
    if type(actual) is int and actual >= 0:
        run.credits += actual - charge
    if structured:
        run.record("provider", operation=operation, credits=run.credits, returned=len(data["results"]),
                   status=response.status_code, elapsed_ms=int((time.monotonic()-started)*1000))
    return data["results"]
