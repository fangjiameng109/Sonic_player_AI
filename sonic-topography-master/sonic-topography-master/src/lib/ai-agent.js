/**
 * AI Agent - LLM-powered music control client.
 * Supports local command parsing (no API needed), DeepSeek, and OpenAI.
 */
export class AIAgent {
  constructor(options = {}) {
    // Use same host:port as the page, fallback to 8088 for dev
    const defaultBase = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'
      ? `http://127.0.0.1:${window.location.port || '8088'}`
      : `http://${window.location.hostname}:8088`;
    this.apiBase = options.apiBase || localStorage.getItem('ai_backend_url') || defaultBase;
    this.chatHistory = [];
    this.onCommand = options.onCommand || (() => {});
    this.provider = options.provider || localStorage.getItem('ai_provider') || 'deepseek';
    this.apiKey = options.apiKey || localStorage.getItem('ai_api_key') || '';
    this.model = options.model || localStorage.getItem('ai_model') || 'deepseek-chat';
  }

  setConfig(provider, apiKey, model) {
    this.provider = provider;
    this.apiKey = apiKey;
    this.model = model || (provider === 'openai' ? 'gpt-4' : 'deepseek-chat');
    localStorage.setItem('ai_provider', provider);
    localStorage.setItem('ai_api_key', apiKey);
    localStorage.setItem('ai_model', this.model);
  }

  getConfig() {
    return {
      provider: this.provider,
      apiKey: this.apiKey ? '••••' + this.apiKey.slice(-4) : '',
      hasKey: !!this.apiKey,
      model: this.model,
    };
  }

  async sendMessage(message) {
    // Add to history
    this.chatHistory.push({ role: 'user', content: message });

    // Try Flask backend first
    let backendFailed = false;
    try {
      const response = await fetch(this.apiBase + '/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, history: this.chatHistory.slice(0, -1) }),
      });

      if (response.ok) {
        const data = await response.json();
        if (data.success) {
          // Check if the response is actually an auth error from the LLM
          const resp = data.response || '';
          if (resp.includes('401') || resp.includes('Authentication Fails') || resp.includes('invalid api key')) {
            backendFailed = true;
          } else {
            this.chatHistory.push({ role: 'assistant', content: resp });
            if (data.tool_calls) {
              data.tool_calls.forEach(tc => this._processCommand(tc));
            }
            return { success: true, response: resp, toolCalls: data.tool_calls || [] };
          }
        }
      }
    } catch (e) {
      backendFailed = true;
    }

    // Backend failed or returned auth error - try direct API with localStorage key
    if (backendFailed && this.apiKey) {
      return this._directLLMCall(message);
    }

    if (backendFailed && !this.apiKey) {
      return { success: false, response: 'No API key configured. Set it in the chat panel (DeepSeek or OpenAI). Get a key at platform.deepseek.com' };
    }

    return { success: false, response: 'AI service error. Check your API key in the chat panel config bar.' };
  }

  async _directLLMCall(message) {
    const apiUrl = this.provider === 'openai'
      ? 'https://api.openai.com/v1/chat/completions'
      : 'https://api.deepseek.com/v1/chat/completions';

    try {
      const response = await fetch(apiUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer ' + this.apiKey,
        },
        body: JSON.stringify({
          model: this.model,
          messages: [
            { role: 'system', content: this._getSystemPrompt() },
            ...this.chatHistory,
          ],
          temperature: 0.7,
        }),
      });

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        const errMsg = errData.error?.message || `HTTP ${response.status}`;
        return { success: false, response: `API error (${response.status}): ${errMsg}. Check your API key.` };
      }

      const data = await response.json();
      const aiMessage = data.choices?.[0]?.message?.content || 'No response.';
      this.chatHistory.push({ role: 'assistant', content: aiMessage });
      return { success: true, response: aiMessage, toolCalls: [] };
    } catch (e) {
      return { success: false, response: 'Network error: ' + e.message };
    }
  }

  _getSystemPrompt() {
    return `You are a music assistant. You help users play and control music.
Available commands you can suggest: play, pause, resume, next, previous, volume 0-100, search <query>.
When users want to play music, suggest searching for it.
Reply concisely in plain text. Do not use emoji.`;
  }

  _processCommand(tc) {
    const name = tc.name;
    const args = tc.args || {};

    switch (name) {
      case 'play_song':
        this.onCommand({
          action: 'play-song',
          encryptedId: args.encrypted_id,
          originalId: args.original_id,
        });
        break;
      case 'pause_music':
        this.onCommand({ action: 'pause' });
        break;
      case 'resume_music':
        this.onCommand({ action: 'play' });
        break;
      case 'next_song':
        this.onCommand({ action: 'next' });
        break;
      case 'prev_song':
        this.onCommand({ action: 'previous' });
        break;
      case 'set_volume':
        this.onCommand({ action: 'volume', volume: args.volume / 100 });
        break;
      case 'search_song':
        this.onCommand({ action: 'search', query: args.keyword });
        break;
    }
  }

  processLocalCommand(text) {
    const lower = text.toLowerCase().trim();

    // Greetings
    if (/^(hi|hello|hey|你好|嗨|在吗|早上好|晚上好)[!！.。]*$/.test(lower)) {
      const hasKey = !!this.apiKey;
      return {
        success: true,
        response: hasKey
          ? 'Hello! I can search and play music for you. Try "play Jay Chou" or "pause".'
          : 'Hello! Local commands: play, pause, next, volume 50. Set an API key for full AI features.',
      };
    }

    // Exact single-word commands ONLY (not part of longer sentences)
    if (/^(play|resume|播放|继续|pause|stop|暂停|停|next|skip|下一首|切歌|previous|prev|上一首)$/i.test(lower)) {
      if (/^(play|resume|播放|继续)$/i.test(lower)) {
        this.onCommand({ action: 'play' });
        return { success: true, response: 'Playing.' };
      }
      if (/^(pause|stop|暂停|停)$/i.test(lower)) {
        this.onCommand({ action: 'pause' });
        return { success: true, response: 'Paused.' };
      }
      if (/^(next|skip|下一首|切歌)$/i.test(lower)) {
        this.onCommand({ action: 'next' });
        return { success: true, response: 'Next track.' };
      }
      if (/^(previous|prev|上一首)$/i.test(lower)) {
        this.onCommand({ action: 'previous' });
        return { success: true, response: 'Previous track.' };
      }
    }

    // Volume command: exact pattern "volume 50" or "音量 50"
    const volMatch = lower.match(/^(volume|音量)\s*(\d+)$/i);
    if (volMatch) {
      const vol = parseInt(volMatch[2]) / 100;
      this.onCommand({ action: 'volume', volume: Math.max(0, Math.min(1, vol)) });
      return { success: true, response: 'Volume set to ' + volMatch[2] + '.' };
    }

    // Anything else → send to AI backend
    return null;
  }

  clearHistory() {
    this.chatHistory = [];
  }
}
