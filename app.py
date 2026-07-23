"""
Sonic Reactor Player - Flask API server.
Serves both the API and the built frontend static files.
"""
import os
import json
import logging
import subprocess
import base64
import io
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv

from agent.music_agent import MusicAgent
from agent.tools import pop_commands

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

# --- Agent instance (configurable at runtime) ---
_agent = None


def _get_agent():
    global _agent
    if _agent is None:
        _agent = MusicAgent(
            provider=os.getenv("LLM_PROVIDER", "deepseek"),
            model=os.getenv("LLM_MODEL", "deepseek-chat"),
        )
    return _agent


# ==================== API Endpoints ====================

@app.route("/api/chat", methods=["POST"])
def chat():
    """Main chat endpoint. User message -> Agent -> Response + commands."""
    data = request.get_json() or {}
    message = data.get("message", "").strip()
    history = data.get("history", [])

    if not message:
        return jsonify({"success": False, "response": "Empty message"}), 400

    agent = _get_agent()
    result = agent.chat(message, history)

    return jsonify({
        "success": True,
        "response": result["response"],
        "tool_calls": result.get("tool_calls", []),
    })


@app.route("/api/play-command", methods=["GET"])
def get_play_command():
    """Browser polls this to get pending playback commands."""
    commands = pop_commands()
    if commands:
        return jsonify({"success": True, "commands": commands})
    return jsonify({"success": False, "commands": []})


@app.route("/api/config", methods=["GET"])
def get_config():
    """Get current agent config (masked API key)."""
    agent = _get_agent()
    return jsonify({
        "provider": agent.provider,
        "model": agent.model,
        "has_key": bool(agent.api_key),
    })


@app.route("/api/config", methods=["POST"])
def set_config():
    """Update agent config at runtime without restart."""
    global _agent
    data = request.get_json() or {}
    provider = data.get("provider", "deepseek")
    model = data.get("model", "deepseek-chat")
    api_key = data.get("api_key", "")

    _agent = MusicAgent(provider=provider, model=model, api_key=api_key)
    return jsonify({"success": True, "provider": provider, "model": model, "has_key": bool(api_key)})


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


# ==================== NCM CLI Login ====================

def _run_ncm(args, timeout=60):
    """Run ncm-cli command and return parsed result."""
    try:
        result = subprocess.run(
            ["ncm-cli"] + args,
            capture_output=True, text=True,
            shell=(os.name == 'nt'), timeout=timeout
        )
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()
        if result.returncode != 0 and stderr:
            return {"success": False, "error": stderr}
        try:
            data = json.loads(stdout.lstrip('﻿'))
            return {"success": True, "data": data}
        except json.JSONDecodeError:
            return {"success": True, "data": {"raw": stdout}}
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "ncm-cli timeout"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.route("/api/ncm/login", methods=["POST"])
def ncm_login():
    """Trigger ncm-cli login, returns QR code as base64 image."""
    result = _run_ncm(["login", "--output", "json"], timeout=120)
    if result["success"]:
        data = result["data"]
        qr_url = data.get("qrCodeUrl") or data.get("clickableUrl") or ""
        qr_b64 = ""
        if qr_url:
            try:
                import qrcode as qrcode_lib
                img = qrcode_lib.make(qr_url)
                buf = io.BytesIO()
                img.save(buf, format='PNG')
                qr_b64 = base64.b64encode(buf.getvalue()).decode()
            except Exception as e:
                logger.warning(f"QR code generation failed: {e}")
        return jsonify({
            "success": True,
            "qr_url": qr_url,
            "qr_base64": qr_b64,
            "message": data.get("message", "Scan QR code with Netease Music app"),
        })
    return jsonify({"success": False, "error": result.get("error", "ncm-cli login failed")})


@app.route("/api/ncm/status", methods=["GET"])
def ncm_status():
    """Check ncm-cli login status."""
    result = _run_ncm(["login", "--check", "--output", "json"], timeout=15)
    if result["success"]:
        data = result["data"]
        # ncm-cli returns message like "已登录实名账号" when logged in
        msg = data.get("message", "") or data.get("raw", "")
        logged_in = bool(
            data.get("loggedIn") or data.get("logged_in") or
            ("已登录" in str(msg)) or ("logged" in str(msg).lower())
        )
        return jsonify({
            "success": True,
            "logged_in": logged_in,
            "profile": data.get("profile") or data.get("nickname") or (msg if logged_in else ""),
        })
    return jsonify({"success": False, "logged_in": False, "error": result.get("error", "")})


import re
import time as time_module
from threading import Lock

# Audio URL cache (TTL: 20 minutes)
_audio_url_cache = {}
_audio_cache_lock = Lock()

