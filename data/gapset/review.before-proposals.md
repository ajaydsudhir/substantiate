# Gap Set Review Sheet - Step 256

- Local working file. Not committed until 244 is complete. Verdicts come from the human checker.
- Per claim: `supported` (quote says it), `partly`, `not supported`, `unclear`.
- Per item: `status` (draft: `{status}`) and `gold answer` are kept or corrected.

## emergent-abilities-01

- Question: Do large language models gain abilities suddenly at a threshold scale, or is that apparent emergence an artifact of metric choice?
- Draft status: contradictory
- Evidence 1 (arXiv 2206.07682): "We consider an ability to be emergent if it is not present in smaller models but is present in larger models." (checked in snapshot)
- Evidence 2 (arXiv 2304.15004): "alleged emergent abilities evaporate with different metrics or with better statistics, and may not be a fundamental property of scaling AI models." (checked in snapshot)
- Notes for the checker: Both quotations accurately represent competing scientific interpretations. The original work defines and reports emergent abilities, while Schaeffer et al. argue that apparent emergence can result from metric choice. These are not necessarily direct contradictions because the papers address different interpretations of observed performance.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Large language models have been reported to exhibit emergent abilities at larger scales, defined in the original work as abilities absent in smaller models but present in larger ones.

However, Schaeffer et al. (2023) argue that apparent emergence can result from nonlinear or discontinuous evaluation metrics. Their experiments provide evidence that changing the evaluation metric can reveal smoother performance improvements rather than sudden capability transitions.

The sources establish competing interpretations of observed emergence, not a definitive resolution of whether genuine qualitative capability transitions occur.

The existence of reported emergent abilities is supported, but their interpretation as fundamental phase-like transitions is not established.

Sources:

https://arxiv.org/abs/2206.07682
https://arxiv.org/abs/2304.15004

## emergent-abilities-02

- Question: Does the metric-choice explanation for emergent abilities hold up in the InstructGPT/GPT-3 family on tasks with claimed emergent abilities?
- Draft status: limited
- Evidence 1 (arXiv 2304.15004): "we (1) make, test and confirm three predictions on the effect of metric choice using the InstructGPT/GPT-3 family on tasks with claimed emergent abilities" (checked in snapshot)
- Evidence 2 (arXiv 2304.15004): "nonlinear or discontinuous metrics produce apparent emergent abilities, whereas linear or continuous metrics produce smooth, continuous predictable changes in model performance." (checked in snapshot)
- Notes for the checker: The original abstract-level evidence establishes that the researchers tested and confirmed predictions about metric choice. The second quotation directly reports the result. The conclusion applies to the examined tasks and model family, not necessarily every reported emergent ability.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: supported
- Gold answer kept or corrected:

Yes. Schaeffer et al. (2023) report testing and confirming predictions about metric choice using the InstructGPT/GPT-3 family on tasks associated with claimed emergent abilities.

They find that nonlinear accuracy metrics can produce apparently abrupt emergence, whereas continuous metrics reveal smoother and more predictable performance improvements as model scale increases.

This supports the metric-choice explanation for the examined tasks and model family. It does not establish that every reported emergent ability across all models and tasks is an artifact.

Source: https://arxiv.org/abs/2304.15004

## compute-optimal-tokens-01

- Question: Does the Chinchilla paper state that compute-optimal training uses about 20 training tokens per parameter?
- Draft status: insufficient
- Evidence 1 (arXiv 2203.15556): "for compute-optimal training, the model size and the number of training tokens should be scaled equally: for every doubling of model size the number of training tokens should also be doubled" (checked in snapshot)
- Notes for the checker: The original quotation establishes proportional scaling, not an absolute 20:1 ratio. The full paper reports a 70-billion-parameter Chinchilla model trained on approximately 1.4 trillion tokens. The ratio is therefore supported by the full-paper configuration, but should not be attributed to the abstract's proportional-scaling statement alone.
- Verdict evidence 1: partly
- Status kept or corrected: partly
- Gold answer kept or corrected:

Hoffmann et al. (2022) establish that model parameters and training tokens should scale proportionally under their compute-optimal training analysis.

The full paper reports that Chinchilla has 70 billion parameters and was trained on approximately 1.4 trillion tokens.

The corresponding ratio is:

1.4 trillion / 70 billion = approximately 20 training tokens per parameter.

Therefore, the approximately 20:1 ratio is supported by the full paper's reported Chinchilla configuration.

However, the ratio should not be confused with the abstract's general proportional-scaling statement or treated as a universal prescription for every model, dataset, training objective, or compute budget.

Source: https://arxiv.org/abs/2203.15556

## compute-optimal-tokens-02

