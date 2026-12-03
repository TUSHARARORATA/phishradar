#!/usr/bin/env python3
"""PhishRadar analyst dashboard.

Reads everything from Confluent Lightning Tables (through `confluent lightning query`, so it uses
your own CLI login) and writes analyst decisions back to the `analyst_decisions` topic.

    uv run --with 'confluent-kafka[avro,schemaregistry]' --with cryptography --with certifi \
        python dashboard/server.py            # then open http://127.0.0.1:8010

Analyst loop: Confirm or Dismiss on an alert -> written to Kafka -> visible in Lightning
-> the precision numbers per brand update on the next refresh.
"""

import json
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8010
CLUSTER = os.environ.get("KAFKA_CLUSTER_ID", "lkc-j52gdw8")
ENVIRONMENT = os.environ.get("CONFLUENT_ENV_ID", "env-kz83rg")
CACHE_SECONDS = 3
_cache = {"at": 0.0, "data": None}
_lock = threading.Lock()
_producer = None


def load_env() -> None:
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def lightning(sql: str) -> list:
    """Run one read-only query on Lightning Tables and return its rows as a list of dicts."""
    cmd = [
        "confluent", "lightning", "query", "--cluster", CLUSTER, "--environment", ENVIRONMENT,
        "--sql", sql, "--max-rows", "200", "-o", "json",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "lightning query failed")
    return json.loads(result.stdout or "[]")


VERDICT_COLUMNS = (
    "SELECT `domain`, `brand`, `tld`, `risk_score`, `verdict`, `action`, `evidence`, `logged_at` "
    "FROM `phish_verdicts_v2`"
)


def build_state() -> dict:
    # Lightning returns at most 200 rows per query, so fetch the agent-flagged names first.
    # Otherwise a busy benign tail can push the flagged names (and their decisions) out of the window.
    alerts = lightning(VERDICT_COLUMNS + " WHERE `verdict` <> 'LOOKS BENIGN'")
    alerts += lightning(VERDICT_COLUMNS + " WHERE `verdict` = 'LOOKS BENIGN'")
    decisions = lightning("SELECT `domain`, `decision`, `analyst`, `decided_at` FROM `analyst_decisions`")
    strict = lightning("SELECT `domain` FROM `phish_verdicts`")

    latest_decision = {}
    for row in decisions:  # keep the most recent decision per name
        latest_decision[row["domain"]] = row
    for alert in alerts:
        decided = latest_decision.get(alert["domain"])
        alert["decision"] = decided["decision"] if decided else None
        alert["decided_by"] = decided["analyst"] if decided else None

    by_brand = {}
    for alert in alerts:
        d = alert.get("decision")
        if not d:
            continue
        stats = by_brand.setdefault(alert["brand"], {"confirmed": 0, "dismissed": 0})
        stats["confirmed" if d == "CONFIRM" else "dismissed"] += 1
    confirmed = sum(v["confirmed"] for v in by_brand.values())
    dismissed = sum(v["dismissed"] for v in by_brand.values())
    reviewed = confirmed + dismissed

    return {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "counts": {
            "strict_candidates": len(strict),
            "alerts": len(alerts),
            "likely_phishing": sum(1 for a in alerts if a.get("verdict") == "LIKELY PHISHING"),
            "suspicious": sum(1 for a in alerts if a.get("verdict") == "SUSPICIOUS"),
            "reviewed": reviewed,
            "confirmed": confirmed,
            "dismissed": dismissed,
            "precision_so_far": round(confirmed / reviewed, 2) if reviewed else None,
        },
        "by_brand": by_brand,
        "alerts": sorted(alerts, key=lambda a: (-(a.get("risk_score") or 0), a["domain"])),
    }


def cached_state() -> dict:
    with _lock:
        if _cache["data"] is None or time.time() - _cache["at"] > CACHE_SECONDS:
            _cache["data"] = build_state()
            _cache["at"] = time.time()
        return _cache["data"]


def get_producer():
    """Create the Kafka producer once, using the Avro schema that Flink registered for the topic."""
    global _producer
    if _producer is None:
        from confluent_kafka import SerializingProducer
        from confluent_kafka.schema_registry import SchemaRegistryClient
        from confluent_kafka.schema_registry.avro import AvroSerializer
        from confluent_kafka.serialization import StringSerializer

        load_env()
        sr = SchemaRegistryClient({
            "url": os.environ["SCHEMA_REGISTRY_URL"],
            "basic.auth.user.info": f"{os.environ['SCHEMA_REGISTRY_API_KEY']}:{os.environ['SCHEMA_REGISTRY_API_SECRET']}",
        })
        schema_str = sr.get_latest_version("analyst_decisions-value").schema.schema_str
        _producer = SerializingProducer({
            "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"].replace("SASL_SSL://", ""),
            "security.protocol": "SASL_SSL",
            "sasl.mechanisms": "PLAIN",
            "sasl.username": os.environ["KAFKA_API_KEY"],
            "sasl.password": os.environ["KAFKA_API_SECRET"],
            "key.serializer": StringSerializer("utf_8"),
            "value.serializer": AvroSerializer(sr, schema_str),
        })
    return _producer


def record_decision(domain: str, decision: str, analyst: str) -> None:
    producer = get_producer()
    record = {
        "domain": domain,
        "decision": decision,
        "analyst": analyst,
        "decided_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    producer.produce(topic="analyst_decisions", key=domain, value=record)
    producer.flush(15)
    with _lock:
        _cache["at"] = 0.0  # refresh on the next read


PAGE = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            try:
                body = json.dumps(cached_state()).encode("utf-8")
                self._send(200, body, "application/json")
            except Exception as exc:  # show the error on the page instead of crashing
                self._send(500, json.dumps({"error": str(exc)}).encode("utf-8"), "application/json")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):  # noqa: N802
        if self.path != "/api/decide":
            self._send(404, b"not found", "text/plain")
            return
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        domain = str(payload.get("domain", "")).strip().lower()
        decision = str(payload.get("decision", "")).upper()
        analyst = str(payload.get("analyst", "analyst")).strip()[:40] or "analyst"
        if not domain or decision not in ("CONFIRM", "DISMISS"):
            self._send(400, b'{"error":"domain and decision (CONFIRM or DISMISS) are required"}', "application/json")
            return
        try:
            record_decision(domain, decision, analyst)
            self._send(200, b'{"ok":true}', "application/json")
        except Exception as exc:
            self._send(500, json.dumps({"error": str(exc)}).encode("utf-8"), "application/json")

    def log_message(self, fmt, *args):  # keep the terminal quiet
        return


if __name__ == "__main__":
    load_env()
    print(f"PhishRadar dashboard: http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
