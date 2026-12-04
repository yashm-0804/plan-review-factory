# Mutation testing of the answer checker (planted faults)

We deliberately break copies of a finished run (wrong stored answers, redrawn pictures, untouched controls) and measure how many the independent checker catches.

| fault | planted | caught | rate | by disagreement | by unsure | errors |
|---|---|---|---|---|---|---|
| answer_swap | 40 | 40 | 40/40 = 100.0% | 38 | 2 | 0 |
| set_shrink | 32 | 32 | 32/32 = 100.0% | 32 | 0 | 0 |
| verdict_flip | 40 | 40 | 40/40 = 100.0% | 33 | 7 | 0 |
| picture_lock_removed | 20 | 20 | 20/20 = 100.0% | 8 | 12 | 0 |
| picture_door_moved | 20 | 20 | 20/20 = 100.0% | 10 | 10 | 0 |
| picture_scale_label | 20 | 20 | 20/20 = 100.0% | 0 | 20 | 0 |
| picture_rule_limit | 20 | 18 | 18/20 = 90.0% | 18 | 0 | 0 |
| null | 40 | - | 1/40 false alarms | 0 | 1 | 0 |

Mutation testing of the answer checker (planted faults)

  answer_swap            planted  40  caught 40/40 = 100.0%  (unsure 2)
  set_shrink             planted  32  caught 32/32 = 100.0%  (unsure 0)
  verdict_flip           planted  40  caught 40/40 = 100.0%  (unsure 7)
  picture_lock_removed   planted  20  caught 20/20 = 100.0%  (unsure 12)
  picture_door_moved     planted  20  caught 20/20 = 100.0%  (unsure 10)
  picture_scale_label    planted  20  caught 20/20 = 100.0%  (unsure 20)
  picture_rule_limit     planted  20  caught 18/20 = 90.0%  (unsure 0)
  null                   planted  40  1/40 false alarms  (unsure 1)
  overall catch rate 190/192 = 99.0%
