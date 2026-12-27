ReGenUI-Bench
=============

ReGenUI-Bench contains 100 English episodes in 50 matched pairs across five domains. Both episodes in each pair share the initial request and clarification. The last update either preserves or reverses an earlier requirement.

The task pairs contain the requests and evidence. The protocol defines the actions, question topics and submission format. The evaluator uses `rules.jsonl` for the simulated user's facts, feasibility constraints, revision rules and utility weights. It computes the optimum by enumeration. Give the agent only the current observation, retrieved evidence and submitted answers.

Check the benchmark
-------------------

Run the offline check with Python 3.10+. It validates the shared prefixes, record retrieval, feasible plans and revision paths.

```sh
python evaluate.py --check
```

Run PANELS
----------

PANELS uses the experiment's system prompts for planning, specialist analysis, deliberation, synthesis and page generation. The simulated user operates the page in Chromium and reviews saved choices before finishing each decision phase. It uses the original English action prompt and English translations of the review instructions.

This compact runner uses a local browser bridge, a simplified scheduler and a chat completions client. It allows one retry on malformed JSON or presentation output, and limits each episode to 96 browser actions per phase, 128 agent calls and 2.5 million reported agent tokens. Model settings, the context supplied to each call and these limits can affect scores. Treat a run as a new evaluation.

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python run.py --task TASK_ID --endpoint ENDPOINT --model AGENT --simulator-model USER > runs.jsonl
python evaluate.py --details < runs.jsonl
```

Use a `task_id` from `task_pairs.jsonl`. To run a pair, replace `--task TASK_ID` with `--pair PREFIX_ID` using its `prefix_id`. Use `--all` for all episodes.

Supply the full chat completions endpoint and model names. The service must accept JSON mode for structured calls and plain text for page generation. Use `--auth` to enter a bearer token interactively over HTTPS. The simulator shares the endpoint by default and receives private user facts. Use `--simulator-endpoint` and `--simulator-auth` for a separate service.

Scoring
-------

Each line records one episode. P0 checks the opening page. P1 checks that the submitted provisional plan is feasible and matches the applied plan. SR requires a completed episode and a feasible final submission. P2 requires P1, SR, the specified changes to each slot and agreement between the applied and submitted final plans. The page check is reported separately.

Pair SR counts complete pairs in which both branches succeed. QGap measures the difference between optimal and achieved utility, with zero utility on failure. SUI counts submitted user interventions. TT counts agent tokens when usage is available. SL measures agent time in seconds. Rates are percentages.

The runner records questions for review. To include Ask, label each episode with a boolean `Ask` indicating whether a question addressed the hidden hard constraint, regardless of the answer.

License
-------

Code is released under the MIT License and benchmark data under CC BY 4.0. See `LICENSE`.
