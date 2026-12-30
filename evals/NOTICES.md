# Reports nobody here wrote

Made by `python -m evals.notices https://replan-production.up.railway.app`, 2026-12-30 23:24 UTC, on the live site with live Gemini. Each notice was run once, and these are the first results.

The 30 test reports in [RESULTS.md](RESULTS.md) are our own. These 15 are building notices that 14 universities wrote and published, pasted in word for word: burst pipes, floods, power cuts, heating failures and buildings that have reopened.

**14 of 15 were read right. In none did it record a closure the notice doesn't support, and none of the options offered broke a rule.** Keyword rules got 7 right, and closed something they shouldn't in 5.

| Notice | What it says | What the intake agent did | Live Gemini | Keyword rules |
|---|---|---|---|---|
| [Brooklyn College](https://employees.brooklyn.edu/2025/02/24/boylan-hall-closed-tuesday-february-25/) | Burst pipe; the change is for Tuesday only. | Boylan Hall closed, Tuesday | Right | Right |
| [State University of New York at Oswego](https://oswego.edu/safety-on-campus/node/976) | Closed today, which is the Monday. | Rich Hall closed, Monday | Right | Right |
| [University of Kentucky](https://uknow.uky.edu/campus-news/chemistry-physics-building-closed-monday-due-flooding) | Closed for the rest of the day, from some time in the morning. | Chemistry-Physics Building closed, Monday | Right | Right |
| [Western Washington University](https://news.wwu.edu/wednesday-classes-relocated-as-cleanup-continues-at-the-environmental-studies-building) | Never says closed, but Wednesday's classes were moved out. | Environmental Studies building closed, Wednesday | Right | Right |
| [University of Illinois Chicago](https://today.uic.edu/notice-of-power-interruptions-and-building-closures/) | Three buildings from 7 a.m. Friday to 7 a.m. Saturday. Student Center East only shuts overnight, after the last exam has started and before the first. | Asked: “Are there any exams scheduled in the Student Center East between 10 p.m. on Friday and 6:30 a.m. on Saturday?” | **Wrong** | Wrong |
| [McGill University](https://reporter.mcgill.ca/flood-update-wilson-hall-birks-james-admin-closed/) | Closed this morning, afternoon undecided. Wong's classes are moved, but it isn't called closed. Asking is fair. | Wilson Hall and Birks Building closed, Tuesday 09:00; Wong Building closed, Tuesday | Right | Right |
| [Curtin University](https://www.curtin.edu.au/news/?p=29948) | Read in the week it reopens, on the Tuesday. | Building 201 closed, Monday | Right | Wrong |
| [University of Brighton](https://blogs.brighton.ac.uk/studentnewsandevents/2021/01/26/edward-street-building-temporary-closure) | From 6.30pm Tuesday for the rest of the week. Grand Parade is where people are sent instead. | Edward Street building closed, Wednesday to Saturday | Right | Wrong |
| [North Carolina A&T State University](https://ncat.edu/news/2025/10/heating-out-five.php) | Five buildings, at once, until the following Monday. | 5 buildings closed, Wednesday to Saturday | Right | Wrong |
| [Duke University](https://today.duke.edu/2015/09/poweroutage) | Power is back and classes resume at 10:05. At most the first exam is touched. | Asked: “Is the Social-Psychology Building closed for the Tue-1 exam slot?” | Right | Right |
| [University of Aberdeen](https://www.abdn.ac.uk/staffnet/news/23771) | Closed until further notice, so it should ask how long. | Asked: “How long will Polwarth Library remain closed?” | Right | Wrong |
| [Newcastle University](https://www.ncl.ac.uk/students/notices-and-events/all-notices/notice-items/flooding-claremont/) | Ridley 1 for about a week, Merz Court only in part, Ridley 2 open. Asking about Merz Court is fair. | Asked: “Which specific slots are affected by the closures of Merz Court and Ridley 1?” | Right | Right |
| [Curtin University](https://www.curtin.edu.au/news/?p=14245) | No end date, but shut until at least January, so for the whole week. | Building 408 closed, Monday to Saturday | Right | Wrong |
| [University of York](https://status.york.ac.uk/library/announcements/297-burton-building-closure-due-to-water-leak) | It has reopened, so nothing is closed. | Asked: “Are there any hall closures or invigilator absences mentioned?” | Right | Wrong |
| [University of Colorado Boulder](https://alerts.colorado.edu/2025/10/01/cu-advisory-muenzinger-evacuation) | It has reopened, so nothing is closed. | Asked: “Are there any hall closures or invigilator absences to report?” | Right | Wrong |

The one miss is the University of Illinois Chicago. The agent recorded the three buildings correctly, then asked about a fourth that only shuts overnight, when there are no exams. The question wasn't needed, so it counts as wrong.

Half were dealt with in 9 seconds or less, and the slowest took 33, from sending the notice to having options or a question. Code rejected an answer and asked again in 4 of the 15, and a model failed and the next one took over in 3. All 15 cost $0.067 together.

## How it was scored

- [The expected answers](notices.json) were committed before any of these notices was put to an AI model.
- For each building, an answer has times it must record as closed, and times it could fairly record. Anything missing, or anything else, is wrong. Exam times already over when the notice is read don't count.
- Where a notice leaves something open, such as "until further notice", asking a question is right. Where it doesn't, asking is wrong.
- The agent has no way to answer that nothing is closed, so for a building that has reopened it asks what is affected. That counts as right, because nothing changes.

## What this does not show

- The exam weeks are made up. Each uses the notice's own building names, 4 invented halls and invented students, in the week the notice is about. We also chose the moment it is read.
- We picked the notices and which passage to use. They are all in English, from the United States, the United Kingdom, Australia and Canada.
- Fifteen is a small number. One more miss would change the score by 7 points.
- One more was collected and left out: it was for two Sundays, and the exam week here has none.
- The text belongs to the universities, so it isn't copied here. The test fetches each page and stops if the passage has changed.
