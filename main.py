
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import httpx

app = FastAPI(
    title="Panese LLM",
    description="API independente de inteligência artificial do Panese",
    version="0.1.0",
)

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
MODEL = "llama3.2:1b"

# Histórico temporário, separado por sessão.
conversations: dict[str, list[dict[str, str]]] = {}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str = Field(default="default", max_length=100)


class ChatResponse(BaseModel):
    reply: str
    session_id: str


@app.get("/health")
async def health():
    return {"status": "online", "service": "panese-llm"}


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    session = request.session_id
    history = conversations.setdefault(session, [])

    messages = [
        {
            "role": "system",
            "content": (
                "Você é um assistente pessoal amigável. "
                "Responda em português brasileiro por padrão. "
                "Seja claro, útil e honesto."
            ),
        },
        *history,
        {"role": "user", "content": request.message},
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

    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=503,
            detail="Não foi possível comunicar com o Ollama.",
        ) from exc

    reply = data.get("message", {}).get("content", "").strip()

    if not reply:
        raise HTTPException(
            status_code=502,
            detail="O modelo retornou uma resposta vazia.",
        )

    history.extend([
        {"role": "user", "content": request.message},
        {"role": "assistant", "content": reply},
    ])

    # Mantém apenas as 10 mensagens mais recentes.
    conversations[session] = history[-20:]

    return ChatResponse(reply=reply, session_id=session)
