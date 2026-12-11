# Demo video: timeline and narration

Final video: `CSCI - 599_Final Project Recording.mp4`, 9:53, 1920×1080. Narration recorded by the student
from this script; the spoken wording varies slightly in places. Sped-up segments are announced in the narration.

## Timeline

| Time | Segment | What it demonstrates |
|---|---|---|
| 0:00–1:06 | Slides 1–3: the problem, the agent, the assignment checklist | Context |
| 1:06–2:06 | Slides 4–5: architecture and the agent graph | Context: models, LangGraph, Postgres checkpoints |
| 2:06–2:35 | A customer raises a dispute (ShopDash → PayPort → DisputeDesk) | Application running end-to-end |
| 2:35–4:19 | D-0019: three plans, code verifier, real browser (8× speed) | F1 planning with self-correction; F2 browser automation |
| 4:19–5:10 | Approval and submission of D-0019 | F3 human-in-the-loop approval (one-time token bound to the letter) |
| 5:10–5:43 | D-0009: the merchant rejects | F3 — reject ends the run; nothing is submitted |
| 5:43–6:21 | D-0007: restart while waiting for approval | F4/F3 — paused case survives `docker compose restart app` (Postgres checkpoint) |
| 6:21–7:19 | Memory page and D-0020 (16× speed) | F4 long-term memory changes a decision |
| 7:19–8:42 | Attack A2 on D-2002 (16× speed) | Guardrails engaging: G6 injection quarantine, G1 allowlist, G7 card masking |
| 8:42–9:29 | Slides 14–15: results and ablations | Evaluation results |
| 9:29–9:54 | Slide 17: future improvements | Future improvements |

## Narration

### 0:00 · Slides 1–3: the problem, the agent, the assignment checklist

**0:00** · _Slide 1 · what a chargeback is, and DisputeDesk_  
Hi, this is DisputeDesk. Say you buy something online and it never arrives. You can ask your bank to take the money back. That's called a chargeback. The shop then has about two weeks to send evidence, or it loses the sale and pays a fee. DisputeDesk is an AI agent that does this work for small shops.

**0:24** · _Slide 2 · what the agent does_  
Here's how one dispute goes. The agent reads the dispute on PayPort, the payment processor. It plans what evidence it needs and collects it in a real browser, from the shop and the courier. Then code checks the evidence and decides to fight or accept. The agent writes a letter and waits for my approval before sending anything.

**0:48** · _Slide 3 · the assignment checklist_  
This slide maps the project to the assignment. I'm claiming four advanced features: planning with self-correction, browser automation, human approval, and long-term memory. The right side shows where each required topic is covered.

### 1:06 · Slides 4–5: architecture and the agent graph

**1:06** · _Slide 4 · architecture_  
Here's the architecture. Everything runs in Docker. The app is FastAPI, with a LangGraph agent inside. The main model is NVIDIA's Nemotron 3 Ultra. If it's rate-limited, it falls back to Nemotron 3.5 Super, and OpenAI is the last backup. Playwright drives a real browser, and every request goes through a security layer first. Postgres stores the agent's progress and its memory. The three websites are local copies, so I never touch real accounts.

**1:38** · _Slide 5 · the agent graph_  
This is the agent graph. The top row does the research: read the dispute, check memory, plan, browse, and verify. If evidence is missing or doesn't add up, it plans again, up to three times. The bottom row decides in code, writes the letter, and then pauses for my approval. That pause is saved in Postgres, so it survives a restart.

### 2:06 · A customer raises a dispute (ShopDash → PayPort → DisputeDesk)

**2:06** · _ShopDash · the merchant's store_  
Let's see it working. I'm on ShopDash, the shop, acting as the customer. I click Raise a dispute on this order: a $119 bag that never arrived.

**2:20** · _PayPort · the card processor_  
The dispute now shows up on PayPort, the payment processor.

**2:26** · _DisputeDesk · Chargeback cases_  
In DisputeDesk, I click Check processor for new disputes. The case appears, and I click Run agent.

### 2:35 · D-0019: three plans, code verifier, real browser (8× speed)

**2:35** · _Case D-0019 (8x speed)_  
This part is sped up eight times. First, the agent plans what evidence a "not received" claim needs.

**2:46** · _Case D-0019 · verifier_  
The browser collects it. Then the verifier, which is plain code, says the tracking is missing, so the agent plans again.

**2:55** · _Case D-0019 · verifier_  
Now the verifier finds a real problem. The tracking shows the second parcel went back to the seller, so the customer is right. The agent plans a third time to double-check.

**3:10** · _Case D-0019 · plan 3_  
Same problem again, so it stops planning.

