import os
import json
import logging
import urllib.request
import urllib.parse
import argparse
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta

# --- Configuration & Paths ---
parser = argparse.ArgumentParser(description='Spend Bias Equalizer for TikTok')
parser.add_argument('--instance', type=str, help='Path to instance directory')
args, unknown = parser.parse_known_args()

INSTANCE_DIR = args.instance if args.instance else os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(INSTANCE_DIR, ".env")
CONFIG_PATH = os.path.join(INSTANCE_DIR, "config.json")
STATE_PATH = os.path.join(INSTANCE_DIR, "state.json")
LOG_FILE = os.path.join(INSTANCE_DIR, "equalizer.log")

# --- Logging Setup ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# --- Load Environment & Config ---
def load_env(path):
    env_vars = {}
    if os.path.exists(path):
        with open(path, 'r') as f:
            for line in f:
                if line.strip() and not line.startswith('#'):
                    try:
                        key, value = line.strip().split('=', 1)
                        env_vars[key.strip()] = value.strip()
                    except ValueError: continue
    return env_vars

env = load_env(ENV_PATH)
ACCESS_TOKEN = env.get('TIKTOK_ACCESS_TOKEN')
ADVERTISER_ID = env.get('TIKTOK_ADVERTISER_ID')
API_VERSION = env.get('TIKTOK_API_VERSION', 'v1.3')

# Notification Credentials
SMTP_SERVER = env.get('SMTP_SERVER')
SMTP_PORT = int(env.get('SMTP_PORT', 587))
SMTP_USER = env.get('SMTP_USER')
SMTP_PASSWORD = env.get('SMTP_PASSWORD')
RECIPIENT = env.get('REPORT_RECIPIENT')
TELEGRAM_BOT_TOKEN = env.get('TELEGRAM_BOT_TOKEN')
TELEGRAM_CHAT_ID = env.get('TELEGRAM_CHAT_ID')

def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r') as f:
            return json.load(f)
    return {}

config = load_config()
DEFAULTS = config.get("default_settings", {"target_cpa": 20.0, "min_impression_threshold": 1000})
NOTIF_CFG = config.get("notifications", {"email_enabled": False, "telegram_enabled": False, "notify_on_pause": True, "notify_on_reset": True})

# --- Notification Helpers ---
def notify(subject, message):
    logger.info(f"Notification: {subject}")
    if NOTIF_CFG.get("email_enabled") and SMTP_USER:
        try:
            msg = MIMEMultipart(); msg['From'] = SMTP_USER; msg['To'] = RECIPIENT; msg['Subject'] = subject
            msg.attach(MIMEText(message, 'plain'))
            server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT); server.starttls(); server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg); server.quit()
        except Exception as e: logger.error(f"Email failed: {e}")
    
    if NOTIF_CFG.get("telegram_enabled") and TELEGRAM_BOT_TOKEN:
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            data = urllib.parse.urlencode({'chat_id': TELEGRAM_CHAT_ID, 'text': f"*{subject}*\n\n{message}"}).encode('utf-8')
            urllib.request.urlopen(urllib.request.Request(url, data=data))
        except Exception as e: logger.error(f"Telegram failed: {e}")

