-- PhishRadar step 4: the analyst loop. A person confirms or dismisses each alert on the dashboard.
-- Each click is written to this topic by dashboard/server.py. Lightning Tables then expose it,
-- so the dashboard and the precision numbers read the same data.
CREATE TABLE `analyst_decisions` (
  `domain` STRING,
  `decision` STRING,
  `analyst` STRING,
  `decided_at` STRING
) DISTRIBUTED INTO 1 BUCKETS WITH ('changelog.mode' = 'append');
