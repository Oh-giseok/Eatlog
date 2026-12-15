"""Verify the seeded catalog using the running local customer API."""

from datetime import datetime, timedelta
from decimal import Decimal
import json
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from seed_reservation_stores import ROOT, latest_seed_floor, stable_id


def get(path, *, photo=False):
    if not path.startswith("/customer/") or urlsplit(path).netloc:
        raise ValueError(f"Unexpected API path: {path}")
    with urlopen(f"http://127.0.0.1:8000{path}", timeout=10) as response:
        if photo:
            if response.headers.get_content_type() != "image/webp" or response.read(4) != b"RIFF":
                raise ValueError(f"Invalid image response: {path}")
            return
        return json.load(response)


def main():
    specs = [
        spec for path in sorted((ROOT / "scripts").glob("demo_reservation_stores*.json"))
        for spec in json.loads(path.read_text(encoding="utf-8"))
    ]
    if len({spec["key"] for spec in specs}) != len(specs):
        raise ValueError("Duplicate store keys")
    tomorrow = datetime.now(ZoneInfo("Asia/Seoul")).date() + timedelta(days=1)
    errors = []
    photos_checked = set()
    for spec in specs:
        path = f"/customer/stores/{stable_id(spec['key'])}"
        try:
            detail = get(path)
            expected = sum(row["active"] for row in spec["menu_display"]) if "menu_display" in spec else len(spec["menus"])
            expected += sum(row[2] in {"food", "side"} for row in spec.get("menu_supplement", []))
            if curation := spec.get("menu_curation"):
                expected += len(curation["add"]) - len(curation["retire_base"]) - len(curation["retire_supplement"])
            if final := spec.get("menu_final"):
                expected += len(final["add"]) - sum(item[-1] is None for item in final["edits"])
            expansion = spec.get("menu_expansion", [])
            expected += len(expansion)
            if detail["name"] != spec["name"] or len(detail["menu"]) != expected:
                raise ValueError("Unexpected name or active menu count")
            if any(item["menu_kind"] in ("drink", "alcohol") for item in detail["menu"]):
                raise ValueError("Beverage present in the customer menu")
            if final or expansion:
                visible = {item["name"]: item for item in detail["menu"]}
                for _, name, _, kind, group, _, price in (final or {}).get("edits", []):
                    if price is None:
                        if name in visible:
                            raise ValueError(f"Retired menu remains visible: {name}")
                    elif (Decimal(visible[name]["price"]), visible[name]["menu_kind"], visible[name]["menu_group"]) != (price, kind, group):
                        raise ValueError(f"Updated menu differs: {name}")
                for name, price, kind, group, _ in (final or {}).get("add", []) + expansion:
                    if (Decimal(visible[name]["price"]), visible[name]["menu_kind"], visible[name]["menu_group"]) != (price, kind, group):
                        raise ValueError(f"Added menu differs: {name}")
            representative = [item for item in detail["menu"] if item["is_representative"]]
            representative_name, representative_price = spec["menus"][0]
            if (len(representative) != 1 or representative[0]["name"] != representative_name
                    or Decimal(representative[0]["price"]) != representative_price):
                raise ValueError("Representative menu or price differs")
            for url in [detail["image_urls"][0], *(item["image_url"] for item in detail["menu"])]:
                if not url:
                    raise ValueError("Missing image reference")
                if url not in photos_checked:
                    get(url, photo=True)
                    photos_checked.add(url)
            for days in range(7):
                date = tomorrow + timedelta(days=days)
                slots = get(f"{path}/reservation-slots?" + urlencode({"service_date": date, "party_size": 2}))
                start = next((slot["scheduled_start"] for slot in slots["slots"] if slot["available_table_count"]), None)
                if start:
                    break
            else:
                raise ValueError("No two-person slot in the next seven days")
            plan = get(f"{path}/reservation-floor-plan?" + urlencode({"scheduled_start": start, "party_size": 2}))
            if not any(table["is_available"] for table in plan["tables"]):
                raise ValueError("No available table in selected floor plan")
            floor = latest_seed_floor(spec)
            if floor is not spec:
                if (plan["canvas_width"], plan["canvas_height"]) != (floor["width"], floor["height"]):
                    raise ValueError("Published plan canvas differs")
                if [{key: value for key, value in item.items() if value is not None} for item in plan["elements"]] != floor["elements"]:
                    raise ValueError("Published plan decorations differ")
                by_id = {item["table_id"]: item for item in plan["tables"]}
                if len(by_id) != len(floor["layout"]) + len(floor.get("bar_seats", [])):
                    raise ValueError("Published table count differs")
                for index, (capacity, placement) in enumerate(zip(spec["tables"], floor["layout"], strict=True)):
                    item = by_id[str(stable_id(f"{spec['key']}:table:{index}"))]
                    geometry = [Decimal(item[key]) for key in ("x", "y", "width", "height", "rotation")]
                    if geometry + [item["shape_code"]] != placement or item["max_capacity"] != capacity:
                        raise ValueError("Published table geometry or capacity differs")
                for seat in floor.get("bar_seats", []):
                    label = seat["label"]
                    item = by_id[str(stable_id(f"{spec['key']}:review-seat:{label}"))]
                    geometry = [Decimal(item[key]) for key in ("x", "y", "width", "height", "rotation")]
                    if (item["label"] != label or item["min_capacity"] != 1 or item["max_capacity"] != 1
                            or geometry + [item["shape_code"]] != seat["placement"]):
                        raise ValueError("Published individually bookable seat differs")
            elif spec.get("elements") and len(plan["elements"]) != len(spec["elements"]):
                raise ValueError("Published plan decorations differ")
        except (OSError, ValueError, KeyError, IndexError) as exc:
            errors.append(f"{spec['key']}: {exc}")
    for error in errors:
        print(error)
    print(f"매장 통과 {len(specs) - len(errors)}/{len(specs)} · 이미지 응답 {len(photos_checked)}개")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
