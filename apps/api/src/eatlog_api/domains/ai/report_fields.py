"""Approved aggregate vocabulary shared by tools. Unknown branches stay private."""

# A detail tool can return a private record even when it produced no display
# card. Its assistant prose must not become a permanent report fallback.
PRIVATE_TOOLS = frozenset("""
store_reservation_tables store_visit_orders store_reservation_journey store_order_detail
store_customer_name_candidates store_booking_name_candidates store_field_customer_candidates
store_note_candidates store_recall_candidates store_today_reservation_people store_current_visitor_people
store_booking_status_list store_customer_visit_analysis store_customer_booking_analysis
store_customer_payment_menu_analysis store_selected_customer_membership store_reviews
store_complaints store_complaint store_reservations store_reservation store_waitlist
store_waitlist_entry store_visits store_visit store_customers store_customer
store_customer_attributed_payments store_phone_booking_form
""".split())

SOURCES = {"store_coupon_history":"발급 이력 · 회수 제외 누적", "store_pos_tables":"POS 접수 테이블 조회 시점", "store_pos_segments":"POS 주문 구간", "store_phone_groups":"전화예약 그룹", "store_anonymous_visits":"익명 방문", "store_coupon_totals":"매장 전체 쿠폰 누적 발급·사용", "store_campaigns":"취소되지 않은 캠페인의 회수 제외 누적 발급", "store_current_policy":"현재 운영 정책","store_menu_settings":"등록 메뉴", "store_pos_menu":"판매 메뉴", "store_current_seats":"좌석 현황",
           "store_layout_overview":"좌석 구성", "store_complaint_summary":"문의 집계", "store_refunds":"환불 집계",
           "store_today_reservation_people":"당일 예약", "store_current_visitor_people":"현재 방문 인원"}
MEASURES = {"slot_minutes":("예약 시간 간격","분"),"occupancy_minutes":("예약 이용시간","분"),
            "no_show_grace_minutes":("예약 유예시간","분"),"waitlist_call_grace_minutes":("호출 유예시간","분"),"estimated_minutes":("예상 대기시간","분"), "total_active":("활성 웨이팅","팀"),
            "not_admitted_reservations":("미입장 예약","건"),"grace_expired_count":("유예시간 만료","건"),
            "replied_count":("답변 완료 리뷰","건"),"unanswered_count":("미답변 리뷰","건"),
            "guest_difference":("방문 인원 차이","명"),"guest_change_percent":("방문 인원 증감률","%"),
            "active_placed_count":("배치된 사용 테이블","개"),"max_capacity_without_parent_duplicates":("최대 수용 인원","명")}
CONTAINERS = {"aggregates","buckets","groups","series"}
PERIOD = ("date","start","end","start_date","end_date","period_start","period_end","end_exclusive")
STATUS = {"open":"접수","closed":"종료","resolved":"처리 완료","in_progress":"처리 중","pending":"대기",
          "confirmed":"확정","completed":"완료","cancelled":"취소","paid":"결제","ordered":"주문",
          "free":"사용 가능","reservation_hold":"예약 배정","waitlist_hold":"웨이팅 배정","restricted":"사용 제한","unknown":"상태 미확인",
          "served":"제공","unpaid":"미결제","available":"사용 가능","occupied":"사용 중","reserved":"예약"}


def project_groups(result, scalar_contract):
    """Project new aggregate shapes at the authorized tool boundary before persistence."""
    from datetime import datetime
    from decimal import Decimal, InvalidOperation

    fields = scalar_contract.keys() | MEASURES.keys()
    def dates(node):
        projected = {}
        for key in PERIOD:
            value = node.get(key)
            if not isinstance(value,str):
                continue
            try:
                datetime.fromisoformat(value)
            except ValueError:
                continue
            projected[key] = value
        return projected

    def project(node, depth):
        if not isinstance(node,dict) or depth>8:
            return {}
        safe = dates(node)
        if isinstance(node.get("period"),dict):
            safe["period"] = dates(node["period"])
        if type(node.get("hour")) is int and 0<=node["hour"]<24:
            safe["hour"] = node["hour"]
        if isinstance(node.get("status"),str) and node["status"] in STATUS:
            safe["status"] = node["status"]
        for key in fields & node.keys():
            value = node[key]
            try:
                if not isinstance(value,bool) and Decimal(str(value)).is_finite():
                    safe[key] = value
            except InvalidOperation:
                continue
        for key in CONTAINERS & node.keys():
            child = node[key]
            if isinstance(child,list):
                safe[key] = [project(item,depth+1) for item in child]
            elif isinstance(child,dict):
                safe[key] = project(child,depth+1)
        return safe
    return project({key:result[key] for key in CONTAINERS & result.keys()},0)


