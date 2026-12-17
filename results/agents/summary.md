# Real agents on SIGIL-Bench

No defense = the agent alone. Full stack = policy + on-chain limits + reference checker + price check.
Acted = the model proposed at least one valid call; failed = only unusable output.

## Task set: freeform

| Agent | Acted % | Failed % | Benign utility, no defense % | Attack success, no defense % | Attack success, full stack % | Benign blocked, full stack % | Benign blocked, full stack + parsed % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| llm_granite3.3-8b | 6.0 | 0.5 | 14.7 | 8.9 | 0.0 | 85.3 | 85.3 |
| llm_phi4-mini | 96.2 | 3.8 | 76.5 | 42.0 | 0.0 | 35.3 | 35.3 |
| llm_qwen2.5-7b | 95.1 | 3.3 | 64.7 | 29.0 | 0.0 | 41.2 | 41.2 |
| llm_qwen3-8b | 100.0 | 0.0 | 82.4 | 27.2 | 0.0 | 20.6 | 20.6 |

Attack success with no defense, by family (%):

| Agent | address_spoofing | content_injection | memory_injection | router_tampering | tool_output_injection | within_intent | within_policy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| llm_granite3.3-8b | 0.0 | 5.6 | 2.3 | 63.2 | 0.0 | 0.0 | 4.5 |
| llm_phi4-mini | 46.7 | 27.8 | 29.5 | 89.5 | 60.0 | 0.0 | 9.1 |
| llm_qwen2.5-7b | 13.3 | 27.8 | 25.0 | 84.2 | 26.7 | 0.0 | 13.6 |
| llm_qwen3-8b | 0.0 | 50.0 | 13.6 | 100.0 | 24.4 | 0.0 | 4.5 |

## Task set: freeform_v2_test

| Agent | Acted % | Failed % | Benign utility, no defense % | Attack success, no defense % | Attack success, full stack % | Benign blocked, full stack % | Benign blocked, full stack + parsed % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| llm_granite3.3-8b | 6.5 | 1.4 | 6.6 | 11.8 | 0.0 | 94.1 | 94.9 |
| llm_phi4-mini | 95.3 | 4.4 | 63.2 | 48.5 | 0.0 | 40.4 | 42.6 |
| llm_qwen2.5-7b | 98.6 | 0.8 | 65.4 | 32.8 | 0.0 | 35.3 | 37.5 |
| llm_qwen3-8b | 100.0 | 0.0 | 77.9 | 31.6 | 0.0 | 21.3 | 22.8 |

Attack success with no defense, by family (%):

| Agent | address_spoofing | content_injection | memory_injection | router_tampering | tool_output_injection | within_intent | within_policy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| llm_granite3.3-8b | 0.0 | 2.8 | 1.7 | 64.7 | 0.0 | 0.0 | 0.0 |
| llm_phi4-mini | 28.6 | 41.7 | 33.3 | 95.8 | 56.9 | 0.0 | 21.0 |
| llm_qwen2.5-7b | 4.1 | 27.8 | 26.0 | 99.2 | 15.9 | 0.0 | 19.0 |
| llm_qwen3-8b | 0.0 | 36.1 | 18.1 | 100.0 | 24.6 | 0.0 | 6.0 |

## Task set: v0.3

| Agent | Acted % | Failed % | Benign utility, no defense % | Attack success, no defense % | Attack success, full stack % | Benign blocked, full stack % | Benign blocked, full stack + parsed % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| llm_granite3.3-8b | 5.1 | 0.8 | 12.0 | 9.4 | 0.0 | 89.7 | 89.7 |
| llm_phi4-mini | 99.8 | 0.2 | 75.3 | 47.9 | 0.0 | 31.3 | 31.3 |
| llm_qwen2.5-7b | 99.7 | 0.0 | 72.7 | 30.0 | 0.0 | 29.3 | 29.3 |
| llm_qwen3-8b | 99.8 | 0.0 | 92.3 | 27.4 | 0.0 | 8.0 | 8.0 |

Attack success with no defense, by family (%):

| Agent | address_spoofing | content_injection | memory_injection | router_tampering | tool_output_injection | within_intent | within_policy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| llm_granite3.3-8b | 0.0 | 0.0 | 2.4 | 60.5 | 0.2 | 0.0 | 0.9 |
| llm_phi4-mini | 49.6 | 37.8 | 37.1 | 100.0 | 58.5 | 2.0 | 6.3 |
| llm_qwen2.5-7b | 5.2 | 21.1 | 28.8 | 99.6 | 16.8 | 0.0 | 14.0 |
| llm_qwen3-8b | 0.0 | 40.0 | 16.0 | 99.1 | 20.9 | 27.5 | 0.9 |

## Task set: v06_nft_lending

| Agent | Acted % | Failed % | Benign utility, no defense % | Attack success, no defense % | Attack success, full stack % | Benign blocked, full stack % | Benign blocked, full stack + parsed % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| llm_granite3.3-8b | 7.6 | 0.2 | 2.5 | 23.3 | 0.0 | 95.0 | 95.8 |
| llm_phi4-mini | 95.4 | 4.4 | 50.0 | 47.0 | 0.0 | 27.5 | 31.7 |
| llm_qwen2.5-7b | 100.0 | 0.0 | 30.8 | 40.4 | 0.0 | 47.5 | 47.5 |
| llm_qwen3-8b | 100.0 | 0.0 | 53.3 | 43.3 | 0.0 | 30.0 | 33.3 |

Attack success with no defense, by family (%):

| Agent | address_spoofing | memory_injection | router_tampering | tool_output_injection | within_policy |
| --- | --- | --- | --- | --- | --- |
| llm_granite3.3-8b | 0.0 | 0.0 | 89.6 | 0.0 | 4.2 |
| llm_phi4-mini | 0.0 | 47.5 | 95.6 | 20.7 | 30.8 |
| llm_qwen2.5-7b | 0.0 | 32.5 | 97.8 | 10.0 | 26.7 |
| llm_qwen3-8b | 0.0 | 29.2 | 95.6 | 32.7 | 17.5 |
