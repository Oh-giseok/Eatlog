from contextlib import contextmanager
from contextvars import ContextVar

from fastapi import HTTPException

from .write_schemas import customer_write_adapter, merchant_write_adapter

_scope = ContextVar('ai_write_preview_scope', default=None)
_pending_request = ContextVar('ai_pending_request', default=None)


def remember_request(request):
    captured = _pending_request.get()
    if captured is not None:
        captured.append(request)


TOOL_NAME = 'prepare_write_preview'


@contextmanager
def preview_scope(session_id, account_id, mode, store_id):
    token = _scope.set((session_id, account_id, mode, store_id))
    captured = []
    pending = _pending_request.set(captured)
    try:
        yield captured
    finally:
        _pending_request.reset(pending)
        _scope.reset(token)


def current_scope(account_id, mode, store_id):
    scope = _scope.get()
    if scope is None or scope[1:] != (account_id, mode, store_id):
        return None
    return scope[0]


def definition(mode, *, include_records=False, actions=None):
    adapter = {'customer': customer_write_adapter, 'merchant': merchant_write_adapter}[mode]
    schema = adapter.json_schema()
    if mode == 'merchant':
        # Decode historical approvals, but never expose manual queue calls to the model.
        for action in ('call_waitlist', 'recall_waitlist'):
            ref = schema['discriminator']['mapping'].pop(action)
            schema['oneOf'].remove({'$ref': ref})
            del schema['$defs'][ref.rsplit('/', 1)[-1]]
    if include_records and mode == 'customer':
        from .customer_record_actions import adapter as record_adapter
        schema['$defs']['AITableSelection'].pop('required', None)
        records = record_adapter.json_schema()
        schema['oneOf'].extend(records['oneOf'])
        schema['$defs'].update(records['$defs'])
        schema['discriminator']['mapping'].update(records['discriminator']['mapping'])
    if include_records and mode == 'merchant':
        from . import merchant_records, merchant_settings
        for adapter in (merchant_settings.adapter, merchant_records.adapter):
            extra = adapter.json_schema()
            schema['oneOf'].extend(extra['oneOf'])
            schema['$defs'].update(extra['$defs'])
            schema['discriminator']['mapping'].update(extra['discriminator']['mapping'])
    definitions = schema.pop('$defs', {})
    if mode == "customer" and actions is not None:
        mapping = schema["discriminator"]["mapping"]
        kept = {key: ref for key, ref in mapping.items() if key in actions}
        if not kept:
            raise ValueError("Missing customer preview scope")
        schema["discriminator"]["mapping"] = kept
        schema["oneOf"] = [entry for entry in schema["oneOf"] if entry["$ref"] in kept.values()]
        # Follow nested refs (table selection, date/time etc.) before pruning.
        import re
        import json
        pending = list(kept.values())
        selected = {}
        while pending:
            key = pending.pop().rsplit("/", 1)[-1]
            if key not in selected:
                selected[key] = definitions[key]
                pending.extend(re.findall(r"#/\$defs/([\w.-]+)", json.dumps(selected[key])))
        definitions = selected
    parameters = {'type': 'object', 'properties': {'request': schema}, 'required': ['request'], 'additionalProperties': False}
    if definitions:
        parameters['$defs'] = definitions
    return {'type': 'function', 'name': TOOL_NAME,
            'description': 'Prepare a read-only preview of exactly one explicitly requested action from the schema. For a selected registered store with known inputs prepare the proposed operation without repeating a store search. Never execute. Obtain all required fields and verified target IDs via read tools; ask the user if anything is ambiguous.',
            'parameters': parameters, 'strict': False}


def complete_change_selection(account_id, request):
    """Fill unchanged fields from the owner's current blocking allocation."""
    from uuid import UUID
    from ... import auth
    selection = request.get("selection")
    if not isinstance(selection, dict) or not selection:
        raise ValueError("Select a change")
    with auth.service_connection() as conn:
        rows = conn.execute("""SELECT a.resource_id AS table_id,r.scheduled_start,r.party_size
                              FROM reservations r JOIN seat_allocations a
                                ON a.reservation_id=r.id AND a.store_id=r.store_id
                              WHERE r.id=%s AND r.booked_by_account_id=%s AND r.status='confirmed'
                                AND a.is_blocking AND a.visit_id IS NULL""",
                            (UUID(str(request.get("reservation_id"))), account_id)).fetchall()
    if len(rows) != 1:
        raise ValueError("Reservation selection unavailable")
    current = rows[0]
    request["selection"] = {"table_id": str(current["table_id"]), "scheduled_start": current["scheduled_start"].isoformat(),
                            "party_size": current["party_size"], **selection}


def prepare_preview(account_id, mode, store_id, arguments):
    session_id = current_scope(account_id, mode, store_id)
    if session_id is None:
        raise HTTPException(403, detail={'code': 'AI_WRITE_SESSION_REQUIRED'})
    if not isinstance(arguments, dict) or set(arguments) != {'request'} or not isinstance(arguments['request'], dict):
        raise ValueError('Invalid preview arguments')
    from .write_prepare import prepare_customer_write, prepare_merchant_write

    if mode == "merchant" and arguments["request"].get("action") == "replace_weekly_hours" and "edits" not in arguments["request"]:
        raise HTTPException(422, detail={"code":"AI_HOURS_SCOPE_MISMATCH"})

    if mode == 'customer':
        from . import customer_record_actions as records
        if arguments['request'].get('action') in records.ACTIONS:
            from ... import auth
            with auth.service_connection() as conn:
                return records.snapshot(conn, arguments['request'], account_id)[0]
    prepare = {'customer': prepare_customer_write, 'merchant': prepare_merchant_write}[mode]
    preview = prepare(account_id, session_id, arguments['request'])
    if mode == 'merchant':
        preview = {**preview, **{key: {k: v for k, v in preview[key].items() if k != 'customer_name'} for key in ('before', 'after') if isinstance(preview.get(key), dict)}}
    return {**preview, 'confirmation_id': None, 'execution_available': False}
