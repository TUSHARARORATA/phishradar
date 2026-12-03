# PhishRadar

PhishRadar watches real public certificate logs for names that imitate well-known brands, such as `appleid-info.help`, and uses Confluent Streaming Agents and Lightning Tables to explain each suspicious name.

Built for the Confluent Streamhouse AI Day hackathon (3 Dec 2026). Uses only real public data. No synthetic data.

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
   topic: lookalike_candidates               sql/02  Streaming Agent: verdict + evidence
        |  sql/03  AI_RUN_AGENT on every candidate
        v
   topic: phish_verdicts  ---> Lightning Table ---> SQL queries (confluent lightning query)
```

| Step | File | What it does |
|---|---|---|
| 0 | `sql/00_model.sql` | Creates a Claude model hosted inside Confluent (no outside API key) |
| 1 | `reader/ct_reader.py` | Reads real certificate-log entries, pulls out the domain names, sends matching names to `ct_domains` |
| 2 | `sql/01_lookalike_candidates.sql` | Rules that score each name (0 to 3) and keep the ones with a score of 2 or more |
| 3 | `sql/02_triage_agent.sql` | The Streaming Agent `phish_triage_agent`: returns VERDICT, BRAND, EVIDENCE, ACTION |
| 4 | `sql/03_phish_verdicts.sql` | Runs the agent on every candidate and splits its answer into columns |
| 5 | `infra/` | Terraform: a new Kafka cluster and Flink pool inside an existing Confluent environment |

## Run it

1. Copy `infra/terraform.tfvars.example` to `infra/terraform.tfvars` and fill in your own Confluent Cloud API key. Never commit this file.
2. `cd infra && terraform init && terraform apply`
3. Create a `.env` file in the project root from the Terraform outputs (Kafka, Schema Registry and Flink values). Never commit it.
4. Run the Flink statements in `sql/` in order, with the Confluent CLI.
5. `uv run --with 'confluent-kafka[avro,schemaregistry]' --with cryptography python reader/ct_reader.py --minutes 30`

## Honest limits

- The rules flag names, and the agent explains them. A flag is not proof of phishing. Precision is measured by hand on a sample (see the results section once written).
- The reader sees only the brand words listed in `reader/ct_reader.py`. Brands outside that list are not covered.
- Certificate logs show that a certificate was issued. They do not show whether a site is live or malicious.

## Security

- No API keys, passwords or tokens are in this repo. Keys live in git-ignored `.env` and `*.tfvars` files.
- The Terraform state and reader output are git-ignored.
