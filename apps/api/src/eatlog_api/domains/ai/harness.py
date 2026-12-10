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
                  'dashboard','crm_customers','crm_reservations','crm_waitlist','crm_visits','crm_sales','crm_reviews']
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
MERCHANT_PAGES = frozenset({'dashboard','crm_customers','crm_reservations','crm_waitlist','crm_visits','crm_sales','crm_reviews'})

# Entries are added only after the corresponding shared service contract and
# integration tests are reviewed. Existing implementations remain available
# for isolated tests, but are not exposed to the model by default.
from . import external_search, tools

APPROVED_DOMAIN_TOOLS = frozenset((*tools.SPECS, *tools.MERCHANT_SPECS,
                                   *tools.CUSTOMER_DETAIL_SPECS, *tools.MERCHANT_DETAIL_SPECS))


class ScreenContext(BaseModel):
    model_config = ConfigDict(extra='forbid')
    page: Literal['home','search','store_detail','reservation','reservations','waitlist','history',
                  'dashboard','crm_customers','crm_reservations','crm_waitlist','crm_visits','crm_sales','crm_reviews']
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


def registry(mode, *, research=False):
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
    if research and mode == 'merchant':
        result[external_search.TOOL] = {'schema': tools.NoArguments, 'description': 'Retrieve current public restaurant research for the verified question. No arguments.',
                                        'type': ToolType.READ, 'permissions': ('reports.read',)}
    return result


def definitions(mode, *, include_navigation=True, research=False):
    # Keep legacy names dispatchable for existing callers, but give the model
    # one clear tool per public search/detail/complaint intent.
    legacy_customer_aliases = {'search_stores', 'store_detail', 'my_complaints'} if mode == 'customer' else set()
    return [{'type':'function','name':name,'description':spec['description'],
             'parameters':spec['schema'].model_json_schema(),'strict':False}
            for name,spec in registry(mode, research=research).items()
            if name not in legacy_customer_aliases and (include_navigation or name != 'ui_action')]


class Budget:
    def __init__(self, max_calls=8, max_seconds=45):
        self.max_calls=max_calls; self.deadline=time.monotonic()+max_seconds; self.calls=0; self.seen=set()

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


def dispatch(name, arguments, account_id, mode, store_id=None, *, research_topic=None, research_terms=()):
    spec=registry(mode, research=research_topic is not None).get(name)
    if spec is None: raise ValueError('Unknown or disallowed tool')
    args=spec['schema'].model_validate(arguments)
    if name == external_search.TOOL:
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
