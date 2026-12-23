"""EatLog API entry point."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from typing import get_args

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .auth import finalize_withdrawals, router as auth_router
from .domains.ai.customer_decisions import router as customer_decisions_router
from .domains.ai.router import router as ai_router
from .domains.ai.specialist import check_catalog
from .domains.ai.sessions import router as ai_sessions_router
from .domains.booking.booking_writes import router as customer_booking_writes_router
from .domains.booking.waitlist_eligibility import router as customer_waitlist_eligibility_router
from .domains.booking.reservation_reads import router as customer_reservations_router
from .domains.booking.waitlist_reads import router as customer_waitlist_router
from .domains.customer_crm.visit_reads import router as customer_visits_router
from .domains.complaints import router as complaints_router
from .domains.reviews import router as reviews_router
from .domains.review_replies import router as review_replies_router
from .domains.review_media import router as review_media_router
from .domains.pos_refunds import router as pos_refunds_router
from .domains.store_memberships import router as store_memberships_router
from .domains.store_campaigns import router as store_campaigns_router
from .domains.customer_membership_benefits import router as customer_membership_benefits_router
from .domains.customer_store_interests import router as customer_store_interests_router
from .domains.visit_purposes import router as visit_purposes_router
from .domains.notifications import router as notifications_router
from .domains.discovery.store_reads import router as customer_stores_router
from .domains.discovery.kakao_places import router as customer_places_router
from .domains.store_reservation_writes import router as store_reservation_writes_router
from .domains.store_waitlist_calls import router as store_waitlist_calls_router
from .domains.store_visit_writes import router as store_visit_writes_router
from .domains.store_operations import create_store_operations_router
from .domains.store_onboarding import router as store_onboarding_router
from .domains.store_staff import Role as StaffRole, router as store_staff_router
from .domains.store_settings import router as store_settings_router
from .domains.store_hours import pos_router as store_pos_hours_router, router as store_hours_router
from .domains.store_layout import router as store_layout_router
from .domains.store_menu import router as store_menu_router
from .domains.store_policies import router as store_policies_router
from .domains.store_publication_readiness import router as store_publication_readiness_router
from .domains.store_media import router as store_media_router
from .domains.store_crm import router as store_crm_router
from .domains.store_feedback_notifications import router as store_feedback_notifications_router
from .domains.store_ai_conversation_categories import router as store_ai_conversation_categories_router
from .domains.booking_expiry import booking_expiry_lifespan
from .social import router as social_router

async def poll_withdrawals():
    while True:
        try:
            await asyncio.to_thread(finalize_withdrawals)
        except Exception:
            logging.getLogger(__name__).exception("Account withdrawal processing failed")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app):
    async with booking_expiry_lifespan(app):
        await check_catalog()
        worker = asyncio.create_task(poll_withdrawals()) if os.getenv("DATABASE_URL") else None
        try:
            yield
        finally:
            if worker:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker


app = FastAPI(title="EatLog API", version="0.1.0", lifespan=lifespan)
web_origins = [part.strip() for part in os.environ.get("EATLOG_WEB_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if part.strip()]
write_origins = set(web_origins) | {os.environ.get("EATLOG_API_PUBLIC_URL", "http://localhost:8000").rstrip("/")}
app.add_middleware(
    CORSMiddleware,
    allow_origins=web_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(ai_router)
app.include_router(ai_sessions_router)
app.include_router(customer_decisions_router)
app.include_router(social_router)
app.include_router(customer_stores_router)
app.include_router(customer_waitlist_eligibility_router)
app.include_router(customer_places_router)
app.include_router(customer_reservations_router)
app.include_router(customer_waitlist_router)
app.include_router(customer_booking_writes_router)
app.include_router(customer_visits_router)
app.include_router(complaints_router)
app.include_router(reviews_router)
app.include_router(review_replies_router)
app.include_router(review_media_router)
app.include_router(store_reservation_writes_router)
app.include_router(store_waitlist_calls_router)
app.include_router(store_visit_writes_router)
app.include_router(pos_refunds_router)
app.include_router(store_memberships_router)
app.include_router(store_campaigns_router)
app.include_router(customer_membership_benefits_router)
app.include_router(customer_store_interests_router)
app.include_router(visit_purposes_router)
app.include_router(notifications_router)
app.include_router(create_store_operations_router(
    lambda role, permissions, action: (
        action in {"reservations.read", "waitlist.read", "visits.read"}
        and (role == "owner" or (
            role in get_args(StaffRole) and isinstance(permissions, dict)
            and permissions.get({"reservations.read": "reservations.manage",
                                 "waitlist.read": "reservations.manage",
                                 "visits.read": "visits.read"}[action]) is True
        ))
    ), include_visit_detail=False
))
app.include_router(store_onboarding_router)
app.include_router(store_staff_router)
app.include_router(store_settings_router)
app.include_router(store_hours_router)
app.include_router(store_pos_hours_router)
app.include_router(store_layout_router)
app.include_router(store_menu_router)
app.include_router(store_policies_router)
app.include_router(store_publication_readiness_router)
app.include_router(store_media_router)
app.include_router(store_crm_router)
app.include_router(store_feedback_notifications_router)
app.include_router(store_ai_conversation_categories_router)


@app.middleware("http")
async def reject_cross_site_writes(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if origin and origin not in write_origins:
            return JSONResponse({"error": {"code": "CSRF_REJECTED", "message": "요청 출처를 확인할 수 없습니다."}}, status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"error": {"code": "CSRF_REJECTED", "message": "요청 출처를 확인할 수 없습니다."}}, status_code=403)
    return await call_next(request)


@app.exception_handler(HTTPException)
async def auth_error(_request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "REQUEST_FAILED", "message": str(exc.detail)}
    code = detail.get("code", "REQUEST_FAILED")
    return JSONResponse({"error": {"code": code, "message": detail.get("message", code)}}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, _exc: RequestValidationError):
    return JSONResponse({"error": {"code": "INVALID_REQUEST", "message": "입력값을 확인해 주세요."}}, status_code=422)


@app.get("/health", tags=["development"])
def health() -> dict[str, str]:
    """Confirm the API process is reachable; this does not check PostgreSQL."""
    return {"status": "ok"}
