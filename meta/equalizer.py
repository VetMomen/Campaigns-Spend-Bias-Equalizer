import os
import json
import logging
import urllib.request
import urllib.parse
from datetime import datetime, timedelta

import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import sys
import argparse

# --- Configuration & Paths ---
parser = argparse.ArgumentParser(description='Spend Bias Equalizer for Meta')
parser.add_argument('--instance', type=str, help='Path to instance directory (containing .env and config.json)')
args, unknown = parser.parse_known_args()

# If instance path provided, use it. Otherwise use script directory.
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
ACCESS_TOKEN = env.get('FACEBOOK_ACCESS_TOKEN')
AD_ACCOUNT_ID = env.get('AD_ACCOUNT_ID')
API_VERSION = env.get('FB_API_VERSION', 'v25.0')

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
DEFAULTS = config.get("default_settings", {})
NOTIF_CFG = config.get("notifications", {
    "email_enabled": False,
    "telegram_enabled": False,
    "notify_on_pause": True,
    "notify_on_reset": True
})

# --- Notification Helpers ---
def send_email(subject, body):
    if not NOTIF_CFG.get("email_enabled") or not SMTP_USER: return
    try:
        msg = MIMEMultipart()
        msg['From'] = SMTP_USER
        msg['To'] = RECIPIENT
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.send_message(msg)
        server.quit()
        logger.info(f"Email notification sent to {RECIPIENT}")
    except Exception as e:
        logger.error(f"Failed to send email: {e}")

def send_telegram(message):
    if not NOTIF_CFG.get("telegram_enabled") or not TELEGRAM_BOT_TOKEN: return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        data = urllib.parse.urlencode({'chat_id': TELEGRAM_CHAT_ID, 'text': message}).encode('utf-8')
        req = urllib.request.Request(url, data=data)
        with urllib.request.urlopen(req) as response:
            logger.info("Telegram notification sent.")
    except Exception as e:
        logger.error(f"Failed to send Telegram: {e}")

def notify(subject, message):
    logger.info(f"Notification: {subject}")
    send_email(subject, message)
    send_telegram(f"*{subject}*\n\n{message}")

def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, 'r') as f:
            return json.load(f)
    return {"paused_by_system": {}} # {ad_id: {"paused_at": timestamp, "reason": str}}

def save_state(state):
    with open(STATE_PATH, 'w') as f:
        json.dump(state, f, indent=4)

# --- Meta API Helpers ---
def make_meta_request(endpoint, params=None, method='GET'):
    url = f"https://graph.facebook.com/{API_VERSION}/{endpoint}"
    if params is None: params = {}
    params['access_token'] = ACCESS_TOKEN
    query_string = urllib.parse.urlencode(params)
    
    if method == 'GET':
        url = f"{url}?{query_string}"
        req = urllib.request.Request(url)
    else:
        data = query_string.encode('utf-8')
        req = urllib.request.Request(url, data=data, method=method)
    
    try:
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read().decode('utf-8'))
    except Exception as e:
        logger.error(f"Meta API Error ({endpoint}): {e}")
        return None

def update_ad_status(ad_id, status):
    logger.info(f"Setting Ad {ad_id} status to {status}")
    return make_meta_request(ad_id, {'status': status}, method='POST')

