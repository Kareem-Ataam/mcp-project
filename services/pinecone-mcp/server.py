"""
Pinecone MCP Server

Exposes Pinecone vector operations as MCP tools:
- insert_vectors: Upsert embeddings to specified namespace
- search_by_quarter: Intelligent namespace routing based on quarter/year
- search_vectors: Generic vector search with namespace filter
- list_namespaces: Resource showing all available namespaces

Critical Feature: Namespace Router using regex FY(\d{2})_Q([1-4])
"""

import os
import re
from typing import Any, Dict, List, Optional

from fastmcp import FastMCP
from pinecone import Pinecone, ServerlessSpec
from pydantic import BaseModel, Field

# Initialize FastMCP server
mcp = FastMCP("pinecone-mcp")

# Manual tool registry for internal calls
tool_registry = {}

def register_tool(name):
    def decorator(fn):
        tool_registry[name] = fn
        mcp.tool(name=name)(fn)
        return fn
    return decorator

@mcp.custom_route("/call/{tool_name}", methods=["POST"])
async def internal_call(request):
    try:
        from starlette.responses import JSONResponse
        tool_name = request.path_params["tool_name"]
        arguments = await request.json()
        
        fn = tool_registry.get(tool_name)
        if not fn:
            return JSONResponse({"success": False, "error": f"Tool {tool_name} not found"}, status_code=404)
            
        result = await fn(**arguments)
        return JSONResponse({"success": True, "result": result})
    except Exception as e:
        from starlette.responses import JSONResponse
        print(f"❌ Internal call error ({tool_name}): {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)

# Configuration
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
PINECONE_INDEX = os.getenv("PINECONE_INDEX", "rag-1")
PINECONE_ENVIRONMENT = os.getenv("PINECONE_ENVIRONMENT", "us-east-1")

# Global state
pc = None
index = None


class VectorData(BaseModel):
    """Schema for vector data."""
    id: str
    values: List[float]
    metadata: Optional[Dict[str, Any]] = None


def initialize_pinecone():
    """Initialize Pinecone client and index."""
    global pc, index
    
    if not PINECONE_API_KEY:
        print("⚠️  PINECONE_API_KEY environment variable not set. Pinecone features will be disabled.")
        return
    
    try:
        pc = Pinecone(api_key=PINECONE_API_KEY)
        
        # Check if index exists
        existing_indexes = pc.list_indexes()
        index_names = [idx.name for idx in existing_indexes]
        
        if PINECONE_INDEX not in index_names:
            print(f"⚠️  Index '{PINECONE_INDEX}' not found. Available indexes: {index_names}")
            print(f"📝 Creating index '{PINECONE_INDEX}'...")
            
            # Create index with serverless spec
            pc.create_index(
                name=PINECONE_INDEX,
                dimension=768,  # nomic-embed-text dimension
                metric="cosine",
                spec=ServerlessSpec(
                    cloud="aws",
                    region=PINECONE_ENVIRONMENT
                )
            )
            print(f"✅ Index '{PINECONE_INDEX}' created")
        
        index = pc.Index(PINECONE_INDEX)
        print(f"✅ Pinecone index '{PINECONE_INDEX}' initialized")
    
    except Exception as e:
        print(f"❌ Failed to initialize Pinecone: {e}")


def extract_namespace(query: str, year: Optional[str] = None, quarter: Optional[str] = None) -> str:
    """
    Extract namespace from user query using regex FY(\d{2})_Q([1-4]).
    
    This implements the critical namespace routing logic from the "Edit Fields1" node.
    
    Args:
        query: User query text
        year: Optional explicit year (e.g., "2025")
        quarter: Optional explicit quarter (e.g., "Q1")
    
    Returns:
        Namespace string in format: FY{YY}_Q{N}_Consolidated_Financial_Statements.pdf
    
    Examples:
        - query="Q1 2025" → "FY25_Q1_Consolidated_Financial_Statements.pdf"
        - query="2024 Q3" → "FY24_Q3_Consolidated_Financial_Statements.pdf"
        - year="2025", quarter="Q1" → "FY25_Q1_Consolidated_Financial_Statements.pdf"
    """
    # If explicit year and quarter provided, use them
    if year and quarter:
        fy_year = year[-2:]  # "2025" → "25"
        q_num = quarter.replace("Q", "").strip()  # "Q1" → "1"
        return f"FY{fy_year}_Q{q_num}_Consolidated_Financial_Statements.pdf"
    
    # Otherwise, extract from query using regex
    # Pattern matches: "2025 Q1", "Q1 2025", "FY25 Q1", etc.
    match = re.search(r'20(\d{2}).*Q([1-4])', query, re.IGNORECASE)
    
    if match:
        fy_year = match.group(1)  # "25"
        quarter_num = match.group(2)  # "1"
        return f"FY{fy_year}_Q{quarter_num}_Consolidated_Financial_Statements.pdf"
    else:
        # Fallback for insufficient data
        return "Insufficient_Data.pdf"


@register_tool("insert_vectors")
async def insert_vectors(
    namespace: str,
    vectors: List[Dict[str, Any]],
    index_name: Optional[str] = None
) -> Dict[str, Any]:
    """
    Insert vectors into Pinecone index.
    
    Args:
        namespace: Namespace to insert vectors into (typically filename)
        vectors: List of vector objects with id, values, and metadata
        index_name: Optional index name (defaults to configured index)
    
    Returns:
        Dictionary with upsert results
    """
    if not index:
        return {
            "success": False,
            "error": "Pinecone index not initialized. Check API key.",
            "namespace": namespace
        }
    
    try:
        # Convert dict vectors to tuples format for Pinecone
        vector_tuples = [
            (
                v["id"],
                v["values"],
                v.get("metadata", {})
            )
            for v in vectors
        ]
        
        # Upsert vectors
        upsert_response = index.upsert(
            vectors=vector_tuples,
            namespace=namespace
        )
        
        return {
            "success": True,
            "upserted_count": upsert_response.upserted_count,
            "namespace": namespace
        }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "namespace": namespace
        }


