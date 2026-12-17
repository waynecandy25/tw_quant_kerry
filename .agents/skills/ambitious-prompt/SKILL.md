---
name: ambitious-prompt
description: >-
  Rewrite and upgrade user prompts, task specs, and project goals using Felix
  Rieseberg's "How to be more ambitious: A tutorial for humans with models"
  framework (Altitude, Depth, Range, Outside Judge, Environment, and
  Self-Efficacy). Use whenever the user asks to optimize, upgrade, rewrite, or
  sharpen a prompt — including Chinese triggers such as 「優化這段 prompt」、
  「幫我優化 prompt」、「優化提示詞」、「改寫 prompt / 提示詞」、「把這個需求寫得更好」、
  「用 Felix 文章優化」、「拉高高度/深度/廣度」— or wants to push a request beyond
  surface-level "speed" usage into an expert-grade, verifiable multi-domain
  prompt.
---

# Ambitious Prompt Optimizer (Felix Rieseberg Framework)

Transform low-ambition, task-level prompts ("Speed") into high-leverage,
verifiable prompts across **Altitude**, **Depth**, and **Range**, anchored to an
independent **Outside Judge** and a real execution **Environment**.

For the full theory, original quotes, and psychological self-efficacy hacks from
Felix Rieseberg's essay, read [references/essay-framework.md](./references/essay-framework.md).
For concrete before/after transformations, read [examples/before-after-rewrites.md](./examples/before-after-rewrites.md).

---

## Mode Selection

Pick the mode that fits the user's request (default to **Full** unless the user
asks for a single axis):

- **Full** *(default)*: Upgrade across Altitude + Depth + Range + Environment + Outside Judge.
- **Depth-only** *(user's scope is already locked; wants "deeper, not bigger")*: Run Step 2 only.
- **Altitude-only** *(recurring workflow / meetings / reports)*: Run Step 1 + Outside Judge.
- **Range-only** *(stuck in one silo / needs breakthroughs)*: Run Step 3 + Outside Judge.

---

## Workflow: 5-Step Prompt Upgrade Protocol

When the user supplies a raw prompt, rough idea, or goal, execute these 5 steps
in order. Do **not** skip straight to execution unless the user explicitly says
"優化完直接執行" / "rewrite and execute immediately".

### Step 0 — Diagnose the Ambition Gap (2–3 lines max)
1. Identify the user's **non-negotiable invariants** (budget, risk/MDD limits, no
   leverage/shorting, tech stack, deadlines, compliance) — preserve these
   strictly; never trade away safety rails for fake ambition.
2. Pinpoint where the current draft is capped:
   - Stuck on **Speed** (doing the exact same manual step faster)?
   - Too low in **Altitude** (asking for an artifact instead of an outcome)?
   - Shallow in **Depth** (pre-digested inputs, vocabulary cosplay, timid target, no outside judge)?
   - Narrow in **Range** (single-discipline tunnel vision)?
   - Missing **Environment** (model lacks raw data, tools, or execution access)?

### Step 1 — Elevate Altitude (高度：目標背後的目標)
Ask: **"What happens next? What is the goal beyond the goal?"**
- Apply the **Meeting Litmus Test**: If humans would hold a meeting to review
  the output (e.g., slide deck, bug list, status report), Altitude is too low.
  Elevate from *artifact* → *synthesis + urgent decisions (for/against)* →
  *system/workflow redesign proven against history and run in parallel*.
- Specify the **Environment Unlock**: Name the exact raw data sources, repos,
  logs, databases, APIs, MCP connectors, or OS/compute tools the model needs to
  take the human out of the repetitive loop.
- *Boundary*: Skip heavy Altitude elevation for personal creative/artistic tasks
  where the user intentionally wants hands-on control of the artifact.

### Step 2 — Push Depth (深度：要更深，不是更大)
Run Felix's mandatory **4-Question Depth Audit** before rewriting:
1. **Expert Blind Spot**: What would a field-leading practitioner do here that
   the user isn't asking for?
2. **Rawest Primary Material**: What raw, un-digested data/logs/source files
   should replace summaries or secondary interpretations?
3. **Real Professional Instruments**: Which concrete domain tools, statistical
   models, profilers, backtesters, databases, or simulations replace shallow
   markdown tables and role-play jargon?
4. **Outside Judge (Mandatory)**: What objective, external, ideally executable
   verification (unit/benchmark suite, held-out OOS data, compiler, ground-truth
   replay, ablations) proves the result is right? **Never let the model grade
   its own homework.**

