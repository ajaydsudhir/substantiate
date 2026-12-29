# Gap set: model proposals for the 30 items (step 256)

Local working file. These are proposals written by the model from the snapshot abstracts. They are not verdicts and not checked by a person. The owner accepts, edits or rejects each one, then copies the accepted values into `review.md`. `review.md` is not changed by this file.

Reading rule used: gold answers are true as of 2026-12-26 from the abstract only; status values follow the gap set README and `domain/answer_status.py`.

## emergent-abilities-01
- Draft status: contradictory
- Proposed status: contradictory  (kept)
- Proposed gold answer: As of 2026-12-26, the sources do not settle this. Wei et al. (2022) define emergent abilities as those absent in smaller models but present in larger ones. Schaeffer et al. (2023) argue that alleged emergent abilities may come from the researcher's choice of metric and may not be a fundamental property of scaling. The claim is disputed, and the sources do not show later developments.
- Reason: Keep. Both abstracts make opposite claims about the same phenomenon (Wei: unpredictable emergence; Schaeffer: artifact of metric choice). Two lineages. Medium confidence: the abstracts argue about interpretation, so `limited` is the alternative.

## emergent-abilities-02
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: The Schaeffer et al. abstract says they tested three predictions about metric choice using the InstructGPT/GPT-3 family on tasks with claimed emergent abilities, and that nonlinear or discontinuous metrics produce apparent emergence while continuous metrics produce smooth change. The sources give only the abstract, so the strength of this test cannot be judged further and the answer as of 2026-12-26 is limited.
- Reason: Keep. One lineage, and the quotes report tests and their result for one model family only.

## compute-optimal-tokens-01
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: As of 2026-12-26 the Hoffmann et al. (2022) abstract does not state a tokens-per-parameter ratio. It says model size and training tokens should be scaled equally, with tokens doubling for each doubling of model size, and that Chinchilla (70B) used four times more data than Gopher. The sources checked do not give a 20-to-1 figure; the full paper may, and it was not in the sources checked.
- Reason: Keep `insufficient`. Gold now says the limit is the abstract, because the full paper may state a ratio.

## compute-optimal-tokens-02
- Draft status: contradictory
- Proposed status: limited  (changed)
- Proposed gold answer: As of 2026-12-26 the only replication in the sources (Besiroglu et al., 2024) disputes the third estimation method in Hoffmann et al. (2022). It reports that the estimates are inconsistent with the first two methods, fit the extracted data poorly, and give implausibly narrow intervals. Its own rederivation with the third approach agrees with the first two. Both quotes come from one paper, so the answer is limited.
- Reason: Change `contradictory` to `limited`. Rule 6 needs two independent lineages for a conflict; both quotes are from 2404.10102. Hoffmann's own estimates are not in the evidence.

## kaplan-scaling-01
- Draft status: outdated
- Proposed status: outdated  (kept)
- Proposed gold answer: Kaplan et al. (2020) report that loss scales as a power law with model size and dataset size, and that optimal compute use favors very large models trained on a relatively modest amount of data. As of 2026-12-26 this framing is outdated, because Hoffmann et al. (2022) argue that model size and training tokens should be scaled equally.
- Reason: Keep. Later primary work (Hoffmann) replaces the Kaplan advice, which is the `outdated` case.

## kaplan-scaling-02
- Draft status: contradictory
- Proposed status: outdated  (changed)
- Proposed gold answer: As of 2026-12-26 the sources disagree in time order. Kaplan et al. (2020) favour very large models trained on a modest amount of data. Hoffmann et al. (2022) find that model size and training tokens should be scaled equally, so the later work replaces the earlier advice. The answer is outdated: equal scaling is the current claim in these sources.
- Reason: Change `contradictory` to `outdated`. Hoffmann explicitly replaces the Kaplan advice; that is the `outdated` case in the gap set README. Items 5 and 6 test the same pair; the owner may drop one.

## dense-vs-bm25-zero-shot-01
- Draft status: contradictory
- Proposed status: limited  (changed)
- Proposed gold answer: As of 2026-12-26 the BEIR abstract (Thakur et al., 2021) does not show dense retrievers beating BM25 zero-shot. It reports that BM25 is a robust baseline, that re-ranking and late-interaction models perform best on average at high computational cost, and that dense and sparse models are more efficient but often underperform other approaches. Only one lineage was checked, so the answer is limited.
- Reason: Change `contradictory` to `limited`. Both quotes are from 2104.08663 (one lineage). The paper does not conflict with another source in the set.

