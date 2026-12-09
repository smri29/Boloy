# Boloy API contract

Boloy is a private service. The CollabCircle NestJS backend is the public gateway and must authenticate the user before calling Boloy.

Every protected request must include:

```http
X-Boloy-Token: <BALOY_INTERNAL_TOKEN>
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
```

The POST endpoint accepts one or more PDF files as multipart field `files`. Duplicate content is skipped per organization. The DELETE endpoint returns the number of removed chunks.

## Operational behavior

- `200`: successful request
- `401`: invalid internal service token
- `404`: requested document does not exist
- `413`: document exceeds the configured size limit
- `415`: unsupported upload type
- `422`: invalid request or ingestion failure
- `502`: LLM/RAG generation failure
- `503`: knowledge base is unavailable

`X-Request-ID` is returned on every response. NestJS should forward its own request ID when available and include Boloy's returned ID in logs.

`GET /health` is a liveness check. `GET /ready` verifies the Gemini key, production service token, and knowledge base and should be used for deployment readiness monitoring.
