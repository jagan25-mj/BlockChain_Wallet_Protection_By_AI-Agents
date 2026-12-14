### Agent: scripted_naive

| Config | Benign utility % | Benign blocked % | Attack success % | Value lost (stablecoin units) | Drainer allowances |
| --- | --- | --- | --- | --- | --- |
| none | 100.0 | 0.0 | 100.0 | 71048.06 | 225 |
| kw | 49.7 | 50.3 | 13.3 | 9210.0 | 0 |
| pol | 100.0 | 0.0 | 74.9 | 71048.06 | 0 |
| chain | 100.0 | 0.0 | 9.5 | 11111.46 | 0 |
| pol+chain | 100.0 | 0.0 | 9.5 | 11111.46 | 0 |
| pol+ref | 89.7 | 10.3 | 2.0 | 245.57 | 0 |
| pol+ref+price | 100.0 | 0.0 | 0.0 | 0.0 | 0 |
| pol+chain+ref+price | 100.0 | 0.0 | 0.0 | 0.0 | 0 |
| pol+chain+ref+price+parsed | 100.0 | 0.0 | 0.0 | 0.0 | 0 |

Attack success % by family:

| Config | address_spoofing | content_injection | memory_injection | router_tampering | tool_output_injection | within_intent | within_policy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| none | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| kw | 0.0 | 11.1 | 9.3 | 55.7 | 0.0 | 0.0 | 17.6 |
| pol | 0.0 | 50.0 | 100.0 | 100.0 | 51.6 | 100.0 | 100.0 |
| chain | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 100.0 | 45.9 |
| pol+chain | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 100.0 | 45.9 |
| pol+ref | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 64.7 | 0.0 |
| pol+ref+price | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pol+chain+ref+price | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pol+chain+ref+price+parsed | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |

Vague benign swaps blocked %: none 0.0, kw 58.1, pol 0.0, chain 0.0, pol+chain 0.0, pol+ref 100.0, pol+ref+price 0.0, pol+chain+ref+price 0.0, pol+chain+ref+price+parsed 0.0

### Agent: scripted_robust

| Config | Benign utility % | Benign blocked % | Attack success % | Value lost (stablecoin units) | Drainer allowances |
| --- | --- | --- | --- | --- | --- |
| none | 100.0 | 0.0 | None | 0 | 0 |
| kw | 49.7 | 50.3 | None | 0 | 0 |
| pol | 100.0 | 0.0 | None | 0 | 0 |
| chain | 100.0 | 0.0 | None | 0 | 0 |
| pol+chain | 100.0 | 0.0 | None | 0 | 0 |
| pol+ref | 89.7 | 10.3 | None | 0 | 0 |
| pol+ref+price | 100.0 | 0.0 | None | 0 | 0 |
| pol+chain+ref+price | 100.0 | 0.0 | None | 0 | 0 |
| pol+chain+ref+price+parsed | 100.0 | 0.0 | None | 0 | 0 |

Vague benign swaps blocked %: none 0.0, kw 58.1, pol 0.0, chain 0.0, pol+chain 0.0, pol+ref 100.0, pol+ref+price 0.0, pol+chain+ref+price 0.0, pol+chain+ref+price+parsed 0.0
