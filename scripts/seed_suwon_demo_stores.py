"""Seed fictional Suwon demo stores for the customer home C01 section.

Usage (repository root, dev database only):
  EATLOG_AUTH_DEV_MODE=1 DATABASE_URL=... python scripts/seed_suwon_demo_stores.py [--dry-run]
      [--owner-account ACCOUNT_UUID] [--enable-waitlist]

- Every store, menu, table and address is fictional (docs/team/suwon-demo-stores-2026-12-09.md).
  Coordinates are rough neighbourhood centres, not real buildings.
- IDs are derived with uuid5, so running the script again inserts nothing new.
- Stores pass the 1F publication checks (tables, published floor plan, menu, hours, policy)
  and are inserted as published so GET /customer/discovery/stores can find them.
- The policy keeps reservations and waitlists OFF: reservation policy values are an open
  team decision (AGENTS.md rule 7), so this script does not choose slot/no-show minutes.
- --dry-run applies everything in one transaction, prints the checks, then rolls back.
- --owner-account links an existing local account as active 'owner' of all ten stores
  (store_staff), so the CRM can open them for demos. The account is never created here.
- --enable-waitlist turns the waitlist ON for the seeded policy with a 10-minute call grace.
  DEMO ONLY: this is not a decided reservation policy (docs/team/suwon-demo-stores-2026-12-09.md).
  Waitlist entries are still accepted only while open and when every fitting table is occupied.
"""

import os
import sys
from datetime import time
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg
from psycopg.rows import dict_row


NAMESPACE = uuid5(NAMESPACE_URL, "https://eatlog.local/seed/suwon-demo-stores/v1")
PLAN_EFFECTIVE_FROM = "2026-12-01T00:00:00+09:00"
DEFAULT_HOURS = (time(11, 0), time(21, 0))
TABLES = (("T1", 1, 2), ("T2", 1, 2), ("T3", 2, 4), ("T4", 2, 4))  # label, min, max

# name, category, neighbourhood, address, lat, lng, intro, menus[(name, price)], hours
STORES = (
    ("온기한상", "한식", "행궁동", "경기 수원시 팔달구 행궁동 시연길 1", 37.2830, 127.0150,
     "제철 재료로 차린 따뜻한 한식 한상", (("제철 한상 정식", 14000), ("된장찌개", 9000)), None),
    ("화성숯불갈비", "한식", "인계동", "경기 수원시 팔달구 인계동 시연길 2", 37.2645, 127.0305,
     "숯불에 구운 수원식 양념갈비", (("수원식 양념갈비", 32000), ("생갈비", 38000)), None),
    ("홍등반점", "중식", "매탄동", "경기 수원시 영통구 매탄동 시연길 3", 37.2620, 127.0440,
     "동네에서 편하게 먹는 중식", (("간짜장", 8000), ("탕수육(소)", 18000)), None),
    ("운향루", "중식", "광교동", "경기 수원시 영통구 광교동 시연길 4", 37.2880, 127.0510,
     "모임하기 좋은 중식 코스", (("코스 A", 55000), ("유린기", 28000)), None),
    ("우동마루", "일식", "영통동", "경기 수원시 영통구 영통동 시연길 5", 37.2515, 127.0710,
     "직접 뽑은 면으로 만드는 우동", (("붓카케 우동", 10000), ("새우튀김 우동", 12000)), None),
    ("스시하루", "일식", "광교동", "경기 수원시 영통구 광교동 시연길 6", 37.2905, 127.0480,
     "저녁에만 여는 오마카세", (("오마카세 디너", 120000), ("런치 코스", 60000)), (time(17, 30), time(22, 0))),
    ("파스타공방", "양식", "정자동", "경기 수원시 장안구 정자동 시연길 7", 37.2960, 127.0060,
     "생면 파스타와 리조또", (("생면 라구 파스타", 19000), ("버섯 리조또", 18000)), None),
    ("그릴하우스 수원", "양식", "권선동", "경기 수원시 권선구 권선동 시연길 8", 37.2575, 127.0290,
     "그릴에 구운 스테이크", (("채끝 스테이크", 52000), ("시저 샐러드", 16000)), None),
    ("행궁분식", "분식", "행궁동", "경기 수원시 팔달구 행궁동 시연길 9", 37.2815, 127.0130,
     "즉석 떡볶이와 김밥", (("즉석 떡볶이 2인", 14000), ("김밥", 4000)), None),
    ("수원역 김밥집", "분식", "매산로", "경기 수원시 팔달구 매산로1가 시연길 10", 37.2665, 127.0005,
     "역 앞에서 빠르게 먹는 분식", (("참치김밥", 5000), ("라볶이", 7000)), None),
)


def sid(*parts: object) -> UUID:
    return uuid5(NAMESPACE, "/".join(str(part) for part in parts))


def category_id(conn, name: str) -> UUID:
    """Reuse an existing top-level category with the same name; otherwise create a fixed one."""
    row = conn.execute(
        "SELECT id FROM food_categories WHERE name=%s AND parent_id IS NULL ORDER BY created_at, id LIMIT 1",
        (name,),
    ).fetchone()
    if row:
        return row["id"]
    new_id = sid("category", name)
    conn.execute(
        "INSERT INTO food_categories(id,name,status) VALUES (%s,%s,'active') ON CONFLICT (id) DO NOTHING",
        (new_id, name),
    )
    return new_id


