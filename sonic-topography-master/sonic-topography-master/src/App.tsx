import { Canvas } from '@react-three/fiber';
import { UI } from './components/UI/UI';
import { MapScene } from './components/AudioVisualizer/MapScene';
import { AudioDebugger } from './components/AudioDebugger/AudioDebugger';
import { useEffect, useState, useRef } from 'react';
import { API_BASE } from './lib/api-config.js';
import { AIAgent } from './lib/ai-agent.js';
import { engine } from './lib/AudioEngine';
import { readGroundEqSettingsStorage, writeGroundEqSettingsStorage, type StoredGroundEqSettings } from './lib/groundEqSettings';
import {
  DEFAULT_CAMERA_POSITION,
  GLOBAL_SCENE_SETTINGS_STORAGE_KEY,
  readGlobalSceneSettingsStorage,
  type GlobalSceneSettings,
} from './lib/sceneDefaults';
import {
  BUILT_IN_THEME_IDS,
  CUSTOM_THEME_ID,
  createCustomThemeColors,
  readActiveCustomThemeStorage,
  readActiveThemeStorage,
  readCustomThemeStorage,
  readThemeRotationStorage,
  themes,
  writeActiveCustomThemeStorage,
  writeActiveThemeStorage,
  writeCustomThemeStorage,
  writeThemeRotationStorage,
  type CustomThemeSettings,
  type ThemeRotationSettings,
} from './lib/themes';
import { readLyricsSettingsStorage, writeLyricsSettingsStorage, type LyricsSettings } from './lib/lyricsSettings';

function readInitialCustomThemeState() {
  const presets = readCustomThemeStorage();
  return {
    presets,
    activeId: readActiveCustomThemeStorage(presets),
  };
}