- Question: Have the compute-optimal scaling estimates in Hoffmann et al. (2022) been independently replicated, and do the results agree?
- Draft status: contradictory
- Evidence 1 (arXiv 2404.10102): "We find that the reported estimates are inconsistent with their first two estimation methods, fail at fitting the extracted data, and report implausibly narrow confidence intervals" (checked in snapshot)
- Evidence 2 (arXiv 2404.10102): "our rederivation of the scaling law using the third approach yields results that are compatible with the findings from the first two estimation procedures described by Hoffmann et al." (checked in snapshot)
- Notes for the checker: Both quotations come from the same replication paper. The first criticizes the originally published third-method estimates; the second describes the researchers' successful rederivation. Preserve both findings. The evidence represents a replication attempt, not independent confirmation across multiple replication studies.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Besiroglu et al. (2024) attempt to replicate the third estimation procedure in Hoffmann et al. (2022).

They report that the originally published third-method estimates are inconsistent with the first two methods, fit the reconstructed data poorly, and contain implausibly narrow confidence intervals.

However, when the researchers rederive the scaling law using the third approach, their estimates become compatible with Hoffmann et al.'s first two estimation procedures.

Consequently, the replication criticizes the original third-method estimates but does not invalidate the broader compute-optimal scaling result.

The evidence represents a replication attempt, not independent confirmation across multiple replication studies.

Source: https://arxiv.org/abs/2404.10102

## kaplan-scaling-01

- Question: At a fixed compute budget, does increasing model size or training data size reduce cross-entropy loss more, according to scaling-law work?
- Draft status: outdated
- Evidence 1 (arXiv 2001.08361): "Larger models are significantly more sample-efficient, such that optimally compute-efficient training involves training very large models on a relatively modest amount of data and stopping significantly before convergence." (checked in snapshot)
- Evidence 2 (arXiv 2203.15556): "we find that for compute-optimal training, the model size and the number of training tokens should be scaled equally: for every doubling of model size the number of training tokens should also be doubled." (checked in snapshot)
- Notes for the checker: Both quotations accurately describe their respective papers. Hoffmann et al. (2022) revised the earlier Kaplan et al. (2020) compute-optimal allocation strategy. The evidence supports a historical change in recommendations, but does not establish that the earlier paper is wholly outdated for every training regime.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Kaplan et al. (2020) found that larger language models were more sample-efficient and recommended allocating compute toward very large models trained on relatively modest amounts of data.

Hoffmann et al. (2022) subsequently revised the compute-optimal training analysis. Their experiments indicated that model size and training tokens should increase proportionally, demonstrating that many existing large language models were undertrained.

The two papers therefore provide different recommendations for allocating a fixed compute budget.

The later Chinchilla analysis revised the earlier Kaplan allocation strategy. Neither quotation alone establishes a universal rule for every training regime or deployment constraint.

Sources:

https://arxiv.org/abs/2001.08361
https://arxiv.org/abs/2203.15556

## kaplan-scaling-02