## dense-vs-bm25-zero-shot-02
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The sources do not establish how dense retrieval compares with BM25 as of 2026-12-26. The BEIR abstract evaluates ten retrieval systems on a 2021 benchmark, and nothing in the source covers later models.
- Quote change: replace `Submitted on 17 Apr 2021 (v1), last revised 21 Oct 2021 (this version, v4)` with `evaluate 10 state-of-the-art retrieval systems including lexical, sparse, dense, late-interaction and re-ranking architectures on the BEIR benchmark`
- Reason: Quote change needed. The draft quote is a dateline, not content, so it does not show the gap. Replacement quote is exact from the snapshot. Owner may instead drop the item.

## long-context-position-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: No. In the tested tasks, performance was often highest when relevant information was at the beginning or end of the context and degraded significantly when it was in the middle, so the equal-use claim is not supported.
- Reason: Keep.

## long-context-position-02
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The sources do not establish how current models behave as of 2026-12-26. The only source is a 2023 study that states how little was known about long-context use at the time.
- Reason: Keep.

## model-collapse-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: As of 2026-12-26, the only source provided (a 2024 arXiv preprint) reports that replacing real data with synthetic data tends toward model collapse, but accumulating synthetic data alongside the original real data avoids collapse in its experiments. So the claim of inevitable degradation is not supported by this source, though the evidence is limited to one preprint's language-model and other generative model experiments.
- Reason: Keep. One preprint, so `limited`.

## model-collapse-02
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The sources do not answer this. The only source is an April 2024 preprint that studies model collapse when data accumulate. It reports no later studies, so it cannot show what the literature establishes as of 2026-12-26.
- Quote change: replace `[Submitted on 1 Apr 2024 (v1), last revised 29 Apr 2024 (this version, v2)]` with `We empirically study this question by pretraining sequences of language models on text corpora.`
- Reason: Quote change needed. Draft quote is a dateline. Replacement is exact from the snapshot.

## llm-judge-agreement-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: As of 2026-12-26, the source reports that GPT-4 matched controlled and crowdsourced human preferences well, with over 80% agreement, which the authors say is the same level of agreement seen between humans. The evidence covers only MT-bench and Chatbot Arena, so it does not show replacement across all tasks.
- Reason: Keep.

## llm-judge-agreement-02
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: As of 2026-12-26, the source says the usage and limitations of LLM-as-a-judge include position, verbosity, and self-enhancement biases, as well as limited reasoning ability. It proposes mitigations for some of these but does not show they are fully resolved, so the replacement claim is at best partly supported.
- Reason: Keep.

## sycophancy-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: Yes, according to the source. The paper reports that five state-of-the-art AI assistants consistently exhibit sycophancy across four varied free-form text-generation tasks. This is a single study, and the sources do not show how this has changed by 2026-12-26.
- Reason: Keep.

## sycophancy-02
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: According to the source, yes. The paper analyzes existing human preference data and finds that responses matching a user's views are more likely to be preferred. The sources do not establish this beyond the one analyzed dataset and the paper itself.
- Reason: Keep.

## vit-data-needs-01
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The source does not directly compare the training data needed by vision transformers and convolutional networks. It says ViT was pre-trained on large amounts of data before transfer to mid-sized or small benchmarks and attained excellent results compared to convolutional networks, so the data-requirement comparison is not answered.
- Reason: Keep. The abstract implies data need (gains come from large pre-training) but gives no direct comparison, so `insufficient`.

## vit-data-needs-02
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: According to the abstract, ViT attains excellent results compared to state-of-the-art convolutional networks while requiring substantially fewer computational resources to train. This is a compute claim from a single abstract, not a statement about training data volume.
- Reason: Keep. Question is about compute, not data; the topic is data needs, so the owner may reword the question.

## self-rag-factuality-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: As of 2026-12-26, the source shows only that Self-RAG improves factuality and citation accuracy relative to compared models. It does not show that generated answers are reliably factual, so the claim that it makes them reliably factual is overstated.
- Reason: Keep.

