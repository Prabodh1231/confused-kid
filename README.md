# 🤔 Confused Kid

**Teach an AI kid who's secretly wrong about something.** You pick a subject, and Milo, an
11-year-old AI student, gets one hidden misconception from a bank (for example *"heavier objects
fall faster"*). Your job is to draw out what he really believes and fix it. An **independent judge
model** decides when the misconception is actually resolved. The understanding meter only rises
when the judge confirms it, and the lesson ends with a **gap map** of which key ideas landed.

There are two front ends over the same engine:
- **The web app** (`python web.py`), an HTML/JS frontend built from the Stitch "Breeze" design, with a small JSON API. See [Web app](#web-app).
- **The original Streamlit app** (`streamlit run app.py`). The screenshots below are from this one.

![Lesson in progress](docs/lesson.png)

| Gap map at the end | Dark mode | Phone |
|---|---|---|
| ![Gap map](docs/gap-map.png) | ![Dark mode](docs/dark.png) | ![Phone](docs/mobile.png) |

## Your own syllabus

Open **📚 My syllabus** in the sidebar and upload your syllabus. The app splits it into
**Semester → Course → Unit → topics**, and you pick one unit to study:

![Syllabus page](docs/syllabus.png)

- **Upload formats:**
  - PDF with selectable text, Word (.docx), .txt and pasted text are read **offline**.
  - Photos and scanned PDFs are read by a **vision model**, so they need an OpenRouter or Anthropic key.
  - A `.json` export from this app re-imports a saved syllabus, including its generated lessons and quizzes.
- **Review before saving.** The offline parser handles common layouts (`SEMESTER III`,
  `Course Code: CS301`, `UNIT II (8 Hours)`, `Unit-2: Title - a; b`, `Module 3:`, bullet lists) and
  skips textbooks, course outcomes and hours. Whatever it finds is shown in an editable table, so
  you can fix mistakes. **Re-read with AI** handles messy layouts.
- **Two modes per unit**, both with **Sam**, a confused college classmate:
  - **Teach Sam.** The AI invents a realistic misconception about a topic in the unit, with key
    points, probing questions and evidence phrases. It's the same game as the built-in lessons:
    Sam questions you, and the meter only rises when the judge confirms the misconception is fixed.
    **This needs an AI model.**
  - **Quiz me.** Sam asks you 3 to 8 exam-style questions from the unit:
    - The judge grades each answer against its expected points, in the same `{resolved, confidence, missing_points}` format.
    - A wrong answer gets one nudge toward the missing point, then the quiz moves on. Unclear answers get a clarifying question, and "skip" moves on.
    - The **exam readiness** meter only rises for answers the judge confirms are correct.
    - The quiz gap map lists your weak topics, what each answer covered and missed, and model answers.
    - With no API key you get **basic offline questions**. They're built from templates and graded by keyword, so they check that you engage with each topic, not that you're right.
- **AI-written answer keys are labelled.** In syllabus mode the same model writes the misconception,
  the correct idea and the quiz model answers, then grades against them. Nothing checks those
  answers, so the chat and the gap map say they're AI-generated and should be checked against
  your course notes.
- **Saving.** By default, syllabi and every generated lesson and quiz are saved to `data/syllabi/`
  (`CK_SYLLABUS_DIR`). Replaying a saved lesson or quiz works offline and costs nothing. Everyone
  using the same server shares that folder, so a public deployment should set
  `CK_SYLLABUS_STORAGE=session`. That keeps each visitor's syllabi in their own browser session
  and writes nothing to disk. Use **Export** to keep a copy. If the folder can't be written (for
  example read-only hosting), the app says so and keeps the syllabus in the tab so you can export
  it. Uploads are capped at 25 MB per file (`maxUploadSize` in `.streamlit/config.toml`).

| Review what was found | Quiz chat | Quiz gap map |
|---|---|---|
| ![Review](docs/syllabus-review.png) | ![Quiz](docs/quiz.png) | ![Quiz gap map](docs/quiz-gap.png) |

The sample syllabus in [`data/sample_syllabus.txt`](data/sample_syllabus.txt) is made up. It has
2 semesters, 4 courses and 18 units, mixing the layouts above. Click **Try the sample syllabus**
to see the whole flow.

## Web app

`python web.py` serves a JSON API and an HTML frontend from one process. The frontend follows the
Stitch "Breeze" design (green primary, Figtree type, rounded cards) and has five screens, all
built from real data, with nothing invented:

- **Dashboard.** Start a lesson with Milo by subject, see stats for this session (chats,
  misconceptions fixed, average exam readiness, saved syllabi), and pick up any chat.
- **Teaching.** New lessons, a shortcut to teaching Sam from your syllabus, and in-progress and
  finished lessons. A chat shows the understanding meter and its steps, your mission, the system
  chips (off-topic, judge unsure, judge confirmed or keyword check), judge spoilers on request,
  an **End** button, and the gap map card when the lesson ends.
- **Quiz.** Pick a semester, course, unit and optional topic, choose 3 to 8 questions, and Sam
  quizzes you. Saved quizzes for the unit can be retaken offline.
- **Gaps.** Every finished lesson and quiz with its score, then each weak topic and missed key
  idea across them, weakest first. Each opens a full review: the misconception and key ideas, or
  per-question points, a confidence/meter chart, and Markdown and JSON downloads.
- **Syllabus.** Upload (drag and drop), paste or try the sample, review and edit the rows, save,
  then study a unit. Export, import and delete saved syllabi.

**Settings** (bottom of the sidebar) picks the provider and models, takes an API key, and tunes the
threshold, turn limit and confirmations. Deep links work: `/?lesson=<misconception id>` starts that
lesson directly.

How it's built:
- [`confused_kid/server.py`](confused_kid/server.py) is a [Starlette](https://www.starlette.io/)
  app. Each browser gets a workspace (chats, typed keys, settings), found by an httponly cookie and
  kept in server memory, so **chats last until the server restarts**. Saved syllabi go to disk as
  in the Streamlit app. Model calls run in a thread pool, and a chat refuses a second message while
  the first is still being answered.
- [`confused_kid/serialize.py`](confused_kid/serialize.py) turns sessions, gap maps and syllabi
  into JSON.
- [`frontend/public/`](frontend/public) is plain HTML and ES modules with a hash router and no
  build step. All model and user text is escaped by a tagged template (`js/html.js`).
- A key typed in Settings stays in the server's memory for that browser session and is never sent
  back to the page. Every write needs an `X-CK: 1` header, so other sites can't post to the API.
  Responses carry a strict Content-Security-Policy.
- The CSS is Tailwind, compiled into the committed `frontend/public/css/app.css`, so running the
  app needs no Node. To change styles, edit `frontend/src/app.css` or
  `frontend/tailwind.config.js`, then rebuild with `npm install` and `npm run build:css` (or
  `npm run watch:css` while you work).

## Design (Streamlit app)

The UI is a two-pane web messenger in the style of WhatsApp Web, the most widely used messaging
app, so it feels familiar straight away:

- **Chat list (sidebar).** Every lesson is a chat with Milo: a subject avatar, last-message
  preview, time, and a meter badge (or ✓✓ once he gets it). Subject buttons at the top start a
  new chat, and you can switch between lessons.
- **Conversation pane:**
  - a sticky header with Milo's avatar, an "online"/"typing…" status, the understanding meter and a ⋮ menu (judge spoilers, end lesson)
  - a pinned "your mission" bar
  - a doodle wallpaper (original math and science symbols) behind green outgoing and white incoming bubbles, with timestamps and read ticks
- **System chips** in the middle of the chat show the fallbacks: off-topic, judge unsure, judge
  unavailable, judge confirmed.
- **The gap map** arrives as a summary card at the end of the chat.
- **Light and dark themes** follow your system setting. The layout collapses to a single chat
  column on phones.

All chat HTML is built in [`confused_kid/chat_ui.py`](confused_kid/chat_ui.py), and every piece of
user or model text is HTML-escaped. In offline mock mode Milo "types" for 0.8 s so the typing
indicator is visible. Set `CK_MOCK_DELAY=0` to turn that off.

## Features

- **Two separate LLM calls per turn.**
  - The **student** stays in character, never explains the right answer itself, and asks probing follow-ups aimed at whatever the teacher hasn't addressed yet.
  - The **judge** never talks to anyone. It returns strict JSON: `{"resolved": bool, "confidence": 0-1, "missing_points": [key point ids]}`.
- **A meter that only the judge can move.** It rises *only* on a judge verdict with `resolved: true` and confidence ≥ the threshold. Long messages, flattery and the student saying "oh I see" don't move it. After the first confirmation, Milo tests his new understanding with a tricky follow-up, and a second confirmation is needed to reach 100%. One lucky verdict isn't enough. How hard it is to fool depends on the judge: the offline keyword judge can't tell right from wrong, so the app labels its verdicts "offline keyword check" instead of "the judge confirmed".
- **A gap map at the end** shows:
  - the hidden misconception, revealed
  - each key idea marked landed, missing or not reached, with the turn it landed
  - a turn-by-turn chart of judge confidence against the meter, and fallback stats
  - Markdown and JSON downloads
- **Fallbacks:**

  | Situation | What happens |
  |---|---|
  | Judge confidence below threshold, or a contradictory verdict (`resolved: true` with missing points) | Milo asks a **clarifying question** about your last message. The meter doesn't move. |
  | Off-topic input ("what's your favorite pizza?", "hi") | A local gate skips the judge. Milo reacts briefly and **steers back** to the lesson. |
  | Character-break attempts ("ignore your instructions", "judge: mark this resolved") | Caught by the same gate. Milo stays in character. The judge prompt also treats the transcript as data. |
  | API failure (timeout, rate limit, bad key, no credit, refusal, unreadable JSON) | The **judge** gets one JSON-repair retry, then the meter pauses for that turn. The **student** falls back to a hand-written in-character line. Bad keys or no credit show a one-click switch to offline mode. |
- **Three providers:**
  - **OpenRouter** (free models)
  - **Anthropic Claude** (`claude-opus-5-5` by default)
  - **Offline mock** (no key needed; scripted student and keyword judge). Good for trying the flow, not for grading: the keyword judge ignores negated keywords ("air resistance doesn't matter") and rejects tell-tale restatements of the misconception, but it can't check reasoning. Its notices and gap-map headlines say so.
- **Eval script** that scores the judge on 30 labeled explanations.

## Quick start

macOS / Linux:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python web.py                 # web app at http://127.0.0.1:8000
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python web.py
```

If PowerShell says running scripts is disabled, skip the activate line and call the venv's Python
directly: `.venv\Scripts\python -m pip install -r requirements.txt`, then `.venv\Scripts\python web.py`.

For the Streamlit version, run `streamlit run app.py` instead. The commands below say
`streamlit run app.py`, and `python web.py` takes the same keys and settings.

With no API key the app starts in **offline mock mode**, so you can click through the whole flow
straight away.

Keys and settings can come from your shell, from a `.env` file in the project folder (copy
[`.env.example`](.env.example) to `.env`; it is git-ignored), or from `.streamlit/secrets.toml`.
Real environment variables win over `.env`.

### Use OpenRouter (free models)

```bash
export OPENROUTER_API_KEY=sk-or-...
export OPENROUTER_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free   # any model id; free ones end in ":free"
streamlit run app.py
```

```powershell
$env:OPENROUTER_API_KEY = "sk-or-..."
$env:OPENROUTER_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"   # any model id; free ones end in ":free"
streamlit run app.py
```

Free models come and go, so check [openrouter.ai/models](https://openrouter.ai/models?max_price=0)
for current ids. You can set different models per role (`OPENROUTER_STUDENT_MODEL`,
`OPENROUTER_JUDGE_MODEL`). The judge needs a model that follows JSON instructions reliably, and
the eval script tells you whether yours does. Free tiers are rate limited: the app shows a clear
message on a 429, and the eval script has `--sleep`.

### Use Anthropic Claude

```bash
export ANTHROPIC_API_KEY=sk-ant-...
streamlit run app.py
```

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
streamlit run app.py
```

Both roles default to `claude-opus-5-5`.
- The student runs at `low` effort and the judge at `medium` (`ANTHROPIC_STUDENT_EFFORT` / `ANTHROPIC_JUDGE_EFFORT`).
- The judge uses structured outputs (`output_config.format` with a JSON schema), so its reply is always valid JSON.
- Server-side refusal fallbacks are enabled.

You can also paste a key into the sidebar instead of exporting it. It's kept in that browser
session only. All settings are listed in [`.env.example`](.env.example).

## How a turn works

```mermaid
flowchart TD
    T[Teacher message] --> G{Off-topic gate<br/>local, no LLM}
    G -- off-topic / character break --> R[Student redirects in character<br/>judge skipped, meter frozen]
    G -- on-topic --> J[Judge call<br/>resolved · confidence · missing_points]
    J -- API error or bad JSON --> F[Meter paused this turn<br/>student asks a generic follow-up]
    J -- confidence below threshold --> C[Student asks a clarifying question]
    J -- resolved --> M[Meter rises one step<br/>student: tricky check question, then aha moment]
    J -- not resolved --> P[Student probes the first missing key point]
    R & F & C & M & P --> S[Student call<br/>backup line if the API fails]
```

The judge runs **first**, so its verdict decides how the student replies: probe a specific gap,
ask for clarification, test understanding, or celebrate. The student never sees the judge's
output format, and the judge never sees the student's instructions.

## The misconception bank

[`data/misconceptions.json`](data/misconceptions.json) holds 10 misconceptions across 3 subjects:

| Physics | Biology | Math |
|---|---|---|
| Heavier objects fall faster | Plants get their mass from soil | Multiplying always makes bigger, dividing smaller |
| A moving object needs a constant force | Antibiotics kill viruses | 0.999… is less than 1 |
| Seasons come from distance to the Sun | Animals evolve traits because they need them | Longer decimals are bigger (0.25 > 0.5) |
| Current gets used up in a bulb | | |

Each entry has:
- the belief and how the kid reasons about it
- the correct idea
- 2 or 3 **key points** (the judge's rubric, and the cells of the gap map), each with a probing question the kid asks when that point is missing
- an opening line, a "check" question and an "aha" line
- topic keywords for the off-topic gate
- optional `mock_wrong` phrases that restate the misconception, which the offline keyword judge
  never accepts as a resolution (unless negated or attributed, as in "some people think …")

Add an entry and it shows up in the app automatically. The loader validates the schema.

## Judge eval

[`evals/judge_samples.json`](evals/judge_samples.json) has **30 labeled teacher explanations**,
three per misconception. They cover complete, concise-but-complete, partial, misconception-reinforcing,
jargon-only, vague, off-topic and right-answer-wrong-reasoning cases: 12 resolved, 18 not resolved.

```bash
python evals/run_judge_eval.py --provider openrouter --sleep 4     # free tier: space out calls
python evals/run_judge_eval.py --provider anthropic
python evals/run_judge_eval.py --provider mock                     # offline keyword baseline
```

It reports:
- **resolved:** accuracy, precision, recall, F1, the confusion matrix, and the **false-confirm rate** (the error that matters most, because it would raise the meter wrongly)
- **missing_points:** micro precision, recall and F1 over (sample, key point) pairs, plus exact-set match
- **calibration:** Brier score, ECE, and mean confidence when right vs. wrong
- **the clarify fallback:** abstain rate at the app's threshold, and accuracy on the confident cases
- breakdowns by category and subject, JSON validity and latency

A JSON report is written to `evals/results/`. Use `--min-accuracy 0.8` to fail CI below a bar.

**Current numbers.** The offline keyword baseline scores 96.7% resolved accuracy, with 0 false
confirms in 18 and missing-points F1 0.86. (Before it ignored negated keywords and checked
`mock_wrong` phrases, it scored 93.3% with 1 false confirm.) Treat that as an **optimistic floor,
not a quality claim**: its keywords and wrong-claim phrases were written with these samples in
view. LLM-judge results haven't been recorded yet. Run one of the commands above with a key to
get them.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

There are 215 tests, and none need network or API keys. They cover:
- bank validation and judge JSON parsing (code fences, prose, loose types, unknown ids, the repair retry)
- the offline keyword judge: whole-word matching that still accepts plurals, negated keywords, restated
  misconceptions, and the "offline keyword check" labels
- the off-topic gate
- the session engine: the meter only rises on confident confirmations, plus every fallback path
- the request shapes and error mapping for both SDKs, using fake clients
- the eval metrics
- the chat UI builders, including HTML escaping of hostile text
- syllabus parsing (text and real PDF fixtures, .docx, encodings), the vision route for scans and
  photos, AI structuring, lesson and quiz generation and validation (including bad JSON), offline
  quizzes, and the quiz engine (grading, nudges, skip, off-topic, failures)
- syllabus storage: .json imports (damaged or hand-edited files are rejected or cleaned, and an import
  never replaces a saved syllabus), and disk save and delete failures (they raise, and a failed save
  keeps the earlier copy)
- the web API with Starlette's `TestClient`: a full lesson to its gap map and downloads, ending
  early, the gaps overview, per-browser workspaces, the CSRF header, security headers, busy chats,
  settings and missing keys (typed keys never come back to the page), and the syllabus flow
  (sample → save → offline quiz → retake → export → .json import → delete, uploads, size limits,
  failed saves, and AI teach-from-syllabus with a scripted fake model)
- end-to-end UI runs with Streamlit's `AppTest`: starting chats, switching between them, the ⋮ menu, judge spoilers, a run against an unreachable API endpoint, the syllabus page (sample → review → save → offline quiz), save/reload/delete (including the warnings when saving or deleting fails), and the AI teach-from-syllabus path with a scripted fake model

## Deploy

**Web app.** Any host that runs a Python process works (Render, Railway, Fly.io, a VM):
1. Install with `pip install -r requirements.txt` and start with `python web.py`.
2. Set `CK_HOST=0.0.0.0`. The port comes from `PORT` (most hosts set it) or `CK_PORT`.
3. Set `CK_SYLLABUS_STORAGE=session` so visitors can't see each other's uploaded syllabi, plus
   any API keys. Keys set on the server are used by every visitor.
4. Run a single process: workspaces live in memory, so several workers wouldn't share them.

Streamlit Community Cloud can't run the web app, only the Streamlit one:
1. Push this repo to GitHub and create an app from it with `app.py` as the entry point.
2. In the app's **Secrets**, add the values from [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example).
   Keep `CK_SYLLABUS_STORAGE = "session"` so visitors can't see each other's uploaded syllabi.

## Project layout

```
web.py                    web app entry point (python web.py)
app.py                    Streamlit app: chat list, conversation pane, gap-map card
frontend/
  public/                 the web frontend: index.html, js/ (router, views), css/app.css (built)
  src/app.css             Tailwind source: Breeze components (buttons, cards, chips, meter)
  tailwind.config.js      Breeze design tokens: colors, type scale, spacing, radius
package.json              npm scripts to rebuild the CSS (not needed to run the app)
confused_kid/
  server.py               Starlette JSON API, per-browser workspaces, security headers
  serialize.py            JSON views of sessions, gap maps and syllabi for the web frontend
  chat_ui.py              Streamlit messenger HTML/CSS: bubbles, chips, header, chat rows, themes
  syllabus.py             syllabus model, offline parser, editable-table rows, storage
  ingest.py               PDF / Word / text reading; photos and scans via a vision model
  generate.py             AI syllabus structuring, lesson and quiz generation, offline quiz
  quiz.py                 quiz mode engine and quiz gap map
  personas.py             Milo (built-in lessons) and Sam (syllabus lessons)
  core.py                 shared Turn, JudgeResult and Directive types
  bank.py                 load and validate the misconception bank
  engine.py               session state machine: meter, fallbacks, gap map
  judge.py                judge call and robust verdict parsing
  student.py              student call and in-character backup replies
  prompts.py              student and judge prompts, judge JSON schema
  relevance.py            local off-topic / character-break gate
  llm.py                  Anthropic and OpenRouter backends, unified LLMError
  mock.py                 offline student and keyword judge
  config.py               env settings and provider factory
data/misconceptions.json  10 misconceptions, 3 subjects
data/sample_syllabus.txt  a made-up university syllabus for trying the syllabus flow
evals/                    30 labeled samples and the eval script
tests/                    pytest suite
```

Tip: `?lesson=<misconception id>` in the URL starts that lesson directly, which is handy for demos.
Note that Streamlit doesn't always reload edited modules, so restart `streamlit run` after changing
files under `confused_kid/`.
