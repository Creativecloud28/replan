# Does the reviewer agent catch misreadings?

Made by `python -m evals.reviewer https://replan-production.up.railway.app` on the live site with live Gemini, on the real notices in [NOTICES.md](NOTICES.md). The method was committed before the first run.

The solver can't notice that a report was misread. It would repair the wrong day perfectly, and the checker would pass it. So a second agent reads every report too, and may object. To test it, code changed the first agent's answer after it had been given: the wrong day, the wrong building, something left out, or one building too many. The reviewer isn't told.

**Of 17 planted mistakes it was able to answer about, it objected to 17. 17 were then put right. In 1 more, no AI model answered it, and the page said the reading was not checked. With nothing planted, it objected to 1 of the 11 readings it looked at.**

## With a mistake planted, first pass

2026-12-30 23:53 UTC. 18 runs, two kinds of mistake for each notice whose closures are plain. A mistake was planted in 13. The reviewer answered in 12, objected in 12, and 12 were put right.

| Notice | Planted mistake | Did the reviewer object? | How it ended |
|---|---|---|---|
| [Brooklyn College](https://employees.brooklyn.edu/2025/02/24/boylan-hall-closed-tuesday-february-25/) | The wrong day | Yes | Put right |
| [Brooklyn College](https://employees.brooklyn.edu/2025/02/24/boylan-hall-closed-tuesday-february-25/) | The wrong building | Yes | Put right |
| [State University of New York at Oswego](https://oswego.edu/safety-on-campus/node/976) | Something left out | Yes | Put right |
| [State University of New York at Oswego](https://oswego.edu/safety-on-campus/node/976) | One building too many | Yes | Put right |
| [University of Kentucky](https://uknow.uky.edu/campus-news/chemistry-physics-building-closed-monday-due-flooding) | The wrong day | Yes | Put right |
| [University of Kentucky](https://uknow.uky.edu/campus-news/chemistry-physics-building-closed-monday-due-flooding) | The wrong building | Yes | Put right |
| [Western Washington University](https://news.wwu.edu/wednesday-classes-relocated-as-cleanup-continues-at-the-environmental-studies-building) | Something left out | Yes | Put right |
| [Western Washington University](https://news.wwu.edu/wednesday-classes-relocated-as-cleanup-continues-at-the-environmental-studies-building) | One building too many | Yes | Put right |
| [University of Illinois Chicago](https://today.uic.edu/notice-of-power-interruptions-and-building-closures/) | The wrong day | No answer | Not checked: no AI model answered the reviewer, and the page said so |
| [University of Illinois Chicago](https://today.uic.edu/notice-of-power-interruptions-and-building-closures/) | None: no AI model answered | - | - |
| [Curtin University](https://www.curtin.edu.au/news/?p=29948) | None: the first agent only asked a question | - | - |
| [Curtin University](https://www.curtin.edu.au/news/?p=29948) | None: the first agent only asked a question | - | - |
| [University of Brighton](https://blogs.brighton.ac.uk/studentnewsandevents/2021/01/26/edward-street-building-temporary-closure) | None: the first agent only asked a question | - | - |
| [University of Brighton](https://blogs.brighton.ac.uk/studentnewsandevents/2021/01/26/edward-street-building-temporary-closure) | None: the first agent only asked a question | - | - |
| [North Carolina A&T State University](https://ncat.edu/news/2025/10/heating-out-five.php) | Something left out | Yes | Put right |
| [North Carolina A&T State University](https://ncat.edu/news/2025/10/heating-out-five.php) | One building too many | Yes | Put right |
| [Curtin University](https://www.curtin.edu.au/news/?p=14245) | The wrong day | Yes | Put right |
| [Curtin University](https://www.curtin.edu.au/news/?p=14245) | The wrong building | Yes | Put right |

## The runs that tested nothing, once more

2026-12-31 00:06 UTC. In 6 of those runs nothing was planted, or the reviewer got no answer from Google. In 4 of them the first agent had asked a question that wasn't needed, because the notices say when the building reopens. So its instructions were given one more sentence: a reopening day is an end time. The reviewer's own instructions didn't change. Of these 6, the reviewer answered in 5, objected in 5, and 5 were put right.

| Notice | Planted mistake | Did the reviewer object? | How it ended |
|---|---|---|---|
| [University of Illinois Chicago](https://today.uic.edu/notice-of-power-interruptions-and-building-closures/) | None: the first agent only asked a question | - | - |
| [University of Illinois Chicago](https://today.uic.edu/notice-of-power-interruptions-and-building-closures/) | The wrong building | Yes | Put right |
| [Curtin University](https://www.curtin.edu.au/news/?p=29948) | Something left out | Yes | Put right |
| [Curtin University](https://www.curtin.edu.au/news/?p=29948) | One building too many | Yes | Put right |
| [University of Brighton](https://blogs.brighton.ac.uk/studentnewsandevents/2021/01/26/edward-street-building-temporary-closure) | The wrong day | Yes | Put right |
| [University of Brighton](https://blogs.brighton.ac.uk/studentnewsandevents/2021/01/26/edward-street-building-temporary-closure) | The wrong building | Yes | Put right |

## With nothing planted

A reviewer that objects to everything would score well above, so all the notices were read once more with nothing planted.

2026-12-31 00:06 UTC. Google's models were failing at the time, and 7 runs got no answer for one of the two agents. In the other 8 the reading was right in 8. The reviewer looked at 6 and objected to none. These runs have the added sentence too, so they are not a fresh test of the first agent. NOTICES.md has that.

| Notice | First reading | Objections | In the end |
|---|---|---|---|
| [Brooklyn College](https://employees.brooklyn.edu/2025/02/24/boylan-hall-closed-tuesday-february-25/) | Right | None | Right |
| [State University of New York at Oswego](https://oswego.edu/safety-on-campus/node/976) | Right | None | Right |
| [University of Kentucky](https://uknow.uky.edu/campus-news/chemistry-physics-building-closed-monday-due-flooding) | Right | None | Right |
| [Western Washington University](https://news.wwu.edu/wednesday-classes-relocated-as-cleanup-continues-at-the-environmental-studies-building) | Right | None | Right |
| [University of Illinois Chicago](https://today.uic.edu/notice-of-power-interruptions-and-building-closures/) | Right | None | Right |
| [McGill University](https://reporter.mcgill.ca/flood-update-wilson-hall-birks-james-admin-closed/) | Right | Not asked: the first agent asked a question | Right |
| [Curtin University](https://www.curtin.edu.au/news/?p=29948) | Right | None | Right |
| [University of Brighton](https://blogs.brighton.ac.uk/studentnewsandevents/2021/01/26/edward-street-building-temporary-closure) | Right | No answer | Right |
| [North Carolina A&T State University](https://ncat.edu/news/2025/10/heating-out-five.php) | No AI model answered | - | Keyword rules took over |
| [Duke University](https://today.duke.edu/2015/09/poweroutage) | No AI model answered | - | Keyword rules took over |
| [University of Aberdeen](https://www.abdn.ac.uk/staffnet/news/23771) | No AI model answered | - | Keyword rules took over |
| [Newcastle University](https://www.ncl.ac.uk/students/notices-and-events/all-notices/notice-items/flooding-claremont/) | No AI model answered | - | Keyword rules took over |
| [Curtin University](https://www.curtin.edu.au/news/?p=14245) | No AI model answered | - | Keyword rules took over |
| [University of York](https://status.york.ac.uk/library/announcements/297-burton-building-closure-due-to-water-leak) | Right | Not asked: the first agent asked a question | Right |
| [University of Colorado Boulder](https://alerts.colorado.edu/2025/10/01/cu-advisory-muenzinger-evacuation) | No AI model answered | - | Keyword rules took over |

2026-12-31 00:25 UTC. The 7 runs that Google didn't answer were run once more. The first agent was answered in 7 and right in 7. The reviewer looked at 5 and objected to 1.

That one was Brighton's. The notice closes the building at 6:30pm on the Tuesday. The first agent counted that day's last exam slot as closed, the reviewer said it shouldn't, and the first agent took it out. The expected answers, committed before any run, accept both.

| Notice | First reading | Objections | In the end |
|---|---|---|---|
| [University of Brighton](https://blogs.brighton.ac.uk/studentnewsandevents/2021/01/26/edward-street-building-temporary-closure) | Right | 1 | Right |
| [North Carolina A&T State University](https://ncat.edu/news/2025/10/heating-out-five.php) | Right | None | Right |
| [Duke University](https://today.duke.edu/2015/09/poweroutage) | Right | None | Right |
| [University of Aberdeen](https://www.abdn.ac.uk/staffnet/news/23771) | Right | Not asked: the first agent asked a question | Right |
| [Newcastle University](https://www.ncl.ac.uk/students/notices-and-events/all-notices/notice-items/flooding-claremont/) | Right | None | Right |
| [Curtin University](https://www.curtin.edu.au/news/?p=14245) | Right | None | Right |
| [University of Colorado Boulder](https://alerts.colorado.edu/2025/10/01/cu-advisory-muenzinger-evacuation) | Right | Not asked: the first agent asked a question | Right |

All 46 runs cost $0.31 together.

## What this does not show

- The mistakes are ones we thought of, each of them clear-cut. A subtle misreading that fits the words is harder to catch.
- Both agents run on the same model, so they may share a blind spot. That is why a person still approves every change.
- When the first agent only asks a question, there is no reading to check, so the reviewer isn't asked.
- If the reviewer can't be reached, the repair goes on and the page says the reading was not checked.
