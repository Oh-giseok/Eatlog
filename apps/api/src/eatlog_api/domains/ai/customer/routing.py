"""Per-turn customer tool exposure. Authority remains in the dispatcher and approval service."""
import re
from dataclasses import dataclass

READS = {
    "store": {"search_public_stores", "discover_public_stores", "search_public_menus_by_price",
              "get_public_store_detail", "search_external_places"},
    "booking": {"my_reservations", "my_reservation", "reservation_available_times",
                "reservation_floor_plan", "public_booking_policy"},
    "queue": {"my_waitlist", "my_waitlist_entry", "public_waitlist_policy"},
    "visit": {"my_visits", "my_visit"},
    "review": {"my_reviews", "public_store_reviews", "my_review_receipts", "my_reviewable_visits"},
    "benefit": {"my_memberships", "my_coupons", "my_store_campaigns"},
    "notice": {"my_notifications"},
    "support": {"my_complaint_list", "my_complaint_detail"},
}
TOPICS = {
    "store": r"맛집|식당|가게|매장|메뉴|가격|추천|찾아|근처|음식|영업|카카오|저렴|비싼|원[이미]|주소|위치|가까|주변|휴무",
    "booking": r"예약|좌석|배치도|테이블|빈자리|[0-9]시|시간대|reservation|booking",
    "queue": r"웨이팅|대기|줄서|호출|입장|들어가|들어갈|몇번째|waitlist",
    "visit": r"방문|결제|다녀|갔던|이용내역|지불|먹었던",
    "review": r"리뷰|후기|영수증|별점|평점",
    "benefit": r"쿠폰|혜택|포인트|적립|멤버십|회원권|이벤트|행사|프로모션|할인",
    "notice": r"알림|통지|읽음|미확인",
    "support": r"불편|문의|민원|불만|신고|건의|접수내역",
}
ACTIONS = {
    "create_reservation": ("booking", r"예약|잡아|잡고|잡을"),
    "change_reservation": ("booking", r"변경|수정|바꿔|바꾸|옮겨|미뤄|당겨"),
    "cancel_reservation": ("booking", r"취소|철회|없애"),
    "submit_waitlist": ("queue", r"신청|등록|접수|줄서|걸어|웨이팅|대기"),
    "cancel_waitlist": ("queue", r"취소|철회|빼줘"),
    "edit_review": ("review", r"수정|바꿔|바꾸|고쳐|변경"),
    "delete_review": ("review", r"삭제|지워|지우|없애"),
    "read_notification": ("notice", r"읽음|읽은|읽었|읽고"),
    "submit_inquiry": ("support", r"문의|접수|보내|남겨|작성|등록"),
}
RULES = {
    "store": "새 지역·메뉴·업종·예산은 이전 대상과 분리하세요. 역명과 음식은 함께 search_public_stores에 전달하고 조건을 풀거나 좌표를 추측하지 마세요. 주변 위치가 없으면 질문하세요. 등록 매장 우선, 카카오 보완 결과는 예약 대상이나 확정 건수로 말하지 마세요. 선택 매장의 최저가는 상세 cheapest_menu, 예산은 실제 메뉴 가격으로 확인하세요. 예정 영업과 실제 영업을 구분하세요.",
    "booking": "매장 현지 날짜와 인원을 유지하고 신청일(created)과 방문일(scheduled)을 구분하세요. 예약 가능 시간은 실제 슬롯과 가장 가까운 대체 시간으로 안내하세요. 하나의 매장이 정해지면 아는 조건만 reservation_available_times에 전달하고 조건 카드에서 좌석을 직접 고르게 하세요. 좌석 문의는 배치도를 조회하세요. 가능 여부는 예약 완료가 아닙니다.",
    "queue": "현황·순번은 my_waitlist(current_only=true)로 본인의 현재 순서와 앞 팀 수만 안내하고 과거 내역과 구분하세요. 접수와 즉시 입장은 public_waitlist_policy에서 인원을 반영해 매번 확인하고 모르면 물어보세요. 신청 요청은 인원과 매장을 확인한 후 available_now일 때만 submit_waitlist 승인 카드를 준비하세요. walk_in_now는 좌석 확보 없이 즉시 입장 가능하다고 먼저 안내하세요. 미운영·불가·미확인·오류를 구분하고 호출 상태만으로 만료나 대기 시간을 추정하지 마세요. 호출 기한은 필요할 때만 설명하세요.",
    "visit": "본인 귀속이 확인된 결제만 답하고 누락을 0원이나 단체 결제로 대체하지 마세요.",
    "review": "첫 리뷰는 my_reviewable_visits의 입력 폼을 이용하세요. 리뷰 수정은 기존 증빙을 유지하세요.",
    "support": "본인 접수 건만 확인하세요. 새 문의는 제출할 정확한 문구를 확인하세요.",
}

