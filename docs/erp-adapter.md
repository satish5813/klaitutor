# ERP adapter (contract erp-v1)

Read-only. The application never writes to the ERP, never deletes local people or enrolments, and never sends marks.

## Sources
- `ERP_PROVIDER=` (empty): no ERP. Staff enter students, faculty, classes and enrolments on `/admin/directory`
  (Excel/CSV sheets or forms, source `spreadsheet`, same preview and apply). An exported feed can still be uploaded on
  `/integrations/erp/preview`.
- `ERP_PROVIDER=fixture`: a labelled demo feed (`app/content/demo_erp.py`). Everything it creates is marked as demo data.
- `ERP_PROVIDER=http`: `GET {ERP_BASE_URL}/feed` with `Authorization: Bearer {ERP_TOKEN}`, 15 s timeout. Status says
  "checked when you preview"; it is never shown as connected before a successful read.

## Feed (JSON; unknown fields ignored)
```json
{"people": [{"id": "S-001", "name": "…", "email": "…", "kind": "learner|faculty"}],
 "enrolments": [{"person": "S-001", "offering": "<offering external id>"}],
 "teaching": [{"person": "F-001", "offering": "<offering external id>"}]}
```
Offerings are matched by their external id and are not created by the sync.

## Preview
`POST /api/v1/integrations/erp/preview` (admin, coordinator; audited) returns, per record, `create`, `link` (an
existing account with the same email), `update` (name or email changed in the ERP), `unchanged`, plus:
- conflicts: repeated ERP id, invalid email, email shared by two ERP ids, email registered at another institution,
  account already linked to another ERP id, unknown offering, person not synced, teaching by a non-faculty record;
- records enrolled here but missing from the feed (reported, never removed).

## Sync
`POST /api/v1/integrations/erp/sync` (admin; audited) takes the `feed_hash` from the preview. A different feed is
refused (`feed_changed`). The feed hash is the idempotency key: a retry of the same feed replays the first result.
Syncs run one at a time per institution (advisory lock), and the `external_ref` unique keys turn any later sync into
updates rather than duplicates. Conflicting records are skipped. New accounts have no password; they sign in through
the institution's normal route once enabled.

## Feed additions (in-app data)
`units`: `[{kind: department|programme, code, name, department}]` creates or renames list entries; people's
`programme`/`department` must match a list entry (code or name) or the person is a conflict.
`offerings`: `[{id, course, term, section, title}]` creates classes for existing courses (term created if new);
people may carry `programme`, `year`, `section`, `department`. The idempotency key is the feed plus the last applied
sync, so a retried apply replays and a later identical upload applies again.
