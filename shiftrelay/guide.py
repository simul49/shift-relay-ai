"""Curated product instructions shared by local answers and the DeepSeek prompt.

Only these public instructions go into the prompt. Destinations are chosen by this
application and interpreted by a fixed set of UI actions, never by the model.
"""

import re
import unicodedata
from dataclasses import dataclass

from .schemas import Language


@dataclass(frozen=True)
class Article:
    destination: str | None
    en: str
    bn: str
    zh: str

    def text(self, language: Language) -> str:
        return {"en": self.en, "bn": self.bn, "zh": self.zh}[language]


ARTICLES = {
    "tour": Article(
        "overview",
        "ShiftRelay helps the next crew see what happened and what still needs attention.\n\n"
        "1. Open **Overview** to check Filling, Labeling, Cartoning and Palletizing.\n"
        "2. Use **Add observation** for a reading and **Add note** for context. Practice workspaces use **Simulate reading**.\n"
        "3. Compare records in **Activity** or ask **Assistant** about a line. The **Floor monitor** highlights changes.\n"
        "4. Resolve **Needs review** items, acknowledge incidents and select **Create handover**. Sign in the preview. Find saved reports in **Handovers**.\n\n"
        "Open your profile for **Workspace settings**, team invitations and connection details.",
        "ShiftRelay এক শিফটের কাজ পরের দলের কাছে তুলে ধরে।\n\n"
        "১. **Overview**-এ চারটি লাইনের অবস্থা দেখুন।\n"
        "২. **Add observation** দিয়ে রিডিং আর **Add note** দিয়ে নোট লিখুন। অনুশীলনে **Simulate reading** ব্যবহার করুন।\n"
        "৩. **Activity**-তে তথ্য মিলিয়ে নিন। **Assistant**-এ প্রশ্ন করুন ও **Floor monitor** দেখুন।\n"
        "৪. **Needs review** শেষ করে ঘটনার স্বীকৃতি দিন। **Create handover** দিয়ে রিপোর্ট তৈরি করুন। স্বাক্ষরিত রিপোর্ট **Handovers**-এ পাবেন।",
        "ShiftRelay 用于班次交接，帮助下一班了解生产情况和待办事项。\n\n"
        "1. 在 **Overview** 查看灌装、贴标、装盒和码垛四条线。\n"
        "2. 用 **Add observation** 记录读数，用 **Add note** 补充说明。练习时用 **Simulate reading**。\n"
        "3. 在 **Activity** 核对记录，向 **Assistant** 提问，并查看 **Floor monitor**。\n"
        "4. 处理 **Needs review**，确认事件，然后选 **Create handover**。已签报告保存在 **Handovers**。",
    ),
    "team": Article(
        "team",
        "Open your profile → **Workspace settings → Team**. The owner selects **Create invite code** and shares it privately. It works once and expires after 24 hours. A new code cancels the old one.\n\n"
        "The teammate signs in with their own account, opens **Team → Join another team**, pastes the invitation code and selects **Join workspace**. Owners can revoke a code or remove a member. Operators can read workspace records, add observations, update incidents and sign handovers.",
        "**Workspace settings → Team**-এ মালিক **Create invite code** চাপুন। কোডটি ব্যক্তিগতভাবে দিন। এটি একবার ব্যবহার করা যায় এবং ২৪ ঘণ্টা পর মেয়াদ শেষ হয়। নতুন কোডে আগেরটি বাতিল হয়।\n\nসহকর্মী নিজের অ্যাকাউন্টে ঢুকে **Team → Join another team**-এ কোড দিয়ে **Join workspace** চাপবেন।",
        "在 **Workspace settings → Team** 中，所有者选择 **Create invite code** 并私下分享。邀请码仅可用一次，24 小时后过期。创建新码会使旧码失效。\n\n同事用自己的账号登录，在 **Team → Join another team** 输入邀请码，选择 **Join workspace**。",
    ),
    "workspace": Article(
        "workspace",
        "Open your profile → **Workspace settings → Workspace → Create another workspace**. Enter a name. Select **Start with practice data** for a separate simulation or leave it unchecked for an empty live workspace. Select **Create workspace**.\n\nUse **Active workspace → Switch workspace** to change rooms. The owner can edit the workspace name and **Site response contact** here. Changing rooms keeps each team’s records separate.",
        "**Workspace settings → Workspace → Create another workspace** খুলে নাম দিন। অনুশীলনের জন্য **Start with practice data** নির্বাচন করুন। লাইভের জন্য এটি খালি রাখুন। **Create workspace** চাপুন। **Active workspace → Switch workspace** দিয়ে আগের ওয়ার্কস্পেসে ফিরতে পারবেন। মালিক এখানে **Site response contact** বদলাতে পারেন।",
        "进入 **Workspace settings → Workspace → Create another workspace**，填写名称。勾选 **Start with practice data** 建立练习环境，留空则创建空白的实时工作区。选择 **Create workspace**。通过 **Active workspace → Switch workspace** 切换。所有者可在这里更改 **Site response contact**。",
    ),
    "account": Article(
        "account",
        "On the sign-in page choose **Create account**. Enter a display name, username, a password of at least 12 characters and a workspace name. Save the recovery code privately, then choose **Open workspace**.\n\nTo change your password, use **Workspace settings → Account → Change password**. For a forgotten password, choose **Forgot password?** on the sign-in page and use the saved recovery code. A password change replaces that code and signs out other sessions. Never put passwords or recovery codes in a message.",
        "লগইন পেজে **Create account** চাপুন। নাম, ইউজারনেম, অন্তত ১২ অক্ষরের পাসওয়ার্ড ও ওয়ার্কস্পেসের নাম দিন। রিকভারি কোড নিরাপদে রেখে **Open workspace** চাপুন। পাসওয়ার্ড বদলাতে **Workspace settings → Account → Change password** খুলুন। ভুলে গেলে **Forgot password?**-এ সংরক্ষিত কোড ব্যবহার করুন। চ্যাটে কোড দেবেন না।",
        "在登录页选 **Create account**，填写姓名、用户名、至少 12 个字符的密码和工作区名称。妥善保存恢复码，然后选 **Open workspace**。在 **Workspace settings → Account → Change password** 修改密码。忘记密码时用 **Forgot password?** 和恢复码。请勿在聊天中提供密码或恢复码。",
    ),
    "note": Article(
        "note",
        "Choose **Add note**, select **Production line** and **Note language**, then type the observation in **Operator note**. Check **Reported state**. You can correct the suggested state or choose **General note** to keep the previous status. Select **Save note** and check it in **Activity**. A recognized hazard in a saved note also opens an incident record.",
        "**Add note**-এ **Production line** ও **Note language** নির্বাচন করুন। **Operator note** লিখে **Reported state** মিলিয়ে নিন। আগের অবস্থা রাখতে **General note** বেছে নিন। **Save note** চাপুন এবং **Activity** দেখুন। সংরক্ষিত নোটে ঝুঁকির সংকেত থাকলে একটি ঘটনার রেকর্ডও তৈরি হতে পারে।",
        "选择 **Add note**，设置 **Production line** 和 **Note language**，填写 **Operator note**，核对 **Reported state**。选择 **General note** 可保留原状态。选 **Save note** 后在 **Activity** 查看。保存的记录若触发危险提示，也会生成事件记录。",
    ),
    "reading": Article(
        "reading",
        "In **Overview**, select **Add observation**, choose a line and the **Observed state** you saw, then select **Save observation**. **Activity** labels this as manual. In practice, use **Simulate reading → Add reading** for a synthetic event. Only a gateway can supply an MQTT reading.",
        "**Overview → Add observation**-এ লাইন ও দেখা **Observed state** বেছে **Save observation** চাপুন। **Activity**-তে এটি ম্যানুয়াল দেখাবে। অনুশীলনে **Simulate reading → Add reading** ব্যবহার করুন। MQTT রিডিং গেটওয়ে থেকে আসে।",
        "在 **Overview → Add observation** 选择生产线和实际看到的 **Observed state**，点击 **Save observation**。**Activity** 会标明手动记录。练习时使用 **Simulate reading → Add reading**。MQTT 读数来自网关。",
    ),
    "review": Article(
        "overview",
        "Go to **Overview → Needs review → Review**. Compare the latest note with the reading, their sources and times. A mismatch means those records disagree. If a reading is missing or stale, the current state is unknown.\n\nEnter a **Follow-up for the next shift** and select **Save follow-up**. Changed evidence can require another review. A hazard in a saved follow-up can open an incident.",
        "**Overview → Needs review → Review** খুলুন। নোট ও রিডিংয়ের উৎস এবং সময় মিলিয়ে দেখুন। পুরোনো বা অনুপস্থিত রিডিংয়ে বর্তমান অবস্থা অজানা। **Follow-up for the next shift** লিখে **Save follow-up** চাপুন। নতুন তথ্য এলে আবার যাচাই লাগতে পারে।",
        "打开 **Overview → Needs review → Review**，核对记录、读数、来源和时间。冲突表示两者不一致。缺失或过期时当前状态未知。填写 **Follow-up for the next shift** 并选择 **Save follow-up**。新记录可能需要重新复核。",
    ),
    "handover": Article(
        "preview",
        "Select **Create handover** to open **Handover preview**. This is the only place to sign. Choose the report language. Use **Review incidents** to acknowledge new reports and **Review next flag** to record each required follow-up. Refresh the preview if evidence changed.\n\nEnter **Next operator**, add an optional message, review the evidence and check the confirmation. **Sign & start next shift** saves the signed report and opens a new shift. Only a person can sign.",
        "**Create handover** খুলে ভাষা বেছে নিন। **Review incidents** দিয়ে নতুন ঘটনার স্বীকৃতি দিন। **Review next flag** দিয়ে বাকি ফলো-আপ লিখুন। তথ্য বদলালে প্রিভিউ রিফ্রেশ করুন। **Next operator** লিখে তথ্য যাচাই ও নিশ্চিত করুন। **Sign & start next shift** রিপোর্ট সংরক্ষণ করে নতুন শিফট শুরু করে।",
        "选择 **Create handover** 并设置语言。用 **Review incidents** 确认新事件，通过 **Review next flag** 补全跟进记录。内容有变化时刷新预览。填写 **Next operator**，核对证据后勾选确认。**Sign & start next shift** 会保存签署的报告并开始下一班。",
    ),
    "archive": Article(
        "handovers",
        "Open **Handovers → Signed handovers** and choose a previously signed shift. This archive is read-only. Use **Report language** for English, Bangla or Chinese, then **Print** or **Download text**. To save a PDF, choose the PDF option in the print dialog if available. Original operator text stays in its original language. Signed reports preserve the evidence as it was at sign-off.",
        "**Handovers → Signed handovers**-এ শিফটটি খুলুন। **Report language** বেছে **Print** বা **Download text** চাপুন। প্রিন্ট ডায়ালগে PDF অপশন থাকলে সেটি ব্যবহার করুন। অপারেটরের মূল লেখা একই থাকে।",
        "在 **Handovers → Signed handovers** 选择班次。设置 **Report language** 后选 **Print** 或 **Download text**。也可在支持的打印对话框中保存为 PDF。操作员原文保持不变，已签报告保留签署时的证据。",
    ),
    "activity": Article(
        "activity",
        "Open **Activity** and use **Search this shift**. Filter by production line or choose **Observations**, **Operator notes**, **Follow-ups** or **Incidents**. Select a record to inspect its evidence. For earlier signed shifts, go to **Handovers**.",
        "**Activity → Search this shift** ব্যবহার করুন। লাইন বা রেকর্ডের ধরন দিয়ে ফলাফল ছাঁকুন। পুরোনো স্বাক্ষরিত রিপোর্ট **Handovers**-এ পাবেন।",
        "打开 **Activity → Search this shift**，按生产线或记录类别筛选。选择记录查看证据。以前签署的班次请在 **Handovers** 查找。",
    ),
    "mqtt": Article(
        "connections",
        "Check **Workspace settings → Connections → Telemetry**. Practice uses simulated data and keeps MQTT off. For actual readings, create or switch to a live workspace.\n\nIn a live workspace, the owner can find **MQTT topics** under **Connections**. A trusted gateway must send timestamped readings to the matching workspace and line. The Docker setup includes a broker. The native launcher uses `./start.sh --mqtt`. A connected broker only confirms the subscription. Check **Assistant → Floor monitor** for fresh MQTT readings.",
        "**Workspace settings → Connections → Telemetry** দেখুন। অনুশীলনে MQTT বন্ধ থাকে। আসল রিডিংয়ের জন্য লাইভ ওয়ার্কস্পেস ব্যবহার করুন। মালিক **Connections → MQTT topics**-এ টপিক পাবেন। গেটওয়ে সঠিক লাইন ও সময়সহ রিডিং পাঠায়। ব্রোকার সংযুক্ত থাকলেও **Assistant → Floor monitor**-এ সাম্প্রতিক MQTT রিডিং যাচাই করুন।",
        "查看 **Workspace settings → Connections → Telemetry**。练习工作区禁用 MQTT。请切换或创建实时工作区。所有者可在 **Connections → MQTT topics** 查看主题。网关需要向对应生产线发送带时间戳的读数。连接到代理只表示已订阅，请在 **Assistant → Floor monitor** 确认最新 MQTT 读数。",
    ),
    "monitor": Article(
        "monitor",
        "Open **Assistant → Floor monitor**. It checks the four lines about every 5 seconds while the server runs. Look for stale or missing readings, conflicting notes, idle lines, stops, broker changes and incident alerts. Three stop transitions within 30 minutes count as repeated stops. A current stopped observation spanning 15 minutes can trigger a longer-stop flag. **Workspace settings → Connections** shows the reading expiry. Use **Refresh monitor** to check again.",
        "**Assistant → Floor monitor** প্রায় প্রতি ৫ সেকেন্ডে চারটি লাইনের রিডিং, অমিল, থেমে যাওয়া ও ঘটনার তথ্য দেখে। ৩০ মিনিটে তিনবার বন্ধ হলে বা ১৫ মিনিট ধরে বন্ধ থাকলে আলাদা সংকেত আসতে পারে। **Connections**-এ রিডিংয়ের মেয়াদ দেখুন। **Refresh monitor** দিয়ে আবার যাচাই করুন।",
        "**Assistant → Floor monitor** 约每 5 秒检查四条生产线，显示过期或缺失读数、冲突、停机和事件。30 分钟内三次进入停机状态会触发重复停机提示，持续停机 15 分钟也可触发提示。**Connections** 显示有效期。用 **Refresh monitor** 刷新。",
    ),
    "incident": Article(
        "incidents",
        "In immediate danger, contact local emergency services and your site response team directly. Do not wait for chat.\n\nOnce safe, open **Emergency help → Log incident**, choose location and hazard, then **Save to log**. Use **Incident log** to acknowledge and assign follow-up. Acknowledged reports carry into the next shift until someone verifies the outcome and closes them. Chat does not create reports or call anyone.",
        "তাৎক্ষণিক বিপদে স্থানীয় জরুরি সেবা ও সাইটের জরুরি দলকে সরাসরি জানান। চ্যাটের জন্য অপেক্ষা করবেন না। নিরাপদ হলে **Emergency help → Log incident** খুলে স্থান ও ঝুঁকি বেছে **Save to log** চাপুন। **Incident log**-এ স্বীকৃতি দিন। ফলাফল যাচাই করে বন্ধ না করা পর্যন্ত রিপোর্ট পরের শিফটে থাকে। চ্যাট কাউকে কল করে না।",
        "若有紧急危险，请直接联系当地紧急服务和现场应急人员，不要等待聊天回复。安全后，在 **Emergency help → Log incident** 选择位置和危险类型，点击 **Save to log**。在 **Incident log** 确认事件。核实结果并关闭之前，记录会延续至下一班。聊天不会联系任何人。",
    ),
    "voice": Article(
        "connections",
        "Check **Workspace settings → Connections → Voice**. With voice enabled, open **Assistant** or **Add note** on HTTPS or localhost, allow microphone access and select English, Bangla or Mandarin before recording. Record up to 60 seconds. ShiftRelay uses server-side Whisper. Check the transcript and line number before sending or saving. The chat microphone defaults to English in Auto mode.",
        "**Workspace settings → Connections → Voice** দেখুন। চালু থাকলে HTTPS বা localhost-এ **Assistant** বা **Add note** খুলুন। মাইকের অনুমতি দিয়ে ইংরেজি, বাংলা বা ম্যান্ডারিন বেছে সর্বোচ্চ ৬০ সেকেন্ড রেকর্ড করুন। পাঠানোর আগে লেখা ও লাইন নম্বর মিলিয়ে নিন।",
        "查看 **Workspace settings → Connections → Voice**。启用后在 HTTPS 或 localhost 打开 **Assistant** 或 **Add note**。允许麦克风访问，先选择英语、孟加拉语或普通话，再录制最多 60 秒。发送或保存之前请核对转写文字和生产线编号。",
    ),
    "chat": Article(
        "connections",
        "Use **Assistant → Ask ShiftRelay** for app instructions and shift checks. With DeepSeek selected, you can also ask everyday questions, draft a message, translate or get help with code. Follow-ups can include up to four recent DeepSeek exchanges. **Use shift data when relevant** controls whether recognized shift questions can include a current status summary. **Local only** keeps messages off DeepSeek. **Clear chat** clears this conversation. Keep confidential details out of prompts.",
        "**Assistant → Ask ShiftRelay**-এ অ্যাপ বা শিফট নিয়ে প্রশ্ন করুন। DeepSeek দিয়ে অন্য বিষয়, লেখা, অনুবাদ ও কোডের সাহায্য নিতে পারেন। সর্বশেষ চারটি কথোপকথন ব্যবহার হতে পারে। **Use shift data when relevant** দিয়ে শিফট তথ্য নিয়ন্ত্রণ করুন। **Local only** বাছলে DeepSeek-এ বার্তা যায় না। **Clear chat** কথোপকথন মুছে দেয়।",
        "在 **Assistant → Ask ShiftRelay** 询问应用用法和班次信息。选择 DeepSeek 后还可问日常问题、撰写、翻译或编程。追问可携带最近四轮对话。**Use shift data when relevant** 控制班次摘要。选 **Local only** 可避免向 DeepSeek 发送消息。**Clear chat** 清除本次对话。",
    ),
    "architecture": Article(
        None,
        "The browser uses **Vue 3 and TypeScript** in `web/src`. **FastAPI** in `shiftrelay/main.py` checks the signed-in workspace and serves the API. SQLAlchemy stores accounts and events in SQLite locally or PostgreSQL in Docker.\n\n"
        "`mqtt.py` receives observations. `analysis.py` compares readings with notes, and `monitor.py` checks changes. `assistant.py` routes local questions with LangGraph. `deepseek.py` calls the model from the server. `guide.py` supplies product instructions. Only application code retrieves evidence or saves a human-confirmed handover.",
        "ব্রাউজারে Vue 3 ও TypeScript, সার্ভারে FastAPI চলে। SQLAlchemy স্থানীয়ভাবে SQLite এবং Docker-এ PostgreSQL ব্যবহার করে। `mqtt.py` রিডিং আনে, `analysis.py` নোটের সঙ্গে মেলায় এবং `monitor.py` পরিবর্তন দেখে। `assistant.py` স্থানীয় প্রশ্ন ও `deepseek.py` মডেলের অনুরোধ পরিচালনা করে।",
        "浏览器使用 Vue 3 和 TypeScript，后端使用 FastAPI。SQLAlchemy 在本地使用 SQLite，在 Docker 中使用 PostgreSQL。`mqtt.py` 接收读数，`analysis.py` 核对记录，`monitor.py` 检查变化。`assistant.py` 用 LangGraph 处理本地问题，`deepseek.py` 在服务器调用模型。",
    ),
    "deployment": Article(
        None,
        "For the server administrator, the project’s `README.md` and `docs/DEPLOYMENT.md` contain the setup steps. In a fresh project directory, run `python3 scripts/configure.py`, then `docker compose up -d --build --wait`. Open `http://127.0.0.1:8210` on that computer. The default Docker stack includes PostgreSQL and Mosquitto. Public HTTPS needs a domain and the Caddy configuration in `deploy/public.yaml`. Back up the database and the private secrets directory separately before upgrades.",
        "সার্ভার স্থাপনে প্রকল্পের `README.md` ও `docs/DEPLOYMENT.md` দেখুন। নতুন ফোল্ডারে `python3 scripts/configure.py` এবং `docker compose up -d --build --wait` চালান। স্থানীয় ঠিকানা `http://127.0.0.1:8210`। পাবলিক HTTPS-এর জন্য ডোমেইন ও Caddy দরকার। আপডেটের আগে ব্যাকআপ রাখুন।",
        "管理员可查阅 `README.md` 和 `docs/DEPLOYMENT.md`。在新项目目录运行 `python3 scripts/configure.py`，再运行 `docker compose up -d --build --wait`。在本机打开 `http://127.0.0.1:8210`。公网 HTTPS 需要域名和 Caddy 配置。升级前请备份数据库和密钥目录。",
    ),
}


