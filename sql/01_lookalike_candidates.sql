-- PhishRadar step 1: rules that turn raw certificate names into lookalike candidates.
-- Input : ct_domains (real certificate-log names, sent by reader/ct_reader.py)
-- Output: lookalike_candidates (names that look like a brand but are not the brand)
--
-- Rules (plain words):
--   a) The name contains a brand word (npmjs, paypal, ...).
--   b) The name is not the brand's own domain (second-level label is not exactly the brand).
--   c) Known cloud-hosting suffixes are skipped (amazonaws.com etc.), because they are legitimate.
--   d) A risk score counts three signs: a risky ending (.help, .zip ...), a hyphen in the name,
--      and words that lure a user (login, verify, billing ...). Score 2 or more becomes a candidate.

CREATE TABLE `lookalike_candidates` DISTRIBUTED INTO 1 BUCKETS WITH ('changelog.mode' = 'append') AS
SELECT
  `domain`, `brand`, `label`, `tld`, `logged_at`, `log_index`, `source`, `risk_score`
FROM (
  SELECT
    `domain`, `brand`, `label`, `tld`, `logged_at`, `log_index`, `source`,
    (CASE WHEN `tld` IN ('help', 'zip', 'top', 'xyz', 'click', 'cfd', 'tk', 'ml', 'live', 'support', 'shop', 'online', 'site') THEN 1 ELSE 0 END)
      + (CASE WHEN LOCATE('-', `label`) > 0 THEN 1 ELSE 0 END)
      + (CASE WHEN REGEXP_EXTRACT(`label`, '(login|secure|verify|account|support|update|billing|signin|wallet|helpdesk)', 1) IS NOT NULL THEN 1 ELSE 0 END)
      AS `risk_score`
  FROM (
    SELECT
      `domain`, `logged_at`, `log_index`, `source`,
      CASE
        WHEN `domain` LIKE '%npmjs%' THEN 'npmjs'
        WHEN `domain` LIKE '%github%' THEN 'github'
        WHEN `domain` LIKE '%paypal%' THEN 'paypal'
        WHEN `domain` LIKE '%microsoft%' THEN 'microsoft'
        WHEN `domain` LIKE '%office365%' THEN 'office365'
        WHEN `domain` LIKE '%google%' THEN 'google'
        WHEN `domain` LIKE '%apple%' THEN 'apple'
        WHEN `domain` LIKE '%amazon%' THEN 'amazon'
        WHEN `domain` LIKE '%okta%' THEN 'okta'
        WHEN `domain` LIKE '%procore%' THEN 'procore'
        WHEN `domain` LIKE '%coinbase%' THEN 'coinbase'
        WHEN `domain` LIKE '%dropbox%' THEN 'dropbox'
        WHEN `domain` LIKE '%netflix%' THEN 'netflix'
        WHEN `domain` LIKE '%docusign%' THEN 'docusign'
        ELSE NULL
      END AS `brand`,
      REGEXP_EXTRACT(`domain`, '([^.]+)\.[^.]+$', 1) AS `label`,
      REGEXP_EXTRACT(`domain`, '\.([^.]+)$', 1) AS `tld`
    FROM `ct_domains`
    WHERE `domain` NOT LIKE '%.amazonaws.com'
      AND `domain` NOT LIKE '%.googleapis.com'
      AND `domain` NOT LIKE '%.cloudfront.net'
      AND `domain` NOT LIKE '%.github.io'
      AND `domain` NOT LIKE '%.herokuapp.com'
      AND `domain` NOT LIKE '%.netlify.app'
  ) AS named
  WHERE `brand` IS NOT NULL AND `label` <> `brand`
) AS scored
WHERE `risk_score` >= 2;