@app.route("/api/ncm/audio-url")
def ncm_audio_url():
    """Get playable audio URL for a song via ncm-cli. Cached for 20 min."""
    encrypted_id = request.args.get("id", "")
    if not encrypted_id:
        return jsonify({"success": False, "error": "Missing id"}), 400

    # Check cache
    with _audio_cache_lock:
        cached = _audio_url_cache.get(encrypted_id)
        if cached and cached["expires"] > time_module.time():
            return jsonify({"success": True, "url": cached["url"], "cached": True})

    log_path = os.path.expanduser("~/.config/ncm-cli/app.log")
    # Clear old log
    try:
        if os.path.exists(log_path):
            open(log_path, "w").close()
    except Exception:
        pass

    # Trigger ncm-cli to resolve URL (background, don't actually play)
    try:
        subprocess.Popen(
            ["ncm-cli", "play", "--song", "--encrypted-id", encrypted_id],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            shell=(os.name == "nt"),
        )
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

    # Wait for URL to appear in log (up to 10 seconds)
    url = ""
    for _ in range(20):
        time_module.sleep(0.5)
        try:
            if os.path.exists(log_path):
                with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                match = re.search(r'"playUrl":"(http[^"]+)"', content)
                if match:
                    url = match.group(1).replace("\\u0026", "&")
                    break
        except Exception:
            pass

    if url:
        with _audio_cache_lock:
            _audio_url_cache[encrypted_id] = {"url": url, "expires": time_module.time() + 1200}
        return jsonify({"success": True, "url": url})

    # Fallback: try Netease API directly
    try:
        api_url = f"https://music.163.com/api/song/enhance/player/url?id={encrypted_id}&ids=[{encrypted_id}]&br=320000"
        resp = __import__("urllib.request").request.urlopen(api_url, timeout=5)
        data = json.loads(resp.read())
        fallback_url = data.get("data", [{}])[0].get("url", "")
        if fallback_url:
            with _audio_cache_lock:
                _audio_url_cache[encrypted_id] = {"url": fallback_url, "expires": time_module.time() + 1200}
            return jsonify({"success": True, "url": fallback_url})
    except Exception:
        pass

    return jsonify({"success": False, "error": "Could not resolve audio URL"})


@app.route("/api/ncm/lyric")
def ncm_lyric():
    """Get lyrics for a song via Netease API."""
    song_id = request.args.get("id", "").strip()
    if not song_id:
        return jsonify({"success": False, "lyric": ""})

    try:
        import urllib.request
        url = f"https://music.163.com/api/song/lyric?id={song_id}&lv=-1&kv=-1&tv=-1"
        req = urllib.request.Request(url, headers={
            "Referer": "https://music.163.com/",
            "User-Agent": "Mozilla/5.0",
        })
        resp = urllib.request.urlopen(req, timeout=10)
        data = json.loads(resp.read())
        lyric = data.get("lrc", {}).get("lyric", "") or ""
        tlyric = data.get("tlyric", {}).get("lyric", "") or ""
        return jsonify({"success": True, "lyric": lyric, "translated_lyric": tlyric})
    except Exception as e:
        logger.warning(f"Lyric fetch failed: {e}")
        return jsonify({"success": False, "lyric": ""})


@app.route("/api/ncm/audio-proxy")
def ncm_audio_proxy():
    """Proxy audio stream from Netease CDN with CORS headers."""
    audio_url = request.args.get("url", "")
    if not audio_url:
        return jsonify({"error": "Missing url"}), 400

    try:
        import urllib.request as urlreq
        req = urlreq.Request(audio_url, headers={
            "Referer": "https://music.163.com/",
            "User-Agent": "Mozilla/5.0",
        })
        resp = urlreq.urlopen(req, timeout=30)
        content_type = resp.headers.get("Content-Type", "audio/mpeg")
        content_length = resp.headers.get("Content-Length", "")

        def generate():
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                yield chunk

        from flask import Response
        return Response(
            generate(),
            status=200,
            headers={
                "Content-Type": content_type,
                "Content-Length": content_length,
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET",
                "Cache-Control": "public, max-age=3600",
            }
        )
    except Exception as e:
        logger.warning(f"Audio proxy failed: {e}")
        return jsonify({"error": str(e)}), 502


@app.route("/api/ncm/search")
def ncm_search():
    """Search songs via ncm-cli. No cookie needed."""
    keyword = request.args.get("keyword", "").strip()
    limit = request.args.get("limit", "20")
    if not keyword:
        return jsonify({"success": False, "songs": [], "error": "Missing keyword"})

    try:
        limit_num = int(limit)
    except ValueError:
        limit_num = 20

    result = _run_ncm(["search", "song", "--keyword", keyword, "--limit", str(limit_num), "--output", "json"], timeout=30)
    if result["success"]:
        data = result["data"]
        records = data.get("data", {}).get("records", [])
        songs = []
        for r in records:
            songs.append({
                "encrypted_id": r.get("id", ""),
                "original_id": r.get("originalId", 0),
                "name": r.get("name", ""),
                "artists": [a.get("name", "") for a in r.get("artists", [])],
                "album": r.get("album", {}).get("name", ""),
                "can_play": r.get("playFlag", False),
                "cover": r.get("album", {}).get("picUrl", ""),
            })
        return jsonify({"success": True, "songs": songs})
    return jsonify({"success": False, "songs": [], "error": result.get("error", "Search failed")})


# ---- Serve built frontend ----
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "frontend-dist")

@app.route("/")
def serve_index():
    if os.path.exists(os.path.join(FRONTEND_DIR, "index.html")):
        return send_from_directory(FRONTEND_DIR, "index.html")
    return jsonify({"message": "Frontend not built. Run: cd sonic-topography-master/sonic-topography-master && npm run build"}), 200

@app.route("/<path:path>")
def serve_static(path):
    file_path = os.path.join(FRONTEND_DIR, path)
    if os.path.exists(file_path):
        return send_from_directory(FRONTEND_DIR, path)
    # Let Flask handle 404 for API routes
    return jsonify({"error": "Not found"}), 404


if __name__ == "__main__":
    port = int(os.getenv("FLASK_PORT", "8088"))
    logger.info(f"Starting server on http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)
