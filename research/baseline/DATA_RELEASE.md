# Data release plan

**Current release scope** is synthetic code, a fixture digest, aggregate tables, a figure and documentation. This project has no approved release of field data or human labels. No host has been provisioned for this experiment.

## Before any future collection

1. Record the proposed sensor location, dates, collection purpose, access list, review owner, risk controls and disposal responsibilities. Obtain documented decisions from the faculty guide and the relevant institutional reviewers. Follow [ETHICS.md](../../docs/ETHICS.md). Do not collect before approval.
2. Record UTC clock drift, gaps, sensor and software versions, schema changes and outages. Retain disjoint source provenance for public, local, reviewed and generated examples. Check each dataset's actual licence, attribution, redistribution conditions and consent basis.
3. Keep original captures encrypted with restricted access. Keep private label records separate and permit only unique, independently reviewed matches. Exclude uncertain cases from labelled denominators and report coverage.

## Candidate schemas for independent review

| Artifact | Candidate fields | Suppression rules |
| --- | --- | --- |
| Sessions | Fresh random session ID, coarse time bucket, binned duration and counts | Exclude exact times, IPs, ports, usernames, credentials, free text, file contents and stable device IDs. |
| Fingerprints | Release-specific random group ID and coarse group-size bucket | Exclude raw signatures, credential or command hashes, unique client fingerprints and persistent cross-release tokens. |
| Labels | Random session ID, reviewed category, broad provenance and uncertainty | Omit reviewer identity, source tuple, precise run times and documentation revealing a person. Unknown examples stay unknown. |

The local review tool creates only a restricted pseudonymous intermediate. A separate per-release secret may support internal grouping. Never include secrets, mapping tables or persistent source hashes in a public package. Suppress rare combinations and evaluate linkage across all candidate files together. If anonymity remains doubtful, release only aggregates or withhold the data.

## Approval and maintenance

An independent reviewer must check for free text, small groups, accidental identifiers and incompatible rights. Update the datasheet with actual sample counts, inclusion criteria, rejected records, label agreement, limitations, licence, contact, retention and withdrawal mechanism. Freeze an approved version with file hashes and publish only after written approval. A new release requires a new assessment. Review expiry weekly under the local retention policy.
