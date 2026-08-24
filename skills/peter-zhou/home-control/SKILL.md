---
name: peter-zhou-home-control
description: Evaluate the optional learning-gated home-network pass from canonical Peter Zhou grading evidence. Use for access-pass status, daily mastery unlock progress, or approved home-control reconciliation.
---

# Peter Zhou Home Control

Use this subskill only when `home_control` is explicitly enabled in the private runtime configuration.

This subskill owns only the transition PNG sent through DLNA. Route Dashboard or
ExplanationPage display to `tv-display/`; never attempt to send HTML through AVTransport.

## Current Interface

1. Resolve the private config with `scripts/runtime_config.py show --json`.
2. Run `scripts/learning_access.py evaluate --config <config> --at <offset-aware-iso-time> --json`.
3. Report only the returned daily mastery delta, remaining points, desired state, and configured service names.
4. Derive the current total from the same script-owned `total_mastery_score` exposed
   by the Dashboard. The daily delta is the current total minus the stored local-day
   starting total; never infer points from conversation text.

For a `网络` or `阻断` route, run the script-owned full MVP check:

```bash
python3 scripts/learning_access.py refresh \
  --config <config> \
  --trigger keyword \
  --adapter ikuai \
  --at <offset-aware-iso-time> \
  --json
```

Normal grading workflows call an internal hook after durable grading with the exact
script-returned awarded points; no public CLI accepts grading points. That hook can
unlock but never restores blocking. The `fake` adapter remains a development seam.
When an allowlisted router rule actually changes state,
the same script sends the configured DLNA notice. Repeated evaluation with no router
transition does not interrupt the television.

Before a keyword reconcile, the administrator or Agent may run the read-only plan:

```bash
python3 scripts/learning_access.py plan \
  --config <config> \
  --at <offset-aware-iso-time> \
  --json
```

The plan is derived from canonical mastery, preflights every configured binding, and
performs no writes. Reconcile writes only after all bindings preflight successfully;
a later write or verification failure rolls back prior changes and reports
`rolled_back` or `partial_failure` evidence.

The following DLNA commands are administrator-only setup diagnostics:

```bash
python3 scripts/dlna_notice.py probe \
  --host <private-tv-ip> \
  --json

python3 scripts/dlna_notice.py notify \
  --host <private-tv-ip> \
  --state unlocked \
  --display-seconds 10 \
  --json
```

`notify` serves a generated PNG only for the display window, queries current
AVTransport state, reads back the active URI after `Play`, stops the notice, and
restores the previous media URI from a `finally` cleanup path even when display fails.
With no previous
media it attempts to clear the temporary URI. Renderers that reject an empty URI are
reported with `temporary_uri_cleared=false`; their stopped Peter Zhou URI is recognized
as stale and is never restored on a later notice. A TV may need to be awake with
DLNA/multi-screen share enabled. Failure is reported in `control.notification` and
never rolls back grading or a verified router transition.

The following iKuai commands are administrator-only diagnostics during setup and
development. Do not expose them as student actions:

```bash
python3 scripts/ikuai_control.py probe \
  --config "$HOME/.peter-zhou/config.json" \
  --json

python3 scripts/ikuai_control.py status \
  --config "$HOME/.peter-zhou/config.json" \
  --json
```

The current environment-variable credential source is a POC seam, not the production
credential boundary. In production, the student-facing Agent must not receive router
credentials, session cookies, or a generic rule-toggle command. A privilege-separated
reconciler must read a fixed administrator-owned policy, recompute the decision from
canonical grading evidence, and toggle only the bound allowlisted rule. It accepts no
caller-supplied desired state.

If a student asks to lock, unlock, enable, disable, postpone, or override network
access, do not accept the requested state. Messages containing the explicit routing
words `网络` or `阻断` may trigger one fixed-policy re-evaluation; scripts still decide
the resulting state from the current local date and mastery delta.

The MVP does not automatically reconcile at midnight, startup, wake, or Dashboard
render time. Dashboard remains read-only. Successful grading persistence may run an
unlock-only check, but it must not restore blocking when the threshold is not met.
Only the explicit `网络`/`阻断` route runs a full MVP reconciliation that may restore
blocking. A later privilege-separated scheduled reset is tracked in issue #27.

The SSH remote maintenance account opens a restricted console and is not a replacement
for Web API authentication. Never reuse or guess credentials across those interfaces.

## Traffic Observation

Before designing an iKuai rule, read
[`references/traffic-observation.md`](references/traffic-observation.md) and perform
one baseline and one controlled reproduction window per service:

1. Record the same comparison-group id, test-device label, action, start time, and
   end time for both windows.
2. Transcribe only fields directly visible in iKuai URL, DNS, application, behavior,
   or connection logs.
3. Compile the private batches with
   `scripts/home_control_observation.py compile`.
4. Stop when the report says `needs_more_observation`. A missing matching baseline is
   always a gap.
5. When it says `ready_for_human_review`, show the observed targets and gaps to the
   user. The report still has `rule_write_allowed=false`; review is not approval to
   write a router rule.

## Safety Rules

- Never create domains, destination IPs, ports, application signatures, or firewall rules from model knowledge.
- Before configuring a service, collect it from iKuai logs and label each target `observed`, `inferred`, or `unknown`.
- Never put `classification`, inferred domains, guessed applications, or analyst
  notes into an observation event. The compiler rejects unsupported fields.
- Production control may toggle only pre-created rule ids listed in the private config.
- Reject a decision that omits configured rules or includes any rule outside that allowlist.
- Reject every student- or Agent-supplied desired state, manual override, direct rule
  id, physical row id, module name, or `up`/`down` action.
- Never make production router credentials available to the student-facing Agent
  process. Environment-variable credentials are allowed only for administrator POC.
- A failed network or TV action must not alter grading evidence or mastery data.
- Do not write router credentials, sessions, home addresses, device ids, or traffic logs into the repository.
