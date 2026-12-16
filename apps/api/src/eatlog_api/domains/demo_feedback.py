"""Immediate replies for fictional stores, inside the feedback transaction."""
from uuid import UUID, uuid4

from .review_replies import add_revision

# Disabled service identity has no credentials, staff membership or customer profile.
ACTOR = UUID("b8f587ed-e3c7-460b-b999-c44de9e966c3")


def demo_actor(conn, store_id):
    if not conn.execute("SELECT is_demo_store(%s) AS demo", (store_id,)).fetchone()["demo"]:
        return False
    conn.execute(
        """INSERT INTO accounts(id,status,preferred_mode,display_name)
           VALUES (%s,'disabled','store','시연 매장 자동 답변') ON CONFLICT (id) DO NOTHING""",
        (ACTOR,),
    )
    return True


def reply_to_review(conn, store_id, review_id, rating):
    if not demo_actor(conn, store_id):
        return
    if rating >= 4:
        body = "방문해 주셔서 감사합니다. 다음에도 맛있는 음식으로 보답하겠습니다!"
    elif rating == 3:
        body = "소중한 의견 감사합니다. 다음 방문에는 더 만족하실 수 있도록 노력하겠습니다."
    else:
        body = "이용에 불편을 드려 죄송합니다. 남겨주신 의견을 살펴 부족한 점을 개선하겠습니다."
    reply_id = uuid4()
    conn.execute(
        """INSERT INTO review_replies(id,review_id,store_id,author_account_id,body)
           VALUES (%s,%s,%s,%s,%s)""", (reply_id, review_id, store_id, ACTOR, body),
    )
    add_revision(conn, reply_id, ACTOR, review_id, "created", body)


RESPONSES = (
    (("위생", "청결", "더럽", "벌레", "머리카락", "이물질"), "조리 공간과 식기, 매장 청결 상태를 점검하겠습니다."),
    (("불친절", "직원", "응대", "무례"), "응대 과정을 살펴 직원 교육에 반영하겠습니다."),
    (("대기", "웨이팅", "예약", "기다", "늦"), "예약 확인과 대기 순서 안내 절차를 점검하겠습니다."),
    (("결제", "환불", "금액", "계산"), "주문과 결제 내역을 확인하겠습니다."),
    (("음식", "맛", "짜", "식었", "조리", "메뉴"), "조리 과정과 음식 제공 상태를 점검하겠습니다."),
)


def reply_to_complaint(conn, store_id, complaint_id, subject, body):
    if not demo_actor(conn, store_id):
        return
    text = subject + " " + body
    response = next((answer for words, answer in RESPONSES if any(w in text for w in words)),
                    "남겨주신 내용을 확인하고 개선할 부분을 살펴보겠습니다.")
    conn.execute(
        """INSERT INTO complaint_messages(id,complaint_id,author_account_id,request_key,
               visibility,body,published_at)
           VALUES (gen_random_uuid(),%s,%s,%s,'public',%s,statement_timestamp())""",
        (complaint_id, ACTOR, complaint_id, "이용에 불편을 드려 죄송합니다. " + response),
    )
