"""Compatibility only for pre-structured text. Never process live agent replies here."""
import re

from . import research_evidence
from .external_search import claim_lines, failure_notice


def _decision_statements(paragraph):
    for line in claim_lines(paragraph):
        # Split independent clauses only when a market claim needs validation.
        # Never detach a link from the statement it purports to support.
        if research_evidence._external_claim(line) and not re.search(r"https?://|www\.|〔출처|\[\d+\]", line):
            yield from re.split(r"[;；]\s+", line)
        else:
            yield line


def _decision_evidence(answer, facts, views):
    """Keep the model's paragraphs. Check claims against their own source, not search availability."""
    scoped = False
    for paragraph in answer.splitlines():
        if not paragraph.strip():
            yield None
            continue
        for line in _decision_statements(paragraph):
            if not line.strip():
                continue
            # Keep gaps visible to the dependency check even if a validator
            # rejects the whole observation before yielding a claim.
            parts = research_evidence.local_clauses(line, facts, views, scoped=scoped)
            if not parts:
                scoped = False
                yield research_evidence.Claim(line, "UNVERIFIED", (), False)
            for part in parts:
                if isinstance(part, research_evidence.Claim) and "catalog_reference" in part.dependencies:
                    scoped = True
                elif research_evidence._external_claim(line) and not (
                        isinstance(part, research_evidence.Claim) and part.kind=="LIMITATION"):
                    scoped = False
                yield part


def unavailable_answer(result, answer, mixed, views=(), *, facts=None, optional=False):
    # Compatibility adapter for historical responses without separate claim channels.
    cause = (result or {}).get("cause")
    notice = failure_notice(result)
    kept = []
    lost_context = False
    explained = False
    decision = mixed and facts is not None
    parts = _decision_evidence(answer, facts, views) if decision else claim_lines(answer)
    paragraphs = [[]]
    for line in parts:
        if line is None:
            if paragraphs[-1]:
                paragraphs.append([])
            continue
        verified = line if isinstance(line, research_evidence.Claim) else None
        line = verified.text if verified else line.strip()
        if not line or re.search(r"https?://|www\.|〔출처|\[\d+\]",line):
            lost_context |= bool(line)
            continue
        if not verified and (lost_context or not kept) and re.match(r"^(?:이는|이것은|이 수치는|이 금액은|해당 수치는)\s",line):
            continue
        if decision and not verified and not re.search(r"\d|[%％]",line) and not research_evidence._external_claim(line):
            # Only evidence claims require grounding. Do not classify advice by tone.
            claim = research_evidence.Claim(line,"HYPOTHESIS",(),True)
        else:
            claim = verified or research_evidence.local_claim(line,views)
        if not claim.admissible:
            lost_context = True
            continue
        if not mixed and not research_evidence.independent_advice(line, claim):
            continue
        if not decision and line.endswith((",","，","이며","이고","하며")):
            if claim.kind != "INTERNAL_FACT":
                continue
            line = re.sub(r"(?:이며|이고|하며)$","",line.rstrip(",，")).rstrip()+"입니다."
        if (decision or line not in kept) and line != notice:
            kept.append(line)
            paragraphs[-1].append(line)
            explained |= claim.kind == "LIMITATION" and "external_public_search" in claim.dependencies
            lost_context = False
    # Preserve model paragraphs whenever verification did not change the text.
    original = [part.strip() for part in (_decision_statements(answer) if decision else claim_lines(answer)) if part.strip()]
    body = answer.strip() if kept == original else "\n".join(kept)
    if decision and kept != original:
        body = "\n\n".join(" ".join(lines) for lines in paragraphs if lines)
    if optional and body and (decision or explained or cause=="missing_public_subject"):
        return body
    if explained and cause in ("empty", "insufficient", "not_run", "budget", "no_official"):
        return body
    if facts and kept:
        return body + "\n" + notice
    return notice + ("\n\n" + body if kept else "")
