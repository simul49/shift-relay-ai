# Emergency help and the shift assistant

**If anyone is in immediate danger, move away if you can do so safely. Contact local emergency services and alert the site response team now. Follow the site emergency plan and responders’ instructions. Do not wait for the app.**

ShiftRelay supports handovers and recordkeeping. It cannot call or message anyone, control machinery, determine that an area is safe or authorize a restart. Complete the workspace record only once you are safe. A person must handle any real notification.

[Quick start](../README.md) · [Build guide](BUILD_GUIDE.md) · [Offline card](../web/public/emergency.html) · [Mobile layout](assistant-mobile.png)

## Try the workflow with synthetic data

Start a separate practice server from the project root. This example keeps the usual server on port 8210 available and leaves its saved shifts alone.

```sh
APP_PORT=8211 ./start.sh --fresh
```

1. Open [the practice assistant](http://127.0.0.1:8211/#assistant) in a separate browser profile. Register a temporary practice account, save the recovery code and choose **What needs review?** If DeepSeek is configured, select **Local only** for this exercise. A fresh demo has a line 03 mismatch and an idle line 02. Each card shows the recorded sensor and operator evidence.
2. Ask **Why is line 3 stopped?** The answer shows the last reported state and the record ID. The assistant cannot infer a mechanical cause from the two observations. Select the line to compare the underlying records.
3. Type **There is smoke near line 3**. The guidance appears while you type. Sending this question displays local emergency advice without creating an incident. Choose **Emergency help** for the complete steps.
4. Once ready for the simulated logging exercise, select **Log incident**, choose **Line 03** and **Fire or smoke**, enter a synthetic description and select **Save to log**. A banner appears on the dashboard. The incident log identifies who reported it and when.
5. Choose **Create handover**. Signing is blocked. Choose **Review incidents**, then **Acknowledge** and enter who is following up. Close emergency help and refresh the changed preview. Complete any line reviews, then sign.
6. On the next shift, use **View incident log**. The acknowledged record is still open. In this training exercise, record the confirmed outcome and check the confirmation before choosing **Save to log**. The earlier signed report keeps its original timestamp, words and open state.
7. Stop the practice process with Control+C. The temporary practice database disappears.

![An example of an open incident with a Bangla source note, monitor flags and a workspace incident record](incident.png)

## What is monitored

[The background monitor](../shiftrelay/monitor.py) runs in the FastAPI process. It checks active shifts about every five seconds while the server runs. New observations, a broker change or a time threshold trigger fresh analysis. For unchanged workspaces a database query confirms the shift and most recent event ID. It also refreshes on a board read. The visible browser polls about every five seconds. Monitoring runs entirely on the ShiftRelay server and uses no camera or always-listening microphone.

| Signal | How it appears |
| --- | --- |
| Freshness | A reading becomes stale at the configured age. The default is 60 minutes. Missing and stale readings give an unknown current state. The last recorded value is still cited as history. |
| Handover issue | A line can have a conflicting or unclear note, need a more recent observation, or show idle or stopped. Reviews are tied to that specific evidence. |
| Repeated stops | Three or more observed entries into stopped within 30 minutes. Consecutive stopped samples count only once. The first observed stopped sample can start a sequence. |
| Longer stop | A currently valid stopped observation with an observed stop sequence at least 15 minutes old. A stale gap breaks the duration estimate. No continuous physical measurement is implied. |
| MQTT | A disconnected or connecting broker is flagged. MQTT is off for practice workspaces. In live workspaces, a missing broker also raises a flag. The count of current MQTT readings includes only lines whose latest fresh observation came from MQTT. A manual entry can supersede one. |
| Background checks | A failed worker check or more than 15 seconds since its last successful check triggers a warning on the next successful dashboard response. A lost API connection makes the dashboard display its last known data. |
| Incidents | A new record requires human acknowledgment. Acknowledged records remain visible until a responsible person confirms closure. A running reading cannot clear a record. |

The last 30 changes in monitoring flags are held in memory. They reset on restart. The monitor can miss short-lived conditions between observations. The database retains submitted incidents, updates and handover snapshots, except during a temporary `--fresh` run. Stop history follows shift changes. The dashboard shows notifications only while a person is viewing it. There are no SMS, email, push or emergency dispatch integrations.

## What the assistant reads

[The assistant graph](../shiftrelay/assistant.py) checks urgency and action requests first. Its read-only routes cover the current shift, line evidence, pending reviews, sensor coverage, recent notes, open incidents and stops. It recognizes equipment names and explicit line numbers. A single-line answer lets you ask “What about it?” in the next message. Use the line buttons to change that context.

| English | বাংলা | 中文 |
| --- | --- | --- |
| Summarize the shift | শিফটের সারাংশ | 概述本班情况 |
| What needs review? | কী কী যাচাই করতে হবে? | 哪些需要复核？ |
| Are all sensors reporting? | সেন্সর কি কাজ করছে? | 传感器状态 |
| Show open incidents | অমীমাংসিত ঘটনা দেখাও | 查看事件记录 |
| What did the operators say? | শেষ নোট দেখাও | 最新记录 |
| Which lines are down? | কোন লাইন বন্ধ? | 哪些生产线停机？ |

A local TF-IDF similarity search and phrase rules map questions to supported topics. The optional Ollama integration can choose an allowed topic for an unfamiliar question. Any configured model endpoint may receive such input text. Keep it on a trusted machine. The server assembles answers from the current board. Only server code can attach recorded readings or citations. The model has no write or machine-control tools. The API returns structured evidence in `findings` and `evidence`. Answers are snapshots at the displayed time. Check the updated monitor for changes.

Chat keeps the last 12 exchanges in browser memory and clears them when you leave the page or the shift changes. ShiftRelay does not write questions to the event log. The assistant can misunderstand phrasing or omit relevant information. Inspect the records and consult the responsible person.

With `./start.sh --voice`, choose **English**, **বাংলা** or **中文** before starting the microphone. **Auto language** uses English for speech and infers the script for typed questions. Record up to one minute, stop, verify the transcript and send it yourself. Leaving the page or opening emergency help interrupts an active recording. For urgent help, use the emergency button directly. Transcription can be slow and can mishear words and line numbers.

## Explore the project

Open **Assistant → App guide** or type a question directly. The built-in guide covers the account and team workflows, workspaces, notes, observations, voice, MQTT, monitoring, reviews, incidents, signed reports, app architecture and Docker setup. These instructions are available in English, বাংলা and 中文 even when the model is unavailable.

| Try asking | What to look for |
| --- | --- |
| How does this project work? | A walkthrough starting at Overview. |
| How do I invite a teammate? | **Open Team settings** takes you to the invite and join controls. |
| Where can I add a note? | **Open note form** lets you check the line, language and reported state before you save. |
| Why is MQTT disabled? | A current status check, workspace mode and steps for the broker connection when shift data is enabled. |
| Why can’t I sign a handover? | The incident and review prerequisites, with a shortcut to preview the current shift. |
| How is ShiftRelay built? | An explanation of the UI, Python services, data stores, monitoring and chat. |

The server chooses shortcuts from a fixed list. The model cannot make a button run its own commands, change a record or submit a form. The product guide describes the shipped version. It cannot inspect your private files, server logs or other workspaces.

![Built-in ShiftRelay tour with an Overview shortcut](app-guide.png)

## Using DeepSeek

Use the [private setup prompt](DEPLOYMENT.md#change-the-deepseek-key) on the server. If a key is configured, the chat opens with DeepSeek selected. Choose **Local only** before asking to avoid sharing the question with DeepSeek. The local mode uses rules and retrieval, plus optional Ollama routing when explicitly configured. Keep Ollama on a trusted host.

**Ask anything** offers general examples. Ask for a study plan, a translation, an explanation of code or a draft email. Follow up with “Make it shorter” or “Answer in Spanish”. Use **Auto language** to let the model match your language or follow an explicit language request. The manual language selector supports English, Bangla and Mandarin. **This shift** shows workplace examples. These buttons change suggestions. The **Use shift data when relevant** checkbox controls access to current readings.

![Phone preview of chat in a practice workspace](deepseek-mobile.png)

| What you choose | What the server can send to the [DeepSeek Chat API](https://api-docs.deepseek.com/) |
| --- | --- |
| Local only | Nothing goes to DeepSeek. Local questions accept up to 600 characters. |
| DeepSeek | Your message of up to 6,000 characters, language instructions, the built-in product guide and up to four recent successful DeepSeek exchanges, limited to 12,000 characters of history. General questions receive no fresh workspace snapshot. |
| DeepSeek with shift data enabled | When a question matches an operational topic, the server can also send practice or live mode, the preceding line number, states, sources, flags, review status, incident counts, monitor and broker status, fresh reading counts and up to 20 alert categories with line numbers. |

The server does not automatically attach stored notes, incident descriptions, account names, contacts, audio or report text. Local answers and record cards stay out of model history. Previous generated answers may mention shift details. Changing provider or toggling shift data resets the context for future questions. **Clear chat** also removes the visible messages. Anything you enter or submit as a transcript can leave the server. Omit personal information, keys and confidential details. The provider’s processing and retention terms apply.

Recognized emergencies and equipment commands follow local rules first. A limited detector also blocks some obvious credential patterns. Neither detector covers every phrasing. Check AI answers against recorded evidence. DeepSeek only generates text. It cannot browse, send messages, create an incident, control a machine or sign a handover.

**Stop waiting** stops displaying a pending request. The provider may still complete and bill it. **Continue answer** requests more text if a general answer reached its output limit. A failed request shows the reason. The app displays a local answer when a matching shift check is available. **Try again** resends a question after a temporary error. ShiftRelay stores daily request counts per account, including unsuccessful outbound attempts. The monitor and emergency button work independently of DeepSeek.

## Help during an outage

The red button opens instructions bundled with the loaded interface, including over an unfinished operator form. The **Get help** action stays available while an incident save is waiting. An owner can set an approved site response contact in **Workspace settings**. It is visible to signed-in members. Guests can read generic emergency instructions before login, with no team records or site contact.

Use **Download emergency card** in the help dialog or open [the self-contained HTML card](../web/public/emergency.html) from disk. It contains generic guidance in all three languages, with no personal, contact or shift information. You can print it with the browser print command.

After a successful production build and visit, a supported browser with service workers and storage enabled caches the standalone card. If the server is unavailable, reloading the application root can then show the card. This requires a completed cache installation. An initial visit without a server, a cleared cache, a blocked service worker or a different origin may leave no browser fallback. Keep the downloaded copy and official site instructions accessible. The Vue development server does not install this worker. The offline card cannot display live information or save changes.

## What opens a workspace incident

- A person submits the incident form. Location 0 means a shared area or unknown location. Physical lines are 1 through 4.
- A saved operator note or human line follow-up matches [a configured phrase](../shiftrelay/hazards.json). The event links to the original text. A manually selected machine state does not suppress the check. A voice transcript must be reviewed and saved first.
- A configured MQTT source submits a valid hazard observation. Status messages alone can raise operational flags but never create or close an incident.

Previewing a note, recording audio, asking the assistant or typing a handover message does not open a record. A few explicit denials and training phrases are excluded. The phrase list can miss emergencies, especially with spelling errors, ambiguous wording or other languages. It can also flag harmless text. If multiple categories match, the first matching category is shown. Keep the original words and use manual reporting for missed or additional hazards. This project has no validated emergency-detection accuracy.

## API and integration exercises

Use the [authenticated example](BUILD_GUIDE.md#10-finish-the-handover-workflow) in an isolated practice workspace. `POST /api/assistant` accepts JSON such as `{"text":"লাইন ৩ এর অবস্থা কী?","provider":"local"}`. `GET /api/monitor` returns current flags and a short change history.

To test a general follow-up with a configured key, send the following JSON to `POST /api/assistant`. The server accepts only question and answer strings for history. The client cannot create system messages or tool calls. The separate `POST /api/assistant/check` accepts an empty object and checks access to the selected model.

```json
{
  "provider": "deepseek",
  "use_shift": false,
  "text": "Make it shorter and more formal.",
  "history": [
    {
      "question": "Draft a meeting invitation.",
      "answer": "Can we meet on Friday to discuss the project plan?"
    }
  ]
}
```

`POST /api/incidents` accepts `line` (0 through 4), `category`, `event_id`, `operator` and optional `text`. The session username replaces the submitted operator field on every human write. Reusing the same event ID and payload returns the original event. Conflicting reuse returns HTTP 409.

Acknowledge with `POST /api/incidents/{report_id}/updates` using the returned numeric `event.id`. Supply `action` set to `ack`, `operator` and nonempty `text`. Closure uses `action` set to `close` and requires `confirmed` set to the Boolean `true`. The operator records what the responsible person confirmed. Workspace members can read these records.

For an MQTT exercise, use a disposable **live** workspace. Follow the [gateway instructions](DEPLOYMENT.md#connect-a-gateway) and use `--hazard equipment --detail "Synthetic training observation"` in place of the state argument. MQTT uses the workspace topic ID and an authenticated gateway. A valid hazard creates a record but cannot notify anyone outside ShiftRelay.

## Tests to run when extending the project

```sh
.venv/bin/python -m pytest -q tests/test_assistant.py tests/test_deepseek.py tests/test_monitor.py tests/test_incidents.py
cd web
npm run build
npm run test:e2e
```

The browser suite uses a temporary in-memory server. See the [voice test instructions](BUILD_GUIDE.md#11-verify-each-change) to enable the optional recording checks. The [integration test](../scripts/check_stack.py) writes synthetic inputs and signs a shift. Run it only on an isolated Compose project as described in [the build guide](BUILD_GUIDE.md#11-verify-each-change).

For any operational evaluation, involve trained site responders and qualified speakers of each language. Test the approved emergency plan, disconnected data sources, false alarms and missed hazards independently. The [45 handover examples](EVALUATION.md) evaluate only the original note and sensor review workflow.
