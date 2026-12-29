# Frontend: architecture, sitemap and stack

Status: planned. This page records the design for the web workspace. The code is not yet in the frontend tree. The current chat frontend is the plain HTML and JavaScript UI served at `/app/`. It stays in place until the new workspace replaces it.

The decision is recorded in ADR 0020 (kept on the author's machine). This page is the public summary.

## Principles

- Answer first. The conclusion and its status are visible before any detail.
- Three questions, in order: what did the system conclude, what evidence supports it, what did the pipeline do.
- Model text and pipeline decisions are never shown as evidence.
- No percentage confidence. The answer status and the confidence label are shown as labels only.
- Every state has an icon and a label. Colour is never the only signal.
- Features without a backend route are not built. They appear as disabled controls with a reason, or not at all. There are no mock services in production code.

## Three experiences, one shell

| Experience | Question it answers | Where it appears |
|---|---|---|
| Conversation | What did the system conclude? | Centre column and start screen |
| Evidence and knowledge | What supports it, and what do we hold? | Right panel: Evidence, Sources, Knowledge; source inspector |
| Agent execution | What did the pipeline do, and is it waiting for a person? | Right panel: Activity and Review; trace sheet |

## Sitemap

| Page or view | Route | v1.0 status |
|---|---|---|
| Access gate | `/app/` when no key is set | Planned |
| Start screen | `/app/` | Planned |
| Conversation workspace | `?s=<session>` | Planned |
| Conversation detail | `&i=<investigation>` | Planned |
| Evidence explorer | `&panel=evidence&c=<claim>` or `&e=<evidence>` | Planned |
| Source inspector | `&panel=sources&src=<source>` | Planned |
| Session knowledge view | `&panel=knowledge` | Planned, for the session only |
| Agent activity and review | `&panel=activity` or `&review=1` | Planned |
| Report and export | `?i=<investigation>&view=report` | Planned |
| Settings | `?view=settings` | Planned, without a model list |
| Knowledge Center, collections, uploads, accounts, audit | none | Not in v1.0 (see below) |

## Workspace layout

- Sidebar: 256 px, collapsing to a 56 px rail. It holds New chat, a search field for this tab's sessions, the session list, the session knowledge view and Settings.
- Centre column: 760 to 800 px. The answer, then the composer at the bottom.
- Right panel: 360 px by default, resizable from 320 to 480 px, collapsible.
- Mobile (below 768 px): full-screen conversation. The sidebar and the evidence view open as sheets or drawers.

Reading order inside an answer: the question, a status line (answer status, confidence label, cost against the cap), the sources row, the answer text with numbered claim markers, the gaps, a trace line, then the actions (Copy, Export, Report).

Each claim marker opens its claim in the evidence panel. The evidence card shows the claim, the counts of supporting and contradicting evidence, each cited passage with its relation and reason, and the page image with the supporting region boxed when the backend provides it.

## Verification and provenance

- Verification is a claim-level label: `pending`, `supported`, `partially_supported`, `contradicted`, `insufficient`.
- Provenance describes a source: its tier and type. It never changes a claim's status, and it never says "verified".
- Conflicts are shown beside the answer, with both claims, their sources and dates, and the stated reason.

## Stack and why

| Layer | Choice | Reason |
|---|---|---|
| Build and dev server | Vite, TypeScript in strict mode | Produces static files that the API serves at `/app/`. No Node server in production |
| UI | React | Large set of accessible primitives |
| Styling | Tailwind CSS with semantic CSS-variable tokens | One token source for light and dark themes |
| Accessible primitives | Radix UI: Dialog, Popover, Tabs, Tooltip, Dropdown Menu, Toast | Focus trapping and focus return are hard to build by hand |
| Resizable panels | react-resizable-panels | Keyboard resizing and collapse behaviour are tested upstream |
| Answer rendering | react-markdown with remark-gfm, remark-math and rehype-katex; raw HTML removed | Model and retrieved text never run as HTML |
| Code highlighting | Shiki, loaded only when a code block renders | Code is shown as text and never executed |
| Server state | TanStack Query | Caching, cancellation and refetch on reconnect |
| Client state | Zustand | Layout, panel and theme only |
| Validation | Zod, checked against `docs/openapi.json` | A contract drift fails a test |
| Tests | Vitest and Testing Library; Playwright with axe | Unit, component, end to end and accessibility |
| Lint | ESLint (typescript-eslint, jsx-a11y, rules banning raw HTML sinks), Prettier | Keeps the escaping rules enforced |

Not adopted: Next.js (static export cannot set the security headers), Motion, React Hook Form, Recharts, PDF.js, and a virtual list library (added only if measured).

## Security

- The API serves the bundle at `/app/` with a Content-Security-Policy: `default-src 'self'`, `script-src 'self'` with no inline script, and `frame-ancestors 'none'`. Styles allow `'unsafe-inline'` for KaTeX and component styles. Scripts do not.
- The access key and provider keys stay in `sessionStorage`. They never appear in the URL, logs, error reports or blob URLs.
- Evidence images are fetched with the access key header and shown from a blob URL that is revoked when the view closes.
- Source links accept `https:` and `http:` only.
- The API enforces the key and the rate limits on every route. The frontend is not the security boundary.

## Gated features

These need a backend route first. Each needs its own decision before its interface is built.

| Feature | Needed from the backend |
|---|---|
| File upload and parsing | Upload route with status states and failure reasons |
| Voice input | Audio route with a transcript that has timestamps |
| Knowledge Center: collections and document list | Collection and document routes |
| Cross-investigation list | Paged list of investigations for a key |
| Artifact revisions, rename, share | Revision history and update routes |
| Model selector | Model registry with provider, capabilities and cost |
| Stop control | Cancel route for an investigation |
| Retrieval inspector (structured fields) | Stable trace keys for query, strategy, scores and chunks |
| Agent tool cards and an orchestration graph | Tool events in the trace; the API reports no agent identities |
| Projects, pinned and archived chats, accounts, team, permissions, audit | Durable storage and accounts. Not in v1.0 |

Sessions are scoped to the browser tab in v1.0. Closing the tab ends the session list.