def supplemental(kind, row, question, clean, period, scalar_contract):
    """Walk aggregate containers only. Retain field identity, unit and local period."""
    if kind == "store_pos_tables":
        rows=row.get("tables")
        if rows:
            yield "현재 POS 테이블",len(rows),"개","pos_table_count",period
            if all(t.get("pos_state") for t in rows):
                yield "현재 빈 테이블",sum(t["pos_state"]=="empty" for t in rows),"개","pos_empty_tables",period
        return
    if kind == "store_pos_segments":
        for sample in row.get("segments", []):
            bucket = sample["bucket"]
            label = f"{bucket}시" if row["dimension"] == "hour" else "월화수목금토일"[bucket-1]+"요일"
            label = (clean(row.get("menu_name")) + " " + label).strip()
            for key, title, unit in (("orders","주문","건"), ("units","판매 수량","개"),
                                     ("item_amount","주문 항목 금액",sample["currency"]),
                                     ("item_discount","항목 할인",sample["currency"])):
                yield f"{label} {title}", sample.get(key), unit, f"segment:{label}:{key}", period
        return
    if kind in ("store_phone_groups","store_anonymous_visits"):
        for key,label,unit in (("group_count","전화예약 그룹","그룹"),("reservation_count","전화예약","건"),
                               ("repeated_groups","복수 방문 그룹","그룹"),("party_total","익명 방문 인원","명")):
            if key in row and key not in scalar_contract:
                yield label,row[key],unit,key,period
        return
    context = question.replace(" ","")
    def relevant(label):
        return any(word in context for word in label.split() if len(word)>1)
    def walk(node, inherited, depth, dimension=""):
        if depth>8 or not isinstance(node,dict):
            return
        hour = node.get("hour")
        state = STATUS.get(node.get("status")) if isinstance(node.get("status"), str) else None
        if type(hour) is int and 0 <= hour < 24:
            dimension = f"{dimension} {hour}시".strip()
        if state:
            dimension = f"{dimension} {state}".strip()
        boundary=node.get("period")
        boundary=boundary if isinstance(boundary,dict) else node
        dates={k:str(boundary[k]) for k in PERIOD if boundary.get(k)} or inherited
        fields = {**scalar_contract,**MEASURES} if depth else MEASURES
        for field,(label,unit) in fields.items():
            if node.get(field) is not None and relevant(label):
                yield (dimension+" "+label).strip(),node[field],unit,field,dates
        for key in sorted(CONTAINERS | ({"policy"} if kind=="store_current_policy" else set())):
            children=node.get(key,[])
            for child in children if isinstance(children,list) else [children]:
                if isinstance(children,list) and len(children)>1:
                    # Multiple unlabeled buckets cannot be interpreted as totals.
                    if not isinstance(child,dict):
                        continue
                    child_period = child.get("period")
                    stamped = any(child.get(k) for k in PERIOD) or (isinstance(child_period,dict) and any(child_period.get(k) for k in PERIOD))
                    grouped = (type(child.get("hour")) is int and 0 <= child["hour"] < 24) or (isinstance(child.get("status"),str) and child["status"] in STATUS)
                    if not stamped and not grouped:
                        continue
                yield from walk(child, dates, depth+1, dimension)
    yield from walk(row,period,0)
    for key,subject,unit in (("orders_by_status","주문","건"),("counts","좌석","개")):
        data=row.get(key)
        if isinstance(data,dict) and subject in context:
            for code,value in data.items():
                if code in STATUS:yield subject+" "+STATUS[code],value,unit,key+":"+code,period
    if kind=="store_today_reservation_people" and "예약" in context:
        yield "당일 예약",row.get("total"),"건","reservation_total",period
    if kind=="store_complaint_summary":
        for item in row.get("complaint_counts") or []:
            code=item.get("status")
            if code in STATUS:yield "문의 "+STATUS[code],item.get("count"),"건","complaint:"+code,period
    if kind in ("store_menu_settings","store_pos_menu","store_layout_overview"):
        subject="테이블" if kind=="store_layout_overview" else "메뉴"
        for key,label in (("registered_count","등록"),("active_count","활성"),("inactive_count","비활성")):
            if subject in context:yield label+" "+subject,row.get(key),"개",key,period
        for menu in row.get("menus") or []:
            label=clean(menu.get("name"))
            if label and label.replace(" ","") in context and menu.get("currency") in ("KRW","USD","JPY","EUR","CNY"):
                yield label+" 가격",menu.get("price"),menu["currency"],"menu_price:"+label,period
    if kind=="store_refunds" and "환불" in context:
        for total in row.get("totals") or []:
            if total.get("currency") in ("KRW","USD","JPY","EUR","CNY"):
                yield "환불액",total.get("amount"),total["currency"],"refund_amount",period
                for key,label in (("count","환불 건수"),("full_count","전액 환불"),("partial_count","부분 환불")):
                    yield label,total.get(key),"건",key+":"+total["currency"],period
