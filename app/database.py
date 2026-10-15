
import sqlite3
from pathlib import Path
from datetime import datetime, timezone


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATABASE_PATH = DATA_DIR / "panese_llm.sqlite3"


def conectar():
    """Abre uma conexão com o banco de dados."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DATABASE_PATH, timeout=10)
    conn.row_factory = sqlite3.Row

    return conn


def agora():
    """Retorna a data e hora em UTC."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db():
    """Cria as tabelas necessárias caso ainda não existam."""
    with conectar() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS mensagens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL
                    CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_mensagens_sessao
            ON mensagens(session_id, id)
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS memorias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                created_at TEXT NOT NULL
            )
        """)


def adicionar_mensagem(session_id: str, role: str, content: str):
    """Salva uma mensagem do usuário ou da assistente."""
    with conectar() as conn:
        conn.execute(
            """
            INSERT INTO mensagens
                (session_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, role, content, agora()),
        )


def obter_historico(session_id: str, limite: int = 10):
    """Retorna as mensagens mais recentes em ordem cronológica."""
    limite = max(0, min(int(limite), 1000))

    with conectar() as conn:
        linhas = conn.execute(
            """
            SELECT role, content, created_at
            FROM mensagens
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limite),
        ).fetchall()

    return [dict(linha) for linha in reversed(linhas)]


def apagar_historico(session_id: str):
    """Apaga somente o histórico da sessão informada."""
    with conectar() as conn:
        conn.execute(
            "DELETE FROM mensagens WHERE session_id = ?",
            (session_id,),
        )


def listar_memorias():
    """Lista todas as memórias persistentes."""
    with conectar() as conn:
        linhas = conn.execute(
            """
            SELECT id, content, category, created_at
            FROM memorias
            ORDER BY id DESC
            """
        ).fetchall()

    return [dict(linha) for linha in linhas]


def adicionar_memoria(content: str, category: str = "general"):
    """Salva uma memória que o usuário decidiu registrar."""
    with conectar() as conn:
        cursor = conn.execute(
            """
            INSERT INTO memorias (content, category, created_at)
            VALUES (?, ?, ?)
            """,
            (content, category, agora()),
        )

        linha = conn.execute(
            """
            SELECT id, content, category, created_at
            FROM memorias
            WHERE id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()

    return dict(linha)


def apagar_memoria(memory_id: int) -> bool:
    """Apaga uma memória pelo seu identificador."""
    with conectar() as conn:
        cursor = conn.execute(
            "DELETE FROM memorias WHERE id = ?",
            (memory_id,),
        )

    return cursor.rowcount > 0


def apagar_todas_memorias():
    """Remove todas as memórias persistentes."""
    with conectar() as conn:
        conn.execute("DELETE FROM memorias")


def obter_memorias_texto() -> str:
    """Formata as memórias para serem usadas como contexto."""
    memorias = listar_memorias()

    if not memorias:
        return "Nenhuma memória persistente registrada."

    return "\n".join(
        f"- [{memoria['category']}] {memoria['content']}"
        for memoria in memorias
    )
