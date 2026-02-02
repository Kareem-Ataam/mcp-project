#!/bin/bash
# Test the Apple Financial Analyst RAG System

echo "🚀 Testing Agent Orchestrator Chat API"
echo "======================================"

echo -e "\nTest 1: Q1 2025 Revenue"
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "What was Apple'\''s total revenue in Q1 2025?"}' | jq '.'

echo -e "\nTest 2: 2024 Q3 Data"
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Show me metrics for 2024 Q3"}'| jq '.'

echo -e "\nTest 3: Insufficient Data (Missing Year/Quarter)"
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Tell me about Apple revenue"}' | jq '.'

echo -e "\n======================================"
echo "✅ Testing Complete"