-- PhishRadar step 2 (looser version, for more volume): same rules as 01_lookalike_candidates.sql,
-- but a name becomes a candidate at risk score 1 or more instead of 2 or more.
-- Input : ct_domains
-- Output: lookalike_candidates_v2
-- The strict table (lookalike_candidates) is kept, so both versions can be compared.

CREATE TABLE `lookalike_candidates_v2` DISTRIBUTED INTO 1 BUCKETS WITH ('changelog.mode' = 'append') AS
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
WHERE `risk_score` >= 1;
