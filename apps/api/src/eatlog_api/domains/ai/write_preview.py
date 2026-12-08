from contextlib import contextmanager
from contextvars import ContextVar

from fastapi import HTTPException

from .write_schemas import customer_write_adapter, merchant_write_adapter

_scope = ContextVar('ai_write_preview_scope', default=None)
TOOL_NAME = 'prepare_write_preview'


@contextmanager
def preview_scope(session_id, account_id, mode, store_id):
    token = _scope.set((session_id, account_id, mode, store_id))
    try:
        yield
    finally:
        _scope.reset(token)


def current_scope(account_id, mode, store_id):
    scope = _scope.get()
    if scope is None or scope[1:] != (account_id, mode, store_id):
        return None
    return scope[0]


def definition(mode):
    adapter = {'customer': customer_write_adapter, 'merchant': merchant_write_adapter}[mode]
    schema = adapter.json_schema()
    definitions = schema.pop('$defs', {})
    parameters = {'type': 'object', 'properties': {'request': schema}, 'required': ['request'], 'additionalProperties': False}
    if definitions:
        parameters['$defs'] = definitions
    return {'type': 'function', 'name': TOOL_NAME,
            'description': 'Prepare a read-only preview of exactly one explicitly requested reservation or waitlist action. Never execute. Obtain all required fields and verified target IDs via read tools; ask the user if anything is ambiguous.',
            'parameters': parameters, 'strict': False}


def prepare_preview(account_id, mode, store_id, arguments):
    session_id = current_scope(account_id, mode, store_id)
    if session_id is None:
        raise HTTPException(403, detail={'code': 'AI_WRITE_SESSION_REQUIRED'})
    if not isinstance(arguments, dict) or set(arguments) != {'request'} or not isinstance(arguments['request'], dict):
        raise ValueError('Invalid preview arguments')
    from .write_prepare import prepare_customer_write, prepare_merchant_write

    prepare = {'customer': prepare_customer_write, 'merchant': prepare_merchant_write}[mode]
    preview = prepare(account_id, session_id, arguments['request'])
    if mode == 'merchant':
        preview = {**preview, **{key: {k: v for k, v in preview[key].items() if k != 'customer_name'} for key in ('before', 'after') if isinstance(preview.get(key), dict)}}
    return {**preview, 'confirmation_id': None, 'execution_available': False}
