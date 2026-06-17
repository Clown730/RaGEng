"""
Local Cohere-compatible rerank server using BAAI/bge-reranker-v2-m3.
Run: python rerank_server.py
Endpoint: POST http://localhost:8000/rerank
"""

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
from sentence_transformers import CrossEncoder

MODEL_ID = "BAAI/bge-reranker-v2-m3"

app = FastAPI()
model = CrossEncoder(MODEL_ID, device="cpu")


class RerankRequest(BaseModel):
    model: str = MODEL_ID
    query: str
    documents: list[str]
    top_n: int | None = None


@app.post("/rerank")
def rerank(req: RerankRequest):
    pairs = [[req.query, doc] for doc in req.documents]
    scores = model.predict(pairs).tolist()
    ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)
    if req.top_n:
        ranked = ranked[: req.top_n]
    return {"results": [{"index": i, "relevance_score": s} for i, s in ranked]}


if __name__ == "__main__":
    print(f"Loading {MODEL_ID} on CUDA...")
    uvicorn.run(app, host="0.0.0.0", port=8000)