def seed_store(conn, index: int, store: tuple) -> None:
    name, category, _area, address, lat, lng, intro, menus, hours = store
    store_id = sid("store", index)
    cat_id = category_id(conn, category)
    conn.execute(
        """INSERT INTO stores(id,name,address,timezone,status,introduction,latitude,longitude,is_published)
           VALUES (%s,%s,%s,'Asia/Seoul','active',%s,%s,%s,true) ON CONFLICT (id) DO NOTHING""",
        (store_id, name, address, intro, lat, lng),
    )
    conn.execute(
        """INSERT INTO store_food_categories(id,store_id,food_category_id) VALUES (%s,%s,%s)
           ON CONFLICT DO NOTHING""",
        (sid(store_id, "category"), store_id, cat_id),
    )
    for order, (menu_name, price) in enumerate(menus):
        conn.execute(
            """INSERT INTO menu_items(id,store_id,food_category_id,name,current_price,currency,is_active)
               VALUES (%s,%s,%s,%s,%s,'KRW',true) ON CONFLICT (id) DO NOTHING""",
            (sid(store_id, "menu", order), store_id, cat_id, menu_name, price),
        )
    starts, ends = hours or DEFAULT_HOURS
    for weekday in range(7):
        conn.execute(
            """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
               VALUES (%s,%s,%s,'open',%s,%s,false) ON CONFLICT (id) DO NOTHING""",
            (sid(store_id, "hours", weekday), store_id, weekday, starts, ends),
        )
    plan_id = sid(store_id, "plan", 1)
    conn.execute(
        """INSERT INTO floor_plan_versions(id,store_id,version,status,canvas_width,canvas_height,effective_from)
           VALUES (%s,%s,1,'published',800,600,%s) ON CONFLICT (id) DO NOTHING""",
        (plan_id, store_id, PLAN_EFFECTIVE_FROM),
    )
    for order, (label, low, high) in enumerate(TABLES):
        table_id = sid(store_id, "table", label)
        conn.execute(
            """INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity)
               VALUES (%s,%s,'table',%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
            (table_id, store_id, label, low, high),
        )
        conn.execute(
            """INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
               VALUES (%s,%s,%s,%s,%s,%s,120,90,0,'rectangle') ON CONFLICT (id) DO NOTHING""",
            (sid(store_id, "placement", label), store_id, plan_id, table_id, 80 + (order % 2) * 200, 80 + (order // 2) * 160),
        )
    conn.execute(
        """INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,
                                          confirmation_mode,booking_unit,effective_from)
           VALUES (%s,%s,1,false,false,'instant','table',%s) ON CONFLICT (id) DO NOTHING""",
        (sid(store_id, "policy", 1), store_id, PLAN_EFFECTIVE_FROM),
    )


def link_owner(conn, account_id: UUID) -> int:
    if not conn.execute("SELECT 1 FROM accounts WHERE id=%s AND status='active'", (account_id,)).fetchone():
        raise SystemExit("--owner-account must be an existing active account")
    linked = 0
    for index in range(len(STORES)):
        store_id = sid("store", index)
        cur = conn.execute(
            """INSERT INTO store_staff(id,store_id,account_id,role_code,status)
               VALUES (%s,%s,%s,'owner','active') ON CONFLICT (store_id,account_id) DO NOTHING""",
            (sid(store_id, "owner", account_id), store_id, account_id),
        )
        linked += cur.rowcount
    return linked


def enable_waitlist(conn) -> int:
    ids = [sid(sid("store", index), "policy", 1) for index in range(len(STORES))]
    cur = conn.execute(
        """UPDATE operating_policies SET waitlist_enabled=true,
                  waitlist_call_grace_minutes=COALESCE(waitlist_call_grace_minutes,10)
           WHERE id=ANY(%s) AND NOT waitlist_enabled""",
        (ids,),
    )
    return cur.rowcount


def report(conn) -> None:
    ids = [sid("store", index) for index in range(len(STORES))]
    found = conn.execute(
        "SELECT count(*) AS n FROM stores WHERE id=ANY(%s) AND status='active' AND is_published", (ids,),
    ).fetchone()["n"]
    region = conn.execute(
        "SELECT count(*) AS n FROM stores WHERE id=ANY(%s) AND strpos(address,'수원')>0", (ids,),
    ).fetchone()["n"]
    print(f"published Suwon demo stores: {found}/{len(STORES)}; region '수원' matches: {region}")
    from_api = os.environ.get("EATLOG_SEED_CHECK_READINESS") != "0"
    if from_api:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps", "api", "src"))
        try:
            from eatlog_api.domains.store_publication_readiness import evaluate_publication_readiness
        except Exception as error:  # API package optional for the check
            print(f"readiness check skipped: {error.__class__.__name__}")
            return
        not_ready = {}
        for store_id, store in zip(ids, STORES):
            state = evaluate_publication_readiness(conn, store_id)
            if not state["ready"]:
                not_ready[store[0]] = state["missing"]
        print("1F readiness: all ready" if not not_ready else f"1F readiness missing: {not_ready}")


def main() -> None:
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    owner = None
    if "--owner-account" in args:
        position = args.index("--owner-account") + 1
        if position >= len(args):
            raise SystemExit("--owner-account needs an account UUID")
        try:
            owner = UUID(args[position])
        except ValueError:
            raise SystemExit("--owner-account needs an account UUID") from None
    if os.environ.get("EATLOG_AUTH_DEV_MODE") != "1":
        raise SystemExit("EATLOG_AUTH_DEV_MODE=1 is required for synthetic demo data")
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is required")
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        for index, store in enumerate(STORES):
            seed_store(conn, index, store)
        if owner:
            print(f"owner links added: {link_owner(conn, owner)} (existing links unchanged)")
        if "--enable-waitlist" in args:
            print(f"waitlist enabled on policies: {enable_waitlist(conn)} (already on unchanged)")
        report(conn)
        if dry_run:
            conn.rollback()
            print("dry run: rolled back, nothing was saved")
        else:
            conn.commit()
            print("saved")


if __name__ == "__main__":
    main()
