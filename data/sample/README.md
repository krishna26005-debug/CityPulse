# Sample data (SYNTHETIC TEST EVENTS — NOT REAL TRIPS)

`sandbox_events.csv` contains hand-written test events for the `sandbox` source. They are
not real taxi trips. Each row exercises one ingestion rule:

| Row (1-based, excl. header) | Purpose | Expected outcome |
|---|---|---|
| 1 | valid trip | accepted |
| 2 | valid airport trip (JFK → Midtown) | accepted |
| 3 | timestamps with `Z` (UTC) offset | accepted, converted to NYC local time (08:15–08:35) |
| 4 | exact repeat of row 1 | duplicate |
| 5 | pickup zone 999 | rejected: not an NYC TLC zone id |
| 6 | drop-off before pickup | rejected |
| 7 | missing event_id | rejected |
| 8 | unparseable pickup time | rejected |
| 9 | non-numeric distance | rejected |
| 10 | `record_version = 2` of row 2 with a changed total | correction (v1 kept as history) |
| 11 | same id + version as row 3 but different fare | conflict, quarantined (row 3 kept) |
| 12 | trip crossing midnight (23:50 → 00:10) | accepted, counted on its pickup date |

Ingesting the file a second time produces only duplicates (and the same conflict), which
demonstrates idempotency.

`sandbox_late_event.csv` holds one event (`SANDBOX-TEST-0100`) whose pickup time (06:40) is
earlier than events already stored from the first file. Ingested afterwards, it is accepted
and marked `arrived_late`; aggregates use pickup time, so it is counted in the 06:00 hour.
"Late" is judged against events already stored before the batch, not rows in the same file.
