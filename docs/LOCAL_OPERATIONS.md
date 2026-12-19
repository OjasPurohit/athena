# Local operations · Phase 5

On 19 December 2026 the owner chose a local deployment with no spending. This runbook only covers a single trusted workstation. It does not permit public access, port forwarding, shared-network deployment or unattended collection.

## Start here

From the inner repository with Python 3.11 and requirements.txt installed, choose a command. Open http://127.0.0.1:8001 for server modes. Stop the foreground server with Ctrl+C. Only one mode can use the port at a time.

| Command | Purpose |
| --- | --- |
| python -m deploy preview | Build dist/Athena-Local-Demo.html, a standalone interactive synthetic recording. |
| python -m deploy demo | Serve the same synthetic replay plus read-only Athena state. |
| python -m deploy dev | Start an empty authenticated Athena instance. Read and admin credentials are separate. |
| python -m deploy replay PATH | Play a reviewed chronological Cowrie JSONL or gzip recording of at most 2,000 processed events. No real recording is included. |
| python -m deploy live | Monitor the isolated local Elasticsearch profile once it has been provisioned. |
| python -m deploy kill | Immediately stop only the local sensor container using its project and service labels. |
| python -m deploy down | Stop the local Compose project. Volumes remain for recovery. |

The private view accepts the read token from deploy/.private/read-token. The Flutter console can use the same token and loopback URL. The development admin token is in deploy/.private/admin-token. The standalone replay contains no credentials. It uses six inert event sequences following synthetic warm-up. Playback speed controls presentation cadence. Scoring uses the recorded event times. The demo displays actual first admissions and leaves misses unflagged.

Use only approved, real recordings in replay mode. Synthetic demonstrations use demo or preview so their watermark is always present. The HTML replay scrubs through precomputed prefixes. Flutter receives the last retained snapshot. The existing legacy launcher and other Compose project are separate and must not be used for this profile.

## Docker Desktop profile

The Docker client could validate the configuration but could not access the daemon. Runtime acceptance remains open. The profile includes Cowrie, Filebeat and Elasticsearch. It deliberately omits Kibana and public routing. The private monitor runs on the host.

1. Use a local Linux container engine version 28 or later with access limited to the workstation owner. Review any auto-starting legacy containers before using Docker Desktop. Check the active context. No remote daemon or environment override is supported.
2. Review the local cache for one immutable registry digest each for cowrie/cowrie, docker.elastic.co/elasticsearch/elasticsearch and docker.elastic.co/beats/filebeat. Use compatible supported versions and a non-root Cowrie image. The program cannot choose among tags or authenticate provenance. Confirm image origin, vendor support, user, paths and architecture before use.
3. Run `python -m deploy lock` to record local digests once. Review deploy/pins.env. Startup requires this file and uses pull policy never. Do not commit secrets or substitute the syntax-test digests.
4. Run `python -m deploy stack` to validate bindings, start the authenticated store, install mappings and create separate writer and reader keys, then start the shipper and sensor. Run `python -m deploy live` separately for the monitor. Local availability and health must be verified before relying on observations.

The store binds only to 127.0.0.1 port 19200. Store bootstrap credentials are loaded from a private file. HTTP is limited to the local bridge and loopback. It lacks transport encryption and is unsuitable for shared or remote use. The shipper only has create privileges for local raw indices and cluster monitoring. Its root user is restricted by a read-only root filesystem, dropped capabilities and read-only log mounts. Check actual log permissions on the selected images. Never grant it the sensor network or a Docker socket.

The sensor binds to 127.0.0.1 port 12222 on a separate internal bridge. Telnet is disabled. CPU, memory, process counts and container log rotation are bounded. Storage and sensor do not share a network. Internal networks are not a verified host firewall. No OS, router, update or firewall settings were changed. Host firewall enforcement, denied outbound connection logging, rate limiting, DNS restrictions, host gateway isolation, patch verification and a kill-switch drill all remain mandatory before considering any other environment. Do not publish this profile. See [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/), [Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/) and [Cowrie container layout](https://docs.cowrie.org/en/stable/docker/README.html).

The live page estimates distinct sessions and source addresses over the last hour using Elasticsearch cardinality aggregations. Priority lists use a smaller retained window. The monitor checks every 15 seconds and records transitions in deploy/.private/alarms.log. A five-minute gap triggers a silence warning. Disk alarms use the larger of 1 GiB or 10% remaining on the host volume. Check the Docker VM disk separately. A quiet feed needs investigation and does not itself prove data loss.

## Backup and recovery

Use a closed, chronological local JSONL segment exported from the private sensor volume. No commands below execute recorded contents.

- `python -m deploy archive PATH` validates the stream, compresses it and verifies row count and gzip integrity. Keep an encrypted second copy on an approved local volume. The original is untouched.
- `python -m deploy rebuild PATH` reconstructs deterministic prefix summaries under deploy/.private/rebuild. Supply an archive or JSONL. Preserve the private index key for repeatability. Last version per ID represents its latest state.
- `python -m deploy restore PATH` replays a raw archive into a fresh athena-recovered index on the local store. Requires bootstrap access. It never switches aliases or touches live indices. Inspect recovered counts and quarantine any partial index after errors. Only a mocked store has been tested.
- `python -m deploy review PATH` produces minimized, pseudonymous candidate rows under deploy/.private/review. It has no publishing capability. Follow [ETHICS.md](ETHICS.md).

Container log rotation does not rotate Cowrie data files. Check volume growth, archive completion, recovery and retention manually. No destructive retention job runs on this machine. No real collection, remote deployment or real-traffic demo was attempted.
