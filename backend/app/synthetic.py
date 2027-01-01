"""Generate review-only suggestions from fixed synthetic examples."""

import json
import re
import httpx
from threading import Lock
from .metric_model import EXAMPLES

URL = "https://sreekardevoju-intentsql-qwen.hf.space/gradio_api/call/suggest"
_cache = {}
_lock = Lock()


def suggest_question(metric):
    if metric not in EXAMPLES:
        return None
    if metric in _cache:
        return _cache[metric]
    if not _lock.acquire(blocking=False):
        return None
    try:
        # Do not forward the question, request headers, database, or user identifiers.
        label = next(name for name in EXAMPLES if name == metric)
        with httpx.Client(timeout=12, follow_redirects=False) as client:
            r = client.post(URL, json={"data": [label]})
            r.raise_for_status()
            event = r.json()["event_id"]
            if not re.fullmatch("[a-f0-9-]{16,64}", event):
                return None
            with client.stream("GET", URL + "/" + event) as response:
                response.raise_for_status()
                complete = False
                for i, line in enumerate(response.iter_lines()):
                    if i > 24 or len(line) > 2048 or line == "event: error":
                        return None
                    if line.startswith("event:"):
                        complete = line.strip() == "event: complete"
                    if complete and line.startswith("data:"):
                        answer = json.loads(line[5:])[0]
                        if (
                            isinstance(answer, str)
                            and label in answer.lower()
                            and re.fullmatch(r"[A-Za-z ,'-]{6,120}[?]", answer)
                        ):
                            _cache[label] = answer
                            return answer
                        return None
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
        return None
    finally:
        _lock.release()
