# Sensitive data policy

**Status: class rules and provider list decided (O3, 2026-12-30). Retention decided (O6). Owner items still open: provider terms and agreements for sensitive-personal providers, recorded below before the first sensitive upload.**

This is an engineering control. It does not make the system compliant with HIPAA, GDPR or any other law. Business associate agreements, processing agreements and legal duties are the owner's responsibility. The owner records which agreements exist in the approval entry below.

## 1. Classes

Every upload gets one class. The detector suggests a class; the user confirms it. When unsure, the higher class is used.

| Class | Examples | Stored | Sent to a model |
|---|---|---|---|
| public | Papers, public web pages, public datasets | Plain (page store) | Any approved provider |
| internal | Company documents without personal data, code, spreadsheets of non-personal figures | Encrypted | Approved providers only |
| personal | Names, contact details, HR records, student records | Encrypted | Redacted first where the task allows; approved providers only |
| sensitive-personal | Health records (FHIR, HL7 v2, DICOM metadata), financial account data, privileged legal documents | Encrypted | Redacted first where the task allows; only providers the owner approved for this class |

Web sources and keyless public sources are always `public`. A web snapshot taken for a question that uses a sensitive upload keeps the upload's class.

## 2. Controls

1. **Encryption at rest.** AES-GCM for uploads and their snapshots and page images. The key comes from `SUBSTANTIATE_DATA_KEY`: 32 random bytes, base64url. Generate one with `python3 -c "import secrets,base64; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`. Never commit it, and never put a value in `.env.example`. Losing the key makes stored uploads unreadable. Rotation is a planned task, not in v1.0.0.
2. **Redaction before model calls.** Where the task allows, names, identifiers and account numbers are replaced with placeholders before a model sees the text. The detector can miss content. Redaction reduces exposure; it does not remove the risk.
3. **Provider allowlist per class.** A model call for a class goes only to a provider on that class's list. A call to any other provider is refused before it is made, and the refusal is recorded without content.
4. **Purge.** Uploads, snapshots and page images of a session are deleted when the session closes or at the retention limit, whichever comes first. The database rows go with them.
5. **No content in logs or traces.** Logs and traces hold identifiers, hashes, counts, classes and costs. Upload text, excerpts and key values never appear in them. Exports carry the same rule.
6. **Keys stay out of storage.** Provider keys sent with a request are used for that run only. They are never written to the database, logs, traces or exports.

## 3. Approved providers (owner decision, O3, 2026-12-30)

| Class | Approved model providers | Redaction before the call | Notes |
|---|---|---|---|
| public | OpenAI, Anthropic, Gemini | Not required | |
| internal | OpenAI, Anthropic, Gemini | Where the task allows | |
| personal | OpenAI, Anthropic, Gemini | First, where the task allows | |
| sensitive-personal | OpenAI, Anthropic or Gemini | First, where the task allows | Gemini added to this class by owner decision (2.12, 2026-12-30). The owner confirms each provider's data terms and any business agreement before the first sensitive upload. |

- Tavily (web search) never receives upload text.
- Health records (task 2.14: FHIR, HL7 v2, DICOM metadata) are off by default. A configuration switch enables them, and then only the sensitive-personal providers above may process them.

## 4. Retention

- Decided (O6): purge at session close. Uploads and their session links go then. A session that expires after its idle TTL is closed the same way.
- No retention window: a closed session cannot be reopened, so its files cannot be fetched again.
- Replay recordings hold no upload content from a sensitive class.

## 5. Testing (planned tasks)

- Tests for each control: encryption round trip, purge at close and at expiry, redaction on known identifiers, refused call to an unlisted provider, no content in logs (tasks 2.2 to 2.4, 2.14, 11.2).
- Fuzzing of parsers for hostile input (plan section 10).
- Owner review and sign-off before phase 14 (plan O10).

## 6. Known limits

- Redaction and classification are heuristic. A missed identifier reaches a model if the class allows it.
- A model provider keeps its own logs under its own terms. The owner checks each provider's data terms before approving it for a class.
- A single server holds the data key. Anyone who can read the server environment can decrypt stored uploads.

## Owner approval

| Item | Decision | Date | Approved by |
|---|---|---|---|
| Class rules and controls | Decided (O3) | 2026-12-30 | Owner |
| Provider list per class | Decided (O3) | 2026-12-30 | Owner |
| Retention value | Purge at session close (O6) | 2026-12-30 | Owner |
| Legal agreements in place (BAA, DPA) | Open: owner records before the first sensitive upload | | |
