"""
Ollama Embeddings MCP Server

Wrapper around Ollama to expose embedding generation as an MCP tool.
Uses nomic-embed-text:latest model (768 dimensions).
"""

import os
from typing import Any, Dict, List

from fastmcp import FastMCP
import httpx

# Initialize FastMCP server
mcp = FastMCP("ollama-embeddings-mcp")

# Manual tool registry for internal calls
tool_registry = {}

def register_tool(name):
    def decorator(fn):
        tool_registry[name] = fn
        # Register with MCP using the same name
        mcp.tool(name=name)(fn)
        return fn
    return decorator

# Add internal HTTP endpoint for easier microservice communication
@mcp.custom_route("/call/{tool_name}", methods=["POST"])
async def internal_call(request):
    try:
        from starlette.responses import JSONResponse
        tool_name = request.path_params["tool_name"]
        arguments = await request.json()
        
        # Call directly from our registry
        fn = tool_registry.get(tool_name)
        if not fn:
            return JSONResponse({"success": False, "error": f"Tool {tool_name} not found"}, status_code=404)
            
        result = await fn(**arguments)
        return JSONResponse({"success": True, "result": result})
    except Exception as e:
        from starlette.responses import JSONResponse
        print(f"❌ Internal call error ({tool_name}): {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "nomic-embed-text:latest")

# Global state
ollama_client = None


def initialize_ollama_client():
    """Initialize Ollama HTTP client."""
    global ollama_client
    
    ollama_client = httpx.AsyncClient(
        base_url=OLLAMA_BASE_URL,
        timeout=60.0
    )
    print(f"✅ Ollama client initialized (base_url: {OLLAMA_BASE_URL})")


async def ensure_model_loaded():
    """Ensure the embedding model is loaded in Ollama."""
    try:
        # Check if model exists
        response = await ollama_client.get("/api/tags")
        models = response.json().get("models", [])
        model_names = [m["name"] for m in models]
        
        if OLLAMA_MODEL not in model_names:
            print(f"📥 Pulling model {OLLAMA_MODEL}...")
            
            # Pull the model
            pull_response = await ollama_client.post(
                "/api/pull",
                json={"name": OLLAMA_MODEL},
                timeout=300.0  # 5 minutes for model download
            )
            
            if pull_response.status_code == 200:
                print(f"✅ Model {OLLAMA_MODEL} pulled successfully")
            else:
                print(f"⚠️  Failed to pull model: {pull_response.text}")
        else:
            print(f"✅ Model {OLLAMA_MODEL} already available")
    
    except Exception as e:
        print(f"⚠️  Error checking/loading model: {e}")


@register_tool("generate_embeddings")
async def generate_embeddings(
    texts: List[str],
    model: str = None
) -> Dict[str, Any]:
    """
    Generate embeddings for a list of texts using Ollama.
    
    Args:
        texts: List of text strings to embed
        model: Optional model name (defaults to configured model)
    
    Returns:
        Dictionary containing embeddings and metadata
    """
    if not ollama_client:
        initialize_ollama_client()
    
    target_model = model or OLLAMA_MODEL
    
    try:
        embeddings = []
        
        # Process each text
        for i, text in enumerate(texts):
            response = await ollama_client.post(
                "/api/embeddings",
                json={
                    "model": target_model,
                    "prompt": text
                }
            )
            
            if response.status_code == 200:
                result = response.json()
                embeddings.append(result["embedding"])
            else:
                print(f"⚠️  Failed to generate embedding for text {i}: {response.text}")
                # Return zero vector as fallback
                embeddings.append([0.0] * 768)
        
        return {
            "success": True,
            "embeddings": embeddings,
            "model": target_model,
            "dimensions": len(embeddings[0]) if embeddings else 0,
            "count": len(embeddings)
        }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "embeddings": []
        }


@register_tool("generate_embedding")
async def generate_embedding(text: str, model: str = None) -> Dict[str, Any]:
    """
    Generate embedding for a single text (convenience method).
    
    Args:
        text: Text string to embed
        model: Optional model name
    
    Returns:
        Dictionary containing embedding vector
    """
    result = await generate_embeddings([text], model)
    
    if result["success"] and result["embeddings"]:
        return {
            "success": True,
            "embedding": result["embeddings"][0],
            "model": result["model"],
            "dimensions": result["dimensions"]
        }
    else:
        return {
            "success": False,
            "error": result.get("error", "Unknown error"),
            "embedding": []
        }


@register_tool("health_check")
async def health_check() -> Dict[str, Any]:
    """Health check endpoint for container orchestration."""
    if not ollama_client:
        initialize_ollama_client()
    
    try:
        # Check if Ollama is responsive
        response = await ollama_client.get("/api/tags", timeout=5.0)
        ollama_healthy = response.status_code == 200
        
        return {
            "status": "healthy" if ollama_healthy else "unhealthy",
            "service": "ollama-embeddings-mcp",
            "ollama_base_url": OLLAMA_BASE_URL,
            "model": OLLAMA_MODEL,
            "ollama_responsive": ollama_healthy
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "service": "ollama-embeddings-mcp",
            "error": str(e)
        }


async def startup():
    """Server startup tasks."""
    print("🚀 Starting Ollama Embeddings MCP Server")
    try:
        initialize_ollama_client()
        
        # Ensure model is loaded
        await ensure_model_loaded()
    except Exception as e:
        print(f"❌ Startup error: {e}")


if __name__ == "__main__":
    import asyncio
    
    # Run startup tasks
    asyncio.run(startup())
    
    # Start MCP server
    mcp.run(transport="sse", port=8003, host="0.0.0.0")
