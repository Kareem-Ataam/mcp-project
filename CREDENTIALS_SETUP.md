# Google Cloud Credentials Setup Guide

This guide walks you through setting up Google Cloud Service Account credentials for the Google Drive MCP server.

## Step 1: Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. Note your project ID

## Step 2: Enable Google Drive API

1. In the Google Cloud Console, go to **APIs & Services** > **Library**
2. Search for "Google Drive API"
3. Click **Enable**

## Step 3: Create a Service Account

1. Go to **APIs & Services** > **Credentials**
2. Click **Create Credentials** > **Service Account**
3. Fill in the details:
   - **Service account name:** `apple-rag-drive-reader`
   - **Service account ID:** (auto-generated)
   - **Description:** "Service account for Apple Financial RAG system to read Google Drive files"
4. Click **Create and Continue**
5. **Grant this service account access to project** (optional, skip for now)
6. Click **Done**

## Step 4: Create and Download JSON Key

1. In the **Service Accounts** list, click on the service account you just created
2. Go to the **Keys** tab
3. Click **Add Key** > **Create new key**
4. Select **JSON** format
5. Click **Create**
6. The JSON key file will be downloaded to your computer
7. **Save this file securely** - it contains sensitive credentials

## Step 5: Share Google Drive Folder with Service Account

1. Open the downloaded JSON file and find the `client_email` field
   - It looks like: `apple-rag-drive-reader@your-project.iam.gserviceaccount.com`
2. Go to your Google Drive folder containing Apple financial reports
3. Right-click the folder > **Share**
4. Paste the service account email
5. Set permission to **Viewer** (read-only)
6. Uncheck "Notify people"
7. Click **Share**

## Step 6: Configure the Application

### Option A: Using File Path (Recommended)

1. **Move the JSON file to your project:**
   ```bash
   mkdir -p /home/kareemetaam/code/week_3_code/mcp_project/credentials
   mv ~/Downloads/your-project-*.json /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
   ```

2. **Set permissions:**
   ```bash
   chmod 600 /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
   ```

3. **Update `.env` file:**
   ```bash
   GOOGLE_APPLICATION_CREDENTIALS=/home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
   GOOGLE_FOLDER_ID=16-UV9LMaCRu_6TpF0sXZQ6Rx6KZR-RjU
   ```

4. **Add to `.gitignore`:**
   ```bash
   echo "credentials/" >> .gitignore
   ```

### Option B: Using Inline JSON (Not Recommended)

If you prefer to use inline JSON (not recommended for security reasons):

1. **Read the JSON file:**
   ```bash
   cat /path/to/your-service-account.json
   ```

2. **Copy the entire JSON content** (it's a single line)

3. **Update `.env` file:**
   ```bash
   GOOGLE_CREDENTIALS_JSON={"type":"service_account","project_id":"...","private_key":"..."}
   GOOGLE_FOLDER_ID=16-UV9LMaCRu_6TpF0sXZQ6Rx6KZR-RjU
   ```

## Step 7: Verify Setup

1. **Test the configuration:**
   ```bash
   cd /home/kareemetaam/code/week_3_code/mcp_project
   docker-compose up google-drive-mcp
   ```

2. **Check the logs for:**
   ```
   ✅ Google Drive service initialized from file: /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
   ```

3. **Test file listing:**
   ```bash
   curl -X POST http://localhost:8001/mcp \
     -H "Content-Type: application/json" \
     -d '{
       "jsonrpc": "2.0",
       "method": "tools/call",
       "params": {
         "name": "list_files",
         "arguments": {"include_metadata": true}
       },
       "id": 1
     }' | jq
   ```

## Troubleshooting

### Error: "Credentials file not found"

**Solution:** Verify the path in `.env` matches the actual file location:
```bash
ls -la /home/kareemetaam/code/week_3_code/mcp_project/credentials/google-service-account.json
```

### Error: "Permission denied"

**Solution:** Ensure the service account email has been granted access to the Google Drive folder.

### Error: "Invalid credentials"

**Solution:** 
1. Verify the JSON file is valid JSON (use `jq . < file.json`)
2. Ensure you downloaded the correct key type (JSON, not P12)
3. Try creating a new key if the old one is corrupted

### Error: "API not enabled"

**Solution:** Enable the Google Drive API in Google Cloud Console:
```
https://console.cloud.google.com/apis/library/drive.googleapis.com
```

## Security Best Practices

1. **Never commit credentials to Git:**
   ```bash
   # Add to .gitignore
   credentials/
   *.json
   .env
   ```

2. **Use restrictive file permissions:**
   ```bash
   chmod 600 credentials/google-service-account.json
   ```

3. **Rotate keys periodically:**
   - Create a new key every 90 days
   - Delete old keys after rotation

4. **Use least privilege:**
   - Grant only "Viewer" access to the Drive folder
   - Don't grant project-level permissions unless necessary

5. **Monitor usage:**
   - Check Google Cloud Console > IAM & Admin > Service Accounts
   - Review activity logs for suspicious access

## Alternative: Using Application Default Credentials (ADC)

For local development, you can also use Application Default Credentials:

```bash
# Authenticate with your Google account
gcloud auth application-default login

# Set the environment variable
export GOOGLE_APPLICATION_CREDENTIALS="$HOME/.config/gcloud/application_default_credentials.json"
```

**Note:** This method uses your personal Google account, not a service account. It's suitable for development but not recommended for production.
