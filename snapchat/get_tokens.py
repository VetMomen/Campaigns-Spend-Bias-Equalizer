import urllib.request
import urllib.parse
import json

# Credentials
CLIENT_ID = "c41d3fd6-38e7-420c-b739-f8b685cad5bf"
CLIENT_SECRET = "9dcff57b49d225bc586c"
REDIRECT_URI = "https://srv1078584.hstgr.cloud/callback"
CODE = "uMEN7-WX-eL8KyrRd9oUfWpCTDMaOL0vMWu62XBH_xU"

def exchange_code():
    print("Exchanging code for tokens...")
    url = "https://accounts.snapchat.com/login/oauth2/access_token"
    data = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "code": CODE,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI
    }).encode("utf-8")
    
    req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req) as res:
            tokens = json.loads(res.read().decode("utf-8"))
            refresh_token = tokens.get("refresh_token")
            access_token = tokens.get("access_token")
            print(f"\nSUCCESS! Refresh Token obtained.")
            
            # Now list ad accounts
            print("Fetching associated Ad Accounts...\n")
            # Try /v1/me first
            headers = {"Authorization": f"Bearer {access_token}"}
            
            try:
                # Try to get organizations first
                org_url = "https://adsapi.snapchat.com/v1/me/organizations"
                org_req = urllib.request.Request(org_url, headers=headers)
                with urllib.request.urlopen(org_req) as org_res:
                    orgs = json.loads(org_res.read().decode("utf-8"))
                    for org_wrapper in orgs.get("organizations", []):
                        org = org_wrapper.get("organization", {})
                        org_id = org.get("id")
                        print(f"Checking Organization: {org.get('name')} ({org_id})")
                        
                        # Get accounts for this org
                        acc_url = f"https://adsapi.snapchat.com/v1/organizations/{org_id}/adaccounts"
                        acc_req = urllib.request.Request(acc_url, headers=headers)
                        with urllib.request.urlopen(acc_req) as acc_res:
                            accs = json.loads(acc_res.read().decode("utf-8"))
                            for acc_wrapper in accs.get("adaccounts", []):
                                a = acc_wrapper.get("adaccount", {})
                                print(f"  - Name: {a.get('name')} | ID: {a.get('id')} | Status: {a.get('status')}")
            except Exception as e:
                print(f"Error fetching via organizations: {e}")

            return refresh_token
    except Exception as e:
        print(f"\nERROR: {e}")
        return None

if __name__ == "__main__":
    rt = exchange_code()
    if rt:
        print(f"\nYour Permanent Refresh Token: {rt}")
