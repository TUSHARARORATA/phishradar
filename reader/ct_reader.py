#!/usr/bin/env python3
"""PhishRadar reader: real certificate-log entries -> Confluent topic `ct_domains`.

What it does, step by step:
1. Asks the public Certificate Transparency (CT) log for its current size.
2. Downloads a small batch of the newest certificates (real, public data, no synthetic data).
3. Opens each certificate and reads its list of domain names (the Subject Alternative Names).
4. Keeps only names that contain a well-known brand word, to keep the stream small.
   Flink and the agent make the real decisions later.
5. Sends each name to Confluent as an Avro record that matches the `ct_domains` table.

Politeness rules (the matrix notes say parallel readers got zero entries):
- One reader, one request at a time, short timeouts, back-off on errors.
"""

import argparse
import base64
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from confluent_kafka import SerializingProducer
from confluent_kafka.schema_registry import SchemaRegistryClient
from confluent_kafka.schema_registry.avro import AvroSerializer
from confluent_kafka.serialization import StringSerializer
from cryptography import x509
from cryptography.x509.oid import ExtensionOID

# Public CT log: Sectigo Elephant2027h1 (listed as usable in Google's CT log list).
LOG_URL = "https://elephant2027h1.ct.sectigo.com"
LOG_NAME = "sectigo-elephant2027h1"
BATCH = 256
TOPIC = "ct_domains"

# Brand words used only as a cheap pre-filter. Flink decides what is actually suspicious.
BRAND_WORDS = (
    "npmjs", "github", "paypal", "microsoft", "office365", "google", "apple",
    "amazon", "okta", "procore", "coinbase", "dropbox", "netflix", "docusign",
)


def load_env(path: Path) -> None:
    """Read KEY=VALUE lines from the git-ignored .env file into os.environ."""
    for line in path.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "phishradar-hackathon/0.1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {url}")
        return json.loads(resp.read())


def leaf_fields(entry: dict):
    """Return (timestamp_ms, certificate_der) for one CT entry.

    Two kinds of entry exist:
    - entry type 0 (X.509): the certificate is inside leaf_input.
    - entry type 1 (pre-certificate, the common kind for new certificates): the
      pre-certificate is the first certificate inside extra_data. Its domain names
      are the same as the final certificate's, so we can read them from it.
    """
    raw = base64.b64decode(entry["leaf_input"])
    timestamp_ms = struct.unpack(">Q", raw[2:10])[0]
    entry_type = struct.unpack(">H", raw[10:12])[0]
    if entry_type == 0:
        cert_len = int.from_bytes(raw[12:15], "big")
        return timestamp_ms, raw[15:15 + cert_len]
    extra = base64.b64decode(entry["extra_data"])
    cert_len = int.from_bytes(extra[0:3], "big")
    return timestamp_ms, extra[3:3 + cert_len]


def dns_names(der: bytes) -> set:
    try:
        cert = x509.load_der_x509_certificate(der)
        ext = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME)
        return {n.lower().removeprefix("*.") for n in ext.value.get_values_for_type(x509.DNSName)}
    except Exception:
        return set()


def keep(name: str) -> bool:
    return any(word in name for word in BRAND_WORDS)


def make_producer() -> tuple:
    sr = SchemaRegistryClient({
        "url": os.environ["SCHEMA_REGISTRY_URL"],
        "basic.auth.user.info": f"{os.environ['SCHEMA_REGISTRY_API_KEY']}:{os.environ['SCHEMA_REGISTRY_API_SECRET']}",
    })
    schema_str = sr.get_latest_version(f"{TOPIC}-value").schema.schema_str
    value_ser = AvroSerializer(sr, schema_str)
    producer = SerializingProducer({
        "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"].replace("SASL_SSL://", ""),
        "security.protocol": "SASL_SSL",
        "sasl.mechanisms": "PLAIN",
        "sasl.username": os.environ["KAFKA_API_KEY"],
        "sasl.password": os.environ["KAFKA_API_SECRET"],
        "key.serializer": StringSerializer("utf_8"),
        "value.serializer": value_ser,
    })
    return producer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--minutes", type=float, default=5.0, help="how long to run")
    parser.add_argument("--start-back", type=int, default=20000, help="start this many entries before the newest")
    parser.add_argument("--dry-run", action="store_true", help="print names instead of sending to Confluent")
    args = parser.parse_args()

    load_env(Path(__file__).resolve().parent.parent / ".env")
    producer = None if args.dry_run else make_producer()

    size = get_json(f"{LOG_URL}/ct/v1/get-sth")["tree_size"]
    pos = max(0, size - args.start_back)
    stop_at = time.time() + args.minutes * 60
    stats = {"entries": 0, "names": 0, "sent": 0, "errors": 0}
    last_report = time.time()
    print(f"[reader] log={LOG_NAME} start={pos} tree_size={size} minutes={args.minutes}", file=sys.stderr)

    while time.time() < stop_at:
        try:
            size = get_json(f"{LOG_URL}/ct/v1/get-sth")["tree_size"]
            if pos >= size:
                time.sleep(2)
                continue
            end = min(pos + BATCH - 1, size - 1)
            entries = get_json(f"{LOG_URL}/ct/v1/get-entries?start={pos}&end={end}").get("entries", [])
        except (urllib.error.URLError, RuntimeError, TimeoutError, ValueError) as exc:
            stats["errors"] += 1
            print(f"[reader] request failed, backing off: {exc}", file=sys.stderr)
            time.sleep(5)
            continue
        if not entries:
            time.sleep(1)
            continue

        for entry in entries:
            # Advance the position first, so a skipped entry can never repeat forever.
            log_index = pos
            pos += 1
            stats["entries"] += 1
            try:
                ts_ms, der = leaf_fields(entry)
            except (ValueError, KeyError, IndexError):
                continue
            if not der:
                continue
            seen_at = datetime.fromtimestamp(ts_ms / 1000, timezone.utc).isoformat()
            for name in dns_names(der):
                stats["names"] += 1
                if not keep(name):
                    continue
                record = {"domain": name, "log_index": log_index, "logged_at": seen_at, "source": LOG_NAME}
                if producer is None:
                    print(json.dumps(record))
                else:
                    producer.produce(topic=TOPIC, key=name, value=record)
                    stats["sent"] += 1

        if producer is not None:
            producer.poll(0)
        if time.time() - last_report > 30:
            print(f"[reader] pos={pos} {stats}", file=sys.stderr)
            last_report = time.time()

    if producer is not None:
        producer.flush(30)
    print(f"[reader] done {stats}", file=sys.stderr)


if __name__ == "__main__":
    main()
