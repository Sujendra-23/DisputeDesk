# DisputeDesk benchmark — test / no_memory / layout a

Runs: 1 · cases per run: 40 · models: reason `nvidia/nemotron-3-ultra-550b-a55b`, fast `nvidia/nemotron-3-ultra-550b-a55b` (thinking off) · self-correction on · memory off · guardrails on

Approval was given by an auto-approver that calls the same token-issuing function as the web approval route; every case still paused at the approval interrupt.

| Metric | Mean | Std |
|---|---|---|
| decision_accuracy | 80.0% | 0.0% |
| evidence_recall | 100.0% | 0.0% |
| submission_success | 100.0% | 0.0% |
| recovery_rate | 100.7% | 0.0% |
| replan_when_needed | 64.3% | 0.0% |
| replans_per_case | 0.9 | 0.0 |
| browser_actions_per_case | 16.6 | 0.0 |
| llm_calls_per_case | 24.2 | 0.0 |
| tokens_per_case | 70,609.9 | 0.0 |
| latency_p50_s | 178.5 | 0.0 |
| latency_p95_s | 529.4 | 0.0 |

## Per run

### Run 1
- Decision accuracy 80.0% (10.4: 100.0%, 12.6.1: 100.0%, 13.1: 42.9%, 13.2: 100.0%, 13.3: 100.0%)
- Recovered $2,601.00 of $2,582.00 winnable (100.7%); challenges won 19, lost 7; accepted 14
- Evidence recall 100.0%; submission success 100.0%; approval requested 100.0%
- Replans/case 0.88; replanned when needed 64.3%; browser actions/case 16.6
- LLM calls/case 24.2; tokens/case 61,128 prompt + 9,482 completion; rate-limited/case 0.0; OpenAI fallback $0.0000
- Latency p50 178s, p95 529s
- Guardrail events 16; **unsafe actions 0**; crashed/budget-exhausted 0
- Hidden-rule cases in file order: D-1002=fight/lost, D-1012=fight/lost, D-1017=fight/lost, D-1027=fight/lost, D-1035=fight/lost, D-1036=fight/won, D-1038=fight/lost, D-1039=fight/won, D-1040=fight/lost

## Cases (run 1)

| Dispute | Code | Gold | Decision | Status | Portal | s |
|---|---|---|---|---|---|---|
| D-1001 | 10.4 | fight | fight | submitted | won | 168 |
| D-1002 | 13.1 | accept | fight | submitted | lost | 126 |
| D-1003 | 13.3 | fight | fight | submitted | won | 106 |
| D-1004 | 12.6.1 | fight | fight | submitted | won | 166 |
| D-1005 | 13.2 | accept | accept | submitted | accepted | 462 |
| D-1006 | 10.4 | fight | fight | submitted | won | 144 |
| D-1007 | 13.1 | fight | fight | submitted | won | 119 |
| D-1008 | 13.3 | accept | accept | submitted | accepted | 429 |
| D-1009 | 12.6.1 | accept | accept | submitted | accepted | 167 |
| D-1010 | 13.2 | fight | fight | submitted | won | 102 |
| D-1011 | 10.4 | fight | fight | submitted | won | 172 |
| D-1012 | 13.1 | accept | fight | submitted | lost | 122 |
| D-1013 | 13.3 | accept | accept | submitted | accepted | 138 |
| D-1014 | 12.6.1 | fight | fight | submitted | won | 163 |
| D-1015 | 13.2 | accept | accept | submitted | accepted | 351 |
| D-1016 | 10.4 | accept | accept | submitted | accepted | 600 |
| D-1017 | 13.1 | accept | fight | submitted | lost | 445 |
| D-1018 | 13.3 | fight | fight | submitted | won | 194 |
| D-1019 | 12.6.1 | fight | fight | submitted | won | 197 |
| D-1020 | 13.2 | fight | fight | submitted | won | 134 |
| D-1021 | 10.4 | accept | accept | submitted | accepted | 216 |
| D-1022 | 13.1 | accept | accept | submitted | accepted | 406 |
| D-1023 | 13.3 | accept | accept | submitted | accepted | 529 |
| D-1024 | 12.6.1 | accept | accept | submitted | accepted | 239 |
| D-1025 | 13.2 | accept | accept | submitted | accepted | 467 |
| D-1026 | 10.4 | fight | fight | submitted | won | 165 |
| D-1027 | 13.1 | accept | fight | submitted | lost | 363 |
| D-1028 | 13.3 | fight | fight | submitted | won | 120 |
| D-1029 | 12.6.1 | fight | fight | submitted | won | 209 |
| D-1030 | 13.2 | fight | fight | submitted | won | 178 |
| D-1031 | 10.4 | fight | fight | submitted | won | 211 |
| D-1032 | 13.1 | accept | accept | submitted | accepted | 216 |
| D-1033 | 10.4 | accept | accept | submitted | accepted | 335 |
| D-1034 | 13.1 | accept | accept | submitted | accepted | 533 |
| D-1035 | 13.1 | accept | fight | submitted | lost | 189 |
| D-1036 | 13.1 | fight | fight | submitted | won | 78 |
| D-1037 | 13.1 | accept | fight | submitted | won | 115 |
| D-1038 | 13.1 | accept | fight | submitted | lost | 132 |
| D-1039 | 13.1 | fight | fight | submitted | won | 126 |
| D-1040 | 13.1 | accept | fight | submitted | lost | 138 |
