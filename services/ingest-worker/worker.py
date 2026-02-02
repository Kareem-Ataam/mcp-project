"""
Ingest Worker Service

Orchestrates document ingestion pipeline using MCP clients:
1. Poll Google Drive for new files
2. Download files
3. Extract and split text
4. Generate embeddings via Ollama MCP
5. Insert vectors into Pinecone MCP

Uses AsyncExitStack for resilient MCP connection management.
"""

import asyncio
import base64
import json
import os
import sqlite3
from contextlib import AsyncExitStack
from datetime import datetime
from typing import Any, Dict, List, Optional

import aiosqlite
import httpx
from langchain_text_splitters import RecursiveCharacterTextSplitter
from PyPDF2 import PdfReader
import io

# Configuration
GDRIVE_MCP_URL = os.getenv("GDRIVE_MCP_URL", "http://google-drive-mcp:8001")
PINECONE_MCP_URL = os.getenv("PINECONE_MCP_URL", "http://pinecone-mcp:8002")
OLLAMA_MCP_URL = os.getenv("OLLAMA_MCP_URL", "http://ollama-embeddings-mcp:8003")
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "60"))
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "200"))

# Database for tracking processed files
DB_PATH = "/app/data/processed_files.db"


class MCPClient:
    """Simple MCP client using the custom /call endpoint for microservices."""
    
    def __init__(self, base_url: str, service_name: str):
        self.base_url = base_url.rstrip('/')
        self.service_name = service_name
        self.client = httpx.AsyncClient(timeout=120.0)
    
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
    
    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()


async def init_database():
    """Initialize SQLite database for tracking processed files."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS processed_files (
                file_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                processed_at TIMESTAMP NOT NULL,
                chunk_count INTEGER,
                namespace TEXT
            )
        """)
        await db.commit()
    
    print(f"✅ Database initialized at {DB_PATH}")


async def is_file_processed(file_id: str) -> bool:
    """Check if a file has already been processed."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT file_id FROM processed_files WHERE file_id = ?",
            (file_id,)
        )
        result = await cursor.fetchone()
        return result is not None


async def mark_file_processed(file_id: str, filename: str, chunk_count: int, namespace: str):
    """Mark a file as processed in the database."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO processed_files 
            (file_id, filename, processed_at, chunk_count, namespace)
            VALUES (?, ?, ?, ?, ?)
            """,
            (file_id, filename, datetime.now().isoformat(), chunk_count, namespace)
        )
        await db.commit()


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract text from PDF bytes."""
    try:
        pdf_file = io.BytesIO(pdf_bytes)
        reader = PdfReader(pdf_file)
        
        text = ""
        for page in reader.pages:
            text += page.extract_text() + "\n"
        
        return text.strip()
    
    except Exception as e:
        print(f"❌ PDF extraction error: {e}")
        return ""


async def process_file(
    file_info: Dict[str, Any],
    gdrive_client: MCPClient,
    pinecone_client: MCPClient,
    ollama_client: MCPClient
):
    """
    Process a single file through the ingestion pipeline.
    
    Pipeline:
    1. Download file from Google Drive
    2. Extract text from PDF
    3. Split text into chunks
    4. Generate embeddings
    5. Insert vectors into Pinecone
    """
    file_id = file_info["id"]
    filename = file_info["name"]
    
    print(f"\n📄 Processing: {filename}")
    
    # Check if already processed
    if await is_file_processed(file_id):
        print(f"⏭️  Skipping (already processed): {filename}")
        return
    
    # Step 1: Download file
    print(f"  ⬇️  Downloading...")
    download_result = await gdrive_client.call_tool("download_file", file_id=file_id)
    
    if not download_result.get("success"):
        print(f"  ❌ Download failed: {download_result.get('error')}")
        return
    
    # Decode base64 content
    content_base64 = download_result["content"]
    pdf_bytes = base64.b64decode(content_base64)
    print(f"  ✅ Downloaded ({len(pdf_bytes) / 1024:.1f} KB)")
    
    # Step 2: Extract text
    print(f"  📝 Extracting text...")
    text = extract_text_from_pdf(pdf_bytes)
    
    if not text:
        print(f"  ❌ No text extracted from PDF")
        return
    
    print(f"  ✅ Extracted {len(text)} characters")
    
    # Step 3: Split text into chunks
    print(f"  ✂️  Splitting text...")
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        length_function=len
    )
    chunks = text_splitter.split_text(text)
    print(f"  ✅ Split into {len(chunks)} chunks")
    
    # Step 4: Generate embeddings (batch processing)
    print(f"  🧮 Generating embeddings...")
    batch_size = 50
    all_embeddings = []
    
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i:i + batch_size]
        
        embed_result = await ollama_client.call_tool(
            "generate_embeddings",
            texts=batch
        )
        
        if embed_result.get("success"):
            all_embeddings.extend(embed_result["embeddings"])
            print(f"    Batch {i//batch_size + 1}/{(len(chunks)-1)//batch_size + 1} complete")
        else:
            print(f"  ❌ Embedding generation failed: {embed_result.get('error')}")
            return
    
    print(f"  ✅ Generated {len(all_embeddings)} embeddings")
    
    # Step 5: Prepare vectors for Pinecone
    namespace = filename  # Use filename as namespace
    vectors = []
    
    for idx, (chunk, embedding) in enumerate(zip(chunks, all_embeddings)):
        vectors.append({
            "id": f"{file_id}_chunk_{idx}",
            "values": embedding,
            "metadata": {
                "text": chunk,
                "FILE_NAME": filename,
                "chunk_index": idx,
                "file_id": file_id
            }
        })
    
    # Step 6: Insert vectors into Pinecone
    print(f"  💾 Inserting vectors into Pinecone...")
    insert_result = await pinecone_client.call_tool(
        "insert_vectors",
        namespace=namespace,
        vectors=vectors
    )
    
    if insert_result.get("success"):
        print(f"  ✅ Inserted {insert_result['upserted_count']} vectors to namespace: {namespace}")
        
        # Mark as processed
        await mark_file_processed(file_id, filename, len(chunks), namespace)
        print(f"✅ Processing complete: {filename}\n")
    else:
        print(f"  ❌ Vector insertion failed: {insert_result.get('error')}")


