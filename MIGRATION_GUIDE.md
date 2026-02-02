# Migration Guide: GOOGLE_CREDENTIALS_JSON → GOOGLE_APPLICATION_CREDENTIALS

## What Changed

The Google Drive MCP server now supports using a **file path** to your service account JSON instead of requiring the entire JSON as an inline environment variable.

### Before (Old Method)
```bash
# .env file
GOOGLE_CREDENTIALS_JSON={"type":"service_account","project_id":"...","private_key":"..."}
```

### After (New Method - Recommended)
```bash
# .env file
GOOGLE_APPLICATION_CREDENTIALS=/home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
```

## Why This Change?

✅ **Cleaner** - No need to escape quotes or deal with multi-line JSON  
✅ **More Secure** - File permissions can be set to 600 (read-only for owner)  
✅ **Standard Practice** - Follows Google Cloud's recommended pattern  
✅ **Easier to Manage** - Separate credentials from configuration  
✅ **Git-Safe** - Credentials directory is in `.gitignore`

## How to Migrate

### Step 1: Extract Your Credentials

If you already have `GOOGLE_CREDENTIALS_JSON` in your `.env`:

```bash
# Create credentials directory
mkdir -p /home/kareemetaam/code/week_3_code/mcp_project/credentials

# Extract JSON from .env to file (manual step)
# Copy the JSON value from GOOGLE_CREDENTIALS_JSON and save it to:
# /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
```

### Step 2: Update .env File

Replace this:
```bash
GOOGLE_CREDENTIALS_JSON={"type":"service_account",...}
```

With this:
```bash
GOOGLE_APPLICATION_CREDENTIALS=/home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
```

### Step 3: Set File Permissions

```bash
chmod 600 /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
```

### Step 4: Verify

```bash
# Rebuild and start the service
docker-compose up --build google-drive-mcp

# Look for this in the logs:
# ✅ Google Drive service initialized from file: /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
```

## Backward Compatibility

The old method (`GOOGLE_CREDENTIALS_JSON`) still works! The code checks for credentials in this order:

1. **First:** `GOOGLE_APPLICATION_CREDENTIALS` (file path) - **Recommended**
2. **Fallback:** `GOOGLE_CREDENTIALS_JSON` (inline JSON) - Legacy support

You can continue using the old method if you prefer, but the file path method is recommended.

## Files Modified

1. **`services/google-drive-mcp/server.py`**
   - Added support for `GOOGLE_APPLICATION_CREDENTIALS`
   - Maintains backward compatibility with `GOOGLE_CREDENTIALS_JSON`

2. **`docker-compose.yaml`**
   - Added volume mount for credentials file
   - Updated environment variables

3. **`.env.example`**
   - Updated to show `GOOGLE_APPLICATION_CREDENTIALS` as primary method
   - Kept `GOOGLE_CREDENTIALS_JSON` as commented example

4. **`.gitignore`**
   - Added `credentials/` directory
   - Added `*.json` pattern

5. **`README.md`**
   - Updated configuration documentation

6. **New Files:**
   - `CREDENTIALS_SETUP.md` - Detailed setup guide
   - `credentials/README.md` - Instructions for credentials directory

## Example .env Configuration

```bash
# Google Drive Configuration (NEW METHOD)
GOOGLE_APPLICATION_CREDENTIALS=/home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
GOOGLE_FOLDER_ID=16-UV9LMaCRu_6TpF0sXZQ6Rx6KZR-RjU

# Pinecone Configuration
PINECONE_API_KEY=your-pinecone-api-key
PINECONE_INDEX=rag-1
PINECONE_ENVIRONMENT=us-east-1

# Groq Configuration
GROQ_API_KEY=your-groq-api-key
GROQ_MODEL=llama-3.3-70b-versatile

# Ollama Configuration
OLLAMA_MODEL=nomic-embed-text:latest
OLLAMA_BASE_URL=http://ollama:11434

# Ingest Worker Configuration
POLL_INTERVAL=60
CHUNK_SIZE=1000
CHUNK_OVERLAP=200

# MCP Service URLs (Internal Docker Network)
GDRIVE_MCP_URL=http://google-drive-mcp:8001
PINECONE_MCP_URL=http://pinecone-mcp:8002
OLLAMA_MCP_URL=http://ollama-embeddings-mcp:8003
```

## Troubleshooting

### Error: "Credentials file not found"

**Cause:** The path in `GOOGLE_APPLICATION_CREDENTIALS` doesn't exist.

**Solution:**
```bash
# Verify the file exists
ls -la /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json

# Check the path in .env matches
cat .env | grep GOOGLE_APPLICATION_CREDENTIALS
```

### Error: "Permission denied"

**Cause:** Docker container can't read the credentials file.

**Solution:**
```bash
# Set proper permissions
chmod 644 /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json

# Or if you want stricter security (owner read-only):
chmod 600 /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
```

### Volume Mount Issues in Docker

If you're having issues with the volume mount, you can use an absolute path:

```yaml
# docker-compose.yaml
volumes:
  - /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json:/app/credentials/google-service-account.json:ro
```

Then update `.env`:
```bash
GOOGLE_APPLICATION_CREDENTIALS=/app/credentials/google-service-account.json
```

## Need Help?

See [CREDENTIALS_SETUP.md](CREDENTIALS_SETUP.md) for a complete step-by-step guide on creating and configuring Google Cloud credentials.
