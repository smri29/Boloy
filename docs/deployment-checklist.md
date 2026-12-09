# Production deployment checklist

## Before deploy

- [ ] Configure `GOOGLE_API_KEY` and a long random `BALOY_INTERNAL_TOKEN` as Render secrets.
- [ ] Set `BALOY_ENV=production`, `BALOY_JOB_BACKEND=redis`, and `REDIS_URL`.
- [ ] Keep the Render persistent disk mounted at `/app/chroma_db` for the current single-instance Chroma mode.
- [ ] Back up the existing `chroma_db` directory and source PDFs before migration or redeploy.
- [ ] Confirm NestJS is the only caller exposed to the browser and sends the organization ID after authorization.

## Verification

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
pytest -q
python -m compileall -q backend.py main.py worker.py boloy evaluate.py tests
python -m json.tool evals/questions.json >/dev/null
python evaluate_retrieval.py
```

After deployment, verify `/health`, `/ready`, an authenticated `/v1/chat` request,
an authenticated document upload followed by job polling, and the SSE endpoint
through the NestJS proxy. Run `evaluate.py` only against a deployment with the
intended knowledge base and valid Gemini credentials.

## Scaling gate

Do not add multiple Boloy web instances or a separate worker while using local
Chroma. First implement and validate a managed vector-storage adapter, then enable
the Redis queue and run `python worker.py` as an independent service.
