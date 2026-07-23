# Sonic Reactor Player

AI-powered music player with 3D audio-reactive terrain visualization. Based on Sonic Topography, enhanced with LangChain AI agent for natural language music control.

![Reactor](sonic-topography-master/sonic-topography-master/public/screenshots/main-visualizer.png)

## Architecture

```
Browser (React + Three.js)           Python Backend (Flask + LangChain)
+-----------------------------+      +-------------------------------+
| 3D Terrain Visualizer       |      | /api/chat    - AI Agent       |
| (audio-reactive shaders)    |      | /api/ncm/*   - Netease API    |
|                             |      | /api/config  - LLM settings   |
| Floating Player Bar         |<---->| /api/play-command (polling)   |
| AI Chat Panel               |      | /api/health                   |
+-----------------------------+      +-------------------------------+
        |                                       |
        +--- AudioEngine ---+                   +--- ncm-cli ---+
        | Web Audio API     |                   | search/login  |
        | FFT + Beat Detect |                   | audio resolve |
        +-------------------+                   +---------------+
```

## Features

- **3D Audio-Reactive Terrain** — Real-time frequency analysis drives terrain deformation, ripples, meteors, and floating blocks
- **AI Music Control** — Natural language via LangChain Agent (DeepSeek/OpenAI/Anthropic)
- **Local Commands** — `play`, `pause`, `next`, `volume 50` work without API key
- **Netease Cloud Music** — Search and play songs via ncm-cli (QR code login)
- **5 Visual Themes** — Ink Wash, Nocturnal, Neon Tokyo, Cyber Forest, Minimal Monochrome + Custom
- **Lyrics Display** — LRC lyrics with spatial 3D and dynamic styles
- **Playlist Management** — Local playlists, recently played history
- **Ground EQ** — 8-band equalizer controlling terrain response

## Quick Start

### Prerequisites

- Node.js 18+
- Python 3.10+
- ncm-cli (for Netease music): `npm install -g @music163/ncm-cli`

### 1. Python Backend

```bash
cd Sonic_player
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux

pip install -r requirements.txt

# Edit .env with your DeepSeek API key
# DEEPSEEK_API_KEY=sk-your-key

python app.py
# Backend runs on http://127.0.0.1:8088
```

### 2. Frontend

```bash
cd sonic-topography-master/sonic-topography-master
npm install
npm run dev
# Frontend runs on http://127.0.0.1:3000
```

### 3. Open Browser

Navigate to `http://127.0.0.1:3000`

## Configuration

### LLM API Key

Set in `.env` or via the chat panel config bar in the UI (saved to localStorage + synced to backend):

| Provider | Key Location |
|----------|-------------|
| DeepSeek | https://platform.deepseek.com/api_keys |
| OpenAI | https://platform.openai.com/api-keys |

### Netease Music (ncm-cli)

1. Apply API credentials at https://developer.music.163.com/
2. Run `ncm-cli configure` in terminal, enter App ID and Private Key
3. In the app: **Settings** -> **Login** tab -> **Login with ncm-cli** -> Scan QR code

## Usage

### AI Chat

Click the **+** button in the bottom player bar to open the AI chat panel.

| Input | Action |
|-------|--------|
| `play` / `pause` / `next` | Local command (no API needed) |
| `volume 80` | Set volume |
| `Play Jay Chou's Qing Hua Ci` | AI searches and plays |
| `I want to listen to Chicago` | Natural language search |

### Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `` ` `` | Toggle audio debugger |
| `Ctrl+T` | Cycle themes |

### Settings Panel

Mouse over left edge -> **Settings** button.

| Tab | Description |
|-----|-------------|
| Pulse | Kick drum trigger settings |
| Meteor | Meteor visual effect settings |
| FloatingBlocks | Floating crystal blocks |
| GroundEq | 8-band terrain EQ |
| Color | Custom theme editor |
| Audio | Playback quality |
| Account | Cookie-based login |
| Login | ncm-cli QR login |
| Lyrics | Lyrics display style |
| Display | Clock, UI visibility |

### Recently Played

Mouse over right edge -> **Recent** section shows AI-played songs. Click to switch.

## Project Structure

```
Sonic_player/
├── agent/
│   ├── tools.py            # LangChain tools (search, play, pause, volume)
│   └── music_agent.py      # LangChain Agent orchestrator
├── app.py                  # Flask API server
├── .env                    # API keys (git-ignored)
├── requirements.txt        # Python dependencies
├── prompt_agent_flow.md    # Agent design doc (reference)
├── prompt_ncm_integration.md  # ncm-cli integration doc (reference)
│
└── sonic-topography-master/sonic-topography-master/
    ├── src/
    │   ├── components/
    │   │   ├── AudioVisualizer/   # 3D terrain + shaders
    │   │   ├── AudioDebugger/     # Frequency debug overlay
    │   │   └── UI/                # Player, settings, lyrics
    │   ├── lib/
    │   │   ├── AudioEngine.ts     # Web Audio API + FFT
    │   │   ├── ai-agent.js        # Frontend AI client
    │   │   └── *.ts              # Beat detection, themes, EQ
    │   ├── App.tsx               # Root component
    │   └── main.tsx              # Entry point
    ├── server/                    # Vite API proxies
    ├── public/
    │   ├── demo.mp3              # Demo audio file
    │   └── demo.lrc             # Demo lyrics
    ├── package.json
    └── vite.config.ts
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/chat` | AI chat with LangChain agent |
| GET | `/api/play-command` | Poll playback commands |
| POST | `/api/config` | Update LLM config |
| GET | `/api/ncm/login` | Get QR code for ncm-cli login |
| POST | `/api/ncm/login` | Trigger ncm-cli login |
| GET | `/api/ncm/status` | Check ncm-cli login status |
| GET | `/api/ncm/search` | Search songs via ncm-cli |
| GET | `/api/ncm/audio-url` | Resolve playable audio URL |
| GET | `/api/ncm/audio-proxy` | Proxy audio stream with CORS |
| GET | `/api/ncm/lyric` | Get song lyrics |
| GET | `/api/health` | Health check |

## Tech Stack

- **Frontend**: React 19 + TypeScript + Three.js (react-three-fiber) + Tailwind CSS
- **Backend**: Python Flask + LangChain
- **Audio**: Web Audio API (FFT analysis, beat detection)
- **Music**: ncm-cli (Netease Cloud Music CLI)
