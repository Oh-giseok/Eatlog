"""Add fictional reservation stores to a verified local EatLog Docker database."""

import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from PIL import Image, ImageOps

from eatlog_api.domains.booking.reservation_slots import available_slots
from eatlog_api.domains.floor_plan_elements import FloorElement
from eatlog_api.domains.store_media import media_root
from eatlog_api.domains.store_publication_readiness import evaluate_publication_readiness


ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = UUID("9343803d-c845-41c9-8509-aa6e9ffbe774")
MANIFEST_DIR = ROOT / ".private"
OWNED_TABLES = (
    "store_publication_events", "store_images", "menu_items", "media_assets",
    "floor_plan_placements", "floor_plan_versions", "seating_resources",
    "operating_hours", "operating_policies", "store_food_categories", "store_staff",
)


def stable_id(key):
    return uuid5(NAMESPACE, key)


def local_docker_context():
    def query(*args):
        return subprocess.check_output(
            ["docker", "context", *args], cwd=ROOT, text=True, stderr=subprocess.PIPE, timeout=5,
        ).strip()

    context = os.environ.get("DOCKER_CONTEXT")
    endpoint = os.environ.get("DOCKER_HOST") if not context else None
    if not endpoint:
        context = context or query("show")
        endpoint = query("inspect", context, "--format", "{{.Endpoints.docker.Host}}")
    if not endpoint.startswith(("npipe:////./pipe/", "unix:///")):
        raise ValueError("Docker is not connected to a local engine")


def local_database_identity(dsn):
    endpoint = urlsplit(dsn)
    if (endpoint.scheme not in ("postgresql", "postgres")
            or endpoint.hostname not in ("localhost", "127.0.0.1", "::1")
            or endpoint.path != "/eatlog" or endpoint.query or endpoint.fragment):
        raise ValueError("DATABASE_URL must identify the local eatlog database without connection options")
    local_docker_context()
    endpoint_port = endpoint.port or 5432
    output = subprocess.check_output(
        ["docker", "compose", "ps", "-q", "postgres"], cwd=ROOT, text=True, stderr=subprocess.PIPE, timeout=5,
    ).splitlines()
    if len(output) != 1:
        raise ValueError("Expected one running PostgreSQL container for this checkout")
    container = output[0]
    ports = subprocess.check_output(
        ["docker", "port", container, "5432/tcp"], text=True, stderr=subprocess.PIPE, timeout=5,
    ).splitlines()
    if not any(line.endswith(f":{endpoint_port}") for line in ports):
        raise ValueError("DATABASE_URL port differs from local Compose PostgreSQL")
    return subprocess.check_output(
        ["docker", "exec", container, "psql", "-XAt", "-U", "eatlog", "-d", "eatlog",
         "-c", "SELECT system_identifier FROM pg_control_system()"],
        text=True, stderr=subprocess.PIPE, timeout=5,
    ).strip()


def unexpected_migrations(expected, applied):
    """0039 validates and adopts the local report tables, retaining their old ledger row."""
    extra = applied - expected
    adopted = "0039_crm_ai_report_artifacts.sql"
    if adopted in expected and adopted in applied:
        extra.discard("0037_crm_ai_report_artifacts.sql")
    return extra


def check_database(conn, expected_identity):
    row = conn.execute(
        "SELECT current_database() AS name, system_identifier::text AS identity FROM pg_control_system()"
    ).fetchone()
    if row != {"name": "eatlog", "identity": expected_identity}:
        raise ValueError("Connected database does not match local Docker PostgreSQL")
    available = sorted((ROOT / "database/migrations").glob("[0-9]*.sql"))
    expected = {path.name for path in available}
    if len({path.name.split("_")[0] for path in available}) != len(expected):
        raise ValueError("Duplicate migration numbers")
    applied = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
    extra = unexpected_migrations(expected, applied)
    if expected - applied or extra:
        raise ValueError(f"Migration history differs. Pending: {sorted(expected - applied)}, unexpected: {sorted(extra)}")
    for relation in ("customer_store_interests", "customer_store_promotion_consents",
                     "notifications_campaign_account_source_uq"):
        if not conn.execute("SELECT to_regclass(%s) AS relation", (f"public.{relation}",)).fetchone()["relation"]:
            raise ValueError(f"Missing 0044 schema object: {relation}")


def insert(conn, table, **fields):
    conn.execute(
        sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, fields)),
            sql.SQL(", ").join(sql.Placeholder() for _ in fields),
        ),
        list(fields.values()),
    )


def asset(conn, store_id, owner, root, folders, key, kind):
    source = ROOT / "scripts/demo_reservation_images" / f"{key}-{kind}.webp"
    return import_asset(conn, store_id, owner, root, folders, source)


def import_asset(conn, store_id, owner, root, folders, source):
    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
    image.thumbnail((960, 960))
    asset_id = uuid4()
    folder = root / "menu" / str(asset_id)
    folder.mkdir(parents=True, exist_ok=False)
    folders.append(folder)
    full = folder / "full.webp"
    image.save(full, "WEBP", quality=88)
    image.thumbnail((360, 360))
    image.save(folder / "thumb.webp", "WEBP", quality=85)
    insert(conn, "media_assets", id=asset_id, owner_account_id=owner, store_id=store_id,
           storage_key=f"menu/{asset_id}", mime_type="image/webp", byte_size=full.stat().st_size,
           original_name=source.name, status="ready")
    return asset_id


