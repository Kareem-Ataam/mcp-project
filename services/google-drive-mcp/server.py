"""
Google Drive MCP Server

Exposes Google Drive operations as MCP tools:
- list_files: List files in the monitored Apple folder
- download_file: Download file by ID
- folder_status: Resource showing folder monitoring status

Includes background polling mechanism to detect new files.
"""

import asyncio
import base64
import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastmcp import FastMCP
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
import io

# Initialize FastMCP server
mcp = FastMCP("google-drive-mcp")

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
FOLDER_ID = os.getenv("GOOGLE_FOLDER_ID", "16-UV9LMaCRu_6TpF0sXZQ6Rx6KZR-RjU")
CREDENTIALS_JSON = os.getenv("GOOGLE_CREDENTIALS_JSON")  # Inline JSON (legacy)
CREDENTIALS_PATH = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")  # Path to JSON file (recommended)
POLL_INTERVAL = 60  # seconds

# Global state
seen_file_ids = set()
last_poll_time = None
drive_service = None


def initialize_drive_service():
    """Initialize Google Drive API service."""
    global drive_service
    
    try:
        # Option 1: Use file path (recommended)
        if CREDENTIALS_PATH:
            if not os.path.exists(CREDENTIALS_PATH):
                print(f"⚠️  Credentials file not found: {CREDENTIALS_PATH}")
                return
            
            # Check if it's a directory (common Docker volume mount mistake)
            if os.path.isdir(CREDENTIALS_PATH):
                print(f"❌ Error: {CREDENTIALS_PATH} is a directory, expected a JSON file. This usually happens if the file didn't exist when Docker mounted it.")
                return

            credentials = service_account.Credentials.from_service_account_file(
                CREDENTIALS_PATH,
                scopes=['https://www.googleapis.com/auth/drive.readonly']
            )
            print(f"✅ Google Drive service initialized from file: {CREDENTIALS_PATH}")
        
        # Option 2: Use inline JSON (legacy support)
        elif CREDENTIALS_JSON:
            credentials_dict = json.loads(CREDENTIALS_JSON)
            credentials = service_account.Credentials.from_service_account_info(
                credentials_dict,
                scopes=['https://www.googleapis.com/auth/drive.readonly']
            )
            print(f"✅ Google Drive service initialized from inline JSON")
        
        else:
            print("⚠️  Google credentials not configured. Please set GOOGLE_APPLICATION_CREDENTIALS or GOOGLE_CREDENTIALS_JSON.")
            return
        
        drive_service = build('drive', 'v3', credentials=credentials)
    
    except Exception as e:
        print(f"❌ Failed to initialize Google Drive service: {e}")


@register_tool("list_files")
async def list_files(folder_id: Optional[str] = None, include_metadata: bool = True) -> Dict[str, Any]:
    """
    List all files in the specified Google Drive folder.
    
    Args:
        folder_id: Google Drive folder ID (defaults to configured Apple folder)
        include_metadata: Whether to include file metadata
    
    Returns:
        Dictionary containing list of files with metadata
    """
    if not drive_service:
        return {
            "success": False,
            "error": "Google Drive service not initialized. Check credentials.",
            "files": []
        }
    
    target_folder = folder_id or FOLDER_ID
    
    try:
        # Query files in the folder
        query = f"'{target_folder}' in parents and trashed=false"
        fields = "files(id, name, mimeType, createdTime, modifiedTime, size)"
        
        results = drive_service.files().list(
            q=query,
            fields=fields,
            pageSize=100
        ).execute()
        
        files = results.get('files', [])
        
        return {
            "success": True,
            "folder_id": target_folder,
            "file_count": len(files),
            "files": files if include_metadata else [{"id": f["id"], "name": f["name"]} for f in files]
        }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "files": []
        }


@register_tool("download_file")
async def download_file(file_id: str) -> Dict[str, Any]:
    """
    Download a file from Google Drive by ID.
    
    Args:
        file_id: Google Drive file ID
    
    Returns:
        Dictionary containing file metadata and base64-encoded content
    """
    if not drive_service:
        initialize_drive_service()
    
    try:
        # Get file metadata
        file_metadata = drive_service.files().get(
            fileId=file_id,
            fields="id, name, mimeType, size"
        ).execute()
        
        # Download file content
        request = drive_service.files().get_media(fileId=file_id)
        file_buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(file_buffer, request)
        
        done = False
        while not done:
            status, done = downloader.next_chunk()
        
        # Encode content as base64
        file_buffer.seek(0)
        content_bytes = file_buffer.read()
        content_base64 = base64.b64encode(content_bytes).decode('utf-8')
        
        return {
            "success": True,
            "file_id": file_id,
            "filename": file_metadata["name"],
            "mime_type": file_metadata.get("mimeType", "application/octet-stream"),
            "size": len(content_bytes),
            "content": content_base64
        }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "file_id": file_id
        }


@mcp.resource("gdrive://folder/{folder_id}/status")
async def folder_status(folder_id: str) -> str:
    """
    Get real-time folder monitoring status.
    
    Args:
        folder_id: Google Drive folder ID
    
    Returns:
        JSON string with folder status
    """
    status = {
        "folder_id": folder_id or FOLDER_ID,
        "last_poll_time": last_poll_time.isoformat() if last_poll_time else None,
        "seen_files_count": len(seen_file_ids),
        "polling_interval": POLL_INTERVAL
    }
    return json.dumps(status, indent=2)


async def poll_folder():
    """Background task to poll Google Drive folder for new files."""
    global last_poll_time, seen_file_ids
    
    print(f"🔄 Starting folder polling (interval: {POLL_INTERVAL}s)")
    
    while True:
        try:
            # List current files
            result = await list_files(include_metadata=True)
            
            if result["success"]:
                current_files = result["files"]
                current_file_ids = {f["id"] for f in current_files}
                
                # Detect new files
                new_file_ids = current_file_ids - seen_file_ids
                
                if new_file_ids:
                    new_files = [f for f in current_files if f["id"] in new_file_ids]
                    print(f"📁 Detected {len(new_files)} new file(s):")
                    for file in new_files:
                        print(f"   - {file['name']} (ID: {file['id']})")
                
                # Update seen files
                seen_file_ids = current_file_ids
                last_poll_time = datetime.now()
            
            else:
                print(f"⚠️  Polling error: {result.get('error')}")
        
        except Exception as e:
            print(f"❌ Polling exception: {e}")
        
        await asyncio.sleep(POLL_INTERVAL)


@register_tool("health_check")
async def health_check() -> Dict[str, Any]:
    """Health check endpoint for container orchestration."""
    return {
        "status": "healthy",
        "service": "google-drive-mcp",
        "drive_service_initialized": drive_service is not None,
        "last_poll": last_poll_time.isoformat() if last_poll_time else None
    }


async def startup():
    """Server startup tasks."""
    print("🚀 Starting Google Drive MCP Server")
    initialize_drive_service()
    
    # Start background polling
    asyncio.create_task(poll_folder())


if __name__ == "__main__":
    # Run startup tasks
    asyncio.run(startup())
    
    # Start MCP server
    mcp.run(transport="sse", port=8001, host="0.0.0.0")