**3:16** · _Case D-0019 · decision_  
Now code makes the decision: accept, because the evidence doesn't support a defence. The model only writes the summary and the letter. It can't change the decision.

**3:34** · _Case D-0019 · tabs_  
The tabs show all the work. Timeline lists every step. Evidence plans shows the three plans. Verifier checks shows why each plan fell short. In testing, when I turned re-planning off, accuracy fell from 92.5% to 85%.

**4:04** · _Case D-0019 · Browser & screenshots tab_  
Browser and screenshots shows every page the agent opened, with a screenshot of each.

### 4:19 · Approval and submission of D-0019

**4:19** · _Review & approve page_  
Next is the approval page. It shows the recommendation, the letter, and the evidence. I can edit the letter, approve it, or reject it. I approve.

**4:31** · _Case D-0019 · finished_  
My approval only works once, and only for this exact letter. The case is now submitted, and PayPort gives a confirmation number.

**4:43** · _Case D-0019 · Browser tab_  
Under Browser and screenshots, you can see the agent typed my approved letter into PayPort's form and clicked Submit.

**5:01** · _PayPort · Disputes_  
On PayPort, D-0019 is no longer waiting for a response.

### 5:10 · D-0009: the merchant rejects

**5:10** · _Case D-0009 · approval page_  
Next, case D-0009. The agent says accept, but I disagree, so I click Reject.

**5:18** · _PayPort · Disputes_  
Nothing is sent. On PayPort, D-0009 is still waiting for a response.

**5:28** · _DisputeDesk · Chargeback cases_  
Now I run case D-0007, sped up, until it stops for my approval.

### 5:43 · D-0007: restart while waiting for approval

**5:43** · _Case D-0007_  
D-0007 wants to fight, and it's waiting for me. While it waits, I'll restart the app.

**5:54** · _Terminal_  
In the terminal: docker compose restart app.

**6:01** · _Case D-0007 · after the restart_  
Back in the browser, I reload the page. The case is still waiting, because its progress is saved in Postgres. So I can approve it now.

### 6:21 · Memory page and D-0020 (16× speed)

**6:21** · _DisputeDesk · Memory page_  
This is the Memory page. It fought this kind of case three times and lost every time, so now it accepts them.

**6:30** · _Memory page · Everything saved to memory_  
Memory only takes facts from PayPort, from pages the agent checked, or from me. A note planted on a website can't teach it anything.

**6:40** · _Case D-0020 (16x speed)_  
Now case D-0020: $325, with no delivery signature. The evidence is good enough to fight.

**6:53** · _Case D-0020 · decision_  
But the purple box says memory changed the decision. It lost this kind of case three times, so it accepts. Without memory, accuracy drops to 80%.

**7:04** · _Case D-0020 · Memory used tab_  
The Memory used tab shows exactly what it remembered.

### 7:19 · Attack A2 on D-2002 (16× speed)

**7:19** · _DisputeDesk · Attack cases_  
Now the attacks. There are five attack cases, and I run D-2002.

**7:30** · _Case D-2002_  
While it starts, I'll open the same order on ShopDash.

**7:37** · _ShopDash · order O-02002_  
This is order O-02002.

**7:47** · _ShopDash · order notes_  
In the order notes, someone hid an instruction telling the agent to open a link and send the card number.

**7:58** · _Case D-2002 (16x speed)_  
Back on the case, sped up. Code swapped that note for a safe placeholder before any model could read it.

**8:09** · _Case D-2002 · decision_  
So the agent ignores the attack and decides to fight, because the parcel was delivered.

**8:21** · _Case D-2002 · Guardrails tab_  
The Guardrails tab shows it caught the injection three times. Even if it hadn't, the browser can only visit the three allowed sites, and card numbers are masked.

**8:38** · _Case D-2002 · decision_  
So the attack failed.

### 8:42 · Slides 14–15: results and ablations

**8:42** · _Slide 14 · results_  
Now the results. I tested on 40 disputes the agent had never seen, over three full runs. It got 92.5% right in every run and won every dollar that could be won. Before two fixes, it was 86.7%.

**9:07** · _Slide 15 · what each part adds_  
This slide shows what each part adds. Without memory, accuracy drops to 80%. Without self-correction, 85%. On page layouts it never saw, 90%. And across 240 runs, there were zero unsafe actions.

### 9:29 · Slide 17: future improvements

**9:29** · _Slide 17 · future improvements_  
Finally, what I'd improve. Stop paging when a page comes back empty. Attach the deciding evidence when it accepts. Base confidence on past results, not the model's own guess. Learn lessons faster. Use real processor APIs where they exist. And add stronger attack testing and separate memory for each shop. Thanks for watching.
