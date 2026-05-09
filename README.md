# HART Fitness WhatsApp Agent

A personal fitness assistant that connects your FITTR HART smart ring data to WhatsApp via OpenClaw.

## Architecture

```
HART Ring → FITTR HART App → Health Connect → Scheduled Export (zip)
    → Google Drive → sync_health_data.py → fitness_data.json
    → openclaw_adapter.py (OpenResponses API) → OpenClaw Gateway → WhatsApp
```

## How It Works

1. **HART → Health Connect**: Your FITTR HART app syncs data to Android Health Connect
2. **Health Connect → Google Drive**: Scheduled export (daily) saves a zip to Google Drive
3. **Google Drive → Server**: `sync_health_data.py` downloads and parses the export into `fitness_data.json`
4. **OpenClaw Skill**: `query_fitness.py` reads the JSON and answers questions about your fitness data
5. **WhatsApp**: OpenClaw routes your WhatsApp messages to the fitness agent

## Setup

### 1. Enable Health Connect Scheduled Export

On your Android device:
1. Settings → search "Health Connect"
2. Manage data → Backup and restore → Scheduled export
3. Turn on, set frequency to **Daily**
4. Save to **Google Drive** (pick a folder like `HealthConnect/`)

### 2. Set Up Google Drive API Access

```bash
pip install google-api-python-client google-auth-oauthlib
```

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a project, enable the **Google Drive API**
3. Create OAuth 2.0 credentials (Desktop app)
4. Download `credentials.json` into this project directory
5. Run once to authenticate:
   ```bash
   python sync_health_data.py --auth
   ```

### 3. Install OpenClaw

```bash
curl -fsSL https://openclaw.ai/install.sh | bash
openclaw setup  # configure your LLM provider (Anthropic/OpenAI/Ollama)
```

### 4. Start the Adapter Server

```bash
pip install flask
export HART_ADAPTER_SECRET="your-secret-here"
python openclaw_adapter.py
# Runs on http://localhost:3100
```

### 5. Configure OpenClaw

Copy the config (or merge into your existing `~/.openclaw/openclaw.json`):
```bash
cp openclaw.json ~/.openclaw/openclaw.json
```

Set the same secret in your environment:
```bash
export HART_ADAPTER_SECRET="your-secret-here"
```

### 6. Connect WhatsApp

```bash
openclaw channels login --channel whatsapp
# Scan the QR code with your phone
openclaw gateway
```

### 7. Schedule the Sync

Add to crontab to run daily after Health Connect exports:
```bash
crontab -e
# Add: 0 8 * * * cd /path/to/hart-fitness-agent && python sync_health_data.py
```

## Usage

Message your OpenClaw WhatsApp number:
- "How many steps did I take today?"
- "What was my average heart rate this week?"
- "How did I sleep last night?"
- "Compare my HRV over the last 7 days"
- "What's my fitness summary for this week?"

## Project Structure

```
hart-fitness-agent/
├── README.md
├── requirements.txt
├── openclaw_adapter.py          # OpenResponses adapter (POST /v1/responses)
├── openclaw.json                # OpenClaw provider + agent config
├── sync_health_data.py          # Downloads & parses Health Connect export
├── fitness_data.json            # Parsed fitness data (generated)
├── skill/
│   └── hart-fitness/
│       ├── SKILL.md             # Skill definition
│       └── query_fitness.py     # Queries parsed fitness data
└── agent/
    └── SOUL.md                  # Agent personality config
```
