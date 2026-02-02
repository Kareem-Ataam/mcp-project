#!/bin/bash

# Quick Start Script for Apple Financial Analyst RAG System
# This script helps you set up and test the MCP microservices

set -e

echo "🚀 Apple Financial Analyst RAG - Quick Start"
echo "=============================================="
echo ""

# Check if .env exists
if [ ! -f .env ]; then
    echo "⚠️  .env file not found!"
    echo "📝 Creating .env from .env.example..."
    cp .env.example .env
    echo ""
    echo "⚠️  IMPORTANT: Please edit .env and add your API keys:"
    echo "   - GOOGLE_CREDENTIALS_JSON"
    echo "   - PINECONE_API_KEY"
    echo "   - GROQ_API_KEY"
    echo ""
    echo "Run this script again after configuring .env"
    exit 1
fi

echo "✅ .env file found"
echo ""

# Function to check if a service is healthy
check_health() {
    local service_name=$1
    local url=$2
    local max_attempts=30
    local attempt=1
    
    echo "🏥 Checking $service_name..."
    
    while [ $attempt -le $max_attempts ]; do
        if curl -sf "$url" > /dev/null 2>&1; then
            echo "   ✅ $service_name is healthy"
            return 0
        fi
        
        echo "   ⏳ Attempt $attempt/$max_attempts - waiting for $service_name..."
        sleep 5
        attempt=$((attempt + 1))
    done
    
    echo "   ❌ $service_name failed to become healthy"
    return 1
}

# Build and start services
echo "🔨 Building and starting services..."
docker-compose up -d --build

echo ""
echo "⏳ Waiting for services to start..."
sleep 10

echo ""
echo "🏥 Running health checks..."
echo ""

# Check all services
check_health "Google Drive MCP" "http://localhost:8001/health"
check_health "Pinecone MCP" "http://localhost:8002/health"
check_health "Ollama Embeddings MCP" "http://localhost:8003/health"
check_health "Agent Orchestrator" "http://localhost:8000/health"

echo ""
echo "✅ All services are healthy!"
echo ""

# Test chat endpoint
echo "🧪 Testing chat endpoint..."
echo ""

response=$(curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "What was Apple'\''s revenue in Q1 2025?"}')

echo "Response:"
echo "$response" | python3 -m json.tool

echo ""
echo "=============================================="
echo "✅ System is ready!"
echo ""
echo "📚 Useful commands:"
echo "   View logs:        docker-compose logs -f"
echo "   View specific:    docker-compose logs -f agent-orchestrator"
echo "   Stop system:      docker-compose down"
echo "   Restart:          docker-compose restart"
echo ""
echo "🌐 Endpoints:"
echo "   Chat API:         http://localhost:8000/chat"
echo "   API Docs:         http://localhost:8000/docs"
echo "   Health Check:     http://localhost:8000/health"
echo ""