def menu_id(spec, index):
    return stable_id(f"{spec['key']}:menu:{index + spec.get('menu_offset', 0)}")


def update_catalog(conn, spec):
    previous = spec["catalog_previous"]
    store_id = stable_id(spec["key"])
    conn.execute(
        "UPDATE stores SET name=%s WHERE id=%s AND name=%s AND name<>%s",
        (spec["name"], store_id, previous["name"], spec["name"]),
    )
    menus = spec.get("menu_pricing_previous", spec["menus"])
    for index, ((name, price), previous_price) in enumerate(zip(menus, previous["prices"], strict=True)):
        conn.execute(
            """UPDATE menu_items SET current_price=%s
               WHERE store_id=%s AND id=%s AND name=%s AND currency='KRW'
                 AND current_price=%s AND current_price<>%s""",
            (price, store_id, menu_id(spec, index), name, previous_price, price),
        )


def update_menu_pricing(conn, spec):
    target = spec.get("menu_board_previous", {}).get("menus", spec["menus"])
    for index, ((name, price), (old_name, old_price)) in enumerate(
        zip(target, spec["menu_pricing_previous"], strict=True)
    ):
        if (name, price) == (old_name, old_price):
            continue
        conn.execute(
            """UPDATE menu_items SET name=%s,current_price=%s
               WHERE store_id=%s AND id=%s AND name=%s AND current_price=%s AND currency='KRW'""",
            (name, price, stable_id(spec["key"]), menu_id(spec, index), old_name, old_price),
        )


def spec_asset(conn, spec, store_id, owner, root, folders, index):
    if "photos" not in spec:
        return asset(conn, store_id, owner, root, folders, spec["key"], index)
    name = spec["photos"][index]
    if Path(name).name != name or not name.endswith(".webp"):
        raise ValueError("Invalid demo photo name")
    return import_asset(conn, store_id, owner, root, folders,
                        ROOT / "scripts/demo_reservation_images" / name)


def update_menu_board(conn, spec, root, folders):
    previous = spec["menu_board_previous"]
    store_id = stable_id(spec["key"])
    for index, ((name, price), (old_name, old_price), old_photo) in enumerate(
        zip(spec["menus"], previous["menus"], previous["photos"], strict=True)
    ):
        item_id = menu_id(spec, index)
        row = conn.execute(
            """SELECT m.name,m.current_price,m.image_asset_id,a.original_name
               FROM menu_items m LEFT JOIN media_assets a ON (a.id,a.store_id)=(m.image_asset_id,m.store_id)
               WHERE m.id=%s AND m.store_id=%s AND m.is_active AND m.currency='KRW'
               FOR UPDATE OF m""", (item_id, store_id),
        ).fetchone()
        if not row or (row["name"], row["current_price"], row["original_name"]) != (old_name, old_price, old_photo):
            continue
        image = row["image_asset_id"]
        if spec["photos"][index + 1] != old_photo:
            image = spec_asset(conn, spec, store_id, None, root, folders, index + 1)
        if (name, price, image) != (old_name, old_price, row["image_asset_id"]):
            conn.execute("UPDATE menu_items SET name=%s,current_price=%s,image_asset_id=%s WHERE id=%s AND store_id=%s",
                         (name, price, image, item_id, store_id))


def apply_menu_display(conn, spec, owner, root, folders, *, include_legacy_beverages=True):
    store_id = stable_id(spec["key"])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    for index, ((name, price), display) in enumerate(zip(spec["menus"], spec.get("menu_display", []), strict=True)):
        best = display["best"] and not conn.execute(
            """SELECT 1 FROM menu_items WHERE store_id=%s AND menu_kind=%s
               AND lower(btrim(menu_group))=lower(%s) AND is_best""",
            (store_id, display["kind"], display["group"]),
        ).fetchone()
        conn.execute(
            """UPDATE menu_items SET menu_kind=%s,menu_group=%s,is_best=%s,is_active=%s
               WHERE id=%s AND store_id=%s AND name=%s AND current_price=%s
                 AND is_active AND menu_kind='food' AND menu_group='기본 메뉴' AND NOT is_best
                 AND (%s OR NOT is_representative)""",
            (display["kind"], display["group"], best, display["active"], menu_id(spec, index),
             store_id, name, price, display["active"]),
        )
    if not include_legacy_beverages:
        return
    for drink in spec.get("beverages", []):
        item = stable_id(f"{spec['key']}:beverage:{drink['name']}")
        if conn.execute("SELECT 1 FROM menu_items WHERE id=%s AND store_id=%s", (item, store_id)).fetchone():
            continue
        photo = drink["photo"]
        if Path(photo).name != photo or not photo.endswith(".webp"):
            raise ValueError("Invalid beverage photo name")
        image = import_asset(conn, store_id, owner, root, folders, ROOT / "scripts/demo_reservation_images" / photo)
        insert(conn, "menu_items", id=item, store_id=store_id, name=drink["name"], current_price=drink["price"],
               currency="KRW", image_asset_id=image, menu_kind=drink["kind"],
               menu_group="음료" if drink["kind"] == "drink" else "주류")


