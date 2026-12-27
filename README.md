# ShiftRelay AI

ShiftRelay helps a production team compare readings with operator notes, check open incidents and hand the next shift a signed report. Its four lines are Filling, Labeling, Cartoning and Palletizing. You can also connect DeepSeek for everyday questions, writing, coding, translation and follow-ups on phones and desktops.

[Deploy with Docker](docs/DEPLOYMENT.md) · [Develop the project](docs/BUILD_GUIDE.md) · [Assistant and emergency help](docs/EMERGENCY_ASSISTANT.md) · [Evaluation exercise](docs/EVALUATION.md)

## 📸 Project Screenshots

### Sign-in Page

![ShiftRelay sign-in page](docs/sign-in.png)

### Dashboard Overview

![ShiftRelay dashboard overview](docs/overview.png)

**In immediate danger, contact local emergency services and your site response team directly. Follow your site plan.** ShiftRelay cannot call anyone, send an alarm, operate machinery, authorize a restart or establish that a location is safe.

## Start with Docker

Use Python 3.9+ for the setup tool and Docker with Compose 2.24.4 or newer. Run these commands inside the extracted `shift-relay-ai` directory.

```sh
python3 scripts/configure.py
docker compose up -d --build --wait
```

Open [ShiftRelay on this computer](http://127.0.0.1:8210/). If that port is already in use, start Docker with `APP_PORT=8211 docker compose up -d --build --wait` and use [port 8211](http://127.0.0.1:8211/). The Docker app has its own PostgreSQL database and authenticated MQTT broker. The default attachment is loopback only. Use the [public HTTPS instructions](docs/DEPLOYMENT.md#publish-over-https) for remote users.

1. Choose **Create account**. Enter your display name, username, password of at least 12 characters and workspace name.
2. Leave **Start with practice data** off to start with an empty live workspace. Check it to try a separate practice floor with sample records. You can own workspaces of both types.
3. Save the one-time recovery code in a password manager. Choose **Open workspace**. The code is the reset method if you forget your password. No email address is required.
4. Use **Add observation** to record what you saw or **Add note** for a typed report. The app signs entries with your username. Owners can set the site response contact in **Workspace settings**.
5. For a shared workspace, the owner opens **Workspace settings → Team → Create invite code** and gives the code privately to one trusted teammate. The teammate registers their own account, then enters the code under **Team → Join another team**.
6. Use the profile button to switch workspaces, change your password or sign out. On a shared terminal, sign out between operators. Password changes invalidate the previous recovery code and other sessions.

[Mobile sign-in](docs/sign-in-mobile.png) · [Mobile overview](docs/mobile.png) · [Team management](docs/team.png)

## Enable DeepSeek chat

One server-side key covers all signed-in users of this installation. Obtain a key from the [DeepSeek platform](https://platform.deepseek.com/api_keys). On macOS, double-click **Connect DeepSeek.command** in the project folder or run the first command below. Enter the key only at the private, hidden prompt. Keep it out of chat, source code, browser settings and screenshots.

```sh
python3 scripts/configure.py --deepseek
docker compose up -d --force-recreate --no-deps --wait app
```

The second command is for the running local Docker stack. For HTTPS or voice, use [the matching deployment command](docs/DEPLOYMENT.md#change-the-deepseek-key). The native launcher reads the key file on demand. Refresh the browser after enabling it.

1. Sign in and choose **Workspace settings → Connections → Test connection**. This checks whether DeepSeek accepts the key and lists the configured model. It sends no prompt and does not check your credit balance.
2. Open **Assistant** and select **DeepSeek**. Ask “Help me plan a Python project”, then “Make it a weekend project” or “Translate that into Bangla”. You can also paste text and ask for an edit. Select **This shift** for examples such as “What needs review?”, “লাইন ৩ এর অবস্থা কী?” and “传感器状态”.
3. Choose **App guide** to explore ShiftRelay. Try “How does this whole project work?”, “Where can I invite a teammate?” or “How is ShiftRelay built?” Many answers include a shortcut to the relevant page or form. Opening a form changes no records.
4. For general chat without current readings, turn off **Use shift data when relevant**. Choose **Local only** to keep questions off DeepSeek. The built-in guide, shift checks and emergency instructions are also available locally.

DeepSeek receives the submitted text, a built-in guide to ShiftRelay and up to four recent successful DeepSeek exchanges. A recognized shift question can also include the workspace mode and a limited summary of recorded observations, counts and flags. The app never automatically attaches raw notes, account names, contacts, audio or saved reports. Anything you type or include in a transcript can be shared. Omit confidential information. Read [how chat context works](docs/EMERGENCY_ASSISTANT.md#using-deepseek).

The default model is `deepseek-flash`. Requests can incur charges. The default daily limits are 25 attempts per account and 200 across the installation. Check AI claims against the original records. When DeepSeek is unavailable, supported shift questions still work locally.

![General chat starter screen with DeepSeek configured in a practice workspace](docs/deepseek.png)

![Read-only shift assistant with recorded evidence](docs/assistant.png)

## Why MQTT can be off

- **Practice** uses simulated readings. MQTT stays off for that workspace so exercises stay separate from equipment data.
- **Live** receives readings when the server has a broker and a gateway sends to the workspace’s topics. Docker connects the broker by default. For the native app, use `./start.sh --mqtt`.
- **Connected** confirms a broker subscription. Look at **Assistant → Floor monitor** for current readings and the number supplied by MQTT. A live workspace can be connected and still be empty. Manual observations have their own label.

See [gateway setup and test messages](docs/DEPLOYMENT.md#connect-a-gateway). The app subscribes to observations only.

## Try the practice floor

1. Open **Line 03**. A Bangla note reports that the line is running. A later reading reports a stop. Check both timestamps and leave a follow-up for the next operator.
2. Review the idle labeling line. In **Assistant**, compare “Which lines are down?” with “What did the operators say?”.
3. Select **Create handover**. Check the preview, enter the incoming operator and sign. A new shift opens. Retrieve the signed snapshot from **Handovers**, then print or download it in English, বাংলা or 中文. The original words remain unchanged.
4. In a practice workspace, try [logging and acknowledging a synthetic incident](docs/EMERGENCY_ASSISTANT.md). Acknowledgment leaves the record open for the next shift. Closing it requires human confirmation.

## Native development

Install [uv](https://docs.astral.sh/uv/) and Node.js 22+ with npm. The launcher uses Python 3.12 and builds the UI on first use. Run `./start.sh` then open [the app](http://127.0.0.1:8210/).

| Command | Behavior |
| --- | --- |
| `./start.sh --mqtt` | Start a private local Mosquitto broker with Docker and connect the native app. |
| `./start.sh --voice --mqtt` | Add server-side Whisper for English, Bangla and Mandarin. The initial model download is about 640 MB. |
| `./start.sh --fresh` | Suggest practice mode in a temporary, in-memory account database. Changes disappear on exit. |
| `./start.sh --setup` | Sync dependencies and rebuild the frontend. |

Control+C stops the native app. The native account database is `shiftrelay-accounts.sqlite3`. The earlier shared `shiftrelay.sqlite3` and legacy Docker data stay separate. No new account automatically receives historical records. See [storage and restore](docs/DEPLOYMENT.md#back-up-and-restore) before upgrading.

## Verify and extend

With the development dependencies installed, run

```sh
.venv/bin/ruff check shiftrelay scripts tests
.venv/bin/python -m pytest -q
.venv/bin/python -m scripts.evaluate --output .data/evaluation.json
cd web
npm run build
npm run test:e2e
```

The browser suite uses Chrome and a temporary database. The optional audio cases need synthetic fixtures. The [build guide](docs/BUILD_GUIDE.md) describes the test environment and a full authenticated PostgreSQL and MQTT exercise.

This release targets a single server with low-rate observations. Assess the workflow with your own operators, privacy requirements, emergency procedures and independent monitoring before using it on a factory floor. The [45 evaluation cases](docs/EVALUATION.md) are constructed examples.
