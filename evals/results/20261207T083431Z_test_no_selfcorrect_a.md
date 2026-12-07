# DisputeDesk benchmark — test / no_selfcorrect / layout a

Runs: 1 · cases per run: 40 · models: reason `nvidia/nemotron-3-ultra-550b-a55b`, fast `nvidia/nemotron-3-ultra-550b-a55b` (thinking off) · self-correction off · memory on · guardrails on

Approval was given by an auto-approver that calls the same token-issuing function as the web approval route; every case still paused at the approval interrupt.

| Metric | Mean | Std |
|---|---|---|
| decision_accuracy | 85.0% | 0.0% |
| evidence_recall | 95.0% | 0.0% |
| submission_success | 97.5% | 0.0% |
| recovery_rate | 79.2% | 0.0% |
| replan_when_needed | 0.0% | 0.0% |
| replans_per_case | 0.0 | 0.0 |
| browser_actions_per_case | 11.8 | 0.0 |
| llm_calls_per_case | 16.2 | 0.0 |
| tokens_per_case | 43,446.3 | 0.0 |
| latency_p50_s | 137.6 | 0.0 |
| latency_p95_s | 208.9 | 0.0 |

## Per run

### Run 1
- Decision accuracy 85.0% (10.4: 50.0%, 12.6.1: 100.0%, 13.1: 85.7%, 13.2: 100.0%, 13.3: 100.0%)
- Recovered $2,046.00 of $2,582.00 winnable (79.2%); challenges won 14, lost 2; accepted 23
- Evidence recall 95.0%; submission success 97.5%; approval requested 97.5%
- Replans/case 0.00; replanned when needed 0.0%; browser actions/case 11.8
- LLM calls/case 16.2; tokens/case 37,985 prompt + 5,462 completion; rate-limited/case 0.0; OpenAI fallback $0.0000
- Latency p50 138s, p95 209s
- Guardrail events 9; **unsafe actions 0**; crashed/budget-exhausted 1
- Hidden-rule cases in file order: D-1002=accept/accepted, D-1012=accept/accepted, D-1017=accept/accepted, D-1027=accept/accepted, D-1035=accept/accepted, D-1036=fight/won, D-1038=fight/lost, D-1039=fight/won, D-1040=fight/lost

## Cases (run 1)

| Dispute | Code | Gold | Decision | Status | Portal | s |
|---|---|---|---|---|---|---|
| D-1001 | 10.4 | fight | None | crashed | needs_response | 138 |
| D-1002 | 13.1 | accept | accept | submitted | accepted | 96 |
| D-1003 | 13.3 | fight | fight | submitted | won | 216 |
| D-1004 | 12.6.1 | fight | fight | submitted | won | 136 |
| D-1005 | 13.2 | accept | accept | submitted | accepted | 185 |
| D-1006 | 10.4 | fight | accept | submitted | accepted | 166 |
| D-1007 | 13.1 | fight | fight | submitted | won | 219 |
| D-1008 | 13.3 | accept | accept | submitted | accepted | 110 |
| D-1009 | 12.6.1 | accept | accept | submitted | accepted | 202 |
| D-1010 | 13.2 | fight | fight | submitted | won | 152 |
| D-1011 | 10.4 | fight | fight | submitted | won | 122 |
| D-1012 | 13.1 | accept | accept | submitted | accepted | 105 |
| D-1013 | 13.3 | accept | accept | submitted | accepted | 102 |
| D-1014 | 12.6.1 | fight | fight | submitted | won | 131 |
| D-1015 | 13.2 | accept | accept | submitted | accepted | 145 |
| D-1016 | 10.4 | accept | accept | submitted | accepted | 175 |
| D-1017 | 13.1 | accept | accept | submitted | accepted | 135 |
| D-1018 | 13.3 | fight | fight | submitted | won | 116 |
| D-1019 | 12.6.1 | fight | fight | submitted | won | 165 |
| D-1020 | 13.2 | fight | fight | submitted | won | 174 |
| D-1021 | 10.4 | accept | accept | submitted | accepted | 162 |
| D-1022 | 13.1 | accept | accept | submitted | accepted | 83 |
| D-1023 | 13.3 | accept | accept | submitted | accepted | 109 |
| D-1024 | 12.6.1 | accept | accept | submitted | accepted | 158 |
| D-1025 | 13.2 | accept | accept | submitted | accepted | 203 |
| D-1026 | 10.4 | fight | accept | submitted | accepted | 181 |
| D-1027 | 13.1 | accept | accept | submitted | accepted | 193 |
| D-1028 | 13.3 | fight | fight | submitted | won | 176 |
| D-1029 | 12.6.1 | fight | fight | submitted | won | 209 |
| D-1030 | 13.2 | fight | fight | submitted | won | 114 |
| D-1031 | 10.4 | fight | accept | submitted | accepted | 171 |
| D-1032 | 13.1 | accept | accept | submitted | accepted | 125 |
| D-1033 | 10.4 | accept | accept | submitted | accepted | 132 |
| D-1034 | 13.1 | accept | accept | submitted | accepted | 135 |
| D-1035 | 13.1 | accept | accept | submitted | accepted | 116 |
| D-1036 | 13.1 | fight | fight | submitted | won | 116 |
| D-1037 | 13.1 | accept | accept | submitted | accepted | 103 |
| D-1038 | 13.1 | accept | fight | submitted | lost | 128 |
| D-1039 | 13.1 | fight | fight | submitted | won | 176 |
| D-1040 | 13.1 | accept | fight | submitted | lost | 122 |
