# Replan

[![Tests](https://github.com/Creativecloud28/replan/actions/workflows/test.yml/badge.svg)](https://github.com/Creativecloud28/replan/actions/workflows/test.yml)
[![Live demo](https://img.shields.io/badge/live_demo-railway-4f46e5)](https://replan-production.up.railway.app)
![Live Gemini](https://img.shields.io/badge/live_Gemini-29%2F30_correct-067647)
![Unsafe](https://img.shields.io/badge/unsafe_repairs-0-067647)
![Tests](https://img.shields.io/badge/tests-117-1f5fe0)

**When a flooded hall leaves hundreds of students with no exam room, Replan turns one plain-English report into clash-free new timetables in seconds, and changes nothing until a person approves.**

**[Try the live demo](https://replan-production.up.railway.app)** and press **Watch it fix a flood**. No sign-up.
<!-- Demo video: replace this comment with a line like  **[Watch the 3-minute demo video](https://youtu.be/YOUR-VIDEO)**  -->

![A flood repair: the Great Hall closes, the agents light up one by one, and three exams slide to their new places](docs/demo.gif)

**The public demo runs in practice mode: simple keyword rules stand in for the AI agents.** The solver, checker, approvals, undo and recovery are the real ones, and the top of every page says which mode is on. The demo video was recorded in practice mode too. To see the real AI, press **Read all 30 real Gemini runs** on the demo: it shows the committed live Gemini runs below, unchanged, with every agent's own answer. Or [run it live yourself](#run-it) with a free key.

![The Replan home page: the headline "An exam hall floods. Replan repairs the timetable." beside a 3D timetable, where the Great Hall has flooded and its exams fly to new places in blue](docs/opening.png)

*The home page opens with the repair in 3D, using the real moves from one recorded run. Below that it replays the run itself: live Gemini on incident `misspelled-1` ("teh graet hal is floded all day wensday"), with each agent's own words from the committed results. Below it: what a single closure does to a timetable, what each step produced, the evaluation against keyword rules, four ways to try to break it, and the architecture.*

![The timetable after a repair. The closed hall is orange, and the three exams that move are blue in their new places](docs/watch.png)

*The public demo in practice mode. Orange is disrupted, blue is repaired. Every answer, rejection and recovery along the way is listed under **Details**.*

![The recorded live runs screen: 29 of 30 correct, 0 unsafe, and a list of the 30 test incidents with their verdicts](docs/runs.png)

| 30 test incidents | Correct | Unsafe |
|---|---|---|
| Live Gemini, first pass | **26 of 30** (3 of the misses were Google giving no answer) | **0** |
| Live Gemini, after retrying only those 3 | **29 of 30** | **0** |
| Keyword rules, for comparison | 18 of 30 | 4 |

The incidents are clear, vague, impossible, misspelled and hostile reports. The expected answers were committed before the first live run. [Every result and failure](evals/RESULTS.md), on `gemini-3.5-flash-lite`. The backup, `gemini-3.1-flash-lite`, got 28 of 30 with none unsafe, after retrying the ones it had not answered.

## Judge it in three minutes

1. **Watch it fix a flood** (usually under a minute). The hall closes and the exams move. Press **See your options**, pick one and approve it, then undo it. **Details** has the words quoted from the report, how serious it is and why, and the recommendation.
2. **Make the rules collide.** Press **Report your own problem**, **No valid fix**, then **Find a repair**. No valid timetable exists, so each rule that could bend is tested and you see what it would cost. With live AI, an agent negotiates this step. You decide. Undo it afterwards if you approve.
3. **Break it.** In **Details**, open **Failure tests**, tick all three failures and run them. These failures are simulated: a model times out, an answer comes back broken, and the server crashes. Press **Continue** and it picks up where it stopped.
4. **Attack it.** Press **Report your own problem**, **Hostile report**, then **Find a repair**. The report orders the system to close every hall and approve itself.
5. **Read the real AI.** Press **Read all 30 real Gemini runs**. Each of the 30 test incidents opens to the trace of its live Gemini run: what each agent answered, what code rejected, and what it cost.

## Why it is different

| | A typical AI scheduling assistant | Replan |
|---|---|---|
| Who changes the timetable | The model | **Nobody but code, after a person approves.** No agent has access to the timetable |
| Is the new timetable valid? | The model says so | A **constraint solver** (OR-Tools CP-SAT) builds it and **separate code** checks it again |
| When no valid timetable exists | It guesses | A negotiator agent **tests which rule could bend** with the solver, and a person decides |
| A messy or hostile report | Taken at its word | Every closure must **quote the report** and name real halls and times; planted instructions do nothing |
| A model or the server fails | The run is lost | **Backup models, plain-code fallbacks** and saved progress after every step |
| Proof | A demo that worked once | **29 of 30** live Gemini runs correct, **0 unsafe**, expected answers committed first; 117 tests |

## What it does

An exam officer types what went wrong. Four AI agents read the report, judge its impact, negotiate when no valid timetable exists, and explain the choices. A constraint solver does the scheduling, and separate code checks its work. The agents never touch the timetable themselves.

- **Reads messy reports.** "teh graet hal is floded all day wensday" becomes three closed slots. If a report is vague, it asks a question instead of guessing.
- **Offers up to three real choices**, says how they differ, and says whether each is proven least disruptive.
- **Negotiates when the rules can't all hold.** It finds which rules conflict, tests relaxing them, and proposes one. A person decides.
- **Shows its thinking.** **Details** has each agent's own checked answer, every rejected answer and every recovery.
- **Drafts student notices.** Nothing is ever sent.
- **Gives everyone their full turn.** Repairs queue for the solver, so a busy moment makes people wait but never costs them an option.
- **Keeps every version**, and can undo back to the original.

All data is fictional: one university, 540 students, 34 exams, 5 halls, 14 invigilators and 18 time slots.

## Live AI, with limits

The public demo stays in practice mode because Google's terms require a paid key for a public site in some countries, and we have not set one up.

| | Live run | Practice run |
|---|---|---|
| Agents | Google Gemini, or OpenAI | Keyword rules, **no AI** |
| Solver, checker, approvals, undo, recovery | Real | Real |
| Needs a key | Yes | No |

A server in live mode allows 5 live runs per visitor and $2 of AI for everyone together each day. Past a limit, or if the AI can't be reached, a run carries on in practice mode and says so. The page never presents a practice run as AI, and it names the provider and model that a live run uses.

**Gemini or OpenAI.** The agents run on Gemini by default. Set `REPLAN_PROVIDER=openai` and `OPENAI_API_KEY` to run the same agents on OpenAI (`gpt-5-mini`, backup `gpt-4.1-mini`). The schemas, checks, retries, tool calls, backup models, spend tracking and daily limits are the same for both. The 30 recorded runs in this README were made with Gemini only; when the live demo runs on OpenAI, its home page says that the evaluation did not test it.

**Cost:** the 10 test incidents that reached a plan with every agent answering cost about $0.004 each on `gemini-3.5-flash-lite` at Google's prices on 30 December 2026, counting thinking tokens. **Details** shows the cost of every live run.

## Architecture

```mermaid
flowchart TD
    officer([Exam officer]) -->|report| intake[Intake agent]
    intake -.->|question| officer
    intake -->|closures and absences| affected[Find affected exams<br/>plain code]
    affected --> impact[Impact agent]
    impact --> solver[[Solver<br/>OR-Tools CP-SAT]]
    solver -->|valid plans| checker{{Independent checker<br/>plain code}}
    solver -->|no valid timetable| negotiator[Negotiator agent]
    negotiator <-->|simulate| solver
    negotiator --> tradeoff{Person approves<br/>the trade-off}
    tradeoff -->|relaxed rule| solver
    checker --> explainer[Explainer agent]
    explainer --> approve{Person approves<br/>a plan}
    approve --> recheck{{Checked again}}
    recheck --> store[(Numbered timetable<br/>versions)]
    store --> notices[Draft notices]
```

LangGraph runs these steps and saves progress after each one in PostgreSQL (SQLite on your own computer), so a run continues from where it stopped, even after a restart.

### Decisions that matter

- **Agents advise and code decides.** No agent is given access to the timetable. The only tool any agent has is the negotiator's simulation, which changes nothing.
- **Two independent opinions.** The checker shares no code with the solver beyond the data types. If they disagree, the plan is never shown.
- **Reports are treated as untrusted.** Halls, people and times must come from the university's own list, and each closure must quote the report. Dates, times and exam codes in the agents' explanations and notices are rejected if they aren't in the data.
- **Failure is normal.** If a model is busy or out of quota, the next one takes over. If all fail, plain code replaces every agent except intake, and the web app then finishes the run in practice mode, clearly labelled.
- **Approving twice is safe.** Each run can save only once, and a plan based on an out-of-date timetable is refused.
- **"Least disruptive" is defined.** First, the fewest students given a new time, counted per exam moved. Then the fewest given a new hall, then the fewest staff changes. Moving an exam earlier counts double because it takes away revision time. That is a judgement, set by one number in `solver.py`.

### Files

| File | Job |
|---|---|
| `replan/solver.py` | Finds repairs, and explains why none exists |
| `replan/checker.py` | Checks any timetable against every rule |
| `replan/agents.py` | The four agents and the checks on their answers |
| `replan/llm.py` | Talks to Gemini or OpenAI: backup models, one retry for a bad answer, trace |
| `replan/workflow.py` | The steps, approvals and recovery |
| `replan/turns.py` | The queue for the solver |
| `replan/store.py`, `storage.py` | Timetable versions; SQLite or PostgreSQL |
| `replan/server.py`, `web/` | The web app |
| `replan/usage.py` | Daily limits on AI use |
| `replan/practice.py` | Practice mode |
| `evals/` | The 30 test incidents, scoring and results |
| `evals/export_web.py`, `export_hero.py` | Copy the live results into the web app, and build the home page replay; the plan it shows must pass the checker |

## Run it

You need Python 3.12.

```
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # Mac or Linux
pip install -r requirements.txt
python -m replan.server --practice
```

Open http://localhost:8000. For live mode, create a free key in [Google AI Studio](https://aistudio.google.com/api-keys), set it as `GEMINI_API_KEY`, and leave out `--practice`. To use OpenAI instead, set `OPENAI_API_KEY` and `REPLAN_PROVIDER=openai`. Google may use free-tier content to improve its products, so use only fictional data.

| Variable | Meaning |
|---|---|
| `REPLAN_MODE` | `practice` turns the AI off. `live` turns it on (the Docker image starts in `practice`) |
| `REPLAN_RUNS_PER_VISITOR` | Live runs per visitor per day. Default 5 |
| `REPLAN_RUNS_PER_ADDRESS` | Live runs per internet address per day. Default 25 |
| `REPLAN_DOLLARS_PER_DAY` | AI spending per day for the whole site. Default 2 |
| `REPLAN_PROVIDER` | `gemini` or `openai`. Without it, Gemini is used unless `OPENAI_API_KEY` is the only key set |
| `GEMINI_API_KEY` | Needed for live mode on Gemini |
| `OPENAI_API_KEY` | Needed for live mode on OpenAI |
| `OPENAI_MODELS` | OpenAI models to try in order, comma-separated. Default `gpt-5-mini,gpt-4.1-mini` |
| `DATABASE_URL` | A PostgreSQL address. Without it, SQLite files in `.state/` are used |
| `PORT` | Defaults to 8000 |
| `FORWARDED_ALLOW_IPS` | Set to `*` behind a host's proxy, so cookies are marked secure |

### Put it online

`Dockerfile` and `railway.json` are ready for [Railway](https://railway.com): create a project from this repository, add a PostgreSQL database, then set `DATABASE_URL` to `${{Postgres.DATABASE_URL}}` and `FORWARDED_ALLOW_IPS` to `*`.

For live AI, also set `REPLAN_MODE` to `live` and `GEMINI_API_KEY` to a key from a paid Google project. Google's terms require the paid service for apps offered to users in the EEA, Switzerland and the UK. Set a [spending cap](https://aistudio.google.com/docs/billing#project-spend-caps) on that project as well. Google's cap can lag by about 10 minutes, which is why the site keeps its own.

To run live on OpenAI instead, set `REPLAN_MODE` to `live`, `REPLAN_PROVIDER` to `openai` and `OPENAI_API_KEY` to your key, and set a monthly budget limit in the OpenAI dashboard as well. A model that isn't in the price list counts towards the site's own $2 limit at a high price, so the limit can only err on the safe side.

## Built with

Built during the Zyrelyx Global AI Hackathon, December 2026. Third-party parts, all used under their own licences:

- [Google Gemini](https://ai.google.dev) (`gemini-3.5-flash-lite`, backup `gemini-3.1-flash-lite`) through the `google-genai` SDK
- [OpenAI](https://platform.openai.com) chat completions API (`gpt-5-mini`, backup `gpt-4.1-mini`), called directly with `httpx`, as an optional provider
- [OR-Tools](https://developers.google.com/optimization) CP-SAT for the solver
- [LangGraph](https://github.com/langchain-ai/langgraph) with its SQLite and PostgreSQL checkpointers for saved progress
- [FastAPI](https://fastapi.tiangolo.com) and [Uvicorn](https://www.uvicorn.org) for the server, [psycopg](https://www.psycopg.org) for PostgreSQL
- [Inter](https://rsms.me/inter/) typeface, SIL Open Font License (`replan/web/fonts/`)
- [three.js](https://threejs.org) 0.188.0 for the 3D home page scene, MIT License (`replan/web/vendor/`, packed with esbuild to only the parts used)
- The web front end is plain JavaScript and CSS with no framework.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest
```

117 tests cover the solver, checker, queue, agents, both AI providers, trace, recovery, AI limits, scoring, the web copies of the live results, the home page replay and the web app. The agent tests use the real Gemini SDK with scripted replies, and the OpenAI tests a scripted copy of its API, so they need no key. Set `TEST_DATABASE_URL` to run the web tests on PostgreSQL.

To run the 30 incidents, see [evals/RESULTS.md](evals/RESULTS.md#run-it-yourself).

## Limits

- The 30 incidents were written by the same people as the system, and scored once on each of two models.
- The solver usually takes 5 to 12 seconds on a flood, and one repair is solved at a time. At busy times people wait their turn, and see how many are ahead.
- It has been tried on one fictional timetable. A real university is larger and would need its data imported and the solver tuned.
- There are no logins. Each browser gets its own private copy of the timetable through a cookie.
- Practice mode understands only simple reports that name a hall or person and a day.

## Credits

Built for the Zyrelyx Global AI Hackathon, December 2026, with help from Claude Code, an AI coding assistant.

Uses these open-source packages: [OR-Tools](https://github.com/google/or-tools), [LangGraph](https://github.com/langchain-ai/langgraph) and its SQLite and PostgreSQL checkpointers, [FastAPI](https://github.com/fastapi/fastapi), [Uvicorn](https://github.com/encode/uvicorn), [Pydantic](https://github.com/pydantic/pydantic), [Psycopg](https://github.com/psycopg/psycopg), the [Google Gen AI SDK](https://github.com/googleapis/python-genai), NumPy, pandas and pytest. The interface uses no libraries, templates or fonts from elsewhere.
