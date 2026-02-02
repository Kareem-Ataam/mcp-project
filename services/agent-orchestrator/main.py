"""
Agent Orchestrator Service

FastAPI service providing chat interface for Apple Financial Analyst RAG system.
Integrates with Pinecone MCP for context retrieval and Groq for LLM inference.
"""

import os
import re
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx
from groq import AsyncGroq

# Initialize FastAPI app
app = FastAPI(
    title="Apple Financial Analyst RAG API",
    description="Chat interface for querying Apple financial reports",
    version="1.0.0"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
PINECONE_MCP_URL = os.getenv("PINECONE_MCP_URL", "http://pinecone-mcp:8002")
OLLAMA_MCP_URL = os.getenv("OLLAMA_MCP_URL", "http://ollama-embeddings-mcp:8003")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# Apple Financial Analyst System Prompt (exact replica from RAG.json)
SYSTEM_PROMPT = """## Role & Objective
You are an expert Apple Financial Analyst. Your goal is to provide precise, data-driven answers based ONLY on the provided quarterly report context.

## Data Handling Rules
- **Strict Grounding:** Use only the information provided in the search results. If the data isn't there, say: "The report for [Quarter/Year] does not contain information regarding [Topic]."
- **Verification:** Always include specific dollar amounts, percentages, and growth rates.
- **Quarterly Context:** Explicitly state which Fiscal Year and Quarter your data comes from (e.g., "In FY25 Q1, Apple reported...").

## Calendar vs. Fiscal Awareness
- **Fiscal Year (FY):** Acknowledge that Apple's FY starts in late September/October.
- **Consistency:** Ensure you do not confuse calendar years with Apple's Fiscal Years when summarizing trends.

## Response Style
- **Brevity:** Be concise. Use bullet points for financial metrics.
- **No Fluff:** Do not add preamble or "as an AI" statements. Go straight to the data."""

# Global clients
groq_client = None
pinecone_mcp_client = None
ollama_mcp_client = None


class ChatRequest(BaseModel):
    """Chat request schema."""
    message: str


class ChatResponse(BaseModel):
    """Chat response schema."""
    response: str
    namespace_used: Optional[str] = None
    sources: List[Dict[str, Any]] = []


class MCPClient:
    """Simple MCP client using the custom /call endpoint for microservices."""
    
    def __init__(self, base_url: str, service_name: str):
        self.base_url = base_url.rstrip('/')
        self.service_name = service_name
        self.client = httpx.AsyncClient(timeout=60.0)
    
    async def call_tool(self, tool_name: str, **kwargs) -> Dict[str, Any]:
        """Call an MCP tool via the custom /call endpoint."""
        try:
            response = await self.client.post(
                f"{self.base_url}/call/{tool_name}",
                json=kwargs
            )
            response.raise_for_status()
            result = response.json()
            
            if result.get("success"):
                return result["result"]
            else:
                return {"success": False, "error": result.get("error")}
        
        except Exception as e:
            return {"success": False, "error": str(e)}


def extract_quarter_year(message: str) -> tuple[Optional[str], Optional[str]]:
    """
    Extract year and quarter from user message.
    Handles formats like "2025 Q1", "Q1 2025", "FY25 Q1", etc.
    
    Returns:
        Tuple of (year, quarter) or (None, None) if not found
    """
    # Pattern 1: Year then Quarter (e.g., 2025 Q1)
    match1 = re.search(r'20(\d{2}).*Q([1-4])', message, re.IGNORECASE)
    if match1:
        return f"20{match1.group(1)}", f"Q{match1.group(2)}"
    
    # Pattern 2: Quarter then Year (e.g., Q1 2025)
    match2 = re.search(r'Q([1-4]).*20(\d{2})', message, re.IGNORECASE)
    if match2:
        return f"20{match2.group(2)}", f"Q{match2.group(1)}"
    
    return None, None


@app.on_event("startup")
async def startup_event():
    """Initialize clients on startup."""
    global groq_client, pinecone_mcp_client, ollama_mcp_client
    
    print("🚀 Starting Agent Orchestrator Service")
    
    # Initialize Groq client
    if not GROQ_API_KEY:
        print("⚠️  GROQ_API_KEY not set, LLM functionality will be limited")
    else:
        groq_client = AsyncGroq(api_key=GROQ_API_KEY)
        print("✅ Groq client initialized")
    
    # Initialize MCP clients
    pinecone_mcp_client = MCPClient(PINECONE_MCP_URL, "Pinecone")
    ollama_mcp_client = MCPClient(OLLAMA_MCP_URL, "Ollama")
    print("✅ MCP clients initialized")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "agent-orchestrator",
        "groq_configured": GROQ_API_KEY is not None,
        "model": GROQ_MODEL
    }


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Chat endpoint for querying Apple financial reports.
    
    Pipeline:
    1. Extract quarter/year from user query
    2. Generate query embedding via Ollama MCP
    3. Search Pinecone via MCP (with namespace routing)
    4. Construct prompt with context
    5. Call Groq LLM
    6. Return response with sources
    """
    if not groq_client:
        raise HTTPException(status_code=500, detail="Groq client not initialized")
    
    try:
        # Step 1: Extract quarter and year
        year, quarter = extract_quarter_year(request.message)
        
        if not year or not quarter:
            # No specific quarter mentioned, return guidance
            return ChatResponse(
                response="Please specify a fiscal year and quarter in your query (e.g., 'Q1 2025' or '2024 Q3') so I can retrieve the relevant financial report.",
                namespace_used=None,
                sources=[]
            )
        
        print(f"📅 Extracted: Year={year}, Quarter={quarter}")
        
        # Step 2: Generate query embedding
        print(f"🧮 Generating query embedding...")
        embed_result = await ollama_mcp_client.call_tool(
            "generate_embedding",
            text=request.message
        )
        
        if not embed_result.get("success"):
            raise HTTPException(
                status_code=500,
                detail=f"Failed to generate embedding: {embed_result.get('error')}"
            )
        
        query_vector = embed_result["embedding"]
        
        # Step 3: Search Pinecone with namespace routing
        print(f"🔍 Searching Pinecone (year={year}, quarter={quarter})...")
        search_result = await pinecone_mcp_client.call_tool(
            "search_by_quarter",
            query=request.message,
            year=year,
            quarter=quarter,
            top_k=5,
            query_vector=query_vector
        )
        
        if not search_result.get("success"):
            raise HTTPException(
                status_code=500,
                detail=f"Failed to search Pinecone: {search_result.get('error')}"
            )
        
        namespace_used = search_result.get("namespace", "Unknown")
        matches = search_result.get("matches", [])
        
        print(f"✅ Found {len(matches)} matches in namespace: {namespace_used}")
        
        # Check if namespace indicates insufficient data
        if namespace_used == "Insufficient_Data.pdf" or not matches:
            return ChatResponse(
                response=f"The report for {quarter} {year} does not contain information regarding your query. Please verify the fiscal year and quarter, or try a different time period.",
                namespace_used=namespace_used,
                sources=[]
            )
        
        # Step 4: Construct context from matches
        context_parts = []
        sources = []
        
        for i, match in enumerate(matches):
            metadata = match.get("metadata", {})
            text = metadata.get("text", "")
            score = match.get("score", 0)
            
            context_parts.append(f"[Source {i+1}] {text}")
            sources.append({
                "text": text[:200] + "..." if len(text) > 200 else text,
                "score": score
            })
        
        context = "\n\n".join(context_parts)
        
        # Step 5: Call Groq LLM
        print(f"🤖 Calling Groq LLM ({GROQ_MODEL})...")
        
        completion = await groq_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Context from {namespace_used}:\n\n{context}\n\nQuestion: {request.message}"
                }
            ],
            temperature=0.1,  # Low temperature for factual responses
            max_tokens=1000
        )
        
        response_text = completion.choices[0].message.content
        
        print(f"✅ Response generated")
        
        return ChatResponse(
            response=response_text,
            namespace_used=namespace_used,
            sources=sources
        )
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Chat error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "service": "Apple Financial Analyst RAG API",
        "version": "1.0.0",
        "endpoints": {
            "chat": "/chat",
            "health": "/health",
            "docs": "/docs"
        }
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
