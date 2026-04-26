# Campaigns Spend Bias Equalizer

An automated system to prevent "Spend Bias" in Meta and TikTok ad campaigns by ensuring "Equal Spend Opportunity" for all ads before algorithmic optimization begins.

## Features
- **Multi-Brand Support**: Manage multiple accounts (Admco, Advanced Doors) from a single codebase.
- **Multi-Platform Support**: Specialized adapters for **Meta Ads API** and **TikTok Ads API**.
- **Spending Floors**: Pauses "Budget Hogs" (ads consuming too much budget) to allow trailing ads to catch up.
- **System Reset**: Automatically resumes all system-paused ads once the "Fair Test Threshold" is reached.
- **Real-time Notifications**: Integrated Email and Telegram alerts for every action taken.
- **Health Dashboard**: Compatible with centralized monitoring dashboards.

## Project Structure
```text
Spend-Bias-Equalizer/
├── meta/
│   └── equalizer.py       # Core logic for Meta Ads
├── tiktok/
│   └── equalizer.py       # Core logic for TikTok Ads
├── instances/             # Configuration for each brand/account
│   ├── admco-meta/
│   ├── admco-tiktok/
│   ├── advanced-doors-meta/
│   └── advanced-doors-tiktok/
└── README.md
```

## Setup
1. Create a `.env` file in each instance directory with the following:
   - `ACCESS_TOKEN` (Meta/TikTok)
   - `ADVERTISER_ID`
   - `SMTP_USER` / `SMTP_PASSWORD` (for notifications)
2. Adjust `config.json` for target CPA and thresholds.
3. Schedule the tasks using Cron.

## License
MIT
