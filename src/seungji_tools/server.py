"""승지 Tools API Server.

ElevenLabs Conversational AI의 Server Tools (Webhook)로 사용됨.
Neo4j, Qdrant에서 정보를 조회해서 승지에게 컨텍스트 제공.
"""

import logging
import os
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import FastAPI, HTTPException

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from neo4j import GraphDatabase
from qdrant_client import QdrantClient

app = FastAPI(
    title="승지 Tools API",
    description="ElevenLabs 승지 에이전트용 컨텍스트 조회 API",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# === Database Connections ===

def get_neo4j_driver():
    """Get Neo4j driver."""
    uri = os.getenv("NEO4J_URI") or os.getenv("RAILWAY_NEO4J_URL")
    password = os.getenv("NEO4J_PASSWORD")
    if not uri or not password:
        logger.warning("Neo4j credentials missing: URI=%s, PASSWORD=%s", bool(uri), bool(password))
        return None
    return GraphDatabase.driver(uri, auth=("neo4j", password))


def get_qdrant_client():
    """Get Qdrant client."""
    url = os.getenv("QDRANT_URL")
    api_key = os.getenv("QDRANT_API_KEY")
    if not url:
        logger.warning("Qdrant URL missing")
        return None
    return QdrantClient(url=url, api_key=api_key)


# === Request/Response Models ===

class ToolRequest(BaseModel):
    """ElevenLabs Tool 요청 형식."""
    tool_name: str
    parameters: dict[str, Any] = {}


class ToolResponse(BaseModel):
    """ElevenLabs Tool 응답 형식."""
    result: str


# === Tool Implementations ===

def search_knowledge(query: str, limit: int = 5) -> str:
    """Neo4j에서 지식 검색.

    Episode, Insight, Memory 노드에서 관련 정보 찾기.
    """
    driver = get_neo4j_driver()
    if not driver:
        return "Neo4j 연결 실패. 지식 검색 불가."

    try:
        with driver.session() as session:
            # 최근 Episode에서 검색
            result = session.run("""
                MATCH (e:Episode)
                WHERE e.summary CONTAINS $search_term
                   OR e.full_transcript CONTAINS $search_term
                RETURN e.summary AS summary, e.type AS type, e.created_at AS created
                ORDER BY e.created_at DESC
                LIMIT $max_results
            """, search_term=query, max_results=limit)

            records = list(result)
            if not records:
                return f"'{query}' 관련 기록을 찾지 못했어."

            response_parts = [f"'{query}' 관련 기록 {len(records)}개 찾았어:"]
            for r in records:
                summary = r["summary"][:100] if r["summary"] else "요약 없음"
                response_parts.append(f"- {r['type']}: {summary}")

            return "\n".join(response_parts)
    except Exception as e:
        logger.exception("search_knowledge failed for query=%s", query)
        raise  # Re-raise to let webhook handler catch and return proper HTTP error
    finally:
        driver.close()


def get_recent_sessions(hours: int = 24) -> str:
    """최근 Claude Code 세션 요약."""
    driver = get_neo4j_driver()
    if not driver:
        return "Neo4j 연결 실패."

    try:
        with driver.session() as session:
            result = session.run("""
                MATCH (s:Session)
                WHERE s.started_at > datetime() - duration({hours: $hours})
                RETURN s.session_id AS id, s.summary AS summary,
                       s.started_at AS started, s.task_count AS tasks
                ORDER BY s.started_at DESC
                LIMIT 5
            """, hours=hours)

            records = list(result)
            if not records:
                return f"최근 {hours}시간 내 세션 기록 없어."

            response_parts = [f"최근 {hours}시간 세션 {len(records)}개:"]
            for r in records:
                summary = r["summary"][:80] if r["summary"] else "요약 없음"
                response_parts.append(f"- {summary}")

            return "\n".join(response_parts)
    except Exception as e:
        logger.exception("get_recent_sessions failed for hours=%d", hours)
        raise
    finally:
        driver.close()


def get_user_context() -> str:
    """사용자 컨텍스트 (기본 정보)."""
    now = datetime.now()
    hour = now.hour

    if 5 <= hour < 12:
        time_greeting = "좋은 아침"
    elif 12 <= hour < 18:
        time_greeting = "좋은 오후"
    elif 18 <= hour < 22:
        time_greeting = "좋은 저녁"
    else:
        time_greeting = "늦은 밤"

    weekday = ["월", "화", "수", "목", "금", "토", "일"][now.weekday()]

    context = f"""현재 시간: {now.strftime('%Y-%m-%d %H:%M')} ({weekday}요일)
인사: {time_greeting}이야!
사용자: 윤정식 (Vincent) - Kidsnote 프론트엔드 개발자
관심사: 음악(밴드 정치병자), 영화(A24, 린치), 코딩"""

    return context


def search_documents(query: str, collection: str = "wiki", limit: int = 3) -> str:
    """Qdrant에서 문서 벡터 검색."""
    client = get_qdrant_client()
    if not client:
        return "Qdrant 연결 실패. 문서 검색 불가."

    try:
        # 간단한 키워드 기반 필터 (실제로는 임베딩 필요)
        results = client.scroll(
            collection_name=collection,
            scroll_filter={
                "must": [
                    {"key": "content", "match": {"text": query}}
                ]
            },
            limit=limit
        )

        if not results or not results[0]:
            return f"'{query}' 관련 문서를 찾지 못했어."

        docs = results[0]
        response_parts = [f"관련 문서 {len(docs)}개:"]
        for doc in docs:
            payload = doc.payload or {}
            title = payload.get("title", "제목 없음")
            content = payload.get("content", "")[:100]
            response_parts.append(f"- {title}: {content}...")

        return "\n".join(response_parts)
    except Exception as e:
        logger.exception("search_documents failed for query=%s, collection=%s", query, collection)
        raise


def get_jira_status() -> str:
    """최근 JIRA 이슈 상태."""
    driver = get_neo4j_driver()
    if not driver:
        return "Neo4j 연결 실패."

    try:
        with driver.session() as session:
            result = session.run("""
                MATCH (j:JiraIssue)
                WHERE j.assignee_email = 'vincent.dev@kidsnote.com'
                  AND j.status <> 'Done'
                RETURN j.key AS key, j.summary AS summary, j.status AS status
                ORDER BY j.updated DESC
                LIMIT 5
            """)

            records = list(result)
            if not records:
                return "진행 중인 JIRA 이슈 없어."

            response_parts = ["현재 JIRA 이슈:"]
            for r in records:
                response_parts.append(f"- {r['key']}: {r['summary'][:50]} ({r['status']})")

            return "\n".join(response_parts)
    except Exception as e:
        logger.exception("get_jira_status failed")
        raise
    finally:
        driver.close()


# === Tool Router ===

TOOLS = {
    "search_knowledge": lambda p: search_knowledge(p.get("query", ""), p.get("limit", 5)),
    "get_recent_sessions": lambda p: get_recent_sessions(p.get("hours", 24)),
    "get_user_context": lambda p: get_user_context(),
    "search_documents": lambda p: search_documents(p.get("query", ""), p.get("collection", "wiki"), p.get("limit", 3)),
    "get_jira_status": lambda p: get_jira_status(),
}


# === API Endpoints ===

@app.get("/")
async def root():
    """Health check."""
    return {
        "service": "승지 Tools API",
        "status": "healthy",
        "tools": list(TOOLS.keys())
    }


@app.post("/webhook/tool")
async def handle_tool(request: ToolRequest) -> ToolResponse:
    """ElevenLabs Server Tool webhook 엔드포인트.

    승지가 대화 중 이 엔드포인트를 호출해서 정보를 가져감.
    """
    tool_name = request.tool_name
    parameters = request.parameters

    if tool_name not in TOOLS:
        logger.warning("Unknown tool requested: %s", tool_name)
        raise HTTPException(status_code=400, detail=f"모르는 tool이야: {tool_name}")

    try:
        result = TOOLS[tool_name](parameters)
        logger.info("Tool %s executed successfully", tool_name)
        return ToolResponse(result=result)
    except Exception as e:
        logger.exception("Tool %s execution failed", tool_name)
        raise HTTPException(status_code=500, detail=f"tool 실행 오류: {str(e)}")


@app.get("/tools")
async def list_tools():
    """사용 가능한 tools 목록."""
    tool_descriptions = {
        "search_knowledge": "Neo4j에서 지식/기억 검색 (query, limit)",
        "get_recent_sessions": "최근 Claude Code 세션 요약 (hours)",
        "get_user_context": "현재 시간, 사용자 정보 등 기본 컨텍스트",
        "search_documents": "Qdrant에서 문서 검색 (query, collection, limit)",
        "get_jira_status": "진행 중인 JIRA 이슈 조회",
    }
    return tool_descriptions


def main():
    """Run server."""
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