def supplement_menu(conn, spec, owner, root, folders):
    store_id = stable_id(spec["key"])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    if "menu_supplement" not in spec:
        return
    images = ROOT / "scripts/demo_reservation_images"
    drinks = {"소주": "soju", "맥주": "beer", "와인": "wine", "사케": "sake", "콜라": "cola", "사이다": "cider"}
    for old in spec.get("beverages", []):
        conn.execute(
            """UPDATE menu_items SET is_active=false
               WHERE store_id=%s AND id=%s AND name=%s AND current_price=%s
               AND menu_kind=%s AND NOT is_representative AND NOT is_best""",
            (store_id, stable_id(f"{spec['key']}:beverage:{old['name']}"), old["name"], old["price"], old["kind"]),
        )
    for item in spec["menu_supplement"]:
        name, price, kind, group, photo = item
        item_id = stable_id(f"{spec['key']}:supplement:{name}")
        if conn.execute("SELECT 1 FROM menu_items WHERE store_id=%s AND (id=%s OR (name=%s AND is_active))",
                        (store_id, item_id, name)).fetchone():
            continue
        if kind in {"drink", "alcohol"}:
            source = images / "eatlog_drinks" / f"{drinks[name]}.png"
        else:
            if Path(photo).name != photo or Path(photo).suffix not in {".webp", ".png"}:
                raise ValueError("Invalid supplemental menu photo")
            source = images / photo
        image_id = import_asset(conn, store_id, owner, root, folders, source)
        insert(conn, "menu_items", id=item_id, store_id=store_id, name=name, current_price=price,
               currency="KRW", image_asset_id=image_id, menu_kind=kind, menu_group=group)


def curate_menu(conn, spec, owner, root, folders):
    store_id = stable_id(spec["key"])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    curation = spec["menu_curation"]
    for index in curation["retire_base"]:
        name, price = spec["menus"][index]
        display = spec["menu_display"][index]
        conn.execute(
            """UPDATE menu_items SET is_active=false,is_best=false
               WHERE store_id=%s AND id=%s AND name=%s AND current_price=%s
               AND menu_kind=%s AND menu_group=%s AND is_best=%s AND NOT is_representative""",
            (store_id, menu_id(spec, index), name, price, display["kind"], display["group"], display["best"]),
        )
    for name, price, kind, group, _ in spec["menu_supplement"]:
        if name not in curation["retire_supplement"]:
            continue
        conn.execute(
            """UPDATE menu_items SET is_active=false
               WHERE store_id=%s AND id=%s AND name=%s AND current_price=%s
               AND menu_kind=%s AND menu_group=%s AND NOT is_representative AND NOT is_best""",
            (store_id, stable_id(f"{spec['key']}:supplement:{name}"), name, price, kind, group),
        )
    supplement_menu(conn, {**spec, "beverages": [], "menu_supplement": curation["add"]}, owner, root, folders)


def refine_menu_board(conn, spec, owner, root, folders):
    revision = spec["menu_final"]
    store_id = stable_id(spec["key"])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    for item in revision["edits"]:
        key, name, old_price, kind, group, best, new_price = item
        if key.startswith("base:"):
            item_id = menu_id(spec, int(key.removeprefix("base:")))
        else:
            item_id = stable_id(f"{spec['key']}:supplement:{name}")
        conn.execute(
            """UPDATE menu_items
               SET is_active=%s, is_best=(is_best AND %s),
                   current_price=coalesce(%s,current_price)
               WHERE store_id=%s AND id=%s AND name=%s AND current_price=%s
                 AND menu_kind=%s AND menu_group=%s AND is_best=%s AND is_active AND NOT is_representative""",
            (new_price is not None, new_price is not None, new_price, store_id, item_id, name, old_price, kind, group, best),
        )
    supplement_menu(conn, {**spec, "beverages": [], "menu_supplement": revision["add"]}, owner, root, folders)


def expand_food_menu(conn, spec, owner, root, folders):
    additions = spec["menu_expansion"]
    if any(row[2] not in {"food", "side"} for row in additions):
        raise ValueError(f"{spec['key']}: menu expansion only accepts food and sides")
    supplement_menu(conn, {**spec, "beverages": [], "menu_supplement": additions}, owner, root, folders)


