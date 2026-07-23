"""
LangChain tools for music control. Split into two categories:
- Browser tools: control the browser's AudioEngine (play/pause/volume/skip)
- Search tools: search songs via APIs (Netease, etc.)
"""
import json
import subprocess
import os
import re
import time
import logging
from langchain_core.tools import tool

logger = logging.getLogger(__name__)

# ---- NCM CLI wrapper ----

class NCMTool:
    """Wraps ncm-cli for song search. Falls back gracefully if ncm-cli is not installed."""

    def __init__(self, cli_path="ncm-cli"):
        self.cli_path = cli_path
        self._available = None

    def _check_available(self):
        if self._available is not None:
            return self._available
        try:
            result = subprocess.run(
                [self.cli_path, "--version"],
                capture_output=True, text=True, shell=(os.name == 'nt'), timeout=5
            )
            self._available = result.returncode == 0
        except Exception:
            self._available = False
        return self._available

    def _run(self, args, timeout=30):
        cmd = [self.cli_path] + args
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True,
                shell=(os.name == 'nt'), timeout=timeout
            )
            return {"success": result.returncode == 0, "stdout": result.stdout, "stderr": result.stderr}
        except subprocess.TimeoutExpired:
            return {"success": False, "stdout": "", "stderr": "timeout"}
        except Exception as e:
            return {"success": False, "stdout": "", "stderr": str(e)}

    def search_songs(self, keyword, limit=10):
        """Search songs via ncm-cli. Returns parsed song list."""
        if not self._check_available():
            return {"success": False, "error": "ncm-cli not installed. Install: npm i -g @music163/ncm-cli"}

        args = ["search", "song", "--keyword", keyword, "--limit", str(limit), "--output", "json"]
        result = self._run(args)

        if result["success"]:
            try:
                data = json.loads(result["stdout"].lstrip('﻿'))
                records = data.get("data", {}).get("records", [])
                songs = []
                for r in records:
                    can_play = r.get("playFlag", False)
                    songs.append({
                        "encrypted_id": r.get("id", ""),
                        "original_id": r.get("originalId", 0),
                        "name": r.get("name", ""),
                        "artists": [a.get("name", "") for a in r.get("artists", [])],
                        "album": r.get("album", {}).get("name", ""),
                        "can_play": can_play,
                    })
                return {"success": True, "songs": songs,
                        "playable_count": sum(1 for s in songs if s["can_play"]),
                        "total_count": len(songs)}
            except json.JSONDecodeError:
                return {"success": False, "error": "failed to parse ncm-cli output"}
        return {"success": False, "error": result["stderr"] or "ncm-cli error"}


_ncm = NCMTool()

# ---- Command queue for browser control ----
# The browser polls GET /api/play-command to consume these
_command_queue: list = []


def _push_command(action: str, **kwargs):
    """Push a browser-control command into the queue."""
    cmd = {"action": action, "timestamp": time.time(), **kwargs}
    _command_queue.append(cmd)
    logger.info(f"Command queued: {cmd}")


def pop_commands():
    """Pop all pending commands (called by browser polling)."""
    if not _command_queue:
        return []
    cmds = list(_command_queue)
    _command_queue.clear()
    return cmds


# ==================== LangChain Tools ====================

@tool
def browser_play() -> str:
    """Resume or start playback in the browser music player."""
    _push_command("play")
    return json.dumps({"status": "ok", "message": "Play command sent to browser"})


@tool
def browser_pause() -> str:
    """Pause playback in the browser music player."""
    _push_command("pause")
    return json.dumps({"status": "ok", "message": "Pause command sent to browser"})


@tool
def browser_next() -> str:
    """Skip to the next track in the browser music player."""
    _push_command("next")
    return json.dumps({"status": "ok", "message": "Next track command sent to browser"})


@tool
def browser_previous() -> str:
    """Go back to the previous track in the browser music player."""
    _push_command("previous")
    return json.dumps({"status": "ok", "message": "Previous track command sent to browser"})


@tool
def browser_set_volume(volume: int) -> str:
    """Set the browser music player volume.
    Args:
        volume: Volume level 0-100 (0 = mute, 100 = max)
    """
    vol = max(0, min(100, int(volume)))
    _push_command("volume", volume=vol / 100.0)
    return json.dumps({"status": "ok", "message": f"Volume set to {vol}"})


@tool
def search_music(keyword: str, limit: int = 10) -> str:
    """Search for songs by keyword (song name, artist, etc.).
    Args:
        keyword: Search keyword, e.g. 'Jay Chou Qing Hua Ci'
        limit: Max results to return, default 10
    Returns:
        JSON string with search results including encrypted_id and original_id needed for playback
    """
    result = _ncm.search_songs(keyword, limit)
    return json.dumps(result, ensure_ascii=False)


@tool
def play_song_from_search(encrypted_id: str, original_id: str, song_name: str = "", artist: str = "") -> str:
    """Play a specific song in the browser using IDs from search_music results.
    Args:
        encrypted_id: The encrypted song ID (32-char hex) from search_music result
        original_id: The original numeric song ID from search_music result
        song_name: Song name for display (from search result)
        artist: Artist name for display (from search result)
    """
    _push_command("play-song", encrypted_id=encrypted_id, original_id=str(original_id), name=song_name, artist=artist)
    return json.dumps({"status": "ok", "message": f"Playing: {song_name or original_id}"})


@tool
def get_current_status() -> str:
    """Get the current playback status (what's playing, volume, etc.)."""
    return json.dumps({
        "status": "ok",
        "message": "Browser player is active. Use other commands to control playback.",
        "available_commands": ["play", "pause", "next", "previous", "volume 0-100", "search <query>"]
    }, ensure_ascii=False)


# Tool list for the agent
ALL_TOOLS = [
    search_music,
    play_song_from_search,
    browser_play,
    browser_pause,
    browser_next,
    browser_previous,
    browser_set_volume,
    get_current_status,
]
