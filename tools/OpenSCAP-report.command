#!/bin/bash
# The query is sent on the SSH command line, leaving stdin free for sudo.
set -eu
[[ -f "$(dirname "$0")/../collector/ssh_config" ]] || { echo "Run tools/configure.py first and use local/tools"; exit 1; }
ssh -F "$(dirname "$0")/../collector/ssh_config" -t -o StrictHostKeyChecking=yes -o ConnectTimeout=10 scap-db "$(cat <<'REMOTE'
set -eu
test "$(hostname -s)" = scap-db
sudo -u scaplab sqlite3 -readonly -header -column /var/lib/scaplab/scap-db/audit.db <<'SQL'
.print Latest received scan by host (JST)
WITH expected(node) AS (VALUES ('scap-target01'),('scap-target02')),
latest AS (SELECT *, row_number() OVER (PARTITION BY node ORDER BY finished DESC,received DESC) rn FROM scans)
SELECT e.node, datetime(s.finished,'+9 hours') AS finished_jst, datetime(s.received,'+9 hours') AS received_jst,
  CASE WHEN s.run IS NULL THEN 'MISSING' WHEN julianday(s.finished) < julianday('now','-26 hours') THEN 'LATE' ELSE 'RECENT' END AS arrival,
  count(r.rule) AS total, sum(r.result='pass') AS passed, sum(r.result='fail') AS failed,
  sum(r.result='error') AS errors, sum(r.result='unknown') AS unknowns, sum(r.result='notapplicable') AS na
FROM expected e LEFT JOIN latest s ON s.node=e.node AND s.rn=1 LEFT JOIN rules r ON s.run=r.run
GROUP BY e.node ORDER BY e.node;
.print
.print Detailed result counts
SELECT s.node,r.result,count(*) AS rules FROM scans s JOIN rules r ON s.run=r.run
WHERE s.run=(SELECT b.run FROM scans b WHERE b.node=s.node ORDER BY b.finished DESC,b.received DESC LIMIT 1)
GROUP BY s.node, r.result ORDER BY s.node,r.result;
.print
.print Rules needing review (latest per host)
SELECT s.node,r.result,r.rule FROM scans s JOIN rules r ON s.run=r.run
WHERE s.run=(SELECT b.run FROM scans b WHERE b.node=s.node ORDER BY b.finished DESC,b.received DESC LIMIT 1)
AND r.result IN ('fail','unknown','error','notchecked')
ORDER BY s.node,r.result,r.rule;
SQL
REMOTE
)"
