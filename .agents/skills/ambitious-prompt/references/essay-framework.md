# Felix Rieseberg — "How to be more ambitious: A tutorial for humans with models"

- **Author**: Felix Rieseberg (Engineering Manager at Anthropic — Claude.ai, Cowork, Claude Code Desktop; co-maintainer of Electron; formerly Notion, Stripe, Slack, Microsoft)
- **Source**: https://felixrieseberg.com/how-to-be-more-ambitious-a-tutorial-for-humans-with-models/
- **Core Thesis**: Frontier models exhibit jagged capabilities — *"astounding in some directions, while inadequate in others"* (Terence Tao). Most humans underutilize them because of a **human ambition gap**, not a model ceiling.

---

## 1. The Four Types of Ambition

| Type | Definition | Role in Prompt Design |
|---|---|---|
| **Speed** | Same work in less time | Economic baseline; requires almost no imagination. Never stop here. |
| **Altitude** | Going up in abstraction; targeting the *outcome* rather than the individual task | Eliminate repetitive human-in-the-loop babysitting; redesign workflows around end outcomes. |
| **Depth** | Executing like a field-leading expert; touching raw underlying data, real tools, and hard problems | "Deeper, not bigger" — real instruments, unreasonable targets, adversarial checks, outside judge. |
| **Range** | Drawing on multiple unexpected disciplines beyond the surface domain | Noun → Verb reframing + multi-disciplinary crew (methods, not role-play) + adversarial Red Team. |

**Universal Prerequisite (Environment)**:
All high-ambition patterns require giving the model a **real computer** (ability to run code and install software) plus **direct access to raw data** (files, logs, databases, APIs, MCP connectors).

---

## 2. Altitude (Going Up in Abstraction)

- **Guiding Question**: *"What do you want to happen next? What's the goal beyond the goal?"*
- **Software Example**:
  - Low: *"Fix this individual crash."*
  - High: *"Keep our apps crash-free."*
  - Required workflow change: connect crash reports, map app versions to git commits, and grant access to Windows/macOS/Linux machines so the model reproduces and verifies fixes independently.
- **Business Example (Acme Inc QBR Deck Ladder)**:
  1. *Level 0 (Speed)*: Fill numbers into a QBR slide template.
  2. *Level 1 (Raw Synthesis)*: Feed all raw business data → *"Tell me what changed this quarter, why, and what we should do about it."*
  3. *Level 2 (Decision Prep)*: *"Work out which three decisions are most urgent in the face of everything you've learned, and start working on potential directions with for/against arguments."*
  4. *Level 3 (System Redesign + Historical Proof)*: *"The review exists so leadership catches problems early and moves money and people to the right places. Design a better way to do that than a quarterly deck, show from our own history that it would have caught things sooner, and run it beside the current one for a quarter."*
- **Heuristic**: If humans will hold meetings to discuss the output, Altitude is almost certainly worth raising. Works best for concrete outcomes; less suitable for purely personal creative tasks.

---

## 3. Depth (Deeper, Not Bigger)

Five concrete techniques from the essay:

1. **Insist on Expert Instruments (No Vocabulary Cosplay)**
   - Prompting a model to "act like a pro" often changes tone/vocabulary without changing methods.
   - When the model defaults to markdown tables, insist on real databases, statistical models, profilers, or domain software. You don't have to know every expert tool — ask the model what top practitioners use.
2. **Pick Unreasonable Goals & Frame Them as Reasonable**
   - Need a site to load in 5s instead of 10s? Ask for **200ms**.
   - When the model claims something is impossible, push back, state that it is solvable, and require further iteration.
3. **Challenge What You Know (Adversarial Assumption Testing)**
   - Business beliefs are often rough approximations. Hand raw data to the model: *"We believe churn is an onboarding problem. Try to reproduce that from the raw data."*
4. **Produce New Knowledge (Simulation + Unseen Prediction)**
   - *"Build a simulation of our customers that reproduces the last year from our logs. Then find the earliest signal of churn we don't know about yet, and show it predicts on data it has not seen."*
5. **Use an Outside Judge**
   - **Rule**: *"Do not ask the model to judge itself."*
   - Insist on external objective validation — ideally an executable tool/test/benchmark the model runs for immediate feedback.

### Verbatim Depth Meta-Prompt (Felix Rieseberg)
> "I want a deeper version of this task, not a bigger one. Before rewriting it: (1) say what a top professional in this field would do here that I'm not asking for; (2) name the rawest material they would start from instead of what has already been digested for me; (3) name the specific methods and tools they would use; (4) say what, other than you or me, would show the result is right. Then rewrite my prompt to ask for exactly that."

---

## 4. Range (Interdisciplinary Synthesis)

1. **Replace Nouns with Verbs** *(Tom Kelley & Jonathan Littman, The Art of Innovation)*
   - A QBR isn't *"a deck"* → it is *"getting busy people to believe a story about cause and effect, and to decide under uncertainty, in 30 minutes."*
   - Verbs immediately expose unexpected disciplines (narrative journalism, decision science, motion design, forensic accounting).
2. **Assemble the Crew — Methods, NOT Role-Play**
   - Thought experiment: *"If aliens will blow up Earth unless this succeeds, who does humanity put on the team?"*
   - Example QBR crew:
     - *Production*: analyst, journalist, editor, motion designer, audio designer.
     - *Adversarial Red Team*: short seller, forensic accountant.
   - **Critical Warning**: Do NOT ask the model to *"write like a short seller"* (creates weird role-play transcripts without improving quality). Ask it to **do what a short seller actually does to research their position**.
   - Pairs naturally with multi-agent / subagent parallel execution.

---

## 5. Psychology: Hacking Self-Efficacy

Humans systematically under-ask because we trust ourselves only in narrow silos (Michelangelo resisted painting the Sistine Chapel because he saw himself strictly as a sculptor). Psychology calls this **self-efficacy** — believing a feat is possible measurably raises actual performance.

Four documented self-efficacy hacks to weave into prompt framing:

1. **Specific Hard Goals Beat "Try Your Best"** *(Locke & Latham, 35 years of goal-setting research; Patrick Collison's "Fast" list)*
   - Prompt translation: Replace vague optimization ("make it better/faster") with explicit, demanding numerical targets and hard verification bars.
2. **Treat "Unsolved" as Normal Homework** *(George Dantzig, 1939 Berkeley)*
   - Copied two unsolved statistics problems off the board late to class thinking they were homework, and solved them.
   - Prompt translation: Frame bold targets as standard solvable problems rather than hedging with *"if possible"*.
3. **Social Proof Shatters Artificial Ceilings** *(Roger Bannister's 4-minute mile broken again 46 days later; Sabastian Sawe's sub-2h London marathon where the runner-up also broke 2h)*
   - Prompt translation: Anchor prompts with real-world top-decile benchmarks or prior proven breakthroughs so the baseline expectation resets upward.
4. **Permission to Fail / Sandbox Play** *(The Inner Game of Tennis; Linus Torvalds announcing Linux as "just a hobby, won't be big and professional like gnu")*
   - Prompt translation: Encourage bold, disposable prototypes/experiments inside an isolated sandbox with an unforgiving Outside Judge — cheap to try wild hypotheses, strict to ship.