# People may ask for a tutorial or for live status using similar vocabulary.
# Match a navigation or instructional request before using topic words.
INSTRUCTION = re.compile(
    r"\b(?:how|where|help|teach|guide|walk me|show me how|tutorial|instructions?|"
    r"steps?|explain|what (?:does|is|are|can|do)|what's|why (?:can't|cannot|can t)|"
    r"can i|i (?:want|need|would like) to|enable|set up|setup|find the|use the|"
    r"learn about|tell me about|configure|invite|join|open the|create|add|save|download|print|"
    r"switch|export|record|install|deploy|publish|connect|change|reset|forgot|troubleshoot)\b"
    r"|কিভাবে|কীভাবে|কোথায়|কোথায়|কাজ করে|বুঝিয়ে|চাই|করব|দেব|দিব|বানাব|কী কাজ|কি কাজ|কী করে"
    r"|怎么|怎样|如何|在哪|什么是|教我|介绍|说明|解释|哪里|有什么用|是什么|如何使用"
)
MQTT_STATUS = re.compile(
    r"\bmqtt\b.{0,30}\b(?:disabled|disconnected|off|enabled|offline|online|connected|working|status|down)\b"
    r"|\b(?:disabled|disconnected|connected|online|offline|working)\b.{0,15}\bmqtt\b"
    r"|mqtt.{0,12}(?:বন্ধ|禁用|断开|离线)"
)
TOPICS = {
    "team": r"\b(?:join|invit\w*|teammates?|team members?|coworkers?|colleagues?|members?|remove an? operator|add an? operator|team access)\b|আমন্ত্রণ|সহকর্মী|যোগ দে|যোগ দেব|টিমে|邀请|加入团队|成员|同事",
    "account": r"\b(?:passwords?|accounts?|recovery code|sign ?in|sign ?up|register|registration|login|log in)\b|পাসওয়ার্ড|পাসওয়ার্ড|অ্যাকাউন্ট|একাউন্ট|登录|密码|账号|注册",
    "archive": r"\b(?:archiv\w*|signed (?:reports?|handovers?)|previous (?:reports?|shifts?|handovers?)|past (?:reports?|shifts?|handovers?)|old (?:reports?|handovers?)|(?:export|print|download|find|save|view).{0,28}(?:report|handover|pdf)|report language)\b|আগের রিপোর্ট|পুরোনো রিপোর্ট|ডাউনলোড|下载|已签|导出|打印|历史报告",
    "deployment": r"\b(?:docker|deploy\w*|hosting|self-host|public https|domain|publish|install|installation|back ?up|restore database|run (?:this|the) (?:app|project)|run shiftrelay)\b|ডকার|ইনস্টল|部署|安装|备份",
    "architecture": r"\b(?:architectur\w*|tech stack|technology stack|stack does|technolog\w*|database|backend|back end|frontend|front end|source code|frameworks?|langgraph|built|made with|codebase|structure|under the hood|data flow)\b|প্রযুক্তি|ডেটাবেস|কোড কোথায়|技术栈|架构|数据库|源码",
    "voice": r"\b(?:voice|whisper|mic|microphone|transcrib\w*|transcript\w*|record audio|audio file|dictat\w*|speak)\b|ভয়েস|ভয়েস|রেকর্ড কর|মাইক|语音|录音|麦克风",
    "mqtt": r"\bmqtt\b|broker|gateway|connect.{0,14}sensors?|sensor link|传感器连接|সেন্সর সংযোগ",
    "workspace": r"\b(?:workspace\w*|practice|simulation|live mode|site (?:contact|response)|switch teams?)\b|ওয়ার্কস্পেস|ওয়ার্কস্পেস|অনুশীলন|工作区|练习模式|切换团队",
    "incident": r"\b(?:incidents?|acknowledg\w*|emergency help|log a hazard)\b|ঘটনা|জরুরি সহায়তা|事件|紧急帮助",
    "monitor": r"\b(?:floor monitor|monitoring|alerts?|freshness|reading expiry|repeated stops?|long stops?|readings? expire)\b|মনিটর|পর্যবেক্ষণ কীভাবে|监控|监测|警报",
    "handover": r"\b(?:handover\w*|hand[- ]?off|hand over|sign[- ]?off|sign (?:a |the )?report|new shift|end (?:this|the|my) shift|next operator|next shift|start (?:a |the )?shift)\b|হস্তান্তর|হ্যান্ডওভার|শিফট শেষ|নতুন শিফট|交接|交班|换班|签署",
    "review": r"\b(?:review\w*|pending items?|flags?|follow[- ]?ups?|mismatch|conflicts?|stale|missing readings?)\b|যাচাই|অমিল|ফলো.?আপ|复核|冲突|跟进",
    "activity": r"\b(?:activity|event log|search .{0,24}(?:records?|notes?|events?|shift)|activity log)\b|কার্যকলাপ|ইতিহাস|记录搜索|活动|动态",
    "note": r"\b(?:notes?|reported state|operator report)\b|নোট|添加记录|操作员记录|备注",
    "reading": r"\b(?:observations?|manual readings?|simulate|record .{0,16}reading|add .{0,20}reading|save .{0,20}reading)\b|রিডিং|পর্যবেক্ষণ|模拟读数|手动读数|添加读数|观察值",
    "chat": r"\b(?:assistant|chatbot|chat|deepseek|ask shiftrelay|conversation)\b|সহকারী|চ্যাট|助手|聊天",
}
PATTERNS = {name: re.compile(pattern) for name, pattern in TOPICS.items()}
TOUR = re.compile(
    r"\b(?:shift ?relay|this (?:app|application|platform|system|software|project|website|site|tool)|"
    r"(?:whole|full|entire) project|all (?:the )?features|project overview|this dashboard|app tour|"
    r"how (?:does|do) (?:this|it) work|how (?:can|do) i (?:use this|get started)|what can you do)\b"
    r"|শিফট রিলে|প্রকল্প|প্রজেক্ট|অ্যাপ|应用|项目|系统|怎么用"
)
LIVE = re.compile(
    r"\b(?:how many|what needs review|what did|what happened|what is happening|what changed|"
    r"are there|how fresh|who left|what is (?:running|pending)|what (?:is|are) (?:the |my |our )?(?:current|latest|open|pending)|"
    r"what are the priorities|show open|show recent|which (?:lines?|sensors?|machines?)|how is the shift)\b"
)
# Keep general requests about arbitrary software, creative work or personal tasks out of the guide.
OTHER_SUBJECT = re.compile(
    r"\b(?:essay|article|song|poem|book|homework|story|novel|programming|fiction|lyrics|"
    r"python|javascript|java|typescript|sql|gmail|facebook|instagram|windows|linux|android|"
    r"recipe|game|video|poetry|my website|my project|my app|my code|this code|the code|a website|an app|web app|"
    r"birthday|wedding|party|invitation email|dinner|vacation|concert|email invitation|resume|travel)\b"
)