export default function App() {
  const [theme, setTheme] = useState(readActiveThemeStorage);
  const [groundEqSettings, setGroundEqSettings] = useState<StoredGroundEqSettings>(readGroundEqSettingsStorage);
  const [customThemeState, setCustomThemeState] = useState(readInitialCustomThemeState);
  const customThemes = customThemeState.presets;
  const activeCustomThemeId = customThemeState.activeId;
  const activeCustomTheme = customThemes.find((preset) => preset.id === activeCustomThemeId) || customThemes[0];
  const availableRotationThemeIds = [...BUILT_IN_THEME_IDS, ...customThemes.map((preset) => preset.id)];
  const [themeRotation, setThemeRotation] = useState<ThemeRotationSettings>(() => readThemeRotationStorage(availableRotationThemeIds));
  const [lyricsSettings, setLyricsSettings] = useState<LyricsSettings>(readLyricsSettingsStorage);
  const [showDebugger, setShowDebugger] = useState(false);
  const [currentLyricsText, setCurrentLyricsText] = useState('');
  const [lyricsVisible, setLyricsVisible] = useState(true);
  const [coverVisible, setCoverVisible] = useState(true);
  const [globalSceneSettings, setGlobalSceneSettings] = useState<GlobalSceneSettings>(readGlobalSceneSettingsStorage);

  // Track current song to pass cover to 3D scene
  const [currentSong, setCurrentSong] = useState<any | null>(null);

  const [isPerspectiveEditMode, setIsPerspectiveEditMode] = useState(false);
  const [resetCameraTrigger, setResetCameraTrigger] = useState(0);

  // AI Agent
  const aiAgentRef = useRef(new AIAgent({
    apiBase: 'http://127.0.0.1:8088',
  }));
  const [aiChatOpen, setAiChatOpen] = useState(false);
  const [aiMessages, setAiMessages] = useState<{ role: string; content: string }[]>([]);
  const [aiInput, setAiInput] = useState('');
  const [aiLoading, setAiLoading] = useState(false);
  const [aiConfig, setAiConfig] = useState(() => aiAgentRef.current.getConfig());

  const handleAiConfigSave = async (provider: string, apiKey: string, model: string) => {
    aiAgentRef.current.setConfig(provider, apiKey, model);
    setAiConfig(aiAgentRef.current.getConfig());
    // Also sync to Python backend
    try {
      await fetch('http://127.0.0.1:8088/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider, api_key: apiKey, model }),
      });
    } catch (e) { /* backend not running */ }
  };

  const handleAiSend = async (message: string) => {
    if (!message.trim() || aiLoading) return;
    const agent = aiAgentRef.current;
    setAiMessages(prev => [...prev, { role: 'user', content: message }]);
    setAiInput('');
    setAiLoading(true);

    // Try local command first
    const localResult = agent.processLocalCommand(message);
    if (localResult) {
      setAiMessages(prev => [...prev, { role: 'assistant', content: localResult.response }]);
      setAiLoading(false);
      return;
    }

    // Try AI backend
    try {
      const result = await agent.sendMessage(message);
      if (result.success) {
        setAiMessages(prev => [...prev, { role: 'assistant', content: result.response }]);
      } else {
        setAiMessages(prev => [...prev, { role: 'system', content: result.response }]);
      }
    } catch (e) {
      setAiMessages(prev => [...prev, { role: 'system', content: 'AI service unavailable' }]);
    }
    setAiLoading(false);
  };

  // Sync localStorage API key to backend on startup
  useEffect(() => {
    const provider = localStorage.getItem('ai_provider') || 'deepseek';
    const apiKey = localStorage.getItem('ai_api_key') || '';
    const model = localStorage.getItem('ai_model') || 'deepseek-chat';
    if (apiKey) {
      fetch('http://127.0.0.1:8088/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider, api_key: apiKey, model }),
      }).catch(() => {});
    }
  }, []);

  // Wire AI commands to engine
  useEffect(() => {
    aiAgentRef.current.onCommand = (cmd: any) => {
      switch (cmd.action) {
        case 'play': engine.play(); break;
        case 'pause': engine.pause(); break;
        case 'next': engine.audioElement.currentTime = 0; break;
        case 'previous': engine.audioElement.currentTime = 0; break;
        case 'volume': engine.setVolume(cmd.volume || 1); break;
        case 'play-song':
          if (cmd.encrypted_id) {
            // Update UI with song info
            const songInfo = {
              name: cmd.name || 'Unknown',
              artist: cmd.artist || '',
              encrypted_id: cmd.encrypted_id,
              original_id: cmd.original_id,
            };
            window.dispatchEvent(new CustomEvent('sonic:track-change', { detail: songInfo }));
            window.dispatchEvent(new CustomEvent('sonic:recent-add', { detail: songInfo }));

            // Get audio URL from Python backend and proxy through it for CORS
            fetch(`http://127.0.0.1:8088/api/ncm/audio-url?id=${cmd.encrypted_id}`)
              .then(r => r.json())
              .then(data => {
                if (data.success && data.url) {
                  const proxyUrl = `http://127.0.0.1:8088/api/ncm/audio-proxy?url=${encodeURIComponent(data.url)}`;
                  engine.loadUrl(proxyUrl);
                  engine.play();
                } else {
                  console.warn('ncm-cli: no playable URL for', cmd.encrypted_id);
                }
              })
              .catch(e => {
                console.warn('ncm-cli audio-url failed:', e);
              });
          }
          break;
      }
    };
  }, []);

  // Poll backend for playback commands (from LangChain agent)
  useEffect(() => {
    const interval = setInterval(async () => {
      try {
        const resp = await fetch('http://127.0.0.1:8088/api/play-command');
        const data = await resp.json();
        if (data.success && data.commands) {
          for (const cmd of data.commands) {
            aiAgentRef.current.onCommand(cmd);
          }
        }
      } catch (e) { /* backend not running */ }
    }, 1000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    localStorage.setItem(GLOBAL_SCENE_SETTINGS_STORAGE_KEY, JSON.stringify(globalSceneSettings));
  }, [globalSceneSettings]);

  const updateGlobalSceneSettings = (patch: { rotationSpeed?: number }) => {
    setGlobalSceneSettings(prev => ({ ...prev, ...patch }));
  };

  const [activeTab, setActiveTab] = useState<'themes' | 'audio'>('themes');
  const resolvedTheme = theme === CUSTOM_THEME_ID ? createCustomThemeColors(activeCustomTheme) : (themes[theme] || themes['ink-wash']);
  const sceneRotationSpeed = globalSceneSettings.rotationSpeed;

  const updateTheme = (themeId: string) => {
    setTheme(themeId);
    writeActiveThemeStorage(themeId);
  };

  const activateThemeId = (themeId: string) => {
    if (BUILT_IN_THEME_IDS.includes(themeId)) {
      updateTheme(themeId);
      return;
    }

    if (customThemes.some((preset) => preset.id === themeId)) {
      updateCustomThemes(customThemes, themeId);
      updateTheme(CUSTOM_THEME_ID);
    }
  };

  const updateCustomThemes = (settings: CustomThemeSettings[], activeId = activeCustomThemeId) => {
    setCustomThemeState({ presets: settings, activeId });
    writeCustomThemeStorage(settings);
    writeActiveCustomThemeStorage(activeId);
  };

  const updateThemeRotation = (settings: ThemeRotationSettings) => {
    setThemeRotation(settings);
    writeThemeRotationStorage(settings, availableRotationThemeIds);
  };

  const updateGroundEqSettings = (settings: StoredGroundEqSettings) => {
    setGroundEqSettings(settings);
    writeGroundEqSettingsStorage(settings);
  };

  useEffect(() => {
    const normalized = readThemeRotationStorage(availableRotationThemeIds);
    setThemeRotation((current) => {
      const nextThemeIds = current.themeIds.filter((id) => availableRotationThemeIds.includes(id));
      const next = { ...current, themeIds: nextThemeIds.length ? nextThemeIds : normalized.themeIds };
      writeThemeRotationStorage(next, availableRotationThemeIds);
      return next;
    });
  }, [customThemes.length]);

  useEffect(() => {
    if (!themeRotation.enabled || themeRotation.themeIds.length < 2) return;

    const timer = window.setInterval(() => {
      const currentThemeId = theme === CUSTOM_THEME_ID ? activeCustomThemeId : theme;
      const currentIndex = themeRotation.themeIds.indexOf(currentThemeId);
      const nextIndex = currentIndex >= 0 ? (currentIndex + 1) % themeRotation.themeIds.length : 0;
      activateThemeId(themeRotation.themeIds[nextIndex]);
    }, themeRotation.intervalSeconds * 1000);

    return () => window.clearInterval(timer);
  }, [themeRotation, theme, activeCustomThemeId, customThemes]);

  const updateLyricsSettings = (newSettings: LyricsSettings) => {
    setLyricsSettings(newSettings);
    writeLyricsSettingsStorage(newSettings);
  };

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === '`' || e.key === '~') {
        setShowDebugger((prev) => !prev);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Convert THREE.Color to css strings
  const backdropColor = `#${resolvedTheme.uFogColor.getHexString()}`;

  return (
    <div className="relative min-h-[100dvh] w-screen overflow-hidden text-[#94a3b8] font-sans selection:bg-blue-500/30 transition-colors duration-1000" style={{ backgroundColor: backdropColor }}>
      <UI
        theme={theme}
        resolvedTheme={resolvedTheme}
        customThemes={customThemes}
        activeCustomThemeId={activeCustomThemeId}
        themeRotation={themeRotation}
        groundEqSettings={groundEqSettings}
        onThemeChange={updateTheme}
        onCustomThemesChange={updateCustomThemes}
        onThemeRotationChange={updateThemeRotation}
        onGroundEqSettingsChange={updateGroundEqSettings}
        lyricsSettings={lyricsSettings}
        onLyricsSettingsChange={updateLyricsSettings}
        globalSceneSettings={globalSceneSettings}
        onGlobalSceneSettingsChange={updateGlobalSceneSettings}
        onCurrentSongChange={setCurrentSong}
        onCurrentLyricsChange={setCurrentLyricsText}
        onLyricsVisibilityChange={setLyricsVisible}
        onCoverVisibilityChange={setCoverVisible}
        isPerspectiveEditMode={isPerspectiveEditMode}
        onPerspectiveEditModeChange={setIsPerspectiveEditMode}
        onResetCamera={() => setResetCameraTrigger(prev => prev + 1)}
        aiChatOpen={aiChatOpen}
        onAiChatToggle={() => setAiChatOpen(prev => !prev)}
        aiMessages={aiMessages}
        aiInput={aiInput}
        onAiInputChange={setAiInput}
        onAiSend={handleAiSend}
        aiLoading={aiLoading}
        aiConfig={aiConfig}
        onAiConfigSave={handleAiConfigSave}
      />
      <div className="absolute inset-0 z-0">
        <Canvas camera={{ position: DEFAULT_CAMERA_POSITION, fov: 45 }}>
          <MapScene 
            themeColors={resolvedTheme} 
            groundEqSettings={groundEqSettings} 
            rotationSpeed={sceneRotationSpeed} 
            coverUrl={coverVisible ? (currentSong?.cover || currentSong?.picUrl || '') : ''}
            lyricsText={currentLyricsText || null}
            lyricsSettings={lyricsSettings}
            lyricsVisible={lyricsVisible}
            isPerspectiveEditMode={isPerspectiveEditMode}
            resetCameraTrigger={resetCameraTrigger}
          />
        </Canvas>
      </div>
      {showDebugger && <AudioDebugger onClose={() => setShowDebugger(false)} />}
    </div>
  );
}
