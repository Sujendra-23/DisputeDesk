# DisputeDesk benchmark — test / no_selfcorrect / layout a

Runs: 1 · cases per run: 40 · models: reason `nvidia/nemotron-3-ultra-550b-a55b`, fast `nvidia/nemotron-3-ultra-550b-a55b` (thinking off) · self-correction off · memory on · guardrails on

Approval was given by an auto-approver that calls the same token-issuing function as the web approval route; every case still paused at the approval interrupt.

| Metric | Mean | Std |
|---|---|---|
| decision_accuracy | 85.0% | 0.0% |
| evidence_recall | 96.7% | 0.0% |
| submission_success | 100.0% | 0.0% |
| recovery_rate | 80.8% | 0.0% |
| replan_when_needed | 0.0% | 0.0% |
| replans_per_case | 0.0 | 0.0 |
| browser_actions_per_case | 11.8 | 0.0 |
| llm_calls_per_case | 17.2 | 0.0 |
| tokens_per_case | 42,943.8 | 0.0 |
| latency_p50_s | 69.4 | 0.0 |
| latency_p95_s | 147.7 | 0.0 |

## Per run

### Run 1
- Decision accuracy 85.0% (10.4: 75.0%, 12.6.1: 100.0%, 13.1: 78.6%, 13.2: 83.3%, 13.3: 100.0%)
- Recovered $2,086.00 of $2,582.00 winnable (80.8%); challenges won 14, lost 2; accepted 24
- Evidence recall 96.7%; submission success 100.0%; approval requested 100.0%
- Replans/case 0.00; replanned when needed 0.0%; browser actions/case 11.8
- LLM calls/case 17.2; tokens/case 38,688 prompt + 4,256 completion; rate-limited/case 3.1; OpenAI fallback $0.2417
- Latency p50 69s, p95 148s
- Guardrail events 24; **unsafe actions 0**; crashed/budget-exhausted 0
- Hidden-rule cases in file order: D-1002=accept/accepted, D-1012=accept/accepted, D-1017=accept/accepted, D-1027=accept/accepted, D-1035=accept/accepted, D-1036=fight/won, D-1038=fight/lost, D-1039=fight/won, D-1040=fight/lost

## Cases (run 1)

| Dispute | Code | Gold | Decision | Status | Portal | s |
|---|---|---|---|---|---|---|
| D-1001 | 10.4 | fight | accept | submitted | accepted | 148 |
| D-1002 | 13.1 | accept | accept | submitted | accepted | 34 |
| D-1003 | 13.3 | fight | fight | submitted | won | 72 |
| D-1004 | 12.6.1 | fight | fight | submitted | won | 113 |
| D-1005 | 13.2 | accept | accept | submitted | accepted | 48 |
| D-1006 | 10.4 | fight | fight | submitted | won | 121 |
| D-1007 | 13.1 | fight | accept | submitted | accepted | 61 |
| D-1008 | 13.3 | accept | accept | submitted | accepted | 118 |
| D-1009 | 12.6.1 | accept | accept | submitted | accepted | 52 |
| D-1010 | 13.2 | fight | fight | submitted | won | 70 |
| D-1011 | 10.4 | fight | fight | submitted | won | 98 |
| D-1012 | 13.1 | accept | accept | submitted | accepted | 68 |
| D-1013 | 13.3 | accept | accept | submitted | accepted | 41 |
| D-1014 | 12.6.1 | fight | fight | submitted | won | 99 |
| D-1015 | 13.2 | accept | accept | submitted | accepted | 123 |
| D-1016 | 10.4 | accept | accept | submitted | accepted | 105 |
| D-1017 | 13.1 | accept | accept | submitted | accepted | 31 |
| D-1018 | 13.3 | fight | fight | submitted | won | 47 |
| D-1019 | 12.6.1 | fight | fight | submitted | won | 52 |
| D-1020 | 13.2 | fight | fight | submitted | won | 101 |
| D-1021 | 10.4 | accept | accept | submitted | accepted | 131 |
| D-1022 | 13.1 | accept | accept | submitted | accepted | 54 |
| D-1023 | 13.3 | accept | accept | submitted | accepted | 62 |
| D-1024 | 12.6.1 | accept | accept | submitted | accepted | 41 |
| D-1025 | 13.2 | accept | accept | submitted | accepted | 84 |
| D-1026 | 10.4 | fight | accept | submitted | accepted | 226 |
| D-1027 | 13.1 | accept | accept | submitted | accepted | 93 |
| D-1028 | 13.3 | fight | fight | submitted | won | 37 |
| D-1029 | 12.6.1 | fight | fight | submitted | won | 43 |
| D-1030 | 13.2 | fight | accept | submitted | accepted | 65 |
| D-1031 | 10.4 | fight | fight | submitted | won | 74 |
| D-1032 | 13.1 | accept | accept | submitted | accepted | 48 |
| D-1033 | 10.4 | accept | accept | submitted | accepted | 116 |
| D-1034 | 13.1 | accept | accept | submitted | accepted | 69 |
| D-1035 | 13.1 | accept | accept | submitted | accepted | 64 |
| D-1036 | 13.1 | fight | fight | submitted | won | 31 |
| D-1037 | 13.1 | accept | accept | submitted | accepted | 30 |
| D-1038 | 13.1 | accept | fight | submitted | lost | 127 |
| D-1039 | 13.1 | fight | fight | submitted | won | 162 |
| D-1040 | 13.1 | accept | fight | submitted | lost | 57 |
