# Test Scripts for Apple Financial Analyst RAG System

This directory contains test scripts for validating the MCP microservices.

## Quick Tests

### 1. Health Check All Services

```bash
#!/bin/bash
echo "Testing Google Drive MCP..."
curl http://localhost:8001/health | jq

echo -e "\nTesting Pinecone MCP..."
curl http://localhost:8002/health | jq

echo -e "\nTesting Ollama Embeddings MCP..."
curl http://localhost:8003/health | jq

echo -e "\nTesting Agent Orchestrator..."
curl http://localhost:8000/health | jq
```

### 2. Test Namespace Extraction

```bash
#!/bin/bash
# Test the namespace routing logic

echo "Test 1: Q1 2025"
curl -X POST http://localhost:8002/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
      "name": "search_by_quarter",
      "arguments": {
        "query": "What was revenue in Q1 2025?",
        "year": "2025",
        "quarter": "Q1"
      }
    },
    "id": 1
  }' | jq '.result.namespace'

echo -e "\nTest 2: 2024 Q3"
curl -X POST http://localhost:8002/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
      "name": "search_by_quarter",
      "arguments": {
        "query": "Show me 2024 Q3 data",
        "year": "2024",
        "quarter": "Q3"
      }
    },
    "id": 2
  }' | jq '.result.namespace'
```

### 3. Test Chat Endpoint

```bash
#!/bin/bash
# Test various chat queries

echo "Query 1: Revenue question"
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What was Apple'\''s total revenue in Q1 2025?"
  }' | jq

echo -e "\nQuery 2: Missing data"
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What was revenue in Q4 2026?"
  }' | jq

echo -e "\nQuery 3: No quarter specified"
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Tell me about Apple"
  }' | jq
```

### 4. Test Google Drive MCP

```bash
#!/bin/bash
# Test Google Drive file listing

echo "Listing files in Apple folder..."
curl -X POST http://localhost:8001/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
      "name": "list_files",
      "arguments": {
        "include_metadata": true
      }
    },
    "id": 1
  }' | jq
```

### 5. Test Ollama Embeddings

```bash
#!/bin/bash
# Test embedding generation

echo "Generating test embedding..."
curl -X POST http://localhost:8003/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
      "name": "generate_embedding",
      "arguments": {
        "text": "Apple Inc. reported strong quarterly results"
      }
    },
    "id": 1
  }' | jq '.result | {success, dimensions, embedding: (.embedding[:5] + ["..."])}'
```

### 6. Monitor Ingest Worker

```bash
#!/bin/bash
# Monitor the ingest worker logs

echo "Monitoring ingest worker (Ctrl+C to stop)..."
docker-compose logs -f ingest-worker | grep -E "(Processing:|Downloaded|Extracted|Generated|Inserted|complete)"
```

### 7. Test Pinecone Namespaces

```bash
#!/bin/bash
# List all available namespaces

echo "Listing Pinecone namespaces..."
curl -X POST http://localhost:8002/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
      "name": "list_namespaces",
      "arguments": {}
    },
    "id": 1
  }' | jq
```

## Integration Tests

### End-to-End Ingestion Test

1. Upload a test PDF to Google Drive folder
2. Wait 60 seconds (polling interval)
3. Check ingest worker logs:
   ```bash
   docker-compose logs ingest-worker | tail -50
   ```
4. Verify vectors in Pinecone:
   ```bash
   curl -X POST http://localhost:8002/mcp \
     -H "Content-Type: application/json" \
     -d '{
       "jsonrpc": "2.0",
       "method": "tools/call",
       "params": {
         "name": "list_namespaces",
         "arguments": {}
       },
       "id": 1
     }' | jq '.result.namespaces'
   ```

### End-to-End Query Test

1. Ensure data is ingested
2. Query the chat API:
   ```bash
   curl -X POST http://localhost:8000/chat \
     -H "Content-Type: application/json" \
     -d '{
       "message": "What was Apple'\''s revenue in Q1 2025?"
     }' | jq
   ```
3. Verify response includes:
   - Proper namespace used
   - Relevant sources
   - Accurate financial data

## Performance Tests

### Load Test Chat API

```bash
#!/bin/bash
# Requires Apache Bench (apt-get install apache2-utils)

# Create test query
cat > query.json << EOF
{
  "message": "What was Apple's revenue in Q1 2025?"
}
EOF

# Send 100 requests with 10 concurrent
ab -n 100 -c 10 -p query.json -T application/json \
  http://localhost:8000/chat

# Cleanup
rm query.json
```

### Embedding Generation Throughput

```bash
#!/bin/bash
# Test embedding generation speed

start_time=$(date +%s)

for i in {1..10}; do
  curl -s -X POST http://localhost:8003/mcp \
    -H "Content-Type: application/json" \
    -d '{
      "jsonrpc": "2.0",
      "method": "tools/call",
      "params": {
        "name": "generate_embedding",
        "arguments": {
          "text": "Test text for embedding generation"
        }
      },
      "id": '$i'
    }' > /dev/null
done

end_time=$(date +%s)
duration=$((end_time - start_time))

echo "Generated 10 embeddings in ${duration}s"
echo "Throughput: $(echo "scale=2; 10/$duration" | bc) embeddings/second"
```

## Debugging

### Check Service Connectivity

```bash
#!/bin/bash
# Verify services can communicate

echo "Testing MCP connectivity from agent-orchestrator..."
docker exec agent-orchestrator curl -s http://pinecone-mcp:8002/health | jq

echo -e "\nTesting MCP connectivity from ingest-worker..."
docker exec ingest-worker curl -s http://google-drive-mcp:8001/health | jq
```

### View Container Logs

```bash
# All services
docker-compose logs

# Specific service with timestamps
docker-compose logs -f --timestamps agent-orchestrator

# Last 100 lines
docker-compose logs --tail=100 ingest-worker
```

### Inspect Container

```bash
# Enter container shell
docker exec -it agent-orchestrator /bin/bash

# Check environment variables
docker exec agent-orchestrator env | grep -E "(GROQ|PINECONE|OLLAMA)"
```

## Cleanup

### Stop Services

```bash
docker-compose down
```

### Remove Volumes (WARNING: Deletes data)

```bash
docker-compose down -v
```

### Full Cleanup

```bash
# Stop and remove everything
docker-compose down -v --remove-orphans

# Remove images
docker-compose down --rmi all
```
