# 승지 Tools API

ElevenLabs Conversational AI 승지 에이전트용 Server Tools (Webhook) API

## 개요

승지가 대화 중에 호출해서 컨텍스트를 가져오는 API:
- Neo4j: 지식, 세션, JIRA 이슈 조회
- Qdrant: 문서 벡터 검색
- 사용자 컨텍스트: 시간, 기본 정보

## Tools

| Tool | 설명 | 파라미터 |
|------|------|----------|
| `search_knowledge` | Neo4j 지식 검색 | query, limit |
| `get_recent_sessions` | 최근 세션 요약 | hours |
| `get_user_context` | 시간/사용자 정보 | - |
| `search_documents` | Qdrant 문서 검색 | query, collection, limit |
| `get_jira_status` | JIRA 이슈 조회 | - |

## 로컬 실행

```bash
cd ~/me/features/seungji-tools-api
uv sync
uv run python -m seungji_tools.server
```

## Railway 배포

```bash
railway link
railway up
```

## 환경변수

```
NEO4J_URI=bolt://...
NEO4J_PASSWORD=...
QDRANT_URL=https://...
QDRANT_API_KEY=...
PORT=8000
```

## API 사용

```bash
# Health check
curl https://your-api.railway.app/

# Tool 호출
curl -X POST https://your-api.railway.app/webhook/tool \
  -H "Content-Type: application/json" \
  -d '{"tool_name": "get_user_context", "parameters": {}}'
```

## ElevenLabs 연동

1. ElevenLabs Console → Agents → 승지 → Tools
2. Server Tool 추가:
   - Name: `search_knowledge`
   - URL: `https://your-api.railway.app/webhook/tool`
   - Method: POST
3. 각 tool에 대해 반복
