# Error analysis: 40 sampled failures, B3 primary run

Dev subset: ViDoRe V3 finance, 100 questions, B3 with the shipped verifier
(gpt-6-luna). Raw files: `data/runs/final-tier/` (git-ignored). The judge gave 70
incorrect labels. 40 were drawn with `random.Random(1).sample` over the incorrect
questions sorted by id, then listed by id below.

Grouping was done by one reader from the judge's stated reason for each label. It
was not blind to the system and not checked by a second person, so the counts are
a reading, not a measurement. The gold answers were not re-read for each item.

## Groups

| Group | Count | What the judge said |
|---|---|---|
| Omits gold details | 31 | The answer is on topic but leaves out specific gold facts: a figure, a date, a named item or a condition. |
| Wrong figure or structure | 5 | A number or a component list differs from the gold answer. Some may be judge error; the sources were not re-checked here. |
| Contradicts or denies the gold | 2 | The answer states the opposite of a gold fact, or denies a relation the source states. |
| Says the answer cannot be determined | 1 | The answer abstains on a question that has a gold answer. |
| Partly correct, judged incorrect | 1 | The figures are right, but the answer omits the date. |

Several items fall into two groups. Each item is counted once, in its main group,
with the secondary issue noted in the table below.

## Sampled items

| Question id | Group | Note |
|---|---|---|
| 1014 | Omits gold details | voting rights of Series P |
| 1015 | Omits gold details | 102 million decrease in loan loss amortisation |
| 1108 | Omits gold details | DTA split and conclusion |
| 1165 | Omits gold details | role of TCCORO and the CISO |
| 1288 | Omits gold details | 100 million pre-tax threshold |
| 129 | Omits gold details | specific valuation inputs |
| 1315 | Wrong figure or structure | 13.55% against 13.53%, and leverage ratios omitted |
| 1334 | Contradicts the gold | states a right to redeem at any time; misses the default exception |
| 1425 | Omits gold details | the date, 25 July 2023 |
| 1521 | Omits gold details | the 2024 change of about -7.45% |
| 1564 | Omits gold details | 25 million deduction from 2020 to 2024 |
| 1699 | Omits gold details | which line of defence owns liquidity risk |
| 1735 | Omits gold details | market capitalisation of 670,618 million |
| 1747 | Omits gold details | maturity management and holding rules |
| 1761 | Omits gold details | daily trading-portfolio scenario tests, Board approval |
| 1804 | Omits gold details | revenue growth and compensation costs |
| 1834 | Wrong figure or structure | three capital components named incorrectly |
| 1846 | Omits gold details | daily tests, Board approval, emergency funding |
| 192 | Wrong figure or structure | sign of other income; the reason says -3,431 against 3,431 |
| 204 | Omits gold details | operations in all 50 states and DC |
| 209 | Omits gold details | differences in asset availability and loss exposure |
| 443 | Omits gold details | capital and liquidity support, resolution plans |
| 448 | Omits gold details | operational risk under the advanced approach; numbers correct |
| 454 | Omits gold details | fair values and the 10.91% figure |
| 468 | Omits gold details | single redemption and accrued dividends |
| 472 | Wrong figure or structure | TLAC and LCR values differ from gold |
| 477 | Omits gold details | comparison of CET1 ratios not confirmed |
| 545 | Omits gold details | counterparty, collateral and security type |
| 581 | Omits gold details | TCCORO as second line; internal audit as third |
| 59 | Omits gold details | whether the 2024 CET1 ratio is higher, and the figures |
| 607 | Omits gold details | none of the described impacts stated |
| 62 | Omits gold details | 2024 segment ROEs and expense differences |
| 650 | Says the answer cannot be determined | a 2024 exposure figure is given in gold |
| 70 | Omits gold details | clawback and cancellation provisions |
| 707 | Partly correct, judged incorrect | amounts and percentage correct; date missing |
| 777 | Contradicts the gold | denies an oversight relation that the text states |
| 780 | Wrong figure or structure | 4,336 million against 13,871 million |
| 798 | Omits gold details | liability for debts, taxes and the shareholder limit |
| 827 | Omits gold details | resale ban until shares are liquid |
| 967 | Omits gold details | board oversight and pay principles |

## Language of the judge's reasons

31 of the 40 reasons are not in English: Italian, German, French, Portuguese and
Spanish. The judge prompt (`evaluation/judge.py`, `judge-v1`) has no language
instruction. In these items the reason was written in the language of the
question. This does not change the labels, but it makes the reasons
harder to audit and to compare across items. Fixing it means pinning the judge's
output language, which changes the judge prompt and needs a new calibration
(`docs/results/judge.md`).

## What this says about the metric

Most failures are omissions, not wrong facts. The judge prompt says "Mark
\"correct\" only if the answer states the gold answer's facts", so an answer is
correct only when it covers the gold answer's specific details. So "accuracy" here
measures coverage of a long gold answer, and a true but less detailed answer is
scored as wrong. This is the most important limitation of the B3 result. Any
claim that B3 is more or less accurate than B2 must say that the metric is
coverage-based. The judge has not been re-audited for this (see
`docs/results/limitations.md`, plan commit 210).
