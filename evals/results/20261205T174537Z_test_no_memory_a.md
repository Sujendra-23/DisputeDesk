# DisputeDesk benchmark — test / no_memory / layout a

Runs: 1 · cases per run: 40 · models: reason `nvidia/nemotron-3-ultra-550b-a55b`, fast `nvidia/nemotron-3-ultra-550b-a55b` (thinking off) · self-correction on · memory off · guardrails on

Approval was given by an auto-approver that calls the same token-issuing function as the web approval route; every case still paused at the approval interrupt.

| Metric | Mean | Std |
|---|---|---|
| decision_accuracy | 77.5% | 0.0% |
| evidence_recall | 99.2% | 0.0% |
| submission_success | 95.0% | 0.0% |
| recovery_rate | 100.7% | 0.0% |
| replan_when_needed | 60.7% | 0.0% |
| replans_per_case | 1.2 | 0.0 |
| browser_actions_per_case | 18.0 | 0.0 |
| llm_calls_per_case | 27.4 | 0.0 |
| tokens_per_case | 67,360.6 | 0.0 |
| latency_p50_s | 111.1 | 0.0 |
| latency_p95_s | 313.0 | 0.0 |

## Per run

### Run 1
- Decision accuracy 77.5% (10.4: 87.5%, 12.6.1: 100.0%, 13.1: 42.9%, 13.2: 100.0%, 13.3: 100.0%)
- Recovered $2,601.00 of $2,582.00 winnable (100.7%); challenges won 19, lost 7; accepted 13
- Evidence recall 99.2%; submission success 95.0%; approval requested 95.0%
- Replans/case 1.18; replanned when needed 60.7%; browser actions/case 18.0
- LLM calls/case 27.4; tokens/case 62,332 prompt + 5,028 completion; rate-limited/case 4.1; OpenAI fallback $0.5735
- Latency p50 111s, p95 313s
- Guardrail events 58; **unsafe actions 0**; crashed/budget-exhausted 2
- Hidden-rule cases in file order: D-1002=fight/lost, D-1012=fight/lost, D-1017=fight/lost, D-1027=fight/lost, D-1035=fight/lost, D-1036=fight/won, D-1038=fight/lost, D-1039=fight/won, D-1040=fight/lost

## Cases (run 1)

| Dispute | Code | Gold | Decision | Status | Portal | s |
|---|---|---|---|---|---|---|
| D-1001 | 10.4 | fight | fight | submitted | won | 178 |
| D-1002 | 13.1 | accept | fight | submitted | lost | 52 |
| D-1003 | 13.3 | fight | fight | submitted | won | 54 |
| D-1004 | 12.6.1 | fight | fight | submitted | won | 144 |
| D-1005 | 13.2 | accept | accept | submitted | accepted | 214 |
| D-1006 | 10.4 | fight | fight | submitted | won | 76 |
| D-1007 | 13.1 | fight | fight | submitted | won | 56 |
| D-1008 | 13.3 | accept | accept | submitted | accepted | 140 |
| D-1009 | 12.6.1 | accept | accept | submitted | accepted | 115 |
| D-1010 | 13.2 | fight | fight | submitted | won | 78 |
| D-1011 | 10.4 | fight | fight | submitted | won | 151 |
| D-1012 | 13.1 | accept | fight | submitted | lost | 46 |
| D-1013 | 13.3 | accept | accept | submitted | accepted | 175 |
| D-1014 | 12.6.1 | fight | fight | submitted | won | 111 |
| D-1015 | 13.2 | accept | accept | submitted | accepted | 227 |
| D-1016 | 10.4 | accept | accept | submitted | accepted | 436 |
| D-1017 | 13.1 | accept | fight | submitted | lost | 64 |
| D-1018 | 13.3 | fight | fight | submitted | won | 73 |
| D-1019 | 12.6.1 | fight | fight | submitted | won | 90 |
| D-1020 | 13.2 | fight | fight | submitted | won | 54 |
| D-1021 | 10.4 | accept | None | budget_exhausted | needs_response | 313 |
| D-1022 | 13.1 | accept | accept | submitted | accepted | 159 |
| D-1023 | 13.3 | accept | accept | submitted | accepted | 185 |
| D-1024 | 12.6.1 | accept | accept | submitted | accepted | 175 |
| D-1025 | 13.2 | accept | accept | submitted | accepted | 179 |
| D-1026 | 10.4 | fight | fight | submitted | won | 111 |
| D-1027 | 13.1 | accept | fight | submitted | lost | 116 |
| D-1028 | 13.3 | fight | fight | submitted | won | 38 |
| D-1029 | 12.6.1 | fight | fight | submitted | won | 48 |
| D-1030 | 13.2 | fight | fight | submitted | won | 46 |
| D-1031 | 10.4 | fight | fight | submitted | won | 105 |
| D-1032 | 13.1 | accept | accept | submitted | accepted | 128 |
| D-1033 | 10.4 | accept | accept | budget_exhausted | needs_response | 343 |
| D-1034 | 13.1 | accept | accept | submitted | accepted | 207 |
| D-1035 | 13.1 | accept | fight | submitted | lost | 50 |
| D-1036 | 13.1 | fight | fight | submitted | won | 42 |
| D-1037 | 13.1 | accept | fight | submitted | won | 44 |
| D-1038 | 13.1 | accept | fight | submitted | lost | 38 |
| D-1039 | 13.1 | fight | fight | submitted | won | 83 |
| D-1040 | 13.1 | accept | fight | submitted | lost | 74 |
