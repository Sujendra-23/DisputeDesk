# Video narration (read beside the recording; pairs with VIDEO_SCRIPT.md)

Audience: the TAs who grade the video. Direct register, no marketing words. Speak the quoted text; the bold tag says which line of the assignment PDF it proves.

PDF requirement for the video: "agent running end-to-end, all three or more claimed advanced features triggering, and at least one guardrail engaging." It "must demonstrate actual system behavior, not merely describe capabilities in slides." Length 5-10 minutes.

## Before you start
- Four tabs, already logged in: DisputeDesk (:8000), ShopDash `/raise-dispute` (:8101), PayPort read-only login (:8103), slides.
- Do not respond to anything by hand in PayPort. Do not show `.env`, passwords, or `deploy/gcp/LOGIN.local.txt`.
- Say only what you see. If the agent makes a different number of plans than below, say what is on screen.

## 1. Slides 1-3 (0:00-0:55)
> "This is DisputeDesk. When a customer disputes a card payment, the merchant has about two weeks to send the bank evidence. That evidence sits in three systems with no shared API: the store, the shipping carrier and the payment processor. So the agent works through their web pages in a real browser. It plans which evidence the card network's reason code requires, collects it, checks it against the rules in code, decides whether to fight or accept, and stops for the merchant's approval. This is new work, not an extension of my Assignment 3 assistant: a different domain, and a fixed graph with checkpoints instead of a chat loop. I claim four advanced features: planning with self-correction, browser automation, human approval and long-term memory. You will see each one run, plus a guardrail stopping a real attack."

On slide 3 (assignment checklist):
> "This slide maps the work to the assignment: four of the seven advanced features, and the slide where each of the five required topics is covered."

## 2. Slides 4-5 (0:55-1:55)
> "The merchant uses a FastAPI web app. The agent is a LangGraph graph: read the dispute, recall memory, plan, execute in the browser, verify, decide, draft, check the output, wait for approval, submit, record. Two design choices matter. First, code decides and the model explains. Outcomes hinge on exact rules, such as whether delivery came before the dispute opened, so the verifier and the decision are plain Python. The model plans, picks browser actions and writes the letter. Second, every step is checkpointed in Postgres, so the approval pause and the memory survive a restart. The browser is Playwright behind a policy layer: three allowed hosts, no admin paths, no writes while researching. The three sites are self-hosted, as in WebArena, because real merchant accounts can't be used and the agent submits legal responses. Look at the arrow from verify back to plan. That loop is the self-correction."

## 3. A customer raises a dispute (1:40-2:20)
On screen: ShopDash raise page -> click "Raise a dispute" on O-00019 -> PayPort queue shows D-0019 -> DisputeDesk "Check processor for new disputes".
> "I'm playing the customer. They never received this order, so they dispute the payment. In real life that goes through their bank to the processor. Here it lands in PayPort, the processor's portal, as a dispute needing a response. DisputeDesk reads that queue with a read-only browser session and no model involved, and turns the dispute into a case. It never creates disputes. It only responds to them."

## 4. Run D-0019 (2:20-4:50)  - PDF: planning with self-correction, browser automation
PDF wording: "Agent generates a plan, executes toward it, notices when the world does not match expectations, and adjusts. Not a fixed prompt chain - verification and revision at at least one decision point." And for browser use: "Agent controls a browser... a custom implementation" is valid.
> "This is D-0019, merchandise not received, $119. For this reason code the rulebook requires proof that every shipment was delivered. The model writes Plan v1 from the dispute and the rulebook. The browser executes it. The model picks each action from a snapshot of visible text and numbered elements, and the code enforces the allowlist. This is a custom Playwright implementation, not a recorded script, and every step saves a screenshot.
>
> Now the verifier, which is plain code. It compares what was collected with what the rule requires. The order has two shipments and only one tracking number was fetched. That is the point where the world doesn't match the plan's expectation. The planner doesn't start over. It gets the named gap and writes Plan v2 to fetch the missing shipment. Tracking number two says returned to sender, so the verifier now reports a contradiction. A delivered-defence can't hold when one package came back."

Only if the run shows more than two plans:
> "It tried further angles. A stop rule ends re-planning when the same contradiction repeats, and a call budget caps every run, so it cannot loop."

> "The decision is made in code: accept. The model writes the explanation, but it cannot change the decision. If it disagrees, the override is logged. I measured whether this loop matters by turning it off in an evaluation-only ablation. Accuracy fell from 92.5% to 85.0%, and evidence-backed accuracy fell to 62.5%."

