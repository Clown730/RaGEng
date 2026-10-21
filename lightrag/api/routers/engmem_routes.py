"""
/engmem endpoints: the engineering memory (code library + project register)
answered without AI. /query and /query/stream also try it first.
"""

import sys
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from lightrag.api.utils_api import get_combined_auth_dependency

# Add project root to path so engmem/ is importable (same as calc/)
_PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from engmem.service import EngmemService, conversation_key  # noqa: E402


class EngmemChatRequest(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: Optional[str] = Field(default=None, max_length=128)


class EngmemChatResponse(BaseModel):
    handled: bool
    response: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None


class EngmemResetRequest(BaseModel):
    conversation_id: Optional[str] = Field(default=None, max_length=128)


def create_engmem_routes(
    service: EngmemService, api_key: Optional[str] = None
) -> APIRouter:
    router = APIRouter(prefix="/engmem", tags=["engmem"])
    auth = get_combined_auth_dependency(api_key)

    @router.get("/status")
    async def status(token_info=Depends(auth)):
        """What is built: projects and code editions."""
        return await run_in_threadpool(service.status)

    @router.post("/chat", response_model=EngmemChatResponse)
    async def chat(request: EngmemChatRequest, token_info=Depends(auth)):
        """Answer from the engineering memory only. handled=false means the
        rules could not place the question (no LightRAG fallback here)."""
        key = conversation_key(request.conversation_id, token_info)
        result = await run_in_threadpool(service.answer, request.question, key)
        if result is None:
            return EngmemChatResponse(handled=False, metadata={"conversation_id": key})
        return EngmemChatResponse(
            handled=True, response=result.markdown, metadata=result.metadata()
        )

    @router.post("/reset")
    async def reset(request: EngmemResetRequest, token_info=Depends(auth)):
        """Forget the saved state of a conversation."""
        key = conversation_key(request.conversation_id, token_info)
        await run_in_threadpool(service.reset, key)
        return {"conversation_id": key, "reset": True}

    return router
