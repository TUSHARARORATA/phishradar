-- PhishRadar step 3 (looser version): the triage agent on every candidate from lookalike_candidates_v2.
CREATE TABLE `phish_verdicts_v2` DISTRIBUTED INTO 1 BUCKETS WITH ('changelog.mode' = 'append', 'kafka.consumer.isolation-level' = 'read-uncommitted') AS
SELECT
  c.`domain`, c.`brand`, c.`label`, c.`tld`, c.`risk_score`, c.`logged_at`,
  TRIM(REGEXP_EXTRACT(CAST(response AS STRING), '\*{0,2}VERDICT:\*{0,2}\s*([^\n]+)', 1)) AS verdict,
  TRIM(REGEXP_EXTRACT(CAST(response AS STRING), '\*{0,2}BRAND:\*{0,2}\s*([^\n]+)', 1)) AS brand_named,
  TRIM(REGEXP_EXTRACT(CAST(response AS STRING), '\*{0,2}EVIDENCE:\*{0,2}\s*([^\n]+)', 1)) AS evidence,
  TRIM(REGEXP_EXTRACT(CAST(response AS STRING), '\*{0,2}ACTION:\*{0,2}\s*([^\n]+)', 1)) AS action,
  CAST(response AS STRING) AS raw_response
FROM `lookalike_candidates_v2` AS c,
LATERAL TABLE(AI_RUN_AGENT(
  `phish_triage_agent`,
  CONCAT(
    'Certificate-log name flagged by the rules: ', c.`domain`, '\n',
    'Brand imitated (rule match): ', c.`brand`, '\n',
    'Label before the ending: ', c.`label`, '\n',
    'Ending (TLD): ', c.`tld`, '\n',
    'Rule risk score (0-3): ', CAST(c.`risk_score` AS STRING), '\n',
    'Seen in certificate log at: ', c.`logged_at`, '\n',
    'Source log: ', c.`source`
  ),
  MAP['debug', 'true']
));