@register_tool("search_by_quarter")
async def search_by_quarter(
    query: str,
    year: Optional[str] = None,
    quarter: Optional[str] = None,
    top_k: int = 5,
    query_vector: Optional[List[float]] = None
) -> Dict[str, Any]:
    """
    Search vectors with intelligent namespace routing based on quarter/year.
    
    This is the CRITICAL FEATURE that implements the namespace router logic
    from the "Edit Fields1" node using regex FY(\d{2})_Q([1-4]).
    
    Args:
        query: User query text (used for namespace extraction if year/quarter not provided)
        year: Optional explicit year (e.g., "2025")
        quarter: Optional explicit quarter (e.g., "Q1")
        top_k: Number of results to return
        query_vector: Pre-computed query embedding vector
    
    Returns:
        Dictionary with search results and namespace used
    """
    if not index:
        return {
            "success": False,
            "error": "Pinecone index not initialized. Check API key.",
            "namespace": "Unknown",
            "matches": []
        }
    
    # Extract namespace using the regex logic
    namespace = extract_namespace(query, year, quarter)
    
    print(f"🔍 Searching in namespace: {namespace}")
    
    try:
        # If no query vector provided, return namespace info only
        if not query_vector:
            return {
                "success": True,
                "namespace": namespace,
                "message": "Namespace extracted. Provide query_vector to perform search.",
                "matches": []
            }
        
        # Perform vector search
        search_results = index.query(
            vector=query_vector,
            top_k=top_k,
            namespace=namespace,
            include_metadata=True
        )
        
        # Format matches
        matches = [
            {
                "id": match.id,
                "score": match.score,
                "metadata": match.metadata
            }
            for match in search_results.matches
        ]
        
        return {
            "success": True,
            "namespace": namespace,
            "matches": matches,
            "query": query
        }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "namespace": namespace,
            "matches": []
        }


@register_tool("search_vectors")
async def search_vectors(
    query_vector: List[float],
    namespace: str,
    top_k: int = 5,
    include_metadata: bool = True,
    filter_dict: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Generic vector search in specified namespace.
    
    Args:
        query_vector: Query embedding vector
        namespace: Namespace to search in
        top_k: Number of results to return
        include_metadata: Whether to include metadata in results
        filter_dict: Optional metadata filter
    
    Returns:
        Dictionary with search results
    """
    if not index:
        return {
            "success": False,
            "error": "Pinecone index not initialized. Check API key.",
            "namespace": namespace,
            "matches": []
        }
    
    try:
        search_results = index.query(
            vector=query_vector,
            top_k=top_k,
            namespace=namespace,
            include_metadata=include_metadata,
            filter=filter_dict
        )
        
        matches = [
            {
                "id": match.id,
                "score": match.score,
                "metadata": match.metadata if include_metadata else {}
            }
            for match in search_results.matches
        ]
        
        return {
            "success": True,
            "namespace": namespace,
            "matches": matches
        }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "namespace": namespace,
            "matches": []
        }


@register_tool("list_namespaces")
async def list_namespaces() -> Dict[str, Any]:
    """
    List all namespaces in the index.
    
    Returns:
        Dictionary with list of namespaces
    """
    if not index:
        return {
            "success": False,
            "error": "Pinecone index not initialized. Check API key.",
            "namespaces": []
        }
    
    try:
        stats = index.describe_index_stats()
        namespaces = list(stats.namespaces.keys()) if stats.namespaces else []
        
        return {
            "success": True,
            "index": PINECONE_INDEX,
            "namespaces": namespaces,
            "total_vector_count": stats.total_vector_count
        }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "namespaces": []
        }


@register_tool("health_check")
async def health_check() -> Dict[str, Any]:
    """Health check endpoint for container orchestration."""
    return {
        "status": "healthy",
        "service": "pinecone-mcp",
        "index": PINECONE_INDEX,
        "index_initialized": index is not None
    }


def startup():
    """Server startup tasks."""
    print("🚀 Starting Pinecone MCP Server")
    initialize_pinecone()


if __name__ == "__main__":
    # Run startup tasks
    startup()
    
    # Start MCP server
    mcp.run(transport="sse", port=8002, host="0.0.0.0")