def enrich_store(conn, spec, root, folders):
    key = spec["key"]
    store_id = stable_id(key)
    store = conn.execute("SELECT name FROM stores WHERE id=%s FOR UPDATE", (store_id,)).fetchone()
    rename = spec.get("replace_name")
    if rename and store["name"] not in (rename, spec["name"]):
        raise ValueError(f"{key}: existing custom name differs from the original seed")
    category = conn.execute(
        "SELECT id FROM food_categories WHERE name=%s AND status='active' ORDER BY id LIMIT 1",
        (spec["category"],),
    ).fetchone()
    if not category:
        category_id = stable_id(f"category:{spec['category']}")
        insert(conn, "food_categories", id=category_id, name=spec["category"], status="active")
    else:
        category_id = category["id"]
    if rename and store["name"] == rename:
        previous = conn.execute(
            """SELECT fc.name FROM store_food_categories sc JOIN food_categories fc ON fc.id=sc.food_category_id
               WHERE sc.id=%s AND sc.store_id=%s""", (stable_id(f"{key}:category"), store_id)
        ).fetchone()
        if not previous or previous["name"] != "카페":
            raise ValueError(f"{key}: original category was edited")
        conn.execute("UPDATE stores SET name=%s,introduction=%s WHERE id=%s",
                     (spec["name"], spec["intro"], store_id))
        conn.execute("UPDATE store_food_categories SET food_category_id=%s WHERE id=%s AND store_id=%s",
                     (category_id, stable_id(f"{key}:category"), store_id))
        cover = spec_asset(conn, spec, store_id, None, root, folders, 0)
        cursor = conn.execute("UPDATE store_images SET asset_id=%s WHERE id=%s AND store_id=%s",
                              (cover, stable_id(f"{key}:cover"), store_id))
        if cursor.rowcount != 1:
            raise ValueError(f"{key}: original cover was removed")
        conn.execute("""UPDATE menu_items SET is_active=false,is_representative=false
                        WHERE store_id=%s AND id=ANY(%s)""",
                     (store_id, [stable_id(f"{key}:menu:{i}") for i in range(2)]))
    representative = conn.execute(
        "SELECT 1 FROM menu_items WHERE store_id=%s AND is_representative", (store_id,)
    ).fetchone()
    for index, (name, price) in enumerate(spec["menus"]):
        item = menu_id(spec, index)
        if conn.execute("SELECT 1 FROM menu_items WHERE id=%s AND store_id=%s", (item, store_id)).fetchone():
            continue
        insert(conn, "menu_items", id=item, store_id=store_id, food_category_id=category_id,
               name=name, current_price=price, currency="KRW", is_representative=index == 0 and not representative,
               image_asset_id=spec_asset(conn, spec, store_id, None, root, folders, index + 1))


def seed_store(conn, spec, owner, root, folders):
    key = spec["key"]
    store_id = stable_id(key)
    categories = conn.execute(
        "SELECT id FROM food_categories WHERE name=%s AND status='active' ORDER BY id LIMIT 1",
        (spec["category"],),
    ).fetchone()
    if categories:
        category = categories["id"]
    else:
        category = stable_id(f"category:{spec['category']}")
        insert(conn, "food_categories", id=category, name=spec["category"], status="active")
    insert(conn, "stores", id=store_id, name=spec["name"],
           address=spec.get("address") or f"경기도 수원시 {spec['area']} (가상 매장)", timezone="Asia/Seoul",
           status="active", introduction=spec["intro"], is_published=False)
    if owner is not None:
        insert(conn, "store_staff", id=stable_id(f"{key}:owner"), store_id=store_id,
               account_id=owner, role_code="owner", status="active")
    insert(conn, "store_food_categories", id=stable_id(f"{key}:category"),
           store_id=store_id, food_category_id=category)
    insert(conn, "store_images", id=stable_id(f"{key}:cover"), store_id=store_id,
           asset_id=spec_asset(conn, spec, store_id, owner, root, folders, 0), display_order=0)
    for index, (name, price) in enumerate(spec["menus"]):
        insert(conn, "menu_items", id=menu_id(spec, index), store_id=store_id,
               food_category_id=category, name=name, current_price=price, currency="KRW",
               image_asset_id=spec_asset(conn, spec, store_id, owner, root, folders, index + 1),
               is_representative=index == 0)
    if "menu_display" in spec:
        apply_menu_display(conn, spec, owner, root, folders, include_legacy_beverages="menu_supplement" not in spec)
    if "menu_supplement" in spec:
        supplement_menu(conn, spec, owner, root, folders)
    if "menu_curation" in spec:
        curate_menu(conn, spec, owner, root, folders)
    if "menu_final" in spec:
        refine_menu_board(conn, spec, owner, root, folders)
    if "menu_expansion" in spec:
        expand_food_menu(conn, spec, owner, root, folders)
    for weekday in range(7):
        if weekday in spec["closed"]:
            continue
        periods = [("open", spec["hours"])]
        if spec["break"]:
            periods.append(("break", spec["break"]))
        for kind, (start, end) in periods:
            insert(conn, "operating_hours", id=stable_id(f"{key}:{weekday}:{kind}"),
                   store_id=store_id, weekday=weekday, period_kind=kind,
                   starts_at=start, ends_at=end, crosses_midnight=False)
    plan = stable_id(f"{key}:plan")
    now = conn.execute("SELECT transaction_timestamp() AS at").fetchone()["at"]
    floor = latest_seed_floor(spec)
    if floor is not spec:
        validate_review_floor(spec, floor)
    insert(conn, "floor_plan_versions", id=plan, store_id=store_id, version=1,
           status="published", canvas_width=floor.get("width", 800), canvas_height=floor.get("height", 540),
           effective_from=now, elements=psycopg.types.json.Jsonb(floor["elements"]) if "elements" in floor else None)
    for index, (capacity, placement) in enumerate(zip(spec["tables"], floor["layout"], strict=True)):
        x, y, width, height, rotation, shape = placement
        table = stable_id(f"{key}:table:{index}")
        insert(conn, "seating_resources", id=table, store_id=store_id, resource_kind="table",
               label=f"A{index + 1}", min_capacity=max(1, capacity - 2), max_capacity=capacity)
        insert(conn, "floor_plan_placements", id=stable_id(f"{key}:placement:{index}"),
               store_id=store_id, floor_plan_id=plan, resource_id=table, x=x,
               y=y, width=width, height=height, rotation=rotation, shape_code=shape)
    add_review_seats(conn, key, store_id, plan, floor.get("bar_seats", []))
    interval, duration, grace = spec["policy"]
    insert(conn, "operating_policies", id=stable_id(f"{key}:policy"), store_id=store_id,
           version=1, reservation_enabled=True, waitlist_enabled=spec.get("waitlist", True), confirmation_mode="instant",
           booking_unit="table", slot_minutes=interval, occupancy_minutes=duration,
           no_show_grace_minutes=grace, waitlist_call_grace_minutes=spec.get("waitlist_grace", 10), effective_from=now)
    readiness = evaluate_publication_readiness(conn, store_id)
    if not readiness["ready"]:
        raise ValueError(f"{key}: {readiness['missing']}")
    conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (store_id,))
    if owner is not None:
        insert(conn, "store_publication_events", id=stable_id(f"{key}:publication"),
               store_id=store_id, actor_account_id=owner, previous_is_published=False, new_is_published=True)
    tomorrow = datetime.now(ZoneInfo("Asia/Seoul")).date() + timedelta(days=1)
    for offset in range(7):
        date = tomorrow + timedelta(days=offset)
        result = available_slots(conn, store_id, date, 2, public_only=True)
        if any(slot.available_table_count > 0 for slot in result.slots):
            print(f"{spec['name']}: {date} 예약 시간 {len(result.slots)}개 확인")
            return
    raise ValueError(f"{key}: no bookable two-person slot in the next week")


