"""Safe, request-local progress events for verified AI tool execution."""

from contextvars import ContextVar

_emitter = ContextVar("ai_progress_emitter", default=None)

LABELS = {
    "external_public_search": "최신 외부 정보를 확인하고 있습니다.",
    "research_store_data": "매장 데이터를 분석하고 있습니다.",
    "model_response": "답변을 준비하고 있어요...",
    "store_menu_settings": "매장에 등록된 메뉴와 가격을 확인하고 있어요.",
    "store_pos_menu": "현재 판매 중인 메뉴와 가격을 확인하고 있어요.",
    "store_current_policy": "현재 운영 정책을 확인하고 있어요.",
    "store_layout_overview": "테이블과 현재 배치 정보를 확인하고 있어요.",
    "store_current_seats": "현재 좌석 현황을 확인하고 있어요.",
    "prepare_write_preview": "요청하신 처리 조건과 현재 상태를 확인하고 있어요.",
    "search_stores": "공개 매장 정보를 검색하고 있어요.",
    "search_public_stores": "공개 매장과 메뉴 정보를 검색하고 있어요.",
    "store_detail": "매장 상세 정보를 확인하고 있어요.",
    "get_public_store_detail": "매장 상세 정보를 확인하고 있어요.",
    "reservation_floor_plan": "이용 가능한 테이블을 확인하고 있어요.",
    "my_reservations": "예약 내역과 상태를 확인하고 있어요.",
    "my_reservation": "예약 상세 정보를 확인하고 있어요.",
    "my_waitlist": "웨이팅 순서와 호출 상태를 확인하고 있어요.",
    "my_waitlist_entry": "웨이팅 상세 상태를 확인하고 있어요.",
    "my_visits": "방문 내역을 확인하고 있어요.",
    "my_visit": "방문 상세 정보를 확인하고 있어요.",
    "my_complaints": "문의 처리 상태를 확인하고 있어요.",
    "get_own_store_operations": "매장 운영 설정을 확인하고 있어요.",
    "store_reservations": "매장의 예약 현황을 조회하고 있어요.",
    "store_reservation": "매장의 예약 상세를 확인하고 있어요.",
    "save_conversation_report": "보고서 저장 중...",
    "store_waitlist": "매장의 웨이팅 현황을 조회하고 있어요.",
    "store_active_waitlist": "현재 대기·호출 고객을 확인하고 있어요.",
    "store_today_reservation_people": "오늘 예약 고객 기록을 확인하고 있어요.",
    "store_current_visitor_people": "현재 체류 고객 기록을 확인하고 있어요.",
    "store_field_customer_candidates": "예약·웨이팅 이름 후보를 확인하고 있어요.",
    "store_waitlist_entry": "매장의 웨이팅 상세를 확인하고 있어요.",
    "store_visits": "매장의 방문 기록을 조회하고 있어요.",
    "store_visit": "매장의 방문 상세를 확인하고 있어요.",
    "store_sales_summary": "기간별 매장 운영 데이터를 확인하고 있어요.",
    "store_visit_comparison": "한국 시간 기준으로 이전 기간과 방문 인원을 비교하고 있어요.",
    "store_today_operations": "오늘 예약과 웨이팅, 실제 방문 현황을 확인하고 있어요.",
    "store_customer_overview": "매장 고객 현황을 확인하고 있어요.",
    "store_customers": "매장 고객 목록을 확인하고 있어요.",
    "store_customer": "매장 고객 기록을 확인하고 있어요.",
    "store_customer_attributed_payments": "귀속 결제 정보를 확인하고 있어요.",
    "store_complaint_summary": "매장 문의 처리 현황을 확인하고 있어요.",
}


def listen(callback):
    return _emitter.set(callback)


def stop(token):
    _emitter.reset(token)


def emit(name, stage):
    callback = _emitter.get()
    if callback is not None and name in LABELS:
        callback({"stage": stage, "tool": name, "message": LABELS[name]})
