# Athena data handling and ethics

## Scope

The current authorization is for local, zero-cost work only. The shipped demonstration consists solely of inert synthetic telemetry. No public sensor, external activity generation, data release or third-party enrichment is authorized. No attempt will be made to identify, contact or profile individuals.

Real Cowrie records can contain network addresses, precise times, session IDs, client fingerprints, entered usernames and passwords, terminal text and file references. Such records can identify people or expose secrets. Treat all sensor data as untrusted. Never execute captured content, follow URLs, reuse credentials or open downloaded samples. Avoid collecting payload files. Isolate any that exist from normal backups and from the operator workstation.

## Proposed handling policy

These periods are project defaults pending faculty and institutional review. They are not institutional requirements. Until approval, use synthetic or specifically authorized local material only.

| Material | Proposed maximum | Controls |
| --- | --- | --- |
| Raw segments, raw indices and encrypted backups | 30 days from collection | Restrict to designated operators, encrypt the volume, and review weekly |
| Derived session summaries and private evaluation labels | 90 days | Keep outside source control. Restrict by role and separate labels from inference. |
| Candidate exports and private release keys | Until review ends or 30 days, whichever comes first | Keep keys separate from shared material. Delete rejected candidates and retired keys. |
| Approved aggregate tables | Project lifetime, subject to faculty review | Review disclosure risk before sharing |

Retention is manual for the local pilot. The owner must review dates, document disposal, include replicas and backups, and obtain authorization before destructive changes. Pause collection if expiry cannot be enforced. Credentials and keys are stored under the ignored deploy/.private directory. On Windows use a private account and verify inherited ACLs. File permission bits alone are insufficient. Restrict access to raw media and management secrets separately.

## Release gate

Generate a different private random key for each proposed release. The local review utility uses HMAC-SHA256 over canonical IP bytes with a per-input secret and truncates the result to 128 bits. The same private input reuses its key for reproducibility. Rotate to a fresh key before any separate release. Only day, pseudonymous source code and a coarse event category are kept. Keys, exact timestamps, command strings, raw addresses, passwords and identifiers must never accompany a release.

Pseudonymization does not ensure anonymity. Examine rare combinations and linkage risk. Prefer sufficiently aggregated counts and suppress small groups. Obtain a documented decision from the faculty guide on collection permission, institutional review, retention, sharing, licensing and incident contacts before any real capture or external release. Review candidate material independently. No approval has been assumed.

On suspected exposure, stop the sensor and monitor, restrict access, preserve a minimal incident record, inform the responsible project owner and guide, and rotate affected credentials before resuming. Do not publish sensitive records in issue trackers.