def add_review_seats(conn, key, store_id, plan_id, seats):
    for seat in seats:
        label = seat["label"]
        table_id = stable_id(f"{key}:review-seat:{label}")
        x, y, width, height, rotation, shape = seat["placement"]
        insert(conn, "seating_resources", id=table_id, store_id=store_id, resource_kind="table",
               label=label, min_capacity=1, max_capacity=1)
        insert(conn, "floor_plan_placements", id=stable_id(f"{key}:review-placement:{label}"),
               store_id=store_id, floor_plan_id=plan_id, resource_id=table_id, x=x, y=y,
               width=width, height=height, rotation=rotation, shape_code=shape)


def latest_seed_floor(spec):
    return spec.get("floor_plan_final", spec.get("floor_plan_review", spec.get("floor_plan_revision", spec)))


def validate_review_floor(spec, floor):
    placements = floor["layout"] + [seat["placement"] for seat in floor.get("bar_seats", [])]
    if len(floor["layout"]) != len(spec["tables"]):
        raise ValueError(f"{spec['key']}: the review plan must retain all existing tables")
    for index, (x, y, width, height, _, _) in enumerate(placements):
        if min(x, y) < 0 or min(width, height) <= 0 or x + width > floor["width"] or y + height > floor["height"]:
            raise ValueError(f"{spec['key']}: a seat is outside the review plan")
        for left, top, w, h, _, _ in placements[:index]:
            if x < left + w and left < x + width and y < top + h and top < y + height:
                raise ValueError(f"{spec['key']}: review plan seats overlap")
    for item in floor["elements"]:
        element = FloorElement.model_validate(item)
        if element.x + element.width > floor["width"] or element.y + element.height > floor["height"]:
            raise ValueError(f"{spec['key']}: a review plan element is outside the canvas")


