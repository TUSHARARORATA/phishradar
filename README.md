# PhishRadar

PhishRadar watches real public certificate logs for names that imitate well-known brands, such as `appleid-info.help`, and uses Confluent Streaming Agents and Lightning Tables to explain each suspicious name.

Built for the Confluent Streamhouse AI Day hackathon (3 Dec 2026). Uses only real public data. No synthetic data.

## Demo video

[![PhishRadar demo](docs/img/dashboard-live.png)](docs/demo/phishradar-demo.mp4)

Demo (about 90 seconds): [docs/demo/phishradar-demo.mp4](docs/demo/phishradar-demo.mp4). The dashboard part is recorded from the live app, reading from Lightning Tables. Nothing is mocked.

## Business problem (written by the team, no AI)

> TODO (team member writes this by hand): what problem this solves, who is affected, and the measurable benefit.

## How it works

```
Certificate Transparency log (public, real)
        |  reader/ct_reader.py  (one polite reader, brand-word prefilter)
        v
   topic: ct_domains                         sql/01  rules: brand, risky ending, hyphen, lure words
        |
        v
   topic: lookalike_candidates               sql/03  Streaming Agent: verdict + evidence
        |  AI_RUN_AGENT on every candidate
        v
   topic: phish_verdicts  ---> Lightning Table ---> dashboard/server.py ---> analyst queue (browser)
                                                                                |
   topic: analyst_decisions <---- Confirm / Dismiss button (one Kafka write per click)
        |
        +--> Lightning Table  ---> precision panel
```

| Step | File | What it does |
|---|---|---|
| 0 | `sql/00_model.sql` | Creates a Claude model hosted inside Confluent (no outside API key) |
| 1 | `reader/ct_reader.py` | Reads real certificate-log entries, pulls out the domain names, sends matching names to `ct_domains` |
| 2 | `sql/01_lookalike_candidates.sql`, `sql/01b_lookalike_candidates_v2.sql` | Rules that score each name. v1 keeps score 2 or more; v2 keeps score 1 or more (more volume, more noise) |
| 3 | `sql/02_triage_agent.sql` | The Streaming Agent `phish_triage_agent`: returns VERDICT, BRAND, EVIDENCE, ACTION |
| 4 | `sql/03_phish_verdicts.sql`, `sql/03b_phish_verdicts_v2.sql` | Runs the agent on every candidate and splits its answer into columns |
| 5 | `sql/04_analyst_decisions.sql` | The table where a person's Confirm or Dismiss is stored (append-only; the latest row per name wins) |
| 6 | `dashboard/` | Analyst queue: agent-flagged names first, Confirm/Dismiss buttons, precision panel |
| 7 | `infra/` | Terraform: a new Kafka cluster and Flink pool inside an existing Confluent environment |

## Analyst loop

1. The dashboard reads the agent's verdicts from Lightning Tables.
2. An analyst clicks **Confirm** or **Dismiss**. The click is written to the `analyst_decisions` Kafka topic.
3. Lightning Tables expose that topic, and the precision panel updates from it.
4. Precision here means only one thing: the share of reviewed names that an analyst confirmed. It is not a measure of all phishing.

## Run it

1. Copy `infra/terraform.tfvars.example` to `infra/terraform.tfvars` and fill in your own Confluent Cloud API key. Never commit this file.
2. `cd infra && terraform init && terraform apply`
3. Create a `.env` file in the project root from the Terraform outputs (Kafka, Schema Registry and Flink values). Never commit it.
4. Run the Flink statements in `sql/` in order, with the Confluent CLI.
5. `uv run --with 'confluent-kafka[avro,schemaregistry]' --with cryptography --with certifi python reader/ct_reader.py --minutes 30`
6. `uv run --with 'confluent-kafka[avro,schemaregistry]' --with cryptography --with certifi python dashboard/server.py` and open http://127.0.0.1:8010/
7. To record the demo again: `uv run --with playwright python demo/make_demo.py`

## Results (snapshot, 3 Dec 2026, about 12:40 IST)

| Measure | Value | Note |
|---|---|---|
| Names read from the public certificate log | from the live reader | the reader keeps only names that contain a brand word |
| Strict candidates (v1 rules) | 11 | the stricter pipeline, `phish_verdicts` |
| Agent verdicts on the loose pipeline (v2) | 7 LIKELY PHISHING, 57 SUSPICIOUS (snapshot) | `phish_verdicts_v2`; the agent's own label, not verified |
| Analyst reviews so far | 2 | both on Microsoft internal names, both DISMISS |
| Precision so far | 0% (0 of 2 confirmed) | a test run, not a measurement; see limits |

Counts change as the reader runs. The Lightning query returns at most 200 rows, so the dashboard numbers are capped per query.

## Honest limits

- The rules flag names, and the agent explains them. A flag is not proof of phishing. Precision is not yet measured by hand on a sample.
- The two analyst reviews are a test of the loop, not a precision result. Both names are Microsoft internal domains that the agent flagged. One was corrected from CONFIRM to DISMISS; the table keeps both rows.
- The reader sees only the brand words listed in `reader/ct_reader.py`. Brands outside that list are not covered.
- Certificate logs show that a certificate was issued. They do not show whether a site is live or malicious.
- Lightning Tables return at most 200 rows per query, so the dashboard shows a capped view.

## Security

- No API keys, passwords or tokens are in this repo. Keys live in git-ignored `.env` and `*.tfvars` files.
- The Terraform state and reader output are git-ignored.