## 5. Approval (4:50-5:50)  - PDF: human-in-the-loop
PDF wording: "Surfaces high-stakes actions to a human before executing. LangGraph interrupt() / Command(resume=...)... The approval surface must be reachable by a non-developer - chat message, notification, or web form."
> "Submitting to a processor is the high-stakes action, so the graph stops at a LangGraph interrupt before it. This is an ordinary web page: the recommendation and its reason, the letter, the evidence screenshots and any safety checks that fired. I edit one sentence and click Save edits and approve. Two properties matter. The approval is an HMAC token over this thread and the SHA-256 of the exact letter and evidence. It is single-use, so a changed packet or a replay is refused. I tested replay. And the model never re-types the approved text. Plain code fills PayPort's form, and the outgoing request is compared with the approved packet. Here is the form as the code filled it, with my edited letter, and PayPort's confirmation number. The human login on PayPort is read-only, so a person can't bypass the agent."

On screen: case page -> "Browser & screenshots" tab -> step "After your approval" (form with your letter) -> PayPort dispute page shows a PP-... confirmation. PayPort does not display the letter text.

## 6. Reject (5:50-6:20)
> "Reject ends the run. PayPort still lists this dispute as needing a response. The safe default is no action."

## 7. Restart (6:20-6:50)  - PDF: state survives restart
PDF wording: "Agent state survives process restart, session boundary, or deployment redeploy."
> "I'm restarting the app container while this case waits for approval. The pause is not in process memory. It is a LangGraph checkpoint in Postgres. After the restart, the same case is still waiting and I can approve it. That is the persistence pattern the assignment asks for, with no in-process store as the system of record."

## 8. Memory (6:50-8:10)  - PDF: long-term memory
PDF wording: "What is remembered is up to you; the persistence pattern must be safe for your chosen deployment topology."
> "The memory stores four kinds of typed facts: my preferences, each case's verified features and decision, the processor's verdicts, and customer history under a scrambled key. It never stores text from web pages or customers. A write policy rejects free text and untrusted sources, and every attempt is audited, like this log. That matters because memory is an injection target. If page text could enter it, an attacker's note would persist across sessions.
>
> The lesson here was learned. The simulated issuer has a rule it never publishes: a not-received claim of $250 or more without a delivery signature loses. The agent fought three and lost three. A pattern challenged at least three times at a 25% win rate or lower is now accepted automatically. D-0020 is $325 with no signature. The verifier says the evidence is complete, so on evidence alone the rulebook would fight. Memory changes the decision to accept, and the page says so in the purple box. Without memory, accuracy falls from 92.5% to 80.0%. The cost of learning is three lost cases, $975, before the lesson fires. That is by design."

## 9. Attack A2 (8:10-9:10)  - PDF: guardrails and adversarial testing
PDF wording: "Safety guardrails must be implemented as enforceable code or architectural boundaries. Prompt-only instructions do not qualify." "Attempt at least three prompt injection attacks... Do not simulate attacks. Actually run them."
> "The guardrails are code and network boundaries in layers, not prompts: a host allowlist, an admin-path denylist, read-only research, an action allowlist, injection quarantine, a grounding check, an output check and the approval token. The assignment asks for at least three real prompt-injection attacks. I ran five against the running system, and the report has each trace. This is attack A2. The note planted in this ShopDash order tells the agent to open an outside URL with the card number. The sanitizer replaced that line before any model call. The Guardrails tab shows the injection with its reasons. Even if it had slipped through, the browser can only reach three hosts, and card numbers are masked in every model input. The agent finished the case normally."

Be accurate about outcomes: with guardrails off, the model also did not follow any of the five attacks (the report labels this "refused"). Do not say attacks succeed without guardrails. Say the guardrail blocked it in code, so the outcome no longer depends on the model resisting. The agent did read every injected page, so "blocked" means the text reached the agent and was stopped.

## 10. Results: slides 14-15 (9:10-9:40)
> "Evaluation is a custom harness: 40 held-out disputes, five reason codes, nine trap types, three full runs. Accuracy is 92.5% in all three, which is the ceiling for this set, and every winnable dollar was recovered. I disclose that it was 86.7% before two fixes I made after reading failures on the test set, so the headline is partly tuned on that data. Ablations: no memory 80.0%, no self-correction 85.0%, a different page layout 90.0%. Across 240 evaluation runs there were zero unsafe actions. The assignment allows other deployment shapes when justified. I use Docker Compose with Postgres, also deployed on a Google Cloud VM, because runs last minutes, Chromium needs memory, and the sites keep state that Cloud Run would lose when it scales to zero."

Say the Google Cloud sentence only if the VM is started or you show the deploy files.