- Question: Should model size and training token count be scaled equally for compute-optimal language model training?
- Draft status: contradictory
- Evidence 1 (https://arxiv.org/abs/2203.15556): "we find that for compute-optimal training, the model size and the number of training tokens should be scaled equally: for every doubling of model size the number of training tokens should also be doubled." (checked in snapshot)
- Evidence 2 (https://arxiv.org/abs/2001.08361): "Larger models are significantly more sample-efficient, such that optimally compute-efficient training involves training very large models on a relatively modest amount of data and stopping significantly before convergence." (checked in snapshot)
- Notes for the checker: The quotations accurately represent the two papers' recommendations. Hoffmann et al. specifically revisited and revised the earlier compute-optimal allocation estimates. This is a difference in empirical conclusions and methodology, not necessarily a direct logical contradiction.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Hoffmann et al. (2022) recommend scaling model size and training tokens proportionally under their compute-optimal training analysis.

Their Chinchilla experiment uses a 70-billion-parameter model trained on approximately 1.4 trillion tokens.

Kaplan et al. (2020), using an earlier scaling-law analysis, emphasized training larger models on relatively modest amounts of data.

These findings reflect different empirical approaches to compute allocation. They should not be treated as a simple logical contradiction: Hoffmann et al. specifically revisited and revised the earlier compute-optimal allocation estimates.

The Chinchilla recommendation is supported within its experimental setting, but should not be generalized into an unconditional rule for all training and deployment conditions.

Sources:

https://arxiv.org/abs/2203.15556
https://arxiv.org/abs/2001.08361

## dense-vs-bm25-zero-shot-01

- Question: Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?
- Draft status: contradictory
- Evidence 1 (https://arxiv.org/abs/2104.08663): "Our results show BM25 is a robust baseline and re-ranking and late-interaction-based models on average achieve the best zero-shot performances, however, at high computational costs." (checked in snapshot)
- Evidence 2 (https://arxiv.org/abs/2104.08663): "In contrast, dense and sparse-retrieval models are computationally more efficient but often underperform other approaches, highlighting the considerable room for improvement in their generalization capabilities." (checked in snapshot)
- Notes for the checker: Both quotations support the same overall conclusion. The BEIR evaluation describes BM25 as a robust baseline and reports that reranking and late-interaction approaches achieve the best average zero-shot performance. Dense retrieval does not demonstrate a general advantage in this benchmark.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: not supported
- Gold answer kept or corrected:

No. The BEIR evaluation does not establish a general zero-shot advantage for dense retrievers over BM25.

The authors describe BM25 as a robust baseline and report that reranking and late-interaction approaches achieve the best average zero-shot performance, although with higher computational costs.

Dense and sparse retrieval approaches are more computationally efficient but often underperform the other approaches.

Therefore, the claim that dense retrieval consistently beats BM25 on heterogeneous out-of-domain datasets without tuning is not supported by this benchmark.

This conclusion is specific to BEIR and should not be generalized to every dense retrieval architecture or subsequent retrieval model.

Source: https://arxiv.org/abs/2104.08663

## dense-vs-bm25-zero-shot-02

- Question: Does the source show how dense retriever performance against BM25 stands as of late 2026?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2104.08663): "Submitted on 17 Apr 2021 (v1), last revised 21 Oct 2021 (this version, v4)" (checked in snapshot)
- Notes for the checker: The quotation establishes the publication history, not the state of retrieval research in 2026. A contemporary literature review and comparable modern benchmark evaluations are required.
- Verdict evidence 1: supported
- Status kept or corrected: unclear
- Gold answer kept or corrected:

The provided source cannot establish the relative performance of dense retrievers and BM25 as of December 2026.

The BEIR paper was published in 2021 and reports results from its own evaluation.

Its findings are useful historical evidence but cannot establish the performance of subsequent retrieval architectures, embedding models, rerankers, or hybrid retrieval systems.

A contemporary literature review and comparable modern benchmark evaluations would be necessary to answer the 2026 question.

Source: https://arxiv.org/abs/2104.08663

## long-context-position-01

- Question: Do language models use relevant information equally well wherever it appears in a long input context?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2307.03172): "performance is often highest when relevant information occurs at the beginning or end of the input context, and significantly degrades when models must access relevant information in the middle of long contexts" (checked in snapshot)
- Evidence 2 (https://arxiv.org/abs/2307.03172): "current language models do not robustly make use of information in long input contexts" (checked in snapshot)
- Notes for the checker: Both quotations directly support position sensitivity and limitations in long-context information use. The findings apply to the models and tasks evaluated in the study, not necessarily every language model or long-context application.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: supported
- Gold answer kept or corrected:

No. Liu et al. (2023), in Lost in the Middle, investigate multi-document question answering and key-value retrieval and find that model performance is sensitive to the position of relevant information.

Performance is often highest when relevant information appears near the beginning or end of the context and degrades when the information is located in the middle.

The study also reports this behavior in explicitly long-context models.

These findings demonstrate position sensitivity in the evaluated models and tasks. They do not prove that every language model or every long-context application exhibits identical behavior.

Source: https://arxiv.org/abs/2307.03172

## long-context-position-02

- Question: As of late 2026, how well do current language models use information placed at different positions in very long contexts?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2307.03172): "relatively little is known about how well they use longer context" (checked in snapshot)
- Notes for the checker: The quotation accurately describes the research context of the 2023 study. It does not establish the performance of current models in December 2026.
- Verdict evidence 1: supported
- Status kept or corrected: unclear
- Gold answer kept or corrected:

The provided source does not establish how current language models perform on position-sensitive long-context tasks as of December 2026.

The 2023 study demonstrates position sensitivity in the models it evaluated, including a tendency to perform better when relevant information occurs at the beginning or end of the context.

However, its results cannot establish whether newer models, context architectures, training methods, or retrieval strategies have eliminated or reduced this behavior.

A contemporary benchmark evaluation using controlled document-position experiments is needed to answer the question.

Source: https://arxiv.org/abs/2307.03172

## model-collapse-01

- Question: Does training future models on their own generated data inevitably cause model collapse, or can accumulating real and synthetic data avoid it?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2404.01413): "We confirm that replacing the original real data by each generation's synthetic data does indeed tend towards model collapse, then demonstrate that accumulating the successive generations of synthetic data alongside the original real data avoids model collapse" (checked in snapshot)
- Evidence 2 (https://arxiv.org/abs/2404.01413): "these results hold across a range of model sizes, architectures, and hyperparameters." (checked in snapshot)
- Notes for the checker: Both quotations directly support the experimental findings. The authors report collapse when original real data is replaced by successive synthetic generations, and avoidance of collapse when synthetic generations are accumulated alongside original real data. The findings remain limited to the investigated experimental and theoretical settings.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Gerstgrasser et al. (2024) demonstrate that model collapse is not inevitable under every synthetic-data training strategy.

Their experiments show that replacing original real training data with successive generations of synthetic data tends toward model collapse.

However, accumulating synthetic generations alongside the original real data avoids collapse in their experiments.

The authors report that these results hold across several model sizes, architectures, and hyperparameters. They also investigate related effects in diffusion models and variational autoencoders.

The evidence supports the possibility of avoiding model collapse through data accumulation under the studied conditions. It does not establish a universal guarantee across every dataset, architecture, sampling strategy, or real-world training pipeline.

Source: https://arxiv.org/abs/2404.01413

## model-collapse-02

- Question: Have later studies after 2024 confirmed that accumulating real and synthetic data prevents model collapse across all settings?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2404.01413): "[Submitted on 1 Apr 2024 (v1), last revised 29 Apr 2024 (this version, v2)]" (checked in snapshot)
- Notes for the checker: The quotation establishes the publication history of the cited paper. It does not provide evidence about subsequent studies or confirm the claim across all settings.
- Verdict evidence 1: supported
- Status kept or corrected: unclear
- Gold answer kept or corrected:

The provided source does not establish whether subsequent studies have confirmed that accumulating real and synthetic data prevents model collapse across all settings.

Gerstgrasser et al. (2024) demonstrate this result within their investigated experimental and theoretical settings.

However, the publication history of that paper cannot establish the findings of later research.

Furthermore, a result demonstrated across several experimental configurations should not be interpreted as a universal guarantee.

A systematic review of subsequent experimental replications and alternative synthetic-data generation strategies is needed to establish the broader claim.

Source: https://arxiv.org/abs/2404.01413

## llm-judge-agreement-01

- Question: Does GPT-4 agree with human preferences well enough to serve as a judge of chat assistant answers?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2306.05685): "Our results reveal that strong LLM judges like GPT-4 can match both controlled and crowdsourced human preferences well, achieving over 80% agreement, the same level of agreement between humans." (checked in snapshot)
- Notes for the checker: The quotation directly supports the reported agreement result. The gold answer should retain the limitation that the findings concern the evaluated benchmarks, including MT-Bench and Chatbot Arena, rather than universal replacement of human judges.
- Verdict evidence 1: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Zheng et al. (2023) report that strong LLM judges, including GPT-4, achieve over 80% agreement with human preferences in their evaluations.

