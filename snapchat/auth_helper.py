import urllib.parse
import os

# Snapchat Credentials from your .env
CLIENT_ID = "c41d3fd6-38e7-420c-b739-f8b685cad5bf"
REDIRECT_URI = "https://srv1078584.hstgr.cloud/callback"
SCOPES = "snapchat-marketing-api" # Standard scope for Ads Management

def generate_auth_url():
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPES,
    }
    base_url = "https://accounts.snapchat.com/login/oauth2/authorize"
    auth_url = f"{base_url}?{urllib.parse.urlencode(params)}"
    
    print("\n" + "="*50)
    print("STEP 1: Open the following URL in your browser:")
    print("="*50)
    print(f"\n{auth_url}\n")
    print("="*50)
    print("STEP 2: After logging in and clicking 'Allow', you will be redirected.")
    print("Copy the 'code' value from the URL in the address bar.")
    print("Example: https://.../callback?code=YOUR_CODE_HERE")
    print("="*50 + "\n")

if __name__ == "__main__":
    generate_auth_url()