def revise_seed_floor_plan(conn, spec, previous, revised):
    key = spec["key"]
    store_id, plan_id = stable_id(key), stable_id(f"{key}:plan")
    validate_review_floor(spec, revised)
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    versions = conn.execute(
        """SELECT id,status,canvas_width,canvas_height,elements FROM floor_plan_versions
           WHERE store_id=%s ORDER BY id FOR UPDATE""", (store_id,),
    ).fetchall()
    if len(versions) != 1 or versions[0] != {
        "id": plan_id, "status": "published", "canvas_width": previous.get("width", 800),
        "canvas_height": previous.get("height", 540), "elements": previous.get("elements"),
    }:
        raise ValueError(f"{key}: the published seed floor plan has been edited")
    placements = conn.execute(
        """SELECT p.id,p.resource_id,p.x,p.y,p.width,p.height,p.rotation,p.shape_code,
                  t.min_capacity,t.max_capacity
           FROM floor_plan_placements p JOIN seating_resources t ON (t.id,t.store_id)=(p.resource_id,p.store_id)
           WHERE p.store_id=%s AND p.floor_plan_id=%s FOR UPDATE OF p,t""", (store_id, plan_id),
    ).fetchall()
    fields = ("x", "y", "width", "height", "rotation", "shape_code")
    old = {row["id"]: row for row in placements}
    previous_seats = {seat["label"]: seat["placement"] for seat in previous.get("bar_seats", [])}
    revised_seats = {seat["label"]: seat["placement"] for seat in revised.get("bar_seats", [])}
    if len(old) != len(spec["tables"]) + len(previous_seats):
        raise ValueError(f"{key}: seed table count has changed")
    for label, before in previous_seats.items():
        item = stable_id(f"{key}:review-placement:{label}")
        row = old.get(item)
        if (not row or row["resource_id"] != stable_id(f"{key}:review-seat:{label}")
                or row["min_capacity"] != 1 or row["max_capacity"] != 1
                or [row[field] for field in fields] != before or revised_seats.get(label) != before):
            raise ValueError(f"{key}: original bar seat {label} has been edited")
    for index, (capacity, before, after) in enumerate(zip(spec["tables"], previous["layout"], revised["layout"], strict=True)):
        item = stable_id(f"{key}:placement:{index}")
        row = old.get(item)
        if (not row or row["resource_id"] != stable_id(f"{key}:table:{index}")
                or row["max_capacity"] != capacity or row["min_capacity"] != max(1, capacity - 2)
                or [row[field] for field in fields] != before):
            raise ValueError(f"{key}: seed table {index + 1} has been edited")
        conn.execute(
            """UPDATE floor_plan_placements SET x=%s,y=%s,width=%s,height=%s,rotation=%s,shape_code=%s
               WHERE store_id=%s AND floor_plan_id=%s AND id=%s""", (*after, store_id, plan_id, item),
        )
    conn.execute(
        """UPDATE floor_plan_versions SET canvas_width=%s,canvas_height=%s,elements=%s
           WHERE store_id=%s AND id=%s""",
        (revised["width"], revised["height"], psycopg.types.json.Jsonb(revised["elements"]), store_id, plan_id),
    )
    add_review_seats(conn, key, store_id, plan_id, [
        seat for seat in revised.get("bar_seats", []) if seat["label"] not in previous_seats
    ])


def snapshot(conn, store_id):
    relations = conn.execute(
        """SELECT table_name FROM information_schema.columns
           WHERE table_schema='public' AND column_name='store_id' ORDER BY table_name"""
    ).fetchall()
    fingerprints = {}
    for relation in relations:
        name = relation["table_name"]
        row = conn.execute(sql.SQL(
            "SELECT count(*) AS count, md5(string_agg(value, '' ORDER BY value)) AS digest "
            "FROM (SELECT md5(to_jsonb(t)::text) AS value FROM public.{} t WHERE store_id=%s) rows"
        ).format(sql.Identifier(name)), (store_id,)).fetchone()
        if row["count"]:
            fingerprints[name] = row
    store = conn.execute("SELECT md5(to_jsonb(t)::text) AS digest FROM stores t WHERE id=%s", (store_id,)).fetchone()
    if store:
        fingerprints["stores"] = store
    return fingerprints


def remove_new_assets(folders):
    for folder in folders:
        for variant in ("full.webp", "thumb.webp"):
            (folder / variant).unlink(missing_ok=True)
        folder.rmdir()


def refresh_store(conn, spec, owner, root, record, folders, retired):
    key = spec["key"]
    store_id = stable_id(key)
    conn.execute("SELECT id FROM stores WHERE id=%s FOR UPDATE", (store_id,))
    if snapshot(conn, store_id) != record["fingerprints"] or str(root) != record["media_root"]:
        raise ValueError(f"{key}: existing setup or activity changed; refresh refused")
    start = len(folders)
    replacements = [asset(conn, store_id, owner, root, folders, key, index)
                    for index in range(len(spec["menus"]) + 1)]
    conn.execute("UPDATE stores SET name=%s WHERE id=%s", (spec["name"], store_id))
    conn.execute("UPDATE store_images SET asset_id=%s WHERE id=%s AND store_id=%s",
                 (replacements[0], stable_id(f"{key}:cover"), store_id))
    for index, replacement in enumerate(replacements[1:]):
        conn.execute("UPDATE menu_items SET image_asset_id=%s WHERE id=%s AND store_id=%s",
                     (replacement, stable_id(f"{key}:menu:{index}"), store_id))
    floor = latest_seed_floor(spec)
    for index, (x, y, width, height, rotation, shape) in enumerate(floor["layout"]):
        conn.execute(
            """UPDATE floor_plan_placements SET x=%s,y=%s,width=%s,height=%s,rotation=%s,shape_code=%s
               WHERE id=%s AND store_id=%s""",
            (x, y, width, height, rotation, shape, stable_id(f"{key}:placement:{index}"), store_id),
        )
    for old in record["assets"]:
        asset_id = UUID(old)
        folder = root / "menu" / str(asset_id)
        if folder.resolve() != folder or {item.name for item in folder.iterdir()} != {"full.webp", "thumb.webp"}:
            raise ValueError(f"{key}: old image ownership check failed")
        conn.execute("DELETE FROM media_assets WHERE id=%s AND store_id=%s", (asset_id, store_id))
        retired.append(folder)
    record.update(fingerprints=snapshot(conn, store_id), photo_revision=1,
                  assets=[folder.name for folder in folders[start:]])