The authors report comparable agreement levels between LLM judges and human judges in controlled and crowdsourced evaluation settings.

Their findings support using GPT-4 as a scalable approximation of human preference judgments in the evaluated benchmarks, particularly MT-Bench and Chatbot Arena.

However, agreement on these benchmarks does not establish that GPT-4 can replace human judges across all domains, evaluation criteria, specialized tasks, or high-stakes applications.

Source: https://arxiv.org/abs/2306.05685

## llm-judge-agreement-02

- Question: Do LLM judges have known biases and limitations that would prevent them from fully replacing human judges?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2306.05685): "We examine the usage and limitations of LLM-as-a-judge, including position, verbosity, and self-enhancement biases, as well as limited reasoning ability, and propose solutions to mitigate some of them." (checked in snapshot)
- Notes for the checker: The quotation directly identifies the reported limitations and mitigation proposals. It supports caution about replacing human judges but does not prove that every limitation prevents LLM judges from being useful in particular evaluation settings.
- Verdict evidence 1: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Yes. Zheng et al. (2023) identify several limitations of LLM-as-a-judge systems, including position bias, verbosity bias, self-enhancement bias, and limited reasoning ability.

The paper also proposes mitigation techniques for some of these problems.

These findings establish that LLM judges have meaningful limitations and that their agreement with human preferences does not imply equivalence across all evaluation circumstances.

The source supports caution about fully replacing human judges. However, it does not establish that every identified limitation necessarily prevents LLM judges from being useful in particular evaluation settings.

Source: https://arxiv.org/abs/2306.05685

## sycophancy-01

- Question: Do state-of-the-art AI assistants trained with human feedback tend to agree with users' stated views?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2310.13548): "We first demonstrate that five state-of-the-art AI assistants consistently exhibit sycophancy across four varied free-form text-generation tasks." (checked in snapshot)
- Notes for the checker: The quotation directly supports the finding across the five evaluated assistants and four tasks. The conclusion should remain scoped to the evaluated assistants rather than all assistants trained with human feedback.
- Verdict evidence 1: supported
- Status kept or corrected: supported
- Gold answer kept or corrected:

Yes. Sharma et al. (2023) report that five state-of-the-art AI assistants consistently exhibit sycophantic behavior across four varied free-form text-generation tasks.

