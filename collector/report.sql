.headers on
.mode column
-- List only expected nodes. Remove the second row if testing with only one scanner.
WITH expected(node) AS (VALUES ('scap-target01'), ('scap-target02'))
SELECT e.node, MAX(s.finished) AS last_scan_utc, MAX(s.received) AS last_received_utc,
  CASE WHEN MAX(julianday(s.finished)) IS NULL THEN 'MISSING'
       WHEN MAX(julianday(s.finished)) > julianday('now','+5 minutes') THEN 'CLOCK?'
       WHEN MAX(julianday(s.finished)) < julianday('now','-26 hours') THEN 'LATE'
       ELSE 'RECENT' END AS freshness
FROM expected e LEFT JOIN scans s ON s.node=e.node GROUP BY e.node;

SELECT s.node, s.finished, s.rc, substr(s.policy_sha256,1,12) AS policy,
       r.result, count(*) AS rules
FROM scans s JOIN rules r ON s.run=r.run
WHERE s.run IN (SELECT run FROM scans ORDER BY received DESC LIMIT 10)
GROUP BY s.run,r.result ORDER BY s.received DESC,s.node,r.result;

SELECT s.node, s.finished, r.rule, r.result
FROM scans s JOIN rules r ON s.run=r.run
WHERE r.result IN ('fail','unknown','error','notchecked')
AND s.run=(SELECT a.run FROM scans a WHERE a.node=s.node ORDER BY a.finished DESC LIMIT 1)
ORDER BY s.node, r.result, r.rule LIMIT 30;
