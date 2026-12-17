# `sentry-investigation/1`

What an investigation of one Sentry error found. `sentry-investigation` writes one for a
finding the triage marked `investigate` (`mason run sentry-investigation --finding
sentry-errors/<key>#<id>`), or for a brief that names an error. `mason render-investigation`
renders it as a page and writes the manifest that keeps it under the error's fingerprint, with
`.` for `/` (`missing-guard.shop.cancel-unknown-order-500`): one document per error, which a
later investigation replaces, keeping the earlier one as a previous version. `sentry-errors`
reads it before its next triage.

```json
{
  "schema": "sentry-investigation/1",
  "project": "example-org/example-app",
  "produced_by": {
    "skill": "sentry-investigation",
    "automation_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  },
  "run": "20261203-101500-sentry-investigation",
  "fingerprint": "missing-guard/shop/cancel-unknown-order-500",
  "finding": "sentry-errors/production-2026-12-01#sentry-2026-12-cancel-unknown-order",
  "answer": "Cancelling an order that the nightly cleanup already deleted raises DoesNotExist, because the cancel view looks the order up with Order.objects.get. A 404 for a missing order fixes it.",
  "cause": {
    "status": "found",
    "summary": "cancel_order looks the order up with Order.objects.get, and the nightly cleanup deletes unpaid orders after 24 hours, so a customer cancelling an old unpaid order from an open tab gets a 500."
  },
  "evidence": [
    {
      "ref": "apps/shop/views.py:88",
      "note": "Order.objects.get(number=number) with no DoesNotExist handler",
      "status": "verified"
    },
    {
      "ref": "apps/shop/tasks.py:31",
      "note": "cleanup_unpaid deletes unpaid orders older than 24 hours",
      "status": "verified"
    },
    {
      "ref": "EXAMPLE-1A2",
      "note": "every event is between 02:00 and 09:00 UTC, after the cleanup runs at 01:30",
      "status": "inferred"
    }
  ],
  "ruled_out": [
    {
      "cause": "A malformed order number in the URL",
      "why": "the URL pattern only matches eight digits, and every event's number has eight"
    }
  ],
  "explains": [],
  "verdict": "code_fix",
  "fix": {
    "summary": "Use get_object_or_404 in cancel_order, with a test that cancels a deleted order.",
    "files": ["apps/shop/views.py", "apps/shop/tests/test_views.py"]
  },
  "data_needed": [],
  "next_steps": [
    "Approve the next triage's code_fix finding for this fingerprint, so sentry-fixes makes the change."
  ]
}
```

| Field | Meaning |
|---|---|
| `run` | The run that investigated. |
| `fingerprint` | The error's fingerprint, `<class>/<area>/<slug>`, as the triage wrote it: what the result is kept under, and how the next triage finds it. |
| `finding` | The finding investigated, `<workflow>/<key>#<id>`, or `null` for a brief that named no finding. |
| `answer` | The answer first, in two or three sentences: what the cause is, and what to do. |
| `cause` | `status`: `found` (the evidence shows it), `likely` (the evidence points to it, but something is inferred), or `unknown`; and the cause in a few sentences. |
| `evidence[]` | What the cause rests on: `ref` (a file and line, a commit, a Sentry short id, an issue), what it shows, and whether that is `verified` or `inferred`. At least one. |
| `ruled_out[]` | Each other cause considered, and why it isn't this. |
| `explains[]` | The fingerprints of other findings this cause also explains. |
| `verdict` | What it recommends the next triage make of the error, as a finding's `kind`: `code_fix`, `investigate`, `data_fix`, `archive` or `external`. `code_fix` needs `cause.status` `found` and a `fix`. |
| `fix` | When the cause is in this project and a fix is clear: the fix, and the files it changes. Otherwise `null`. |
| `data_needed[]` | Where the project's code and history can't settle it: the `source` that would (logs, metrics, the database, support reports), and what to `look_for` in it. |
| `next_steps[]` | What a person should do next, in order. At least one. |

No secrets, and no personal data from production: the page may be published.