@dataclass(frozen=True)
class Plan:
    topics: set[str]
    actions: set[str]

    def tools(self):
        return set().union(*(READS[t] for t in self.topics))

    def guide(self):
        if not self.topics:
            return ""
        return "\n".join(["사실은 허용된 조회와 answer_facts에서 확인하세요. 본인 기록만 사용하고 다른 사람의 기록 존재 여부를 밝히지 마세요. 조회 실패·빈 결과·일부 목록을 구분하세요. 질문한 시간·수치는 직접 답하고 display_tools에는 요청한 결과만 넣으세요. 대상 확인용 배경 카드는 제외하세요.",
                          *(rule for topic, rule in RULES.items() if topic in self.topics)])

    def unread_answer(self, message, args, result):
        """The service's unread total is account-wide, never a day or subtype count."""
        if self.topics != {"notice"} or self.actions or result.get("status") not in ("ok", "no_results"):
            return None
        if args.get("day") or args.get("reservation_calls_only"):
            return None
        count = result.get("unread_count")
        if type(count) is not int or count < 0:
            return None
        if re.fullmatch(r"(?:내)?(?:읽지않은|안읽은|미확인|미열람)알림[은이가]?(?:몇개|몇건|개수|건수)(?:야|인가요|예요|알려줘)?[?.!]*",
                        "".join(message.split())):
            return f"읽지 않은 알림은 {count:,}건입니다."


def plan(message, last, previous, page, preferred, purpose):
    text = "".join(message.lower().split()).strip("?.!~")
    if re.fullmatch(r"안녕(?:하세요|하십니까)?|반가워요?|고마워요?|감사합니다|(?:넌|너는)?누구(?:야|세요)|(?:어떤|무슨)기능.{0,12}(?:있어|있나요|돼|되나요)", text):
        return Plan(set(), set())
    topics = {key for key, pattern in TOPICS.items() if re.search(pattern, text)}
    prior = {v.get("kind") for v in last.get("read_views") or []}
    prior.add(previous.get("tool"))
    prior.update(last.get("tools_used") or [])
    context = {t for t, tools in READS.items() if tools & prior}
    action = previous.get("action")
    if action in ACTIONS and (previous.get("missing") or previous.get("approval") == "pending"):
        context.add(ACTIONS[action][0])
    if re.search("답변|답글", text) and not topics & {"review", "support"}:
        topics.update(context & {"review", "support"} or {"review", "support"})
    if re.search("그시간|다른시간|몇명으로|인원|그날", text):
        topics.update(context & {"booking", "queue"})
    if topics == {"store"} and re.search("그곳|여기서|이매장에서", text) and re.search("가능|몇명|몇시", text):
        topics.update(context & {"booking", "queue"})
    if not topics:
        topics = context or ({"booking"} if page in ("reservation", "reservations") else
                             {"queue"} if page == "waitlist" else set())
    topics.update(t for t, tools in READS.items() if preferred in tools)
    unknown = not topics
    if unknown:
        topics = set(READS)  # uncertain scope, let the model disambiguate
    actions = set()
    command = purpose in ("prepare", "mixed") or re.search(
        r"(예약|웨이팅|대기|줄서|취소|변경|수정|삭제|문의|접수|신청|읽음|처리|등록|작성|잡아|걸어|보내|바꿔|지워|옮겨|미뤄|빼).{0,10}(줘|주세요|부탁|하고싶|할래|할게|하게$|하려고|해$|해줄|고싶|해주|진행)", text)
    readonly = purpose == "no_write" or re.search(
        r"방법|하는법|하지마|하지말|하지않|현황|순번|말아|여부|가능해|가능한지|(?:알려|보여|찾아|조회해|확인해|추천해|검색해)(?:줘|주세요|줄래|주실래요)$", text)
    if not readonly and not re.search(r"가능(?:할까|한가|하니)|할수있|됐어|했어|취소된|신청한|취소한", text):
        if command and not unknown:
            actions = {name for name,(topic,verb) in ACTIONS.items() if topic in topics and re.search(verb,text)}
            if len(actions) > 1:
                for base, others in [("create_reservation", {"change_reservation","cancel_reservation"}),
                                     ("submit_waitlist", {"cancel_waitlist"})]:
                    if actions & others:
                        actions.discard(base)
        if action in ACTIONS and previous.get("missing") and ACTIONS[action][0] in topics and not actions:
            actions.add(action)
    if "review" in topics:
        topics.add("visit")
    if topics & {"booking","queue","support","review"}:
        topics.add("store")
    return Plan(topics, actions)
