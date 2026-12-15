"""Verify the seeded catalog using the running local customer API."""

from datetime import datetime, timedelta
import json
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from seed_reservation_stores import ROOT, stable_id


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
            if detail["name"] != spec["name"] or len(detail["menu"]) != expected:
                raise ValueError("Unexpected name or active menu count")
            if any(item["menu_kind"] in ("drink", "alcohol") for item in detail["menu"]):
                raise ValueError("Beverage present in the customer menu")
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
            if spec.get("elements") and len(plan["elements"]) != len(spec["elements"]):
                raise ValueError("Published plan decorations differ")
        except (OSError, ValueError, KeyError, IndexError) as exc:
            errors.append(f"{spec['key']}: {exc}")
    for error in errors:
        print(error)
    print(f"매장 통과 {len(specs) - len(errors)}/{len(specs)} · 이미지 응답 {len(photos_checked)}개")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