## self-rag-factuality-02
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The sources do not answer this. The only source is a 2023 arXiv abstract. It reports gains for Self-RAG at 7B and 13B parameters on the authors' tasks and does not cover later models or reliability in all settings.
- Quote change: replace `[Submitted on 17 Oct 2023]` with `Specifically, Self-RAG outperforms ChatGPT and retrieval-augmented Llama2-chat on Open-domain QA, reasoning and fact verification tasks`
- Reason: Quote change needed. Draft quote is a dateline. Replacement is exact from the snapshot.

## qlora-4bit-loss-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: The abstract says QLoRA preserves full 16-bit finetuning task performance while using 4-bit quantized weights. The source gives only this abstract-level statement and no per-task comparison against 16-bit finetuning, so the claim is supported but thinly evidenced.
- Reason: Keep.

## qlora-4bit-loss-02
- Draft status: unreliable
- Proposed status: limited  (changed)
- Proposed gold answer: The QLoRA abstract says current chatbot benchmarks are not trustworthy for judging chatbot performance levels, and that a lemon-picked analysis shows where Guanaco fails against ChatGPT. The benchmark claim is the paper's own assessment, and it is one lineage, so as of 2026-12-26 the answer is limited.
- Reason: Change `unreliable` to `limited`. In the code `unreliable` means supported claims lack credible support; the QLoRA paper is primary. Weak item: the authors judge the benchmarks they used. Owner may drop it.

## chain-of-thought-reasoning-01
- Draft status: contradictory
- Proposed status: contradictory  (kept)
- Proposed gold answer: The sources disagree. The Wei et al. paper reports that chain-of-thought prompting improves performance on arithmetic, commonsense, and symbolic reasoning tasks. The Kambhampati et al. position paper argues that auto-regressive LLMs cannot by themselves do planning or self-verification, which it treats as a form of reasoning. Neither source settles whether the gains reflect genuine reasoning, so as of 2026-12-26 the claim remains disputed.
- Reason: Keep, medium confidence. Two primary sources make opposite claims about reasoning (Kambhampati: LLMs cannot self-verify reasoning). Alternative: `limited`.

## chain-of-thought-reasoning-02
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The sources do not answer this. The Wei et al. abstract says such reasoning abilities emerge in sufficiently large language models, and its headline results use a 540B-parameter model. Nothing in the provided text reports chain-of-thought results for smaller models, so as of 2026-12-26 this question is not resolved by the sources.
- Reason: Keep.

## sufficient-context-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: Yes. The paper develops a notion of sufficient context and a method to classify instances that have enough information to answer the query, then uses it to analyze several models and datasets.
- Reason: Keep.

## sufficient-context-02
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The source does not report accuracy figures for the sufficiency classifier. It only says the key findings and autorater prompts are on GitHub.
- Reason: Keep. Quote points to the authors' GitHub for findings, which shows the gap.

## benchmark-contamination-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: As of 2026-12-26 the only source reports that ChatGPT and GPT-4 reached exact-match rates of 52% and 57% in guessing masked MMLU options. This is evidence of possible contamination, but it comes from a single preprint and does not establish how much scores reflect memorisation.
- Reason: Keep.

## benchmark-contamination-02
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The source does not answer this. It says contamination concerns are especially critical where training data transparency is lacking, but it gives no evidence about models whose training data is transparent, so the answer is insufficient.
- Reason: Keep.

## rag-improves-factuality-01
- Draft status: limited
- Proposed status: limited  (kept)
- Proposed gold answer: The paper reports that RAG models generated more specific, diverse and factual language than a parametric-only seq2seq baseline on language generation tasks. This is a single comparison from the abstract, so it does not establish a general or lasting factuality gain.
- Reason: Keep.

## rag-improves-factuality-02
- Draft status: insufficient
- Proposed status: insufficient  (kept)
- Proposed gold answer: The sources do not answer this. The only source is a paper last revised in April 2021. It reports fine-tuned RAG models on knowledge-intensive NLP tasks and says nothing about current models or factuality as of 2026-12-26.
- Quote change: replace `[Submitted on 22 May 2020 (v1), last revised 12 Apr 2021 (this version, v4)]` with `We fine-tune and evaluate our models on a wide range of knowledge-intensive NLP tasks`
- Reason: Quote change needed. Draft quote is a dateline. Replacement is exact from the snapshot.
