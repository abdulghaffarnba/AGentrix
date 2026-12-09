"""Best-effort alerts to a Slack-compatible webhook. Never breaks the loop."""

from __future__ import annotations

import json
import logging
import os
import urllib.request

log = logging.getLogger(__name__)


def notify(webhook_env: str, text: str) -> None:
    """Post text to the webhook named by webhook_env, if that env var is set."""
    url = os.environ.get(webhook_env, "") if webhook_env else ""
    if not url:
        return
    request = urllib.request.Request(
        url,
        data=json.dumps({"text": text}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=10).close()
    except Exception as exc:  # noqa: BLE001  alerts must never stop the loop
        log.warning("Webhook notify failed: %s", exc)