def run(args, *, specs=None, allow_unowned=False):
    dsn = os.environ["DATABASE_URL"]
    identity = local_database_identity(dsn)
    root = media_root()
    manifest_path = MANIFEST_DIR / f"reservation-stores-{identity}.json"
    pending = manifest_path.with_suffix(".pending")
    manifest = {}
    folders = []
    cleanup_folders = []
    committed = False
    pending_created = False
    catalog_changed = False
    added = 0
    retained = 0
    try:
        with psycopg.connect(dsn, row_factory=dict_row) as conn:
            check_database(conn, identity)
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (478224785124,))
            if pending.exists():
                raise ValueError("Unresolved seed manifest; inspect database and media before retrying")
            if manifest_path.exists():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if args.cleanup:
                if not manifest:
                    raise ValueError("No recorded seed data for this database")
                for key in args.cleanup:
                    record = manifest[key]
                    store_id = stable_id(key)
                    conn.execute("SELECT id FROM stores WHERE id=%s FOR UPDATE", (store_id,))
                    current = snapshot(conn, store_id)
                    if current != record["fingerprints"] or set(current) - {"stores", *OWNED_TABLES}:
                        raise ValueError(f"{key}: store has changes or related activity; cleanup refused")
                    for asset_id in record["assets"]:
                        folder = root / "menu" / str(UUID(asset_id))
                        if str(root) != record["media_root"] or folder.resolve() != folder or set(
                            item.name for item in folder.iterdir()
                        ) != {"full.webp", "thumb.webp"}:
                            raise ValueError(f"{key}: media ownership check failed")
                        cleanup_folders.append(folder)
                    if args.apply:
                        for table in OWNED_TABLES:
                            conn.execute(sql.SQL("DELETE FROM {} WHERE store_id=%s").format(
                                sql.Identifier(table)), (store_id,))
                        conn.execute("DELETE FROM stores WHERE id=%s", (store_id,))
                        for category in record.get("seed_categories", []):
                            conn.execute(
                                """DELETE FROM food_categories c WHERE id=%s
                                   AND NOT EXISTS (SELECT 1 FROM store_food_categories WHERE food_category_id=c.id)
                                   AND NOT EXISTS (SELECT 1 FROM menu_items WHERE food_category_id=c.id)
                                   AND NOT EXISTS (SELECT 1 FROM food_categories WHERE parent_id=c.id)""",
                                (category,),
                            )
                        del manifest[key]
                    print(f"{key}: cleanup checks passed")
            else:
                data = specs if specs is not None else json.loads(args.data.read_text(encoding="utf-8"))
                keys = [spec["key"] for spec in data]
                if not keys or len(keys) != len(set(keys)):
                    raise ValueError("Dataset must contain unique store keys")
                if args.owner is not None and not conn.execute(
                    "SELECT 1 FROM accounts WHERE id=%s AND status='active'", (args.owner,)
                ).fetchone():
                    raise ValueError("Choose an existing active local account with --owner")
                for spec in data:
                    key = spec["key"]
                    existing = conn.execute("SELECT 1 FROM stores WHERE id=%s", (stable_id(key),)).fetchone()
                    if existing:
                        if key not in manifest:
                            raise ValueError(f"{key}: existing ID has no seed ownership record")
                        record = manifest[key]
                        if args.apply and allow_unowned and spec.get("enrich") and not record.get("menu_enriched"):
                            start = len(folders)
                            enrich_store(conn, spec, root, folders)
                            record["assets"].extend(folder.name for folder in folders[start:])
                            record["menu_enriched"] = True
                        if args.apply and allow_unowned and spec.get("catalog_previous") and not record.get("catalog_20261215"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            update_catalog(conn, spec)
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["catalog_20261215"] = True
                            catalog_changed = True
                        if args.apply and allow_unowned and spec.get("menu_pricing_previous") and not record.get("menu_pricing_v2"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            update_menu_pricing(conn, spec)
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["menu_pricing_v2"] = True
                            catalog_changed = True
                        if args.apply and allow_unowned and spec.get("menu_board_previous") and not record.get("menu_board_v3"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            start = len(folders)
                            update_menu_board(conn, spec, root, folders)
                            record["assets"].extend(folder.name for folder in folders[start:])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["menu_board_v3"] = True
                            catalog_changed = True
                        if args.apply and allow_unowned and "menu_display" in spec and not record.get("menu_display_v1"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            start = len(folders)
                            apply_menu_display(conn, spec, args.owner, root, folders)
                            record["assets"].extend(folder.name for folder in folders[start:])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["menu_display_v1"] = True
                            catalog_changed = True
                        if args.apply and allow_unowned and "menu_supplement" in spec and not record.get("menu_supplement_v1"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            start = len(folders)
                            supplement_menu(conn, spec, args.owner, root, folders)
                            record["assets"].extend(folder.name for folder in folders[start:])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["menu_supplement_v1"] = True
                            catalog_changed = True
                        if args.apply and allow_unowned and "menu_curation" in spec and not record.get("menu_curation_v1"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            start = len(folders)
                            curate_menu(conn, spec, args.owner, root, folders)
                            record["assets"].extend(folder.name for folder in folders[start:])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["menu_curation_v1"] = True
                            catalog_changed = True
                        menu_revision = spec.get("menu_final", {}).get("revision", 1)
                        if (args.apply and allow_unowned and "menu_final" in spec
                                and record.get("menu_board_final_v1", 0) < menu_revision):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            start = len(folders)
                            refine_menu_board(conn, spec, args.owner, root, folders)
                            record["assets"].extend(folder.name for folder in folders[start:])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["menu_board_final_v1"] = menu_revision
                            catalog_changed = True
                        if args.apply and allow_unowned and spec.get("menu_expansion") and not record.get("menu_expansion_v1"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            start = len(folders)
                            expand_food_menu(conn, spec, args.owner, root, folders)
                            record["assets"].extend(folder.name for folder in folders[start:])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["menu_expansion_v1"] = True
                            catalog_changed = True
                        if args.apply and allow_unowned and "floor_plan_revision" in spec and not record.get("floor_plan_v2"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            revise_seed_floor_plan(conn, spec, spec, spec["floor_plan_revision"])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["floor_plan_v2"] = True
                            catalog_changed = True
                        if args.apply and allow_unowned and "floor_plan_review" in spec and not record.get("floor_plan_review_v1"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            revise_seed_floor_plan(conn, spec, spec["floor_plan_revision"], spec["floor_plan_review"])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["floor_plan_review_v1"] = True
                            catalog_changed = True
                        if args.apply and allow_unowned and "floor_plan_final" in spec and not record.get("floor_plan_final_v1"):
                            unchanged = snapshot(conn, stable_id(key)) == record["fingerprints"]
                            previous = spec.get("floor_plan_review", spec["floor_plan_revision"])
                            revise_seed_floor_plan(conn, spec, previous, spec["floor_plan_final"])
                            if unchanged:
                                record["fingerprints"] = snapshot(conn, stable_id(key))
                            record["floor_plan_final_v1"] = True
                            catalog_changed = True
                        if args.refresh_photos_and_layout and not record.get("photo_revision"):
                            if args.apply:
                                refresh_store(conn, spec, args.owner, root, record, folders, cleanup_folders)
                            print(f"{key}: {'refreshed' if args.apply else 'would refresh'}")
                        else:
                            print(f"{key}: 이미 등록된 매장 · 유지")
                            retained += 1
                    elif key in manifest:
                        raise ValueError(f"{key}: ownership record exists but store is missing")
                    elif args.refresh_photos_and_layout:
                        raise ValueError(f"{key}: refresh requires an existing owned store")
                    elif args.apply:
                        if args.owner is None and not allow_unowned:
                            raise ValueError("신규 등록에 사용할 활성 계정을 지정해 주세요.")
                        start = len(folders)
                        seed_store(conn, spec, args.owner, root, folders)
                        manifest[key] = {
                            "fingerprints": snapshot(conn, stable_id(key)), "media_root": str(root),
                            "assets": [folder.name for folder in folders[start:]],
                            "seed_categories": [str(stable_id(f"category:{spec['category']}"))],
                            "photo_revision": 1,
                            "menu_enriched": bool(spec.get("enrich")),
                            "catalog_20261215": bool(spec.get("catalog_previous")),
                            "menu_pricing_v2": bool(spec.get("menu_pricing_previous")),
                            "menu_board_v3": bool(spec.get("menu_board_previous")),
                            "menu_display_v1": "menu_display" in spec,
                            "menu_supplement_v1": "menu_supplement" in spec,
                            "menu_curation_v1": "menu_curation" in spec,
                            "menu_board_final_v1": spec["menu_final"].get("revision", 1) if "menu_final" in spec else 0,
                            "menu_expansion_v1": bool(spec.get("menu_expansion")),
                            "floor_plan_v2": "floor_plan_revision" in spec,
                            "floor_plan_review_v1": "floor_plan_review" in spec,
                            "floor_plan_final_v1": "floor_plan_final" in spec,
                        }
                        added += 1
                    else:
                        print(f"{key}: would add")
                    if args.apply and allow_unowned:
                        conn.execute(
                            """INSERT INTO demo_reservation_stores(id)
                               SELECT %s::uuid WHERE NOT EXISTS (SELECT FROM store_staff WHERE store_id=%s)
                               ON CONFLICT DO NOTHING""", (stable_id(key), stable_id(key)),
                        )
            if args.apply and (folders or cleanup_folders or catalog_changed):
                MANIFEST_DIR.mkdir(exist_ok=True)
                with pending.open("x", encoding="utf-8") as handle:
                    pending_created = True
                    json.dump(manifest, handle, ensure_ascii=False, indent=2)
                conn.commit()
                committed = True
                pending.replace(manifest_path)
                if cleanup_folders:
                    remove_new_assets(cleanup_folders)
    except Exception:
        if not committed:
            remove_new_assets(folders)
            if pending_created:
                pending.unlink()
        raise
    return added, retained


def register_development_stores():
    specs = []
    for path in sorted((ROOT / "scripts").glob("demo_reservation_stores*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError(f"{path.name}: expected a list of store specifications")
        specs.extend(data)
    args = argparse.Namespace(owner=None, apply=True, cleanup=None, refresh_photos_and_layout=False)
    return run(args, specs=specs, allow_unowned=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "scripts/demo_reservation_stores.json")
    parser.add_argument("--owner", type=UUID)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cleanup", nargs="+", metavar="KEY")
    mode.add_argument("--refresh-photos-and-layout", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Perform changes instead of previewing")
    run(parser.parse_args())
