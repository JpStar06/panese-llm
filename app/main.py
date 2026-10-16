import os
import secrets

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, FastAPI
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from contextlib import asynccontextmanager

import httpx
from pydantic import BaseModel, Field

from app.database import (
    init_db,
    adicionar_mensagem,
    obter_historico,
    apagar_historico,
    listar_memorias,
    adicionar_memoria,
    apagar_memoria,
    apagar_todas_memorias,
    obter_memorias_texto,
)
from app.prompts import build_system_prompt


OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
MODEL = "llama3.2:1b"


load_dotenv()

API_TOKEN = os.getenv("TOKEN")
bearer_scheme = HTTPBearer(auto_error=False)


def verificar_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    if not API_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="Token da API não configurado.",
        )

    if credentials is None or not secrets.compare_digest(
        credentials.credentials, API_TOKEN
    ):
        raise HTTPException(
            status_code=401,
            detail="Token ausente ou inválido.",
            headers={"WWW-Authenticate": "Bearer"},
        )



@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Panese LLM API",
    description="API local de assistente pessoal com memória persistente.",
    version="0.2.0",
    lifespan=lifespan,
    dependencies=[Depends(verificar_token)]
)


# ---------- Modelos de dados ----------

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str = Field(default="default", min_length=1, max_length=100)


class ChatResponse(BaseModel):
    reply: str
    session_id: str


class MemoryCreate(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    category: str = Field(default="general", min_length=1, max_length=50)


# ---------- Rotas básicas ----------

@app.get("/")
async def home():
    return {
        "name": "Panese LLM API",
        "status": "online",
        "model": MODEL,
        "docs": "/docs",
    }


@app.get("/health")
async def health():
    return {"status": "ok", "model": MODEL}


# ---------- Conversas ----------

@app.post("/v1/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    historico = obter_historico(request.session_id, limite=10)
    memorias = obter_memorias_texto()

    messages = [
        {
            "role": "system",
            "content": build_system_prompt(memorias),
        },
        *historico,
        {
            "role": "user",
            "content": request.message,
        },
    ]

    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            response = await client.post(
                OLLAMA_URL,
                json={
                    "model": MODEL,
                    "messages": messages,
                    "stream": False,
                },
            )
            response.raise_for_status()
            data = response.json()

    except httpx.ConnectError:
        raise HTTPException(
            status_code=503,
            detail="Não foi possível conectar ao Ollama. Verifique se ele está funcionando.",
        )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="O Ollama demorou demais para responder.",
        )
    except httpx.HTTPStatusError:
        raise HTTPException(
            status_code=502,
            detail="O Ollama retornou um erro.",
        )
    except (ValueError, KeyError):
        raise HTTPException(
            status_code=502,
            detail="A resposta do Ollama veio em um formato inválido.",
        )

    reply = data.get("message", {}).get("content", "").strip()

    if not reply:
        raise HTTPException(
            status_code=502,
            detail="O Ollama retornou uma resposta vazia.",
        )

    # Só salva a conversa quando a resposta foi gerada com sucesso.
    adicionar_mensagem(request.session_id, "user", request.message)
    adicionar_mensagem(request.session_id, "assistant", reply)

    return ChatResponse(
        reply=reply,
        session_id=request.session_id,
    )


@app.get("/v1/history/{session_id}")
async def get_history(session_id: str):
    return {
        "session_id": session_id,
        "messages": obter_historico(session_id, limite=100),
    }


@app.delete("/v1/history/{session_id}")
async def delete_history(session_id: str):
    apagar_historico(session_id)
    return {
        "success": True,
        "message": "Histórico da sessão apagado.",
        "session_id": session_id,
    }


# ---------- Memórias persistentes ----------

@app.get("/v1/memories")
async def get_memories():
    return {"memories": listar_memorias()}


@app.post("/v1/memories", status_code=201)
async def create_memory(memory: MemoryCreate):
    memory_id = adicionar_memoria(
        memory.content.strip(),
        memory.category.strip(),
    )

    return {
        "success": True,
        "id": memory_id,
        "content": memory.content.strip(),
        "category": memory.category.strip(),
    }


@app.delete("/v1/memories")
async def delete_all_memories():
    apagar_todas_memorias()
    return {
        "success": True,
        "message": "Todas as memórias foram apagadas.",
    }

@app.delete("/v1/memories/{memory_id}")
async def delete_one_memory(memory_id: int):
    deleted = apagar_memoria(memory_id)

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Memória não encontrada.",
        )

    return {
        "success": True,
        "message": "Memória apagada.",
        "id": memory_id,
    }