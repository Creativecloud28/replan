# Replan

**When an exam hall floods on Wednesday, Replan repairs the timetable by finding the change that disrupts the fewest students, and a person approves it before anything is saved.**

**[Try the live demo](https://replan-production.up.railway.app)** (practice mode, so no AI: see [Two modes](#two-modes))

An exam officer types what went wrong in plain English. Four AI agents read the report, judge its impact, negotiate when no valid timetable exists, and explain the choices. A constraint solver does the scheduling, and separate code checks its work. The agents never touch the timetable themselves.

All data is fictional: one university, 540 students, 34 exams, 5 halls, 14 invigilators and 18 time slots.

## What it does

- **Reads messy reports.** "Burst pipe, the Great Hall is shut all day Wednesday" becomes three closed slots. If a report is vague, it asks a question instead of guessing.
- **Offers up to three real choices**, each shown on the timetable before you decide, and says whether each is proven least disruptive.
- **Negotiates when the rules can't all hold.** It finds which rules conflict, simulates relaxing them, and proposes one. A person decides.
- **Drafts student notices.** Nothing is ever sent.
- **Keeps every version**, and can undo back to the original.
- **Survives failures.** Tick a box to make the model time out, answer badly, or crash the server mid-run, then watch it recover.

## Two modes

| | Practice (the public demo) | Live |
|---|---|---|
| Agents | Keyword rules, **no AI** | Google Gemini |
| Solver, checker, approvals, undo, recovery | Real | Real |
| Needs a key | No | Yes, a free one |

The public demo runs in practice mode, and the page says so. This protects a small free quota, and Google's terms require its paid service for apps offered to users in the EEA, Switzerland and the UK. To see the agents think, run it yourself in live mode.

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
- **Failure is normal.** If a model is busy or out of quota, the next one takes over. If all fail, plain code replaces every agent except intake, where the run pauses and can be continued.
- **Approving twice is safe.** Each run can save only once, and a plan based on an out-of-date timetable is refused.
- **"Least disruptive" is defined.** First, the fewest students given a new time, counted per exam moved. Then the fewest given a new hall, then the fewest staff changes. Moving an exam earlier counts double because it takes away revision time. That is a judgement, set by one number in `solver.py`.

### Files

| File | Job |
|---|---|
| `replan/solver.py` | Finds repairs, and explains why none exists |
| `replan/checker.py` | Checks any timetable against every rule |
| `replan/agents.py` | The four agents and the checks on their answers |
| `replan/llm.py` | Talks to Gemini: backup models, one retry for a bad answer, trace |
| `replan/workflow.py` | The steps, approvals and recovery |
| `replan/store.py`, `storage.py` | Timetable versions; SQLite or PostgreSQL |
| `replan/server.py`, `web/` | The web app |
| `replan/practice.py` | Practice mode |

## Run it

You need Python 3.12.

```
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # Mac or Linux
pip install -r requirements.txt
python -m replan.server --practice
```

Open http://localhost:8000. For live mode, create a free key in [Google AI Studio](https://aistudio.google.com/api-keys), set it as `GEMINI_API_KEY`, and leave out `--practice`. Google may use free-tier content to improve its products, so use only fictional data.

| Variable | Meaning |
|---|---|
| `REPLAN_MODE` | `practice` turns the AI off |
| `GEMINI_API_KEY` | Needed for live mode |
| `DATABASE_URL` | A PostgreSQL address. Without it, SQLite files in `.state/` are used |
| `PORT` | Defaults to 8000 |
| `FORWARDED_ALLOW_IPS` | Set to `*` behind a host's proxy, so cookies are marked secure |

### Put it online

`Dockerfile` and `railway.json` are ready for [Railway](https://railway.com): create a project from this repository, add a PostgreSQL database, then set `DATABASE_URL` to `${{Postgres.DATABASE_URL}}` and `FORWARDED_ALLOW_IPS` to `*`.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest
```

80 tests cover the solver, checker, agents, recovery and web app. The agent tests use the real Gemini SDK with scripted replies, so they need no key. Set `TEST_DATABASE_URL` to run the web tests on PostgreSQL.

## Limits

- It has been tried on one fictional timetable. A real university is larger and would need its data imported and the solver tuned.
- There are no logins. Each browser gets its own private copy of the timetable through a cookie.
- Practice mode understands only simple reports that name a hall or person and a day.

## Credits

Built for the Zyrelyx Global AI Hackathon, December 2026, with help from Claude Code, an AI coding assistant.

Uses these open-source packages: [OR-Tools](https://github.com/google/or-tools), [LangGraph](https://github.com/langchain-ai/langgraph) and its SQLite and PostgreSQL checkpointers, [FastAPI](https://github.com/fastapi/fastapi), [Uvicorn](https://github.com/encode/uvicorn), [Pydantic](https://github.com/pydantic/pydantic), [Psycopg](https://github.com/psycopg/psycopg), the [Google Gen AI SDK](https://github.com/googleapis/python-genai), NumPy, pandas and pytest. The interface uses no libraries, templates or fonts from elsewhere.
