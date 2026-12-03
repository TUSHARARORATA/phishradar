# PhishRadar: find lookalike phishing domains before the scam goes live

![Confluent Streamhouse AI Day 2026](https://img.shields.io/badge/Confluent-Streamhouse%20AI%20Day%202026-1F6FEB?logo=confluent&logoColor=white)
![Streaming Agents](https://img.shields.io/badge/Confluent-Streaming%20Agents-7C3AED)
![Lightning Tables](https://img.shields.io/badge/Confluent-Lightning%20Tables-0EA5E9)

**PhishRadar reads real public certificate logs, finds names that copy a well-known brand (such as `appleid-info.help`), and uses a Confluent Streaming Agent to explain each one. A person confirms or dismisses every alert on a dashboard that reads from Lightning Tables.**

> Built in one day for the Confluent Streamhouse AI Day hackathon (3 Dec 2026). Uses only real, public certificate data. Nothing is synthetic.

**🏆 Result: 1st runner-up at the Confluent Streamhouse AI Day hackathon. Prize: iPad Air 11.**

### ▶ Watch the 90-second demo video: [tushararorata.github.io/phishradar](https://tushararorata.github.io/phishradar/)

The video plays in your browser on that page. The dashboard part is a real recording of the live app reading from Lightning Tables, and the voice is generated offline with Kokoro. Nothing is mocked. The same MP4 is in this repo at [`docs/demo/phishradar-demo.mp4`](docs/demo/phishradar-demo.mp4).

<a href="https://tushararorata.github.io/phishradar/">
  <img src="docs/img/demo-poster.jpg" alt="Click to play the PhishRadar demo video" width="820">
</a>

![PhishRadar analyst queue](docs/img/dashboard-live.png)

---

## The problem

> **TODO (team member writes this by hand, in their own words):** what problem this solves, who is affected, and the measurable benefit.

## What PhishRadar does

| Step | What happens |
|---|---|
| **1. Read** | A small Python reader follows the public Certificate Transparency log (Sectigo Elephant2027h1) and keeps names that contain a brand word. |
| **2. Score** | Flink SQL checks each name against simple rules: a brand match, a risky ending such as `.help` or `.live`, a hyphen, and lure words such as `login` or `verify`. |
| **3. Explain** | A **Streaming Agent** (Claude, hosted by Confluent) reads each candidate and writes a verdict (`LIKELY PHISHING`, `SUSPICIOUS` or `LOOKS BENIGN`), the brand it imitates, the evidence, and a suggested action. |
| **4. Serve** | The verdicts are stored in Lightning Tables, so the dashboard can read them with plain SQL. |
| **5. Decide** | An analyst clicks **Confirm** or **Dismiss**. Each click is written to the `analyst_decisions` Kafka topic, and the precision panel updates from it. |

## Built on Confluent

| Hackathon requirement | How PhishRadar uses it |
|---|---|
| **Streaming Agents** | `CREATE AGENT phish_triage_agent` (`sql/02_triage_agent.sql`) runs through `AI_RUN_AGENT` on every candidate name (`sql/03b_phish_verdicts_v2.sql`). |
| **Lightning Tables** | `phish_verdicts_v2` and `analyst_decisions` are exposed as Lightning Tables. The dashboard reads them with `confluent lightning query`. |
| **Managed model** | Claude Sonnet 4.6 through `provider = 'confluent'` (`sql/00_model.sql`). No outside LLM key. |
| **Flink SQL on Kafka** | Rule scoring and candidate selection (`sql/01b_lookalike_candidates_v2.sql`), and the decision table (`sql/04_analyst_decisions.sql`). |
| **Schemas** | Every topic uses an Avro schema in Schema Registry. |
| **Infrastructure as code** | `infra/` is Terraform: a Kafka cluster and a Flink pool inside an existing Confluent environment. |

## Results

Snapshot taken on 3 Dec 2026, about 13:10 IST, from the live Lightning Tables. The reader is still running, so these counts keep growing.

| Measure | Value | What it means |
|---|---|---|
| Alerts in the queue | 358 | names the rules flagged and the agent reviewed (the query returns at most 200 rows per set) |
| Agent: LIKELY PHISHING | 7 | the agent's own label. Not verified by a person yet |
| Agent: SUSPICIOUS | 151 | the agent wants a human to look |
| Analyst reviews | 2 | a test of the loop, both on Microsoft internal names |
| Precision so far | 0% (0 of 2 confirmed) | a test run, not a measurement. See the limits below |

**Real examples the agent flagged as LIKELY PHISHING** (these are real names from the public log, and the labels are the agent's):

| Name seen in the certificate log | Brand copied | Why the agent flagged it |
|---|---|---|
| `appleid-info.help` | Apple | Apple ID wording plus the `.help` ending, a common pattern for credential pages |
| `apple-helpsupport.com` | Apple | Two support-lure words next to the brand name |
| `apple.com-help.live` | Apple | Looks like apple.com, with a help and support lure on a `.live` ending |
| `office365.playfortuna-inl.top` | Office 365 | The brand name placed inside a gambling-themed domain on a risky `.top` ending |

## Screenshots

**The whole pipeline, as Confluent Stream Lineage shows it** (live cluster `lkc-j52gdw8`):

![Stream Lineage, whole pipeline](docs/img/stream-lineage-1-whole.png)

**First half: the producer, `ct_domains`, and the two candidate jobs** (the strict and looser rules):

![Stream Lineage, first half](docs/img/stream-lineage-2-first-half.png)

**Second half: the verdict jobs and the topics they write to**, including the Streaming Agent consumers:

![Stream Lineage, second half](docs/img/stream-lineage-3-second-half.png)

## Architecture

```mermaid
flowchart LR
  CT[Public Certificate Transparency log] -->|reader/ct_reader.py| T1[(Kafka: ct_domains)]
  T1 --> F1[Flink SQL<br/>rule scoring<br/>lookalike_candidates_v2]
  F1 --> AG[Streaming Agent<br/>phish_triage_agent<br/>Claude, managed]
  AG --> V[(Kafka: phish_verdicts_v2)]
  V --> LT[[Lightning Table]]
  LT --> D[Analyst dashboard<br/>dashboard/server.py]
  D -->|Confirm or Dismiss| AD[(Kafka: analyst_decisions)]
  AD --> LT2[[Lightning Table]]
  LT2 --> D
```

## Run it

1. Copy `infra/terraform.tfvars.example` to `infra/terraform.tfvars` and add your own Confluent Cloud API key. Never commit this file.
2. `cd infra && terraform init && terraform apply`
3. Create a `.env` file in the project root from the Terraform outputs (Kafka, Schema Registry and Flink values). Never commit it.
4. Run the Flink statements in `sql/` in order, with the Confluent CLI.
5. Start the reader: `uv run --with 'confluent-kafka[avro,schemaregistry]' --with cryptography --with certifi python reader/ct_reader.py --minutes 30`
6. Start the dashboard: `uv run --with 'confluent-kafka[avro,schemaregistry]' --with cryptography --with certifi python dashboard/server.py`, then open http://127.0.0.1:8010/
7. Record the demo again (same recipe as our earlier SiteGuard demo: Kokoro voice-over, 1080p frames, a real recording of the live dashboard):
   - `uv run --with kokoro==0.9.4 --with misaki==0.9.4 --with soundfile --with numpy python demo/tts.py`
   - `uv run --with playwright --with soundfile --with numpy python demo/make_demo.py`

## Honest limits

- A flag is not proof of phishing. The labels come from the rules and the agent. Precision has not yet been measured by hand on a random sample of verdicts.
- The two analyst reviews are a test of the loop, not a precision result. Both names are Microsoft internal domains that the agent flagged. One was first confirmed by mistake and then corrected to DISMISS. The table keeps both rows, and the latest one counts.
- The reader only keeps names with a brand word from its list. Brands outside that list are not covered.
- A certificate shows that someone asked for it to be issued. It does not show whether the site is live or harmful.
- Lightning Tables return at most 200 rows per query, so the queue shows a capped view.

## Security

- No API keys, passwords or tokens are in this repo. Keys live in git-ignored `.env` and `*.tfvars` files.
- Terraform state, the reader output and the demo working files are git-ignored.
