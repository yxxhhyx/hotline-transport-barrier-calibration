# Input data (not included)

The hotline narratives, model outputs and human-reference labels are held under
institutional data-use restrictions and are not in this repository. Requests may be
directed to the corresponding author, subject to institutional approval. Place the
files here (or anywhere, and point `config.json` to them). All files are UTF-8 CSV
with one row per report; extra columns are ignored. `production_labels` and
`exposure_ledger` must cover every cohort report, and every analysis period needs
cohort reports and reports from both reference cohorts.

| File (config key) | Required columns | Content |
|---|---|---|
| `production_labels` | `ticket_id`, `event_date`, `continuity_disruption`, `blockage_locus` | Model labels for every cohort report. `event_date` must already be filled (in the study, missing event dates were backfilled from the report creation date or the date in the ticket ID before this step); a blank date is an error |
| `reference_labels` | `ticket_id`, `continuity_disruption`, `blockage_locus` (optional `reference_status`) | Adjudicated human-reference labels |
| `reference_key` | `ticket_id`, `cohort` | Reference cohort: `legacy378` or `new222` |
| `new_sampling_frame` | `ticket_id` | Frame from which the second reference cohort was drawn |
| `old_sampling_frame` (optional) | `ticket_id` | Frame of the first reference cohort; only adds a descriptive column |
| `exposure_ledger` | `ticket_id`, `current_frame_status` | Reference sampling-domain status of every cohort report |
| `recall_audit` | `audit_stratum`, `audit_population_n`, `final_scope` | Recall-audit sample of first-pass exclusions; a partly sampled stratum needs at least 2 audited records |

Label values follow `prompt/schema_v3_6.json`:

- `continuity_disruption`: `yes`, `no_explicit_disruption` or `unknown`.
- `blockage_locus`: `vehicle_dispatch`, `crew_or_in_transit`, `sending_facility`,
  `receiving_facility`, `community_or_policy`, `unclear` or `not_applicable`.

`tests/make_synthetic_data.py` writes synthetic files in exactly these formats.
