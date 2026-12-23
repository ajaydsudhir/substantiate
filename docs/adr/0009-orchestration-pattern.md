# Run workers as plain graph nodes that return evidence bundles to the orchestrator state

## Context and Problem Statement

The orchestrator is a LangGraph graph (phase 8, commits 155 to 165). It fans out to the web, scholarly and multimodal workers, joins their results, and loops until the sufficiency rule stops it. Workers are framework-free (`agents` has no LangGraph imports, architecture section 3) and return `EvidenceBundle` objects without writing conclusions. This decision covers how workers are placed in the graph and how their results pass back to the orchestrator state. It does not cover the worker tools or the sufficiency rule.

## Considered Options

* Plain worker nodes: each worker is a graph node that calls the framework-free `Worker.run` and returns its bundle as a state update. Fan-out and fan-in use LangGraph edges
* Compiled subgraphs: each worker is a separate graph with its own state, and the orchestrator maps state in and out
* One node per claim, dispatched with `Send`, instead of one node per worker type

## Decision Outcome

Chosen option: "Plain worker nodes", because the orchestrator owns all state (architecture section 1), so a worker needs only its task and budget in and its bundle out. A subgraph would add a second state schema and a mapping step for each worker, with no benefit, since no worker needs its own loop. The MVP has three fixed workers, so static edges are enough.

The spike in commit 36 (`spikes/langgraph_worker.py`) checks the pattern this uses: a fan-out from one node to two workers, a join that waits for both (`add_edge(["worker_a", "worker_b"], "assess")`), and a conditional edge that loops or stops. It runs and terminates on both stop paths, with a recursion limit as a backstop.

Dynamic dispatch uses `Send` only where the number of tasks is not fixed. The claim-to-worker assignment in commit 157 is the first place this applies. The choice is made there and recorded in that commit.

### Consequences

* Good, because workers stay framework-free and can be tested with fakes, as the plan requires.
* Good, because the orchestrator state has one schema, and the trace records each decision in one place.
* Good, because the fan-in waits for all three workers, so the sufficiency rule sees a complete round.
* Bad, because a worker node that raises an exception fails the whole run, and the join never completes for the others. Each worker node must catch its own errors and return a recorded gap (commit 162). This is a rule the adapter must follow, and a test must check it.
* Bad, because the list-edge join waits for every listed node. If a worker is slow, the round is slow. The per-worker timeout (commit 68) is what bounds this, not the graph.
* Neutral, because state updates from parallel workers merge through a reducer. Each list field in the state needs an explicit reducer, and the spike uses `operator.add` for findings. The evidence list in commit 147 to 158 will need a reducer that keeps the bundle order stable.

### Dispatch with Send (commit 157)

The claim-to-worker assignment uses `Send`, as this ADR planned. Each open claim goes to the text workers (web and scholarly). A claim whose required evidence includes a table, figure or chart also goes to the multimodal worker. A text-only claim never reaches the multimodal worker. The number of sends changes every round, so static edges cannot express it. Each send carries a budget share (what is left, split evenly across the sends), because a `Send` target receives only its payload and not the full state. Code: `orchestration/dispatch.py`, tests: `tests/orchestration/test_dispatch.py`.

The join after the workers uses plain edges from each worker node to the verify node, not a list-edge join. A list-edge join waits for every listed node, and a worker that was not sent this round would never finish, so the run would hang. All `Send` targets of one round run in the same superstep, so the verify node runs once per round after all of them finish. Test: `test_graph_runs_only_the_workers_that_were_sent_to` checks the fan-out, and the verify test in commit 158 checks that the join runs once.

### Drop condition

Use subgraphs for a worker if its own loop needs a state schema that does not fit the orchestrator state (for example, a multi-step web crawl with its own retry state). Record that change in this ADR before implementing it.
