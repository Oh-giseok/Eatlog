"""Authenticated AI chat endpoint; merchant scope is checked on every request."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ... import auth
from .agent import AnswerMode, ManualAnswerMode, respond
from . import audit
from .harness import ScreenContext, CUSTOMER_PAGES, MERCHANT_PAGES

router = APIRouter(prefix="/ai", tags=["ai"])


class HistoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["customer", "merchant"]
    message: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    store_id: UUID | None = None
    history: list[HistoryItem] = Field(default_factory=list, max_length=10)
    screen_context: ScreenContext | None = None
    answer_mode: AnswerMode = 'auto'

    @model_validator(mode="after")
    def check_scope(self):
        if (self.mode == "merchant") != (self.store_id is not None):
            raise ValueError("merchant mode requires store_id; customer mode must omit it")
        if self.screen_context and self.screen_context.page not in (CUSTOMER_PAGES if self.mode == 'customer' else MERCHANT_PAGES):
            raise ValueError('page unavailable for role')
        if self.mode == 'merchant' and self.screen_context and self.screen_context.selected_store_id not in (None, self.store_id):
            raise ValueError('screen store differs from authenticated store scope')
        if self.mode == 'customer' and self.answer_mode != 'auto':
            raise ValueError('answer mode is merchant only')
        return self


class ChatResponse(BaseModel):
    answer: str
    tools_used: list[str]
    reservation_execution_available: bool
    history_used: Literal[False] = False
    ui_actions: list[dict] = Field(default_factory=list)
    confirmations: list[dict] = Field(default_factory=list)
    applied_answer_mode: ManualAnswerMode | None = None
    mode_settings: dict | None = None


@router.post("/chat", response_model=ChatResponse)
def chat(data: ChatRequest, account: Annotated[dict, Depends(auth.current_account)]):
    from . import local_ner
    scan = None
    if data.mode == "merchant":
        auth.store_access(data.store_id, account)
        with auth.connection() as conn:
            scan = local_ner.prepare(conn, account["id"], data.store_id, [data.message])
    with local_ner.scope(scan):
        if data.mode == "merchant":
            from .privacy import check_merchant_input
            check_merchant_input(data.message)
        if data.screen_context is not None or data.answer_mode != 'auto':
            return audit.run(respond, data.message, data.history, data.mode, account["id"], data.store_id, data.screen_context, data.answer_mode)
        return audit.run(respond, data.message, data.history, data.mode, account["id"], data.store_id)