# --- Main Logic ---
def run_equalizer():
    logger.info("--- Starting Spend Bias Equalizer Cycle ---")
    state = load_state()
    
    # 1. Get all active AdSets
    endpoint = f"{AD_ACCOUNT_ID}/adsets"
    params = {
        'filtering': json.dumps([{'field': 'effective_status', 'operator': 'IN', 'value': ['ACTIVE']}]),
        'fields': 'id,name,campaign_id,campaign{name}'
    }
    adsets_res = make_meta_request(endpoint, params)
    if not adsets_res or 'data' not in adsets_res:
        logger.warning("No active adsets found.")
        return

    now_local = datetime.utcnow() + timedelta(hours=3)
    today_str = now_local.strftime('%Y-%m-%d')

    for adset in adsets_res['data']:
        adset_id = adset['id']
        adset_name = adset['name']
        campaign_id = adset['campaign']['id']
        
        # Get settings for this campaign or use defaults
        campaign_cfg = config.get("campaign_overrides", {}).get(campaign_id, DEFAULTS)
        target_cpa = campaign_cfg.get("target_cpa", 20.0)
        min_spend_threshold = target_cpa * 0.5
        min_impressions = campaign_cfg.get("min_impression_threshold", 1000)
        
        logger.info(f"Processing AdSet: {adset_name} ({adset_id}) | Min Spend: {min_spend_threshold}")

        # 2. Get Ads and their performance in this AdSet
        # We need both ACTIVE and those PAUSED BY SYSTEM to potentially resume them
        ads_params = {
            'fields': 'id,name,status,effective_status'
        }
        ads_res = make_meta_request(f"{adset_id}/ads", ads_params)
        if not ads_res or 'data' not in ads_res: continue
        
        ads_data = ads_res['data']
        ad_ids = [a['id'] for a in ads_data]
        
        # Get Insights for today at the ad level for this adset
        insights_params = {
            'level': 'ad',
            'time_range': json.dumps({'since': today_str, 'until': today_str}),
            'fields': 'ad_id,spend,impressions'
        }
        insights_res = make_meta_request(f"{adset_id}/insights", insights_params)
        insights_map = {item['ad_id']: item for item in (insights_res['data'] if insights_res and 'data' in insights_res else [])}

        # Enrich ads with performance data
        active_ads = []
        system_paused_ads = []
        
        total_adset_spend = 0.0
        for ad in ads_data:
            perf = insights_map.get(ad['id'], {'spend': 0, 'impressions': 0})
            ad['spend'] = float(perf['spend'])
            ad['impressions'] = int(perf['impressions'])
            total_adset_spend += ad['spend']
            
            if ad['effective_status'] == 'ACTIVE':
                active_ads.append(ad)
            elif ad['id'] in state["paused_by_system"]:
                system_paused_ads.append(ad)

        if not active_ads and not system_paused_ads:
            continue

        # Check if ALL ads reached thresholds
        all_reached = True
        for ad in (active_ads + system_paused_ads):
            if ad['spend'] < min_spend_threshold or ad['impressions'] < min_impressions:
                all_reached = False
                break

        # Protocol: System Reset (Resume all if everyone had a fair chance)
        if all_reached and system_paused_ads:
            logger.info(f"All ads in {adset_name} reached thresholds. Resuming system-paused ads.")
            for ad in system_paused_ads:
                if update_ad_status(ad['id'], 'ACTIVE'):
                    del state["paused_by_system"][ad['id']]
            
            if NOTIF_CFG.get("notify_on_reset"):
                notify(f"System Reset: {adset_name}", f"All ads in adset reached fairness thresholds. Resumed {len(system_paused_ads)} ads.")
            
            save_state(state)
            continue # Move to next adset

        # Rule: Pause Winners (Budget Hogs)
        # IF (Ad_Spend > Avg_Group_Spend * 1.5) AND (Any_Ad_Spend < Min_Threshold) THEN PAUSE Ad;
        if active_ads and len(active_ads + system_paused_ads) > 1:
            avg_spend = total_adset_spend / len(active_ads + system_paused_ads)
            
            # Check if anyone is still below threshold
            anyone_below = any(a['spend'] < min_spend_threshold for a in (active_ads + system_paused_ads))
            
            if anyone_below:
                for ad in active_ads:
                    # 20% rule from roadmap or 1.5x average from technical logic
                    is_budget_hog = (ad['spend'] > avg_spend * 1.5) or (total_adset_spend > 0 and ad['spend'] / total_adset_spend > 0.20)
                    
                    if is_budget_hog:
                        reason = f"Budget Hog: {ad['spend']} spent while avg is {avg_spend:.2f}"
                        logger.warning(f"Ad {ad['name']} is consuming too much. Pausing for fairness.")
                        if update_ad_status(ad['id'], 'PAUSED'):
                            state["paused_by_system"][ad['id']] = {
                                "paused_at": datetime.now().isoformat(),
                                "reason": reason
                            }
                            if NOTIF_CFG.get("notify_on_pause"):
                                notify(f"Ad Paused: {ad['name']}", f"Adset: {adset_name}\nSpend: {ad['spend']}\nReason: {reason}")
                save_state(state)

    logger.info("Cycle complete.")

if __name__ == "__main__":
    run_equalizer()
