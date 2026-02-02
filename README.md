# Apple Financial Analyst RAG - MCP Microservices

A production-grade, containerized RAG system specialized in Apple's consolidated financial statements, built using the Model Context Protocol (MCP).

## Architecture

The system consists of **3 MCP Servers** and **2 Orchestration Services**:

### MCP Servers
1. **Google Drive MCP** (Port 8001) - File management and polling
2. **Pinecone MCP** (Port 8002) - Vector operations with intelligent namespace routing
3. **Ollama Embeddings MCP** (Port 8003) - Embedding generation using nomic-embed-text

### Orchestration Services
4. **Ingest Worker** - Document processing pipeline orchestrator
5. **Agent Orchestrator** (Port 8000) - FastAPI chat interface with Groq LLM

## Quick Start

### Prerequisites

- Docker 24.0+ and Docker Compose 2.23+
- API Keys:
  - **Google Cloud Service Account JSON file** (for Google Drive)
  - Pinecone API Key
  - Groq API Key

### Setup

1. **Clone and navigate to the project:**
   ```bash
   cd /home/kareemetaam/code/week_3_code/mcp_project
   ```

2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   # Edit .env with your API keys and credentials
   nano .env
   ```

3. **Build and start all services:**
   ```bash
   docker-compose up --build
   ```

4. **Wait for services to initialize** (check logs):
   ```bash
   docker-compose logs -f
   ```

### Testing the System

#### 1. Health Checks

```bash
# Check all services
curl http://localhost:8001/health  # Google Drive MCP
curl http://localhost:8002/health  # Pinecone MCP
curl http://localhost:8003/health  # Ollama Embeddings MCP
curl http://localhost:8000/health  # Agent Orchestrator
```

#### 2. Chat Query

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What was Apple'\''s total revenue in Q1 2025?"
  }'
```

**Expected Response:**
```json
{
  "response": "In FY25 Q1, Apple reported total net sales of $124.3 billion...",
  "namespace_used": "FY25_Q1_Consolidated_Financial_Statements.pdf",
  "sources": [...]
}
```

## System Workflow

### Ingestion Pipeline

1. **Google Drive Polling** - Ingest Worker polls folder every 60 seconds
2. **File Download** - New PDFs downloaded via Google Drive MCP
3. **Text Extraction** - PyPDF2 extracts text from PDFs
4. **Text Splitting** - RecursiveCharacterTextSplitter (chunk_size=1000, overlap=200)
5. **Embedding Generation** - Ollama MCP generates vectors using nomic-embed-text
6. **Vector Storage** - Pinecone MCP stores embeddings with namespace = filename

### Query Pipeline

1. **User Query** - POST to `/chat` endpoint
2. **Quarter/Year Extraction** - Regex extracts FY and quarter from query
3. **Namespace Routing** - Pinecone MCP maps to correct namespace (e.g., `FY25_Q1_Consolidated_Financial_Statements.pdf`)
4. **Vector Search** - Retrieves top-5 relevant chunks
5. **LLM Generation** - Groq (llama-3.3-70b-versatile) generates response
6. **Response** - Returns answer with sources

## Key Features

### Intelligent Namespace Routing

The Pinecone MCP server implements regex-based namespace routing using pattern `FY(\d{2})_Q([1-4])`:

- "Q1 2025" → `FY25_Q1_Consolidated_Financial_Statements.pdf`
- "2024 Q3" → `FY24_Q3_Consolidated_Financial_Statements.pdf`

### Apple Financial Analyst Persona

The system uses a specialized system prompt that enforces:
- **Strict grounding** - Only uses provided context
- **Fiscal year awareness** - Understands Apple's FY starts in Sept/Oct
- **Precise citations** - Always includes specific metrics and quarters
- **Concise responses** - No fluff, straight to data

### Resilient Architecture

- **AsyncExitStack** for graceful MCP connection management
- **Health checks** with automatic retries
- **SQLite persistence** for tracking processed files
- **Exponential backoff** for API failures

## Monitoring

### View Logs

```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f ingest-worker
docker-compose logs -f agent-orchestrator
```

### Check Container Status

```bash
docker-compose ps
```

### Monitor Ingest Progress

```bash
# Watch ingest worker logs for file processing
docker-compose logs -f ingest-worker | grep "Processing:"
```

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to service account JSON file | Required |
| `GOOGLE_FOLDER_ID` | Google Drive folder ID | `16-UV9LMaCRu_6TpF0sXZQ6Rx6KZR-RjU` |
| `PINECONE_API_KEY` | Pinecone API key | Required |
| `PINECONE_INDEX` | Pinecone index name | `rag-1` |
| `GROQ_API_KEY` | Groq API key | Required |
| `GROQ_MODEL` | Groq model name | `llama-3.3-70b-versatile` |
| `OLLAMA_MODEL` | Ollama embedding model | `nomic-embed-text:latest` |
| `POLL_INTERVAL` | Polling interval (seconds) | `60` |
| `CHUNK_SIZE` | Text splitter chunk size | `1000` |
| `CHUNK_OVERLAP` | Text splitter overlap | `200` |

### GPU Support (Optional)

To enable GPU acceleration for Ollama:

1. Install [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
2. Uncomment the GPU section in `docker-compose.yaml`:
   ```yaml
   deploy:
     resources:
       reservations:
         devices:
           - driver: nvidia
             count: 1
             capabilities: [gpu]
   ```

## Troubleshooting

### Issue: Ollama model not loading

**Solution:** Increase start_period in health check or manually pull model:
```bash
docker exec -it ollama ollama pull nomic-embed-text:latest
```

### Issue: Pinecone index not found

**Solution:** Create the index manually:
```python
from pinecone import Pinecone, ServerlessSpec

pc = Pinecone(api_key="your-api-key")
pc.create_index(
    name="rag-1",
    dimension=768,
    metric="cosine",
    spec=ServerlessSpec(cloud="aws", region="us-east-1")
)
```

### Issue: Google Drive authentication fails

**Solution:** Verify service account has access to the folder and JSON is properly formatted in `.env`

## API Documentation

Once running, visit:
- **Interactive API Docs:** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc

## Stopping the System

```bash
# Stop all services
docker-compose down

# Stop and remove volumes (WARNING: deletes data)
docker-compose down -v
```

## Architecture Diagram

```
┌─────────────────┐
│  Google Drive   │
│     Folder      │
└────────┬────────┘
         │ Polling (60s)
         ▼
┌─────────────────┐     ┌──────────────────┐
│ Google Drive    │────▶│ Ingest Worker    │
│   MCP Server    │     │  (Orchestrator)  │
└─────────────────┘     └────────┬─────────┘
                                 │
                    ┌────────────┼────────────┐
                    ▼            ▼            ▼
         ┌──────────────┐ ┌──────────┐ ┌──────────────┐
         │   Ollama     │ │ Pinecone │ │   Pinecone   │
         │ Embeddings   │ │   MCP    │ │   MCP        │
         │     MCP      │ │  Server  │ │   Server     │
         └──────────────┘ └──────────┘ └──────┬───────┘
                                              │
                                              ▼
         ┌─────────────────────────────────────────┐
         │        Agent Orchestrator (FastAPI)     │
         │  ┌───────────────────────────────────┐  │
         │  │  Apple Financial Analyst Persona  │  │
         │  └───────────────────────────────────┘  │
         └──────────────────┬──────────────────────┘
                            │
                            ▼
                    ┌──────────────┐
                    │  Groq LLM    │
                    │ llama-3.3-70b│
                    └──────────────┘
```

## License

MIT

## Support

For issues or questions, please refer to the architectural documentation in the `brain/` directory.
