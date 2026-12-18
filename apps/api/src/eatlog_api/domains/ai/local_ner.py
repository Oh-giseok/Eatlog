"""Optional offline merchant PII recognizer. No web client or remote model code."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from hashlib import sha256
from pathlib import Path
import re
from threading import Lock

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[6] / ".private" / "ai-ner"
MODEL = "ae2b9ecd35189ad3881dd2bd24a33f993361f3121a4cba9f2cebdb73b47544a0"
TOKENIZER = "d5c7a9a8996aca4fee55a3664381b012bd7dbb3e190061b2591c02502b7171b6"
_current = ContextVar("merchant_pii", default=None)
_load = Lock()


def current():
    return _current.get()


@contextmanager
def scope(scan):
    token = _current.set(scan)
    try:
        yield
    finally:
        _current.reset(token)


def _verified(filename, digest):
    data = (ROOT / filename).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Local model checksum mismatch")
    return data


@cache
def _runtime():
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(_verified("model.fp32.onnx", MODEL),
                                   sess_options=options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_str(_verified("tokenizer.json", TOKENIZER).decode())
    tokenizer.enable_truncation(max_length=128, stride=16)
    tokenizer.no_padding()
    return session, tokenizer, np


def _detect(text, ordinary=None, *, probe=False):
    with _load:
        session, tokenizer, np = _runtime()
    encoded = tokenizer.encode(text)
    people, addresses = set(), set()
    # Weak token probabilities are not reliable on aggregate KPI labels.
    # Use them only for individual records, not every occurrence of 고객.
    from .privacy import _INTERNAL_CLAUSE, _ROLE_NOUNS, NON_NAMES
    record = _INTERNAL_CLAUSE.search(text) or re.search(
        r"(?:권한|내역|이력|연락처|명단|조회|고객\s*방문)", text)
    disputed = set()
    uncertain = set()
    possible = set()
    for chunk in (encoded, *encoded.overflowing):
        scores = session.run(None, {
            "input_ids": np.array([chunk.ids], dtype=np.int64),
            "attention_mask": np.array([chunk.attention_mask], dtype=np.int64),
        })[0][0]
        if scores.shape != (len(chunk.ids), 13) or not np.isfinite(scores).all():
            raise ValueError("Invalid local NER output")
        probs = np.exp(scores - scores.max(axis=1, keepdims=True))
        risk = probs[:, 1:5].sum(axis=1) / probs.sum(axis=1)
        for (i, j), token, label, person in zip(chunk.offsets, chunk.tokens, scores.argmax(axis=1), risk):
            if probe:
                # A counterfactual role is a second opinion only. Never let
                # the role-proximity heuristic vote on an inserted role.
                if 1 <= label <= 4 or person >= .001:
                    people.update(range(i, j))
                continue
            # Wordpieces can split a normal word or cover an attached particle.
            # Every character needs affirmative evidence across all windows.
            if ordinary is not None and j > i:
                if (label == 0 or 5 <= label <= 8) and person < .0001 and token != "[UNK]":
                    ordinary.update(range(i, j))
                else:
                    disputed.update(range(i, j))
            # Include uncertain spans in identity-bearing contexts. These are
            # privacy candidates, never a confirmed CRM identity.
            if 1 <= label <= 4 or person >= .05 or (record and person >= .0001):
                people.update(range(i, j))
            elif person >= .00003:
                uncertain.add((i, j))
                if person >= .001:
                    possible.update(range(i, j))
            if 5 <= label <= 8:
                addresses.update(range(i, j))
    if probe:
        return bool(people)
    if ordinary is not None:
        ordinary.difference_update(disputed)
    # A weak NER signal alone cannot redact arbitrary prose. Treat a possible
    # role contact as a whole (never expose the other syllables of a name).
    for m in re.finditer(r"[가-힣]+(?=\s+(?:고객|직원|회원|예약자))", text):
        indices = range(*m.span())
        if people.intersection(indices) or (
                (m.span() in uncertain or possible.issuperset(indices)) and m[0] not in NON_NAMES
                and m[0].removeprefix("재") not in _ROLE_NOUNS):
            people.update(indices)
    # Place names alone are public. Protect street/lot detail including its
    # numbers, not an adjacent menu price or a station name.
    for m in re.finditer(r"[가-힣0-9·]+(?:동|리|길|로)\s*\d+(?:-\d+)?(?![\d,원])", text):
        if addresses.intersection(range(*m.span())):
            people.update(range(*m.span()))
    # A spaced-out name can be only partially labelled by the tokenizer.
    for m in re.finditer(r"(?<![가-힣])[가-힣](?:[ \t]+[가-힣]){1,3}(?![가-힣])", text):
        if people.intersection(range(*m.span())) or re.match(r"\s*(고객|직원|회원|예약자)", text[m.end():]):
            people.update(range(*m.span()))
    spans = []
    for i in sorted(people):
        if spans and spans[-1][1] == i:
            spans[-1] = (spans[-1][0], i + 1)
        else:
            spans.append((i, i + 1))
    return spans


class Scan:
    """Cache offsets for one turn only. No global cache of user text."""
    def __init__(self, names=()):
        self.names = tuple(sorted(set(names), key=len, reverse=True))
        self.results = {}
        self.probes = {}

    def possible_name(self, text, start, end, *, bound):
        """An unmarked label is ambiguous. Confirm locally, never via an API."""
        candidate = text[start:end]
        if candidate in self.names or any(i < end and j > start for i, j in self.spans(text)):
            return True
        # A grammatical subject is stronger evidence than adjacent words.
        # For that case require agreement across both local probes.
        for suffix in ((" 고객님", " 님") if bound else (" 고객님",)):
            probe = candidate + suffix
            try:
                if probe not in self.probes:
                    self.probes[probe] = _detect(probe, probe=True)
            except Exception:
                raise HTTPException(503, detail={"code": "AI_PRIVACY_UNAVAILABLE"}) from None
            if self.probes[probe]:
                return True
        return False

    @staticmethod
    def _identity_context(text, start, end):
        """Protect explicit identifiers, recipients and personal record requests."""
        left, right = text[:start], text[end:]
        if not re.search(r"\w", left + right):
            return True
        return bool(
            re.search(r"(?:고객|직원|회원|예약자|담당자|성명|실명|이름|고객명|예약자명|[:=：])\s*['\"‘“]?\s*$", left)
            or re.match(r"\s*(?:고객|직원|회원|예약자|님|씨|에게|한테|께)", right)
            or re.match(
                r"(?:의|은|는|이|가|을|를)?\s*(?:좀\s*)?"
                r"(?:예약|웨이팅|연락|전화|조회|권한|방문|이력|내역|근무|출근|퇴근|급여|쿠폰|찾아|검색)", right)
        )

    def ordinary_use(self, text, start, end):
        """Consult the same occurrence decision when replaying a prior alias."""
        if text[start:end] not in self.names:
            return False
        return not any(i < end and j > start for i, j in self.spans(text))

    def spans(self, text):
        if text not in self.results:
            try:
                tokens = set()
                spans = list(_detect(text, tokens))
            except Exception:
                raise HTTPException(503, detail={"code": "AI_PRIVACY_UNAVAILABLE"}) from None
            for name in self.names:
                for match in re.finditer(re.escape(name), text):
                    if (any(i < match.end() and j > match.start() for i, j in spans)
                            or not tokens.issuperset(range(*match.span()))
                            or self._identity_context(text, *match.span())):
                        spans.append(match.span())
            merged = []
            for start, end in sorted(spans):
                if merged and start < merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
                else:
                    merged.append((start, end))
            self.results[text] = tuple(merged)
        return self.results[text]


def prepare(conn, account_id, store_id, texts):
    """Only matching names from the authorized store. Never return a roster."""
    if not ROOT.is_dir():
        return None
    from .privacy import canonical_text
    from ..store_visit_writes import authorize

    try:
        staff = authorize(conn, account_id, store_id, "crm.customers.read")
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        return Scan()
    rows = conn.execute("""
        SELECT DISTINCT display_name FROM (
            SELECT display_name FROM store_customers WHERE store_id=%s
            UNION ALL
            SELECT a.display_name FROM store_staff s JOIN accounts a ON s.account_id=a.id
            WHERE s.store_id=%s AND %s
        ) AS names WHERE btrim(display_name) <> '' AND strpos(%s, btrim(display_name)) > 0
    """, (store_id, store_id, staff["role_code"] == "owner",
          "\n".join(canonical_text(t) for t in texts)))
    return Scan(canonical_text(r["display_name"]).strip() for r in rows if canonical_text(r["display_name"]).strip())