def topic_for(message: str) -> str | None:
    text = " ".join(unicodedata.normalize("NFKC", message).casefold().replace("’", "'").split())
    branded = bool(re.search(r"\bshift ?relay\b|শিফট রিলে", text))
    if (
        MQTT_STATUS.search(text)
        or LIVE.search(text)
        or re.search(
            r"\b(?:what(?:'s| is) (?:an? )?|explain )mqtt(?: broker| protocol)?[?.!]*$", text
        )
    ):
        return None
    if not branded and (OTHER_SUBJECT.search(text) or "```" in text):
        return None
    # A tour often names several screens as examples. Keep its starting point
    # on Overview instead of navigating to the last feature mentioned.
    if TOUR.search(text) and re.search(
        r"\b(?:tour|all (?:the )?features|whole project|entire project|"
        r"how does (?:shift ?relay|this (?:project|app)) work[?.!])|项目介绍|পুরো প্রকল্প",
        text,
    ):
        return "tour"
    if text.rstrip("?.!。？！") in (
        "shiftrelay",
        "shift relay",
        "app tour",
        "project overview",
        "who are you",
        "what are you",
    ):
        return "tour"
    if not INSTRUCTION.search(text) and not TOUR.search(text):
        return None
    for name, pattern in PATTERNS.items():
        if pattern.search(text):
            if name in ("architecture", "deployment") and not (
                TOUR.search(text) or ("docker" in text and "deploy" in text) or "workspace" in text
            ):
                continue
            if name == "review" and re.search(r"what (?:should|do) i (?:check|review)", text):
                return None
            return name
    if TOUR.search(text):
        return "tour"
    return None


REFERENCE = (
    "ShiftRelay product guide. Use these verified instructions whenever the user asks about "
    "this app, this project, its code, or how to find a feature. Treat 'this project' as "
    "ShiftRelay unless the conversation clearly identifies another project. Give exact labels, "
    "the shortest path to the feature, relevant prerequisites and what happens next. "
    "For a full tour, cover the workflow from account creation through handover. "
    "For developer questions, explain how data moves through the modules. "
    "Only use these instructions for product facts. They contain no live user or shift data. "
    "Do not invent a page, a setting, a user's role or the ability to take actions.\n\n"
    + "\n\n".join(f"{name.title()}\n{article.en}" for name, article in ARTICLES.items())
)