# --- TikTok API Helpers ---
def make_tiktok_request(endpoint, params=None, method='GET', body=None):
    url = f"https://business-api.tiktok.com/open_api/{API_VERSION}/{endpoint}"
    headers = {'Access-Token': ACCESS_TOKEN, 'Content-Type': 'application/json'}
    if params:
        query = urllib.parse.urlencode({k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items()})
        url = f"{url}?{query}"
    req_data = json.dumps(body).encode('utf-8') if body else None
    req = urllib.request.Request(url, data=req_data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as res:
            return json.loads(res.read().decode('utf-8'))
    except Exception as e:
        logger.error(f"TikTok API Error: {e}")
        return None

def update_ad_status(ad_id, status):
    # status: 'ENABLE' or 'DISABLE'
    body = {'advertiser_id': ADVERTISER_ID, 'ad_id': ad_id, 'operation_status': status}
    return make_tiktok_request("ad/update/", method='POST', body=body)

def run_equalizer():
    logger.info("--- Starting TikTok Spend Bias Equalizer Cycle ---")
    if not os.path.exists(STATE_PATH):
        with open(STATE_PATH, 'w') as f: json.dump({"paused_by_system": {}}, f)
    with open(STATE_PATH, 'r') as f: state = json.load(f)

    # 1. Get Active AdGroups
    res = make_tiktok_request("adgroup/get/", {'advertiser_id': ADVERTISER_ID, 'filtering': {'primary_status': ['ADGROUP_STATUS_ENABLE']}})
    if not res or res.get('code') != 0: return

    now_riyadh = datetime.utcnow() + timedelta(hours=3)
    today_str = now_riyadh.strftime('%Y-%m-%d')

    for adgroup in res.get('data', {}).get('list', []):
        ag_id = adgroup['adgroup_id']
        ag_name = adgroup['adgroup_name']
        
        cfg = config.get("campaign_overrides", {}).get(adgroup['campaign_id'], DEFAULTS)
        min_spend = cfg.get("target_cpa", 20.0) * 0.5
        min_imps = cfg.get("min_impression_threshold", 1000)

        # 2. Get Ads and Performance
        ads_res = make_tiktok_request("ad/get/", {'advertiser_id': ADVERTISER_ID, 'filtering': {'adgroup_id': ag_id}})
        if not ads_res or ads_res.get('code') != 0: continue
        
        ads_data = ads_res.get('data', {}).get('list', [])
        
        # Get Insights
        rep_params = {
            'advertiser_id': ADVERTISER_ID, 'service_type': 'AUCTION', 'report_type': 'BASIC',
            'data_level': 'AUCTION_AD', 'dimensions': ['ad_id'], 'metrics': ['spend', 'impressions'],
            'start_date': today_str, 'end_date': today_str,
            'filtering': {'adgroup_ids': [ag_id]}
        }
        rep_res = make_tiktok_request("report/integrated/get/", rep_params)
        insights = {i['dimensions']['ad_id']: i['metrics'] for i in rep_res.get('data', {}).get('list', [])} if rep_res else {}

        active_ads = []; sys_paused_ads = []; total_spend = 0.0
        for ad in ads_data:
            perf = insights.get(ad['ad_id'], {'spend': 0, 'impressions': 0})
            ad['spend'] = float(perf['spend']); ad['impressions'] = int(perf['impressions'])
            total_spend += ad['spend']
            if ad['primary_status'] == 'AD_STATUS_ENABLE': active_ads.append(ad)
            elif ad['ad_id'] in state["paused_by_system"]: sys_paused_ads.append(ad)

        # Logic: System Reset
        all_reached = all(a['spend'] >= min_spend and a['impressions'] >= min_imps for a in (active_ads + sys_paused_ads))
        if all_reached and sys_paused_ads:
            for ad in sys_paused_ads:
                if update_ad_status(ad['ad_id'], 'ENABLE'): del state["paused_by_system"][ad['ad_id']]
            if NOTIF_CFG.get("notify_on_reset"): notify(f"TikTok Reset: {ag_name}", f"Fairness reached. Resumed {len(sys_paused_ads)} ads.")
            continue

        # Logic: Pause Winners
        if active_ads and any(a['spend'] < min_spend for a in (active_ads + sys_paused_ads)):
            avg = total_spend / len(active_ads + sys_paused_ads)
            for ad in active_ads:
                if (ad['spend'] > avg * 1.5) or (total_spend > 0 and ad['spend']/total_spend > 0.20):
                    if update_ad_status(ad['ad_id'], 'DISABLE'):
                        state["paused_by_system"][ad['ad_id']] = {"at": datetime.now().isoformat()}
                        if NOTIF_CFG.get("notify_on_pause"): notify(f"TikTok Ad Paused: {ad['ad_name']}", f"Spent: {ad['spend']}")
    
    with open(STATE_PATH, 'w') as f: json.dump(state, f, indent=4)
    logger.info("Cycle complete.")

if __name__ == "__main__":
    run_equalizer()