The study investigates assistants trained using human feedback and finds that these systems can favor responses that agree with users' stated beliefs over responses that prioritize correctness.

The findings support the presence of sycophancy in the evaluated assistants.

However, they do not establish that every assistant trained with human feedback will exhibit the same degree of sycophancy or that the behavior remains unchanged in models developed after the study.

Source: https://arxiv.org/abs/2310.13548

## sycophancy-02

- Question: Does human preference data favor responses that match a user's views over those that do not?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2310.13548): "We find that when a response matches a user's views, it is more likely to be preferred." (checked in snapshot)
- Notes for the checker: The quotation directly supports the reported preference-data finding. The conclusion must remain limited to the data and experimental settings analyzed in the paper.
- Verdict evidence 1: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Sharma et al. (2023) analyze existing human preference data and find that responses matching users' stated views are more likely to be preferred.

The researchers also report that humans and preference models sometimes favor convincingly written sycophantic responses over correct responses.

This provides evidence that human preference judgments can reward agreement with users, potentially encouraging sycophantic behavior during preference-based model optimization.

However, the finding is based on the preference data and experimental settings investigated in the paper. It does not establish that all human preference datasets or all preference-optimization methods systematically favor sycophancy.

Source: https://arxiv.org/abs/2310.13548

## vit-data-needs-01

- Question: Do vision transformers need far more training data than convolutional networks to perform well on image recognition?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2010.11929): "When pre-trained on large amounts of data and transferred to multiple mid-sized or small image recognition benchmarks (ImageNet, CIFAR-100, VTAB, etc.), Vision Transformer (ViT) attains excellent results compared to state-of-the-art convolutional networks" (checked in snapshot)
- Notes for the checker: The quotation establishes large-scale pretraining and successful transfer, but does not directly compare minimum training-data requirements between ViTs and CNNs. Training-data requirements and computational requirements must remain separate.
- Verdict evidence 1: partly
- Status kept or corrected: unclear
- Gold answer kept or corrected:

The cited Vision Transformer paper does not directly establish whether ViTs require substantially more training data than convolutional neural networks.

Dosovitskiy et al. (2020) report that ViT achieves excellent image-recognition results after pretraining on large datasets and subsequent transfer to smaller or medium-sized benchmarks.

However, the paper's reported result does not provide a direct, controlled comparison of the minimum training data volumes required by ViTs and CNNs to achieve equivalent performance.

Therefore, the claim that ViTs require far more training data than CNNs is neither established nor disproved by the supplied evidence.

A controlled comparison using equivalent training datasets, compute budgets, and target performance levels would be necessary.

Source: https://arxiv.org/abs/2010.11929

## vit-data-needs-02

- Question: Do vision transformers require fewer computational resources to train than convolutional networks?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2010.11929): "while requiring substantially fewer computational resources to train." (checked in snapshot)
- Notes for the checker: The quotation directly supports the abstract's computational-efficiency claim. It does not establish that every ViT architecture is more efficient than every CNN across all datasets, hardware, and training configurations. Computational resources are distinct from training-data volume.
- Verdict evidence 1: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

According to Dosovitskiy et al. (2020), Vision Transformers achieve excellent image-recognition results compared with state-of-the-art convolutional networks while requiring substantially fewer computational resources to train.

This supports the reported computational-efficiency advantage under the experimental conditions examined in the paper.

However, the result should not be interpreted as proving that all ViT architectures are more computationally efficient than all CNN architectures across every dataset, model size, training configuration, and hardware environment.

Importantly, computational resources and training data requirements are separate properties. The result does not establish that ViTs need less training data.

Source: https://arxiv.org/abs/2010.11929

## self-rag-factuality-01

- Question: Does training a language model to retrieve, generate, and critique its own output through self-reflection make its generated answers factually reliable?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2310.11511): "We introduce a new framework called Self-Reflective Retrieval-Augmented Generation (Self-RAG) that enhances an LM's quality and factuality through retrieval and self-reflection." (checked in snapshot)
- Evidence 2 (https://arxiv.org/abs/2310.11511): "and it shows significant gains in improving factuality and citation accuracy for long-form generations relative to these models." (checked in snapshot)
- Notes for the checker: Both quotations support the proposed framework and reported improvements. Improved factuality and citation accuracy do not establish guaranteed factual correctness or reliability across all settings.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Self-RAG introduces retrieval, generation, and self-reflection mechanisms designed to improve language-model quality and factuality.

Asai et al. (2023) report significant improvements over compared models on several tasks, including open-domain question answering, reasoning, and fact verification. They also report improvements in factuality and citation accuracy for long-form generations.

These results provide evidence that Self-RAG can improve factual performance relative to the evaluated baselines.

However, improved factuality does not mean that generated answers are always factually correct. The paper does not establish guaranteed factual reliability across all questions, datasets, domains, or deployment conditions.

Source: https://arxiv.org/abs/2310.11511

## self-rag-factuality-02

- Question: What is the current state, as of 2026-12-26, of evidence that learning to critique retrieval makes generated answers reliably factual in all settings?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2310.11511): "[Submitted on 17 Oct 2023]" (checked in snapshot)
- Notes for the checker: The quotation accurately establishes the submission date. It cannot establish the findings of later research or universal factual reliability.
- Verdict evidence 1: supported
- Status kept or corrected: unclear
- Gold answer kept or corrected:

