# Request tracing: structlog context ids, not MLflow or OpenTelemetry

## Context and Problem Statement

An investigation runs for minutes, in a background task, across the API, the LangGraph workers and the model gateway. To follow one investigation end to end, each log line must carry the request id and the investigation id. MLflow already records evaluation runs (phases 5 to 8). The question is whether product requests need a tracing system too.

## Considered Options

* structlog context variables: bind `request_id` per HTTP request and `investigation_id` per run; no new dependency
* OpenTelemetry: spans across the API, workers and gateway, exported to a collector
* MLflow tracing: reuse the evaluation tracking server for product requests

## Decision Outcome

Chosen option: "structlog context variables". The API generates or accepts `X-Request-ID` (short plain tokens only, so a client cannot inject log lines), echoes it in the response, and binds it for the request. The investigation task is created inside the ask request, so its log lines carry `request_id`. The service then binds `investigation_id`. Each log line is one JSON object, so one investigation can be found by filtering on that id.

This needs no new dependency and no collector, which fits a single-process demo on a small VPS. The cost is that spans and timings across processes are not measured. If the demo moves to several processes or hosts, OpenTelemetry is the next step, and this record should be superseded then.

MLflow stays for evaluation runs. It is not used for product requests, because product runs would then write to the evaluation tracking store.

## Consequences

* Good, because one filter on `request_id` or `investigation_id` shows the request and its worker log lines.
* Good, because no new dependency or service.
* Bad, because there are no span timings or cross-process trace trees.
* Bad, because the investigation task is in-process, so the ids only follow it inside one process.
