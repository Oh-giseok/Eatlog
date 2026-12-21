"""Bounded Manus v2 report editor. No connectors, attachments or follow-up actions."""
import json
import logging
import os
import time

import httpx

API = "https://api.manus.ai/v2/"
log = logging.getLogger(__name__)


def enabled():
    return bool(os.getenv("MANUS_API_KEY", "").strip())


def draft(instructions, schema, material):
    prompt = (instructions + " 도구, 검색, 파일 작성, 외부 작업 없이 JSON 객체 하나만 출력한다. "
              "제공된 분석의 최종 판단을 유지한다. JSON Schema\n"
              + json.dumps(schema, ensure_ascii=False) + "\n자료\n"
              + json.dumps(material, ensure_ascii=False, separators=(",", ":")))
    end = time.monotonic() + 42
    with httpx.Client(base_url=API, headers={"x-manus-api-key": os.environ["MANUS_API_KEY"].strip()},
                      follow_redirects=False) as client:
        def call(method, path, **kwargs):
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise ValueError("deadline")
            response = client.request(method, path, timeout=min(10, remaining), **kwargs)
            log.info("provider=manus operation=%s status=%s", path, response.status_code)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict) or data.get("ok") is not True:
                raise ValueError("provider error")
            return data

        task = call("POST", "task.create", json={"message": {"content": prompt}}).get("task_id")
        if not isinstance(task, str) or not task:
            raise ValueError("missing task")
        for _ in range(8):
            time.sleep(min(5, max(0, end - time.monotonic())))
            page = call("GET", "task.listMessages", params={"task_id": task, "order": "desc", "limit": 50})
            if page.get("task_id") != task:
                raise ValueError("task mismatch")
            messages = page["messages"]
            state = next((m["status_update"]["agent_status"] for m in messages
                          if m["type"] == "status_update"), None)
            if state in ("running", None):
                continue
            if state != "stopped":
                raise ValueError("unfinished task")
            for m in messages:
                if m["type"] in ("error_message", "user_stop"):
                    raise ValueError("failed task")
                if m["type"] == "assistant_message":
                    content = m["assistant_message"]["content"].strip()
                    return content.removeprefix("```json").removesuffix("```").strip()
            break
    raise ValueError("no finished report")