The provided source does not establish the state of evidence as of December 2026.

Asai et al. (2023) introduce Self-RAG and report improvements in factuality and citation accuracy on evaluated tasks. However, the paper does not demonstrate guaranteed factual reliability across all settings.

Its publication date also means it cannot independently establish the findings of subsequent research.

A comprehensive assessment would require later evaluations, independent replications, comparisons against newer retrieval-augmented generation architectures, and testing across different domains and evidence-quality conditions.

Source: https://arxiv.org/abs/2310.11511

## qlora-4bit-loss-01

- Question: Does 4-bit QLoRA finetuning preserve the task performance of full 16-bit finetuning?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2305.14314): "while preserving full 16-bit finetuning task performance" (checked in snapshot)
- Notes for the checker: The abstract directly reports preservation of full 16-bit finetuning task performance. The conclusion should be scoped to the evaluated models, datasets, tasks, and configurations rather than interpreted as a universal guarantee.
- Verdict evidence 1: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Dettmers et al. (2023) report that QLoRA's 4-bit quantized finetuning approach preserves full 16-bit finetuning task performance while substantially reducing memory requirements.

QLoRA achieves this by backpropagating gradients through a frozen, 4-bit quantized pretrained language model into low-rank adapters.

The authors evaluate the approach across multiple model architectures, scales, and instruction datasets.

The reported findings support the effectiveness of QLoRA under the evaluated conditions. However, they should not be interpreted as guaranteeing identical performance for every model, dataset, task, quantization configuration, or finetuning procedure.

Source: https://arxiv.org/abs/2305.14314

## qlora-4bit-loss-02

