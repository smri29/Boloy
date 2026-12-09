# Boloy API contract

Boloy is a private service. The CollabCircle NestJS backend is the public gateway and must authenticate the user before calling Boloy.

Every protected request must include:

```http
X-Boloy-Token: <BALOY_INTERNAL_TOKEN>
```

For live UI responses, use:

```http
POST /v1/chat/stream
Accept: text/event-stream
```

The stream emits `token`, `done`, and `error` events. The `done` event includes citations, the conversation ID, and the request ID. NestJS should proxy the stream to the NextJS client, preserve `X-Request-ID`, and stop consuming when the browser disconnects.

NestJS non-streaming example:

```ts
const response = await fetch(`${process.env.BOLOY_URL}/v1/chat`, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-Boloy-Token": process.env.BOLOY_INTERNAL_TOKEN!,
    "X-Request-ID": requestId,
  },
  body: JSON.stringify({
    message,
    language: language ?? "auto",
    conversation_id: conversationId,
    user_id: user.id,
    organization_id: user.organizationId,
    history,
  }),
});

if (!response.ok) {
  throw new Error(`Boloy request failed: ${response.status}`);
}

const answer = await response.json();
```

NestJS must validate the authenticated user and organization before forwarding the request. Never forward a browser-supplied service token directly.

NestJS streaming proxy sketch:

```ts
const upstream = await fetch(`${process.env.BOLOY_URL}/v1/chat/stream`, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "Accept": "text/event-stream",
    "X-Boloy-Token": process.env.BOLOY_INTERNAL_TOKEN!,
    "X-Request-ID": requestId,
  },
  body: JSON.stringify(authorizedChatRequest),
});

if (!upstream.ok || !upstream.body) {
  throw new Error(`Boloy stream failed: ${upstream.status}`);
}
return new Response(upstream.body, {
  status: upstream.status,
  headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" },
});
```

## Chat

```http
POST /v1/chat
Content-Type: application/json
```

```json
{
  "message": "What is the researcher recruitment process?",
  "language": "en",
  "conversation_id": "conversation-123",
  "user_id": "user-456",
  "organization_id": "collabcircle",
  "history": [
    {"role": "user", "content": "Tell me about membership."},
    {"role": "assistant", "content": "Membership is governed by the internal policy."}
  ]
}
```

`language` accepts `auto`, `bn`, or `en`. Boloy answers in the user's language and supports mixed Bangla-English questions.

Response:

```json
{
  "answer": "...",
  "citations": [
    {"source": "CollabCircle_Policy.pdf", "page": 2}
  ],
  "conversation_id": "conversation-123",
  "grounded": true,
  "retrieved_chunks": 5
}
```

## Knowledge management

These endpoints should only be exposed through NestJS admin authorization:

```http
GET    /v1/knowledge/documents?organization_id=collabcircle
POST   /v1/knowledge/documents?organization_id=collabcircle
DELETE /v1/knowledge/documents/:document_id?organization_id=collabcircle
GET    /v1/knowledge/jobs/:job_id?organization_id=collabcircle
```

The POST endpoint accepts one or more PDF files as multipart field `files`, returns `202`, and creates an ingestion job. Poll the job endpoint until `completed` or `failed`. Duplicate content is skipped per organization. Per-file, file-count, and aggregate upload limits are enforced by configuration. The DELETE endpoint returns the number of removed chunks.

## Operational behavior

- `200`: successful request
- `401`: invalid internal service token
- `404`: requested document does not exist
- `413`: document exceeds the configured size limit
- `415`: unsupported upload type
- `400`: empty upload or malformed request workflow
- `415`: non-PDF upload or invalid PDF signature
- `422`: schema validation failure
- `429`: configured Boloy chat rate limit exceeded; honor `Retry-After`
- `502`: LLM/RAG generation failure
- `504`: LLM/RAG generation timeout
- `503`: knowledge base is unavailable

`X-Request-ID` is returned on every response. NestJS should forward its own request ID when available and include Boloy's returned ID in logs.
Streaming is bounded by `BALOY_STREAM_TIMEOUT_SECONDS`; a timeout is emitted as an `error` SSE event and does not expose the underlying exception.
NestJS may retry `502` and `503` with bounded exponential backoff while preserving
the request ID; it should not retry `4xx` validation/authentication errors. Document
uploads are content-hash deduplicated per organization, so a retried upload is safe.

`GET /health` is a liveness check. `GET /ready` verifies the Gemini key, production service token, and knowledge base and should be used for deployment readiness monitoring.
