# Build ShiftRelay AI step by step

The first question to answer is simple. **What should the incoming operator check when a note and a later sensor reading disagree?** Build that single example first. It connects the database model, language processing, review policy, interface and evaluation.

## 1. Start with a concrete acceptance test

An operator selects the cartoning line and says “লাইন ৩ আবার চলছে।” The meaning is “Line 3 is running again.” Nine minutes later, the sensor reports a stop.

A usable handover must show both observations, their order and their sources. It must ask a person to record the follow-up. A new reading must be able to change the current decision without modifying the signed report.

Run `./start.sh --fresh` in the project root. Open [the overview](http://127.0.0.1:8210/), register a temporary account and leave **Start with practice data** checked. Save the recovery code and open **Line 03**. The authenticated board response has `note.state` set to `running`, `signal.state` set to `stopped` and `code` set to `mismatch` on this line. The account and records disappear when this process stops.

## 2. Understand the data flow

```mermaid
flowchart LR
    S[Session and workspace membership] --> A[Typed note] --> B[Operator confirms text and line]
    C[Voice file or microphone] --> D[Server-side Whisper]
    D --> B
    B --> E[Interpret reported state]
    E --> F[(Event log)]
    G[Manual, practice or MQTT] --> H[Validate time, topic and event ID]
    H --> F
    F --> I[Latest operator evidence]
    F --> J[Latest observation]
    I --> K[Reconcile each line]
    J --> K
    K --> L[Human review]
    L --> M[Signed handover]
    M --> N[Next shift]
    F --> O[Background monitor]
    O --> P[Read-only assistant]
    P --> T[Optional DeepSeek shift summary]
    S --> U[General DeepSeek chat with recent exchanges]
    F --> Q[Incident records]
    Q --> R[Human acknowledgment]
    R --> M
    Q --> O
```

The database is the source of evidence. Python decides which observations need review. Vue renders the decision, and the operator decides what to tell the next shift. A model cannot change the sensor state, clear a warning or sign a report.

## 3. Run the backend and frontend while editing

Use Python 3.12, [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 22+ and npm. The repo includes `uv.lock` and `web/package-lock.json`. Start from the ShiftRelay directory in both terminals. Stop any existing ShiftRelay process on port 8210 before starting the first terminal.

**Terminal 1** runs the API with automatic reload.

```sh
uv sync --frozen --python 3.12 --inexact
.venv/bin/python -m uvicorn shiftrelay.main:app --host 127.0.0.1 --port 8210 --reload
```

**Terminal 2** runs the Vue development server.

```sh
cd web
npm ci --no-audit --no-fund
npm run dev
```

Open [the Vue dev server](http://127.0.0.1:5173/). Vite forwards `/api` to port 8210. In a normal run, `npm run build` produces `web/dist` and FastAPI serves that directory directly. The launcher handles these steps for you.

### Account and workspace flow

[App.vue](../web/src/App.vue) reads `GET /api/auth/session` before rendering workspace content. [accounts.py](../shiftrelay/accounts.py) provides registration, login, password change, recovery, invitations and workspace switching. Usernames are case-insensitive. Passwords use Argon2id. Only digests of random session, recovery and invitation tokens are stored. The recovery code appears once at registration or password rotation.

Each signup creates a workspace, owner membership and active shift in one transaction. The browser sends its current account and workspace selection with every protected request. The server resolves the session and membership, and a stale selection triggers a refresh. The UI uses BroadcastChannel to refresh other tabs. Removing an operator deletes sessions active in that workspace. A changed password signs out the other sessions. Owners manage the contact, team and invitations. Operators can read the full workspace, add records, acknowledge incidents and sign handovers. All human writes use the account username on the server.

Read the [account tests](../tests/test_accounts.py) and [browser account scenarios](../web/e2e/account.spec.js) for examples. For a public build, see [deployment and backup](DEPLOYMENT.md).

## 4. Store shifts and events before adding AI

Read [database.py](../shiftrelay/database.py), [schemas.py](../shiftrelay/schemas.py) and [service.py](../shiftrelay/service.py).

| Record | Responsibility | Key fields |
| --- | --- | --- |
| User and login | Identify a person and their current signed-in session | `username`, `password_hash`, `recovery_hash`, `digest`, `expires_at` |
| Workspace and membership | Scope all work and identify the owner | `workspace_id`, `user_id`, `owner_id`, `demo`, `topic` |
| Invitation | Allow one person to join for up to 24 hours | `digest`, `workspace_id`, `expires_at` |
| Model usage | Enforce daily DeepSeek limits | `day`, `user_id`, `requests` |
| Shift | Own a period of work and its signed snapshot | `id`, `workspace_id`, `started_at`, `ended_at`, `active`, `report` |
| Note event | Preserve an operator’s original words and the selected or detected state | `line`, `text`, `operator`, `language`, `method`, `state` |
| Signal event | Record manual, simulated or MQTT observations | `line`, `at`, `source`, `state`, unique `event_key` |
| Review event | Record a person's follow-up for a specific set of evidence | `reference`, `operator`, `text` |
| Incident event | Preserve a manual report, MQTT hazard or a phrase match in saved text | `line`, `source`, `method` for category, `reference` for linked note or review |
| Acknowledgment or closure | Append a human update pointing to the original incident | `reference`, `operator`, `text`, `at` |

The app uses SQLAlchemy with SQLite by default. The PostgreSQL option uses the same model. Event timestamps are Unix milliseconds internally. API device inputs use a timezone-aware date. The UI shows local time and downloaded text uses UTC.

The unique combination of `workspace_id` and a nullable active marker identifies the active shift per workspace. Closing a shift clears this marker, stores the report and opens the next shift inside one transaction. The last note and status observation carry over. The incoming operator must review any continuing flags again.

**First exercise.** Add a general note with **General note · keep previous status**. Check that the note appears in Activity and the existing mismatch remains. The regression test is `test_general_note_does_not_hide_a_problem`.

## 5. Interpret operator notes

[The interpreter](../shiftrelay/intake.py) follows a conservative sequence.

1. Normalize Unicode and punctuation while preserving the operator's original text in the event.
2. Treat questions, plans, competing states and unhandled negation as unclear.
3. Match the longest recognized state phrase. “Not running” must be checked before “running.”
4. For short unfamiliar spellings, compare character n-grams against the small labeled vocabulary with TF-IDF cosine similarity. Accept a high score only when it is separated from the next best class.
5. If configured, ask two local Ollama roles to interpret an otherwise unrecognized note independently. Each must quote the input. A disagreement, invalid quote, timeout or malformed answer becomes `unknown`.
6. Show the result before save. The operator may override the proposed state, mark the note unconfirmed, or record context only.

To see the interpretation in the app, choose **Add note**, set the language to বাংলা and type “লাইন ৩ আবার চলছে।” The preview should show **Running**. Try “চলছে না” and “Is it running?” in their respective languages. The expected states are stopped and unknown. Cancel without saving or review the confirmed text before submission.

**Optional local language model.** With [Ollama](https://ollama.com/) installed and serving locally, pull a multilingual model such as `ollama pull qwen2.5:3b`. Start the workstation with `RELAY_OLLAMA_MODEL=qwen2.5:3b ./start.sh`. Use a fresh port or stop the existing app first. The `--fresh` option disables Ollama and MQTT. Choose Local only in chat if a DeepSeek key is present.

The interpreter and evidence-review prompts use the same configured model in two separate calls. They can share the same errors. An exact quote can still be misinterpreted. The integration tests supply controlled model responses to verify disagreement, invalid output and outages. They do not measure any particular LLM’s accuracy. With Ollama off, no chat model is required.

## 6. Add voice after typed notes work

```sh
./start.sh --voice
```

The first voice run installs optional dependencies and downloads roughly 640 MB of model files. The application then loads them on demand from `.data/models` and runs CPU inference. The browser uploads audio to the ShiftRelay server for transcription. The server never attaches audio to DeepSeek requests. For Docker, see [voice setup](DEPLOYMENT.md#optional-server-side-voice).

| Input | Recognition model |
| --- | --- |
| English and Mandarin | [Systran faster-whisper-base](https://huggingface.co/Systran/faster-whisper-base) |
| Bangla | [livli/whisper-small-bn-ct2](https://huggingface.co/livli/whisper-small-bn-ct2), a CTranslate2 conversion of [anuragshas/whisper-small-bn](https://huggingface.co/anuragshas/whisper-small-bn) |

[The download script](../scripts/download_voice.py) pins the default model revisions. The Bangla conversion lacks a tokenizer file, so the script verifies vocabulary compatibility before copying the multilingual tokenizer locally. The source archive excludes all weights.

Open **Add note**, choose a line and the spoken language, then choose **Record** or **Upload audio**. The recorder uses the browser’s MediaRecorder API. The server decodes the audio to mono samples at 16 kHz and rejects clips longer than about 60 seconds or larger than 8 MB. It returns a draft transcript and creates no event until the operator saves.

Check **numbers, negation and tense**. The app rejects obvious repeated fragments and wrong-script transcripts. A synthetic Bangla test produced the right running state but misheard part of the line number. The explicit line chooser and transcript confirmation are deliberate safeguards. The app does not retain an audio archive. Temporary upload buffers may be created by the web framework.

**Relevant files** — [NoteForm.vue](../web/src/components/NoteForm.vue), [voice.py](../shiftrelay/voice.py) and [main.py](../shiftrelay/main.py).

## 7. Connect MQTT observations

In a practice workspace, **Simulate reading** uses `POST /api/readings`. In a live workspace, **Add observation** uses `POST /api/observations` and records who entered it. The monitor distinguishes current readings from those whose latest source is MQTT.

The [gateway guide](DEPLOYMENT.md#connect-a-gateway) covers the authenticated Mosquitto setup and topic format. A valid observation goes to `shiftrelay/<topic-id>/lines/3/status`. Use the workspace ID shown in **Connections** and the current observation time. Use the dedicated test stack in step 11 for synthetic broker tests.

[The subscriber](../shiftrelay/mqtt.py) accepts a line number from 1 through 4 and a state of running, idle or stopped. It checks that topic and payload name the same line. MQTT requires an observed time. Future readings and readings before the current shift are rejected. Redelivery of the same ID and observation is ignored. Conflicting reuse of an ID is rejected. Newer event time takes precedence over arrival order.

Send status changes or low-rate observations, not a high-frequency raw sensor stream. A newer observation invalidates the earlier review. Rapid repeated messages with distinct IDs would keep reopening the same flag. Aggregate high-frequency data at a gateway before connecting a pilot.

## 8. Reconcile evidence with LangGraph

[analysis.py](../shiftrelay/analysis.py) runs two evidence branches in parallel, joins them per line and checks the recorded reviews. These graph nodes are deterministic. The optional language-model roles take part in note interpretation, outside the transaction.

| Evidence in priority order | Result | What the reviewer should do |
| --- | --- | --- |
| No reading | `missing` | Request verification. |
| Latest reading reaches the expiry threshold | `stale` | Treat current state as unknown and obtain a new observation. |
| Latest status note has no clear state | `uncertain` | Ask the operator to clarify. |
| A different sensor state is as recent as or newer than the note | `mismatch` | Compare both timestamps and confirm the current state. |
| A different status note came after the latest reading | `pending` | Request a fresh reading. |
| Latest confirmed state is idle or stopped | `idle` or `stopped` | Record the outstanding follow-up. |
| Fresh running reading with no conflict | `clear` | No review required by this policy. |

A single primary reason is shown for each line. All evidence stays visible. A sensor reading alone never proves a machine is safe to use.

**Exercise.** With a running line, enter a stopped note. The first decision should be `pending`. Add a newer running reading and the result becomes `mismatch`. Add a stopped reading and the disagreement disappears, but `stopped` still requires follow-up.

## 9. Add the assistant, monitoring and incident log

Build in this order so that emergency help is always available independently of the assistant.

1. Use the [translated text](../web/src/safety-copy.json) to render the emergency dialog and [standalone card](../web/public/emergency.html). Run `.venv/bin/python -m scripts.render_card` after editing the copy.
2. Load the [same hazard phrases](../shiftrelay/hazards.json) in Python and Vue. Warn while typing. When a note or follow-up is saved, append the linked incident in the same transaction. Keep transcript review and explicit line selection.
3. Replay incident events with [safety.py](../shiftrelay/safety.py). Require human acknowledgment before signing. Test that a routine running reading cannot close a record.
4. Compute stop history in [analysis.py](../shiftrelay/analysis.py). Let [monitor.py](../shiftrelay/monitor.py) read the board independently of the browser. Use the worker timestamp to flag a delayed background check.
5. In [assistant.py](../shiftrelay/assistant.py), check immediate help and control requests before retrieval. The [DeepSeek adapter](../shiftrelay/deepseek.py) uses plain text for general questions. Shift questions with context enabled receive a limited summary and a structured response. The server constructs all evidence from the board. Display citations in [Assistant.vue](../web/src/components/Assistant.vue).
6. Keep up to four completed DeepSeek exchanges in memory for follow-up questions. Reset this context on provider, sharing or shift changes. Render model Markdown with [ChatAnswer.vue](../web/src/components/ChatAnswer.vue). Raw HTML, interactive links and remote media are disabled. The API key stays on the server.
7. Test a disconnected server, a misheard recording, a lost response and a provider error. Use the [assistant guide](EMERGENCY_ASSISTANT.md) for reproducible exercises, expected behavior and limits.

Keep [guide.py](../shiftrelay/guide.py) aligned with visible button labels and workflow changes. Its English instructions are included in the DeepSeek prompt. Local mode uses the relevant article in English, Bangla or Chinese. Only a server-selected destination can open an existing page or form through the fixed navigation actions in [Workspace.vue](../web/src/Workspace.vue). Cover new instructions in [test_guide.py](../tests/test_guide.py) and verify the shortcut in [assistant.spec.js](../web/e2e/assistant.spec.js). Never add secrets or real workspace records to the guide.

## 10. Finish the handover workflow

The Vue interface polls every five seconds when visible and refreshes after each write. The review reference identifies the shift, line, reason, note and reading. If those facts change, the server refuses the outdated review. The report revision includes the shift, last event and decision codes so expiry can invalidate a draft even when no new event arrives.

A successful sign-off stores the exact structured evidence and opens another shift. The [report renderer](../web/src/report.ts) provides localized prompts and UTF-8 text export. The [report component](../web/src/components/Handover.vue) adds preview, print and sign-off. Source notes and human follow-ups remain in the original language. New translations of fixed labels can be added without rewriting the historical evidence.

| API | Purpose |
| --- | --- |
| `GET /api/ready` | Check database connectivity before signing in. |
| `GET /api/auth/session` | Read the current profile or sign-up options. |
| `POST /api/auth/register` and `POST /api/auth/login` | Start an authenticated browser session. |
| `POST /api/auth/password`, `POST /api/auth/recover` and `POST /api/auth/logout` | Rotate or end credentials. |
| `GET /api/workspaces/current` | List members and settings. Owners of live workspaces see the MQTT topic ID. |
| `POST /api/workspaces/{action}` | Create, switch, update settings, invite, revoke, join or remove. |
| `GET /api/health` | Check configured integrations and broker connection. |
| `GET /api/shift` | Read the current shift, activity, flags and revision. |
| `POST /api/interpret` | Preview the suggested state and any matching hazard category. |
| `GET /api/monitor` | Read coverage, current flags, worker status and recent changes. |
| `POST /api/assistant` | Ask a read-only question in English, Bangla or Mandarin. |
| `POST /api/incidents` | Save a workspace incident report with a client-generated event ID. |
| `POST /api/incidents/{report_id}/updates` | Record acknowledgment or confirmed closure. |
| `POST /api/transcribe` | Transcribe multipart fields `audio` and `language`. |
| `POST /api/notes` | Save a typed or confirmed voice note. |
| `POST /api/readings` or `POST /api/observations` | Submit a simulated or live manual observation in the appropriate workspace. |
| `POST /api/reviews` | Record a human follow-up against the current reference. |
| `POST /api/handovers` | Sign a checked revision and open the next shift. |
| `GET /api/handovers` and `GET /api/handovers/{id}` | Browse signed reports and retrieve evidence. |

Read the local [API documentation](http://127.0.0.1:8210/docs) to inspect required fields. All POSTs need `X-ShiftRelay: 1`. When supplied, Origin must match. Protected endpoints also need the session cookie and an `X-Relay-Workspace` header containing the user ID, a slash and the active workspace ID. A protected endpoint returns 401 when the session is missing, 403 when the action is forbidden and 412 when the selection changed.

The following example runs from a local Python interpreter using the project's `httpx` dependency. Use a disposable practice account created on the same test server. The context manager keeps the cookie in memory. The script asks for a password privately and logs out afterward.

```python
from getpass import getpass
import httpx

with httpx.Client(base_url="http://127.0.0.1:8210/api", headers={"X-ShiftRelay": "1"}, trust_env=False) as client:
    auth = {"username": input("Username  "), "password": getpass("Password  ")}
    profile = client.post("/auth/login", json=auth).raise_for_status().json()
    client.headers["X-Relay-Workspace"] = f"{profile['user']['id']}/{profile['workspace_id']}"
    try:
        print(client.get("/monitor").raise_for_status().json()["fresh"])
        question = {"text": "What needs review?", "provider": "local"}
        print(client.post("/assistant", json=question).raise_for_status().json()["answer"])
    finally:
        client.post("/auth/logout", json={}).raise_for_status()
```

The [browser client](../web/src/model.ts) applies these same headers. An HTTP 409 means the decision or active shift changed, a review is incomplete or an ID is in conflict. Read the returned detail and refresh the evidence. An HTTP 422 indicates an invalid input, time or recording.

## 11. Verify each change

Run the checks in [the quick start](../README.md#verify-and-extend). For the PostgreSQL and broker smoke test, use an isolated test project. The script adds synthetic observations and signs a shift, so never target a database containing handovers you want to preserve.

```sh
python3 scripts/configure.py
export APP_PORT=18215 MQTT_PORT=18884
docker compose -p shiftrelaytest -f compose.yaml -f deploy/native.yaml up -d --build --wait
.venv/bin/python scripts/check_stack.py --app-port 18215 --mqtt-port 18884
docker compose -p shiftrelaytest -f compose.yaml -f deploy/native.yaml down
unset APP_PORT MQTT_PORT
```

The Playwright suite starts its own in-memory account server on port 18214. It targets installed Chrome. Set `CHROME_CHANNEL` to another installed Playwright channel as needed. To include voice tests, install the voice dependencies and model files with `./start.sh --voice` and stop the launcher after setup. Provide a short synthetic English audio sample saying “Line 3 is running again”. Set `E2E_VOICE_FILE` to the audio file and `E2E_MIC_WAV` to a WAV version before running `npm run test:e2e` from `web`. Browser recording tests use the fake microphone input. The DeepSeek tests use controlled responses and require no live provider access.

See [the evaluation exercise](EVALUATION.md) to compare notes alone with combined evidence. Add a failing test before changing the classifier. Keep an independent set of examples for the final evaluation.

## From demonstration to pilot

Before using any real factory data, agree on a line-state vocabulary, observation intervals and escalation rules with the people doing handovers. Establish consent and privacy procedures. Review workspace roles, per-device broker permissions, HTTPS, data retention, migration plans and backup recovery with the site administrator. Verify multilingual performance with independent speakers and noisy environments. Keep the existing safety procedures and machine-control systems independent.
