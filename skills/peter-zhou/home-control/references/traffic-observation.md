# iKuai Traffic Observation Contract

Use this contract only for private runtime data. Do not save real household traffic
logs, addresses, device labels, or router exports in Git.

## Capture Procedure

For each configured service:

1. Choose one household test device and stop unrelated traffic when practical.
2. Record a short baseline window without using the target service. Give it the same
   `comparison_group` as the reproduction window.
3. Record a controlled reproduction window while playing a Bilibili video or entering
   a Delta Force online session.
4. Read iKuai URL, DNS, application, behavior, and connection logs for that source and
   time window.
5. Transcribe only fields visible in those rows. Do not add a domain from memory or
   attach an IP to a domain unless the same router evidence establishes it.

## Batch Shape

```json
{
  "schema_version": "home_control_observation_batch.v1",
  "batch_id": "bilibili-playback-20260724",
  "service_key": "bilibili",
  "window": {
    "started_at": "2026-07-24T20:00:00+08:00",
    "ended_at": "2026-07-24T20:10:00+08:00"
  },
  "capture_context": {
    "mode": "controlled_reproduction",
    "comparison_group": "bilibili-test-20260724",
    "source_label": "private-test-device-label",
    "action": "played one Bilibili video from start to finish"
  },
  "events": [
    {
      "event_id": "url-1",
      "timestamp": "2026-07-24T20:02:00+08:00",
      "log_kind": "url_log",
      "domain": "domain-shown-by-router.example"
    },
    {
      "event_id": "conn-1",
      "timestamp": "2026-07-24T20:02:01+08:00",
      "log_kind": "connection_log",
      "destination_ip": "203.0.113.20",
      "destination_port": 443,
      "protocol": "tcp"
    }
  ]
}
```

Allowed event fields are:

- `event_id`
- `timestamp`
- `log_kind`
- `domain`
- `application`
- `destination_ip`
- `destination_port`
- `protocol`

`log_kind` must be one of `url_log`, `dns_log`, `application_log`,
`behavior_log`, or `connection_log`. Endpoint fields must be supplied together.
`capture_context.mode` is `baseline` or `controlled_reproduction`; each reproduction
window requires a matching baseline with the same service and `comparison_group`.

## Compile

```bash
python3 skills/peter-zhou/scripts/home_control_observation.py compile \
  --config "$HOME/.peter-zhou/config.json" \
  --input <private-bilibili-batch.json> \
  --input <private-delta-force-batch.json> \
  --at <offset-aware-iso-time> \
  --output <private-observation-report.json> \
  --json
```

The compiler:

- validates configured service keys and reproduction windows;
- requires a matching baseline and excludes reproduction targets also seen in that
  baseline from the candidate list;
- rejects events outside their window and unsupported Agent-authored fields;
- marks directly logged domains, applications, and endpoints as `observed`;
- marks missing identity or connection evidence as `unknown`;
- never creates an `inferred` target;
- always returns `rule_write_allowed=false`.

An `inferred` candidate belongs in a later human review artifact, not in this
observation batch and never directly in a router-write request.