Layer on three Depth multipliers:
- **Unreasonable-but-Specific Target** *(Locke & Latham + Dantzig framing)*:
  Replace timid incremental asks (`10s → 5s`, `+5%`) with audacious, concrete
  targets (`10s → 200ms`, `2x–5x` under strict risk guardrails) framed as
  solvable engineering problems.
- **Adversarial Assumption Check**: Explicitly test whether the user's current
  belief actually reproduces on raw data before building on it.
- **New Knowledge / Blind-Spot Discovery**: Ask the model to uncover an unknown
  leading signal or failure mode and prove it predicts on unseen data.

### Step 3 — Expand Range (廣度：名詞轉動詞＋跨領域特攻隊)
1. **Replace Nouns with Verbs** *(Kelley & Littman)*:
   Rewrite the task's static noun (e.g., *"a QBR deck"*, *"a trading bot"*) into
   the dynamic verb/mechanism (e.g., *"getting decision-makers to verify cause
   and effect and reallocate capital under uncertainty in 30 minutes"*).
2. **Assemble a High-Contrast Crew (Methods, NOT Role-Play)**:
   Pick **2–4 non-obvious disciplines** triggered by those verbs, including at
   least **one adversarial Red Team** (e.g., short seller, forensic accountant,
   site reliability incident responder, experimental physicist, motion designer).
   - **Hard Rule**: NEVER write *"act/speak like a short seller"*. Specify the
     exact **method/audit** that discipline executes (e.g., *"audit every gain
     for survivorship bias, data leakage, fee drag, and top-3 outlier dependency"*).
   - Where work splits cleanly across disciplines or hypotheses, structure the
     prompt for **parallel execution** (subagents / independent workstreams).

### Step 4 — Synthesize the Upgraded Prompt + Confirmation Gate
Present the response in this exact compact structure (match the user's language,
defaulting to Traditional Chinese when prompted in Chinese):

1. **現況診斷（Ambition Gap）**：2–4 行點出原 prompt 卡在哪一軸。
2. **四維升級拆解表**（Compact Markdown Table）：`維度（高度/深度/廣度/外部裁判/環境工具） | 原版限制 | 升級設計`。
3. **可直接貼上執行的升級版 Prompt**（放在單一 fenced code block 內，包含：Hard Invariants、核心目標與大膽指標、原始資料與工具、跨領域方法論與 Red Team、可執行外部裁判驗收門檻、交付規格）。
4. **確認閘門（Confirmation Gate）**：列出至多 1–3 個需要拍板的參數或紅線（若無歧義則直接問「確認直接執行，還是要先微調哪項？」），等待使用者點頭再動手。

---

## Hard Anti-Patterns (Never Do These)

| Anti-Pattern | Failure Mode | Required Fix |
|---|---|---|
| **Vocabulary Cosplay** | `"你是華爾街/矽谷頂級專家"` changes tone, not methods | Name exact instruments, equations, code, databases, and workflows |
| **Bigger Instead of Deeper** | Bloats prompt into 20 unfocused deliverables | Keep scope surgical; deepen rigor, raw data, and validation |
| **Self-Grading Model** | `"請你確認這個結果很準確"` invites confirmation bias | Define an executable **Outside Judge** that can fail the attempt |
| **Weird Role-Play Transcripts** | `"請用放空機構的口吻罵我"` wastes tokens on theatrics | Ask the model to *perform the research & falsification steps* of that role |
| **Breaking Hard Invariants** | Dropping user risk limits / constraints to chase big numbers | Lock user constraints as immutable invariants; push ambition strictly inside them |
| **Blind Prompting Without Environment** | Asking for autonomous outcomes inside a text-only vacuum | Explicitly state required repo/data/tool/compute access in the prompt |

---

## Validation Checklist Before Sending the Upgraded Prompt

Verify all 6 boxes before outputting:
- [ ] Preserves every explicit user constraint/invariant?
- [ ] Elevates at least 2 axes beyond mere **Speed** (or the exact axis requested)?
- [ ] Names **raw primary data** and **real domain tools** (no vague summaries)?
- [ ] Uses **methods** (not role-play costumes) for any cross-domain crew?
- [ ] Contains an objective, falsifiable **Outside Judge** (Pass/Fail criteria)?
- [ ] Ready to copy-paste or execute immediately with zero filler prose?