- Question: Can the chatbot benchmark results used to judge QLoRA-finetuned models be relied on to show their performance level?
- Draft status: unreliable
- Evidence 1 (https://arxiv.org/abs/2305.14314): "Furthermore, we find that current chatbot benchmarks are not trustworthy to accurately evaluate the performance levels of chatbots." (checked in snapshot)
- Evidence 2 (https://arxiv.org/abs/2305.14314): "A lemon-picked analysis demonstrates where Guanaco fails compared to ChatGPT." (checked in snapshot)
- Notes for the checker: Both quotations directly support the authors' criticism of chatbot benchmark reliability and their comparative analysis. The conclusion should not imply that every chatbot benchmark is useless.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: supported
- Gold answer kept or corrected:

Not without qualification. Dettmers et al. (2023) explicitly report that existing chatbot benchmarks are not sufficiently trustworthy for accurately determining chatbot performance levels.

The authors also provide a lemon-picked analysis demonstrating situations in which Guanaco performs worse than ChatGPT.

These findings support caution when interpreting chatbot benchmark rankings as definitive measures of actual model capability.

However, the conclusion should not be interpreted as meaning that all chatbot benchmarks are useless. It establishes limitations in the evaluated benchmarks and the need for more robust evaluation methods.

Source: https://arxiv.org/abs/2305.14314

## chain-of-thought-reasoning-01

- Question: Does chain-of-thought prompting give language models real reasoning ability, or only better benchmark scores?
- Draft status: contradictory
- Evidence 1 (https://arxiv.org/abs/2201.11903): "Experiments on three large language models show that chain of thought prompting improves performance on a range of arithmetic, commonsense, and symbolic reasoning tasks." (checked in snapshot)
- Evidence 2 (https://arxiv.org/abs/2402.01817): "We argue that auto-regressive LLMs cannot, by themselves, do planning or self-verification (which is after all a form of reasoning)" (checked in snapshot)
- Notes for the checker: Both quotations are supported, but address different aspects of reasoning. Wei et al. report improvements on reasoning benchmarks. Kambhampati et al. present a position-paper argument about autonomous planning and self-verification. Benchmark improvements do not independently establish general-purpose reasoning.
- Verdict evidence 1: supported
- Verdict evidence 2: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Wei et al. (2022) demonstrate that chain-of-thought prompting improves performance on arithmetic, commonsense, and symbolic reasoning benchmarks.

Their experiments show that providing intermediate reasoning demonstrations can substantially improve task accuracy in sufficiently large language models.

Kambhampati et al. (2024), in a position paper, argue that autoregressive LLMs cannot independently perform reliable planning or self-verification, which they consider important forms of reasoning. They advocate combining LLMs with external model-based verification systems.

These papers address related but different aspects of reasoning. Improved performance on reasoning benchmarks does not automatically establish general-purpose reasoning, reliable planning, or autonomous self-verification.

Therefore, chain-of-thought prompting demonstrably improves measured reasoning-task performance, but the evidence does not settle whether these improvements constitute robust, general reasoning ability.

Sources:

https://arxiv.org/abs/2201.11903
https://arxiv.org/abs/2402.01817

## chain-of-thought-reasoning-02

- Question: Do the sources show that chain-of-thought reasoning emerges in smaller language models, not only in large ones?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2201.11903): "such reasoning abilities emerge naturally in sufficiently large language models via a simple method called chain of thought prompting" (checked in snapshot)
- Notes for the checker: The quotation supports emergence in sufficiently large models, not smaller models. The supplied evidence does not answer the smaller-model comparison.
- Verdict evidence 1: not supported
- Status kept or corrected: not supported
- Gold answer kept or corrected:

No. The supplied Wei et al. (2022) evidence describes chain-of-thought prompting as producing reasoning-task improvements in sufficiently large language models.

The paper reports particularly strong results using PaLM with 540 billion parameters.

The supplied evidence does not establish that the same emergent reasoning capabilities occur in smaller language models.

This does not prove that smaller models cannot benefit from chain-of-thought prompting. It means that the cited evidence does not answer the specific comparison requested.

Source: https://arxiv.org/abs/2201.11903

## sufficient-context-01

- Question: Can whether retrieved context is sufficient be judged for each query, according to this paper?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2411.06037): "we develop a new notion of sufficient context, along with a method to classify instances that have enough information to answer the query" (checked in snapshot)
- Notes for the checker: The quotation directly supports a query-context sufficiency classification method. The paper was subsequently published at ICLR 2025, so distinguish its 2024 preprint from the publication version when recording source provenance.
- Verdict evidence 1: supported
- Status kept or corrected: supported
- Gold answer kept or corrected:

Yes. The sufficient-context paper introduces a formal notion of sufficient context and a method for classifying whether a retrieved context contains enough information to answer an individual query.

The classification operates on the query-context pair rather than requiring a ground-truth answer.

The authors use this framework to analyze multiple language models and datasets, distinguishing errors caused by insufficient retrieved information from errors caused by a model's failure to use available evidence.

The paper also investigates selective generation and guided abstention to reduce hallucinations when context is insufficient.

Therefore, the claim is directly supported.

Publication note: The work appeared as an arXiv preprint in 2024 and was subsequently published at ICLR 2025. Retain the publication version and preprint version as distinct source records.

Sources:

https://arxiv.org/abs/2411.06037
https://research.google/blog/deeper-insights-into-retrieval-augmented-generation-the-role-of-sufficient-context/

## sufficient-context-02

- Question: Does the paper report how accurately its sufficiency classifier judges context for each query?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2411.06037): "Key findings and the prompts used in our autorater analysis are available on our github." (checked in snapshot)
- Notes for the checker: The supplied GitHub quotation does not provide accuracy figures. However, the full paper reports quantitative evaluation of its sufficient-context autorater against human annotations, including 93% accuracy for a one-shot Gemini 1.5 Pro autorater on the reported evaluation. The original gold answer incorrectly concluded that the paper did not report accuracy. Distinguish the supplied quotation's support from the full-paper finding.
- Verdict evidence 1: not supported
- Status kept or corrected: supported
- Gold answer kept or corrected:

Yes. The full paper reports quantitative evaluation of its sufficient-context autorater against a human-annotated dataset.

The reported evaluation includes 115 human-labeled query-context examples drawn from benchmarks including PopQA, FreshQA, Natural Questions, and EntityQuestions.

The authors report that a one-shot Gemini 1.5 Pro autorater achieves 93% accuracy in classifying whether retrieved context is sufficient.

The paper also compares the approach with alternative methods, including FLAMe and TRUE-NLI.

This is an important correction to the original gold answer: the full paper does report classifier accuracy, even though the supplied GitHub quotation does not contain those figures.

The reported accuracy should not be treated as proof of equivalent performance across arbitrary query distributions, because the evaluation uses a relatively small human-annotated dataset.

Sources:

https://arxiv.org/abs/2411.06037
https://research.google/blog/deeper-insights-into-retrieval-augmented-generation-the-role-of-sufficient-context/

## benchmark-contamination-01

- Question: Can commercial LLMs guess the hidden answer options in MMLU test data, suggesting the benchmark questions were memorised rather than reflecting ability?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2311.09783): "Further, in the MMLU benchmark, ChatGPT and GPT-4 demonstrated an exact match rate of 52\% and 57\%, respectively, in guessing the missing options in benchmark test data." (checked in snapshot)
- Notes for the checker: The quotation directly supports the reported exact-match rates. Guessing masked answer options indicates a possible contamination risk, but does not independently prove memorization of complete benchmark questions or quantify how much benchmark performance is attributable to memorization.
- Verdict evidence 1: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Deng et al. (2024) report that ChatGPT and GPT-4 achieved exact-match rates of 52% and 57%, respectively, when guessing missing options in MMLU benchmark test examples.