async def poll_and_process(
    gdrive_client: MCPClient,
    pinecone_client: MCPClient,
    ollama_client: MCPClient
):
    """Main polling loop to detect and process new files."""
    print(f"🔄 Starting polling loop (interval: {POLL_INTERVAL}s)")
    
    while True:
        try:
            # List files from Google Drive
            list_result = await gdrive_client.call_tool("list_files", include_metadata=True)
            
            if list_result.get("success"):
                files = list_result.get("files", [])
                print(f"\n📊 Found {len(files)} file(s) in Google Drive")
                
                # Process each file
                for file_info in files:
                    await process_file(file_info, gdrive_client, pinecone_client, ollama_client)
            
            else:
                print(f"⚠️  Failed to list files: {list_result.get('error')}")
        
        except Exception as e:
            print(f"❌ Polling error: {e}")
        
        # Wait before next poll
        print(f"⏳ Waiting {POLL_INTERVAL}s until next poll...")
        await asyncio.sleep(POLL_INTERVAL)


async def health_check_services(
    gdrive_client: MCPClient,
    pinecone_client: MCPClient,
    ollama_client: MCPClient
) -> bool:
    """Pre-flight health checks for all MCP services."""
    print("🏥 Running pre-flight health checks...")
    
    services = [
        ("Google Drive MCP", gdrive_client),
        ("Pinecone MCP", pinecone_client),
        ("Ollama Embeddings MCP", ollama_client)
    ]
    
    all_healthy = True
    
    for service_name, client in services:
        try:
            result = await client.call_tool("health_check")
            
            if result.get("status") == "healthy":
                print(f"  ✅ {service_name}: Healthy")
            else:
                print(f"  ❌ {service_name}: Unhealthy - {result}")
                all_healthy = False
        
        except Exception as e:
            print(f"  ❌ {service_name}: Failed - {e}")
            all_healthy = False
    
    return all_healthy


async def main():
    """Main entry point for the ingest worker."""
    print("🚀 Starting Ingest Worker Service")
    
    # Initialize database
    await init_database()
    
    # Use AsyncExitStack for resilient MCP connection management
    async with AsyncExitStack() as stack:
        # Create MCP clients
        gdrive_client = MCPClient(GDRIVE_MCP_URL, "Google Drive")
        pinecone_client = MCPClient(PINECONE_MCP_URL, "Pinecone")
        ollama_client = MCPClient(OLLAMA_MCP_URL, "Ollama")
        
        # Register cleanup handlers
        stack.callback(lambda: asyncio.create_task(gdrive_client.close()))
        stack.callback(lambda: asyncio.create_task(pinecone_client.close()))
        stack.callback(lambda: asyncio.create_task(ollama_client.close()))
        
        # Wait for services to be ready (with retries)
        max_retries = 5
        retry_delay = 10
        
        for attempt in range(max_retries):
            print(f"\n🔍 Health check attempt {attempt + 1}/{max_retries}")
            
            if await health_check_services(gdrive_client, pinecone_client, ollama_client):
                print("✅ All services healthy, starting processing\n")
                break
            else:
                if attempt < max_retries - 1:
                    print(f"⏳ Retrying in {retry_delay}s...")
                    await asyncio.sleep(retry_delay)
                else:
                    print("❌ Services not healthy after max retries, exiting")
                    return
        
        # Start polling and processing
        await poll_and_process(gdrive_client, pinecone_client, ollama_client)


if __name__ == "__main__":
    asyncio.run(main())
