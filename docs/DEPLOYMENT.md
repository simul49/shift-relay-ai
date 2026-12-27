# Deploy ShiftRelay AI

[Quick start](../README.md) · [Development](BUILD_GUIDE.md) · [Assistant and monitoring](EMERGENCY_ASSISTANT.md)

Use a Docker host you administer, Docker Compose 2.24.4 or newer and Python 3.9+ for the two setup and backup scripts. The Docker build installs the pinned Python and JavaScript dependencies. The server needs outbound HTTPS for initial builds, certificate issuance and any enabled model services. Run the commands from the extracted project root. The default Compose project name is `shiftrelay`.

## Prepare the host

```sh
docker compose version
python3 scripts/configure.py
docker compose config --quiet
```

The private `.secrets` directory contains generated database and MQTT passwords and a placeholder for the DeepSeek key. The setup tool retains existing values on repeat runs. Keep the directory private and backed up separately. It is excluded from Git, Docker builds and the source archive. Docker Compose mounts individual files, and the private parent directory limits local access. Restrict access to the Docker daemon too. Do not regenerate database credentials underneath a running database.

To enable the optional cloud assistant, run `python3 scripts/configure.py --deepseek` in your own terminal. Paste the key at the hidden prompt. The provider may bill you for requests. Read [what leaves the server](EMERGENCY_ASSISTANT.md#using-deepseek) first.

## Start on one computer

```sh
docker compose up -d --build --wait
docker compose ps
curl -fsS http://127.0.0.1:8210/api/ready
```

Open [the local app](http://127.0.0.1:8210/). Only the app port is bound to loopback. For an alternate port, prefix the start command with `APP_PORT=8211`. The browser stores cookies by hostname, so use a separate browser profile when testing independent local installations on different ports.

- The app runs as an unprivileged user with a read-only root filesystem. One Uvicorn process owns the background monitor, MQTT subscription and in-memory request limits.
- PostgreSQL 17 stores the account and workspace records in the `account_data` volume. The app uses the non-administrator `shiftrelay` role. The administrator credential stays inside the database service.
- Mosquitto accepts only authenticated clients. The app has a read-only subscription. The bundled writer is a trusted installation-wide gateway. No database or broker port is public.
- `GET /api/ready` is a process and database check. Sign in and open **Workspace settings → Connections** to check integrations. Broker connection and sensor freshness are measured separately.

Stop the local containers with `docker compose down`. Named volumes remain. **Removing volumes deletes saved data.** Keep the same project name and backup credentials when upgrading. Rebuild with `docker compose up -d --build --wait` after reviewing release notes and taking a backup.

## Publish over HTTPS

1. Point a hostname you control at the intended server using DNS. Ensure any IPv6 record is also reachable. Permit inbound TCP 80 and 443 for Caddy. UDP 443 is optional for HTTP/3. Keep database, app and broker ports private.
2. Copy the source archive to that server, extract it and run setup there. Use your real hostname in place of `relay.example.org`. The following example stores the domain and creates missing server secrets.
3. Before offering registration, decide who may join, what records can be stored, who manages costs and support, and what data may go to DeepSeek. Use a private trial with synthetic records first.

```sh
python3 scripts/configure.py --domain relay.example.org
docker compose --env-file .secrets/site.env -f compose.yaml -f deploy/public.yaml config --quiet
docker compose --env-file .secrets/site.env -f compose.yaml -f deploy/public.yaml up -d --build --wait
docker compose --env-file .secrets/site.env -f compose.yaml -f deploy/public.yaml ps
curl -fsS https://relay.example.org/api/ready
```

Caddy provisions and renews certificates and redirects HTTP to HTTPS. The public override removes the direct app port, sets the allowed HTTPS origin, overwrites the client IP header and requests Secure, HttpOnly, SameSite Strict, host-only cookies. The API docs are disabled on the public origin. Only Caddy should have published ports. Use this exact hostname. A working DNS record and certificate are necessary for other people to sign in.

Use the same Compose files and environment options for future starts, updates, log inspection and stops. For example, use `docker compose --env-file .secrets/site.env -f compose.yaml -f deploy/public.yaml logs --tail=80 app gateway` to investigate startup. Do not post private logs, dumps or environment values publicly. If an extra load balancer terminates TLS, review its trusted client address and host configuration before use.

## Change the DeepSeek key

On macOS you can double-click **Connect DeepSeek.command** in the application folder. It opens the same private terminal prompt as the following command. The key is shared by all accounts on this installation.

```sh
python3 scripts/configure.py --deepseek
```

Run one matching command below. Compose mounts the key file at container creation, so recreate the app after replacing it. The native process reloads the file when needed. Environment keys, if supplied to the native app, take precedence over the file.

```sh
# Local Docker
docker compose up -d --no-deps --force-recreate --wait app

# Public HTTPS
docker compose --env-file .secrets/site.env -f compose.yaml -f deploy/public.yaml up -d --no-deps --force-recreate --wait app
```

With the voice option, include `-f deploy/voice.yaml` before `up`. Refresh the page and sign in. Select **Workspace settings → Connections → Test connection**. The server requests the provider’s model list over HTTPS and checks for the configured model, without sending any chat or workspace data. This check is limited to three attempts per account and twelve per server each minute. A successful check confirms key and model access. It cannot predict billing or credit availability.

Open **Assistant**, select **DeepSeek** and ask “What is 12 times 7?” followed by “Explain your answer in Bangla”. These requests may incur charges. In a practice workspace, try **This shift → What needs review?** and compare the generated explanation with the original evidence. A DeepSeek label identifies generated content. The banner explains key errors, insufficient credit, provider outages or daily limits. [Review the data-sharing controls](EMERGENCY_ASSISTANT.md#using-deepseek) before opening registration.

Run `python3 scripts/configure.py --disable-deepseek` and recreate the Docker app to disable the key file. Revoke any exposed key at the provider as well. Never put an API key in a `VITE_` variable.

### Server controls

Set these in the shell for Compose or use an environment file. For a public installation that also uses a private `.env` file, add `--env-file .env` before `--env-file .secrets/site.env`. Pass the same options on every update. Store secrets in their dedicated files.

| Variable | Default | Purpose |
| --- | --- | --- |
| `RELAY_REGISTRATION_OPEN` | `true` | Set to `false` after onboarding for a closed installation. Existing users can still log in and join by invitation. |
| `RELAY_SESSION_HOURS` | `24` | Absolute session lifetime. Sign out on shared devices. |
| `RELAY_STALE_MINUTES` | `60` | Expiry for a status observation. Calibrate to the site. |
| `RELAY_DEEPSEEK_MODEL` | `deepseek-flash` | Alternate supported model is `deepseek-v4-pro`. |
| `RELAY_DEEPSEEK_USER_DAILY` | `25` | Maximum outbound attempts for one account across its workspaces per UTC day. |
| `RELAY_DEEPSEEK_TOTAL_DAILY` | `200` | Maximum chat attempts for the entire installation per UTC day. Zero disables chat requests. Model access checks have a separate rate limit. |
| `RELAY_SITE_CONTACT` | blank | Copied into every new workspace. Prefer the owner’s per-workspace contact setting. |

These request limits do not guarantee a spending cap. Configure a budget at the provider and monitor usage. Sign-up and authentication limits are per process. Open registration has no identity verification or MFA. For internet-facing operation, review access requirements and add deployment-level traffic limits, operational monitoring and an account support process. Use a dedicated browser session per person. Up to ten active sessions and ten owned workspaces are allowed per account.

## Optional server-side voice

Use this instead of the standard start command if operators need transcription. The provisioning service downloads pinned Whisper files once to a separate volume. Allow extra disk space and memory for CPU inference. The app reads the volume in offline mode. The setup job should finish successfully and exit.

```sh
# Local Docker, including voice
docker compose -f compose.yaml -f deploy/voice.yaml up -d --build --wait

# Public HTTPS, including voice
docker compose --env-file .secrets/site.env -f compose.yaml -f deploy/public.yaml -f deploy/voice.yaml up -d --build --wait
```

For microphone access, use a browser on HTTPS or loopback and grant microphone permission when recording. Speech goes to your ShiftRelay server. Review transcripts before saving or sending. When selected, DeepSeek can receive the submitted transcript, recent exchanges and optional shift summary. Audio stays on the ShiftRelay server.

## Connect a gateway

A workspace owner can copy the 24-character topic ID under **Workspace settings → Connections** in a **live** workspace. Use an isolated, disposable live workspace for integration tests. Messages received there are real database writes. Practice workspaces ignore MQTT. No equipment connection is created just by starting Docker.

| Topic | Required JSON fields |
| --- | --- |
| `shiftrelay/<topic-id>/lines/3/status` | `line`, `event_id`, `observed_at`, `state` |
| `shiftrelay/<topic-id>/lines/3/hazard` | `line`, `event_id`, `observed_at`, `category`, `text` |

Use line 1 through 4, a fresh unique event ID and an actual observation timestamp in ISO 8601 with a timezone. The status is `running`, `idle` or `stopped`. Hazard categories are `fire`, `medical`, `leak`, `equipment` and `other`. Send non-retained QoS 1 messages. Acknowledge urgent conditions through approved safety systems independently of MQTT.

The default broker is private. A trusted gateway container on the private Compose network can publish to `mqtt:1883` using the `gateway` identity and the mounted `mqtt_writer_password` secret. This role is trusted to publish for **all** workspaces. Do not distribute it to account holders. For untrusted sites, provision separate identities and topic-specific ACLs with TLS on a private broker. The topic ID routes messages and does not replace authentication.

For a host-side gateway on the same machine, add the loopback-only override. The native launcher `./start.sh --mqtt` also uses port 18883, so choose another port if it is running.

```sh
APP_PORT=8211 MQTT_PORT=18884 docker compose -f compose.yaml -f deploy/native.yaml up -d --build --wait
```

From the extracted project directory, after installing the Python dependencies with `uv sync --frozen --python 3.12 --inexact`, set `TOPIC_ID` to the disposable workspace’s copied ID and publish one test event.

```sh
.venv/bin/python scripts/publish.py --port 18884 --topic-id "$TOPIC_ID" 3 stopped
```

Look for **MQTT sensor** in Activity. If the link is connected but nothing appears, check the topic, matching line, live workspace, observation clock, active shift and gateway ACL. ShiftRelay discards events outside the current shift, mismatched lines and conflicting event IDs. Aggregate frequent signals at the gateway. The included broker has no durable message history. Keep the authoritative telemetry source and monitor connectivity separately.

## Back up and restore

The following commands target the default Docker installation, including HTTPS or voice, by its Compose project name. Add `--project myproject` before `backup` or `restore` if you selected a different project name. Retain a private copy of `.secrets` and your deployment settings separately. The database dump contains sensitive account hashes, workspace records and MQTT topic IDs. Encrypt copies stored elsewhere and follow your retention policy.

```sh
python3 scripts/database.py backup
```

The script prints the path under `backup/`. It uses `pg_dump` in the running database container and checks the archive table list. Sessions and pending invitations are excluded. A valid dump should also be tested by restoring into a **fresh, isolated project**. Replace the example path with the printed filename.

```sh
docker compose -p relayrestore -f compose.yaml up -d --wait db
python3 scripts/database.py --project relayrestore restore backup/your-backup.dump
APP_PORT=8212 docker compose -p relayrestore -f compose.yaml up -d --build --wait
```

Use a separate browser profile at [the restored instance](http://127.0.0.1:8212/). Verify account sign-in, team membership and a signed report. The restore tool refuses a populated database and runs in a single transaction. Only restore trusted archives. When verification is complete, stop the isolated project with `docker compose -p relayrestore -f compose.yaml down`. Its volumes remain private copies of the records and need the same retention controls as the original. For disaster recovery, reconcile any events after the backup, change credentials where appropriate, issue new invitations and reconnect the gateway only after validation.

The native launcher stores account records separately in `shiftrelay-accounts.sqlite3`. Stop the native server before copying that file and its companion files or use a SQLite backup tool. The earlier shared workstation file `shiftrelay.sqlite3` and the earlier Compose volume stay separate. They have no trustworthy per-account ownership, so this release does not import them automatically. Keep any historical data private and map ownership before considering a manual migration.

## Operating limits

Use one app process per installation. The background worker and MQTT receiver run inside it. A separate process would need shared coordination for subscriptions, throttling and daily quotas. Live updates poll at five-second intervals while a dashboard is visible. The worker checks active shifts even with the browser closed. Current shift snapshots include all events from that shift, so use low-rate observations and regular handovers. Set capacity limits based on measurements at your site. This release has no automatic database migration or retention scheduler.

A sign-off records the authenticated operator’s confirmation. It does not supply a legally qualified digital signature. Workspace operators have full read and operational access to their workspace. The owner controls membership and settings. The host administrator controls storage and can access records. Use approved safety procedures, independent alarms and human response plans.