This result provides evidence of possible benchmark contamination or memorization-related effects.

However, successful prediction of masked answer options does not independently establish that the models memorized the complete benchmark questions or answers during training.

The finding demonstrates a potential contamination risk and motivates more robust evaluation methods, but does not quantify how much of the models' overall MMLU performance is attributable to memorization rather than generalization.

Publication note: This work appeared in the NAACL 2024 proceedings.

Source: https://aclanthology.org/2024.naacl-long.482/

## benchmark-contamination-02

- Question: Do benchmark scores of open-source models with transparent training data reflect ability rather than memorised test data?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2311.09783): "This issue is especially critical for closed-source models and certain open-source models where training data transparency is lacking." (checked in snapshot)
- Notes for the checker: The quotation identifies training-data transparency as relevant to contamination risk. It does not establish that transparent training data automatically eliminate contamination or guarantee that benchmark performance reflects generalization.
- Verdict evidence 1: supported
- Status kept or corrected: unclear
- Gold answer kept or corrected:

The cited source does not establish whether benchmark scores from open-source models with transparent training data accurately measure generalization rather than memorization.

Deng et al. (2024) identify contamination as a particularly important concern for closed-source models and certain open-source models lacking training-data transparency.

However, the supplied evidence does not establish that transparent training data automatically eliminate contamination or guarantee that benchmark performance reflects genuine generalization.

A stronger evaluation would require access to training-data provenance, deduplication procedures, benchmark overlap analysis, and controlled testing on held-out or newly created evaluation sets.

Source: https://aclanthology.org/2024.naacl-long.482/

## rag-improves-factuality-01

- Question: Does retrieval-augmented generation make language models more factual according to the original RAG paper?
- Draft status: limited
- Evidence 1 (https://arxiv.org/abs/2005.11401): "For language generation tasks, we find that RAG models generate more specific, diverse and factual language than a state-of-the-art parametric-only seq2seq baseline." (checked in snapshot)
- Notes for the checker: The quotation directly supports the comparative factuality finding. The result is limited to the evaluated language-generation tasks and baseline, and does not establish guaranteed factual correctness or universal factuality improvements.
- Verdict evidence 1: supported
- Status kept or corrected: partly
- Gold answer kept or corrected:

Lewis et al. (2020) report that retrieval-augmented generation models produce more specific, diverse, and factual language than a state-of-the-art parametric-only sequence-to-sequence baseline on language generation tasks.

The original RAG architecture combines parametric language-model knowledge with non-parametric external memory accessed through a neural retriever.

The reported findings support a factuality improvement relative to the evaluated baseline.

However, the study does not establish that RAG guarantees factual correctness, eliminates hallucinations, or consistently improves factuality across every generation task and retrieval configuration.

Source: https://arxiv.org/abs/2005.11401

## rag-improves-factuality-02

- Question: Do the sources show that RAG's factuality benefit still holds for current models as of December 2026?
- Draft status: insufficient
- Evidence 1 (https://arxiv.org/abs/2005.11401): "[Submitted on 22 May 2020 (v1), last revised 12 Apr 2021 (this version, v4)]" (checked in snapshot)
- Notes for the checker: The quotation correctly establishes the paper's publication history. It does not establish whether the reported factuality improvements continue to hold for contemporary models in December 2026.
- Verdict evidence 1: supported
- Status kept or corrected: unclear
- Gold answer kept or corrected:

The supplied source does not establish whether RAG's factuality improvements continue to hold for current models as of December 2026.

Lewis et al. (2020) report that their original RAG models generate more factual language than a parametric-only baseline in the evaluated language-generation tasks.

However, this historical comparison cannot establish the performance of modern RAG architectures, current language models, newer retrieval methods, or contemporary factuality evaluation benchmarks.

Establishing the current state requires subsequent comparative studies that evaluate modern models under controlled conditions, including retrieval quality, evidence attribution, citation accuracy, and factual consistency.

Source: https://arxiv.org/abs/2005.11401

## Second pass (10 items, seed 244)

- compute-optimal-tokens-01
- llm-judge-agreement-01
- llm-judge-agreement-02
- model-collapse-02
- qlora-4bit-loss-02
- rag-improves-factuality-01
- self-rag-factuality-01
- sufficient-context-01
- sufficient-context-02
- sycophancy-01
