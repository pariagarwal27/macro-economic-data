import collections
import datetime
import json
import re
from pathlib import Path

root = Path('data/reports/dashboard-audit')
deployment = root / 'source-repair-deployment.json'
since = json.loads(deployment.read_text())['deployedAt'] if deployment.exists() else None
attempts, early = [], []
failures, recent = collections.Counter(), collections.Counter()
comparable = 0
for line in Path('data/fetch-logs.md').read_text(encoding='utf-8').splitlines():
    match = re.search(r'(\{.*\})', line)
    if not match:
        continue
    try:
        event = json.loads(match[1])
    except ValueError:
        continue
    received = re.search(r'\*\*([^*]+)\*\*', line)
    if event.get('event') == 'attempt_started':
        attempts.append(event)
        try:
            actual = datetime.datetime.fromisoformat(event['at'].replace('Z', '+00:00'))
            scheduled = datetime.datetime.fromisoformat(event['scheduledAt'].replace('Z', '+00:00'))
            if actual.tzinfo and scheduled.tzinfo:
                comparable += 1
                if actual < scheduled:
                    early.append(event)
        except (ValueError, KeyError):
            pass
    if 'failed' in event.get('event', ''):
        metric = event.get('metricId', 'unknown')
        failures[metric] += 1
        if since and received and received[1] >= since:
            recent[metric] += 1
report = {'loggedAttempts': len(attempts), 'metricsWithLoggedAttempts': len({e.get('metricId') for e in attempts}),
          'comparableExactTimes': comparable, 'earlyFetches': early, 'failureCounts': dict(failures),
          'sourceRepairDeployedAt': since, 'failureCountsSinceRepair': dict(recent)}
(root / 'fetch-timing.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps({k: v for k, v in report.items() if k != 'earlyFetches'}))
