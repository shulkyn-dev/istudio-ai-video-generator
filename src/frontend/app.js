/* ================================
   GoldWork Studio — App Logic
   SPA Navigation + Python Bridge
================================ */

// === Error & Action Tracking (Phase 05) ===
window._jsErrors = [];
window._userActions = [];

window.onerror = function(message, source, lineno, colno, error) {
    var entry = {
        ts: new Date().toLocaleTimeString('ru-RU', {hour12: false}),
        type: 'error',
        message: String(message),
        source: String(source || ''),
        line: lineno,
        col: colno,
        stack: error && error.stack ? error.stack : ''
    };
    window._jsErrors.push(entry);
    if (window._jsErrors.length > 100) window._jsErrors.shift();
};

window.addEventListener('unhandledrejection', function(event) {
    var entry = {
        ts: new Date().toLocaleTimeString('ru-RU', {hour12: false}),
        type: 'unhandledrejection',
        message: String(event.reason),
        stack: event.reason && event.reason.stack ? event.reason.stack : ''
    };
    window._jsErrors.push(entry);
    if (window._jsErrors.length > 100) window._jsErrors.shift();
});

// ========== STATE ==========
const DEBUG = false;  // Set to true for console logging
const REF_IMAGE_LIMITS = {
    'banana_gem_pix_2': 3,
    'banana_narwhal': 3,
    'banana_imagen3': 3,
    'whisk': 15
};
const LITE_ALLOWED_TABS = ['thumbnail', 'seo', 'avatar', 'settings'];

// === Consolidated Global State ===
window.GW = {
    // Page state
    currentPage: 'dashboard',
    projects: [],
    consoleCollapsed: false,
    config: {},
    activeProjectIndex: 0,

    // Timers / Cache
    _autoSaveTimer: null,
    _projectPresetsCache: {},
    _apiReady: false,
    _apiTimedOut: false,

    // Auto script
    _autoStylePresetsCache: null,
    _autoStyleImages: [],
    _autoScriptGenerating: false,
    _pendingStyleData: null,
    _scriptPresetsCache: {},

    // Queue
    queuePollTimer: null,
    queueReferences: [],

    // Voice / TTS
    _edgeTtsData: null,
    _previewAudio: null,

    // Pipeline
    _stopRequested: false,
    _errorNotificationCount: 0,
    _lastErrorMsg: '',

    // Studio
    currentStudioTab: 'image',
    studioRefImages: [],
    _studioTabState: {},
    studioVeoTier: 'lite',  // выбор Lite/Fast для video-вкладок Studio

    // Tooltips / Tour
    _tooltipEl: null,
    _tourStep: 0,
    _tourActive: false,
    _tourResizeHandler: null,
    _tourScrollContainer: null,

    // Fonts / Music
    _allFonts: [],
    musicQueue: [],
    availableMusicFiles: [],

    // Inspector
    _inspectorData: null,
    _inspActiveAudio: null,
    _videoDownloadCount: 0,

    // Accounts
    _autoLoginEntryId: 0,

    // Projects tab
    _projectsList: [],
    _selectedProjects: new Set(),
    _expandedProject: null,
    _timelineProjectPath: null,

    // Voicer
    _voicerTemplatesCache: [],
    // YO-YO
    _yoyoTemplatesCache: [],

    // AI Generator
    _aiGenMessages: [],
    _aiGenAttachments: [],
    _aiGenStreaming: false,
    _aiGenThinkingTimer: null,
    _aiGenThinkingStart: 0,
    _aiGenGotFirstChunk: false,
    _aiGenLastActivity: 0,
    _aiGenProcessAlive: true,
    _aiGenCurrentTool: '',
    _aiGenSessionId: null,
    _aiGenCurrentConvId: null,
    _aiGenProvider: localStorage.getItem('aiGenProvider') || 'claude',
    _aiGenSetupState: null,  // initialized below
};
const GW = window.GW;  // shortcut

window._isPro = false;  // License tier — set by loadUserProfile()
window._isFarmOwner = false;  // Farm mode access — set by loadUserProfile()
window._isLite = false;  // Lite tier — set by loadUserProfile()

// === Save/Restore tab state helpers ===
function saveTabState(tabName, fields) {
    const state = {};
    fields.forEach(f => { state[f] = GW[f]; });
    GW._studioTabState[tabName] = state;
}

function restoreTabState(tabName, fields) {
    const state = GW._studioTabState[tabName];
    if (!state) return false;
    fields.forEach(f => { if (f in state) GW[f] = state[f]; });
    return true;
}

// ========== PYTHON API BRIDGE ==========
// pywebview creates window.pywebview.api = {} FIRST (empty),
// then injects methods LATER. We must wait until methods are REAL functions.

// _apiReady, _apiTimedOut — moved to GW

async function waitForApi(timeout = 30000) {
    if (GW._apiReady) return true;
    if (GW._apiTimedOut) return false;  // Don't wait 30s again on subsequent calls
    return new Promise((resolve) => {
        const start = Date.now();
        const statusEl = document.getElementById('loading-status');
        const poll = setInterval(() => {
            // Must check that a REAL method exists as a callable function,
            // not just that the api object exists (it starts as empty {})
            if (window.pywebview && window.pywebview.api &&
                typeof window.pywebview.api.get_config === 'function') {
                clearInterval(poll);
                GW._apiReady = true;
                if (DEBUG) console.log('[pyApi] ✅ API ready, methods loaded');
                resolve(true);
            } else if (Date.now() - start > timeout) {
                clearInterval(poll);
                GW._apiTimedOut = true;
                if (DEBUG) console.error('[pyApi] ❌ API timeout after ' + timeout + 'ms');
                resolve(false);
            } else if (statusEl) {
                const elapsed = Math.round((Date.now() - start) / 1000);
                if (elapsed > 3) statusEl.textContent = 'Инициализация интерфейса... (' + elapsed + 'с)';
            }
        }, 50);
    });
}

async function pyApi(method, ...args) {
    // D-17: Track user actions in ring buffer (max 50)
    if (window._userActions !== undefined) {
        var _entry = {
            ts: new Date().toLocaleTimeString('ru-RU', {hour12: false}),
            action: method,
            tab: (typeof GW.currentPage !== 'undefined') ? GW.currentPage : '',
            params_summary: args.length > 0 ? String(args[0]).slice(0, 40) : ''
        };
        window._userActions.push(_entry);
        if (window._userActions.length > 50) window._userActions.shift();
    }
    try {
        const ready = await waitForApi();
        if (!ready) {
            if (DEBUG) console.warn('[pyApi] API not available, method:', method);
            showToast('Python API не загружен, перезапустите приложение', 'error');
            return null;
        }
        const result = await window.pywebview.api[method](...args);
        return result;
    } catch (e) {
        if (DEBUG) console.error(`[pyApi] Error calling ${method}:`, e);
        if (!['minimize', 'toggle_fullscreen', 'close_window'].includes(method)) {
            showToast(`Ошибка: ${method} — ${e.message}`, 'error');
        }
        return null;
    }
}



// ========== PAGE NAVIGATION ==========
function navigateTo(page, data) {
    // Close timeline editor when navigating away (teardown без navigateTo, чтобы избежать рекурсии)
    if (typeof TimelineEditor !== 'undefined' && TimelineEditor.isOpen()) {
        TimelineEditor.teardown();
    }
    // Auto-save project when leaving project page
    if (GW.currentPage === 'project' && page !== 'project') {
        saveProject(true);
    }
    // Save Queue form state when leaving
    if (GW.currentPage === 'queue' && page !== 'queue') {
        queueSaveFormToLocalStorage();
        queueStopPolling();
    }
    // Save Studio form state when leaving
    if (GW.currentPage === 'studio' && page !== 'studio') {
        studioSaveFormState();
    }
    // Save Avatar form state when leaving
    if (GW.currentPage === 'avatar' && page !== 'avatar') {
        avatarSaveFormState();
    }
    // Save Thumbnail form state when leaving
    if (GW.currentPage === 'thumbnail' && page !== 'thumbnail') {
        thumbSaveFormState();
    }
    // Save SEO form state when leaving
    if (GW.currentPage === 'seo' && page !== 'seo') {
        seoSaveFormState();
    }
    // Auto-save script data when leaving script page
    if (GW.currentPage === 'script' && page !== 'script') {
        saveScriptData(true);
    }
    // Auto-save subtitle settings when leaving subtitles page
    if (GW.currentPage === 'subtitles' && page !== 'subtitles') {
        saveSubtitleSettings(true);
    }
    // Stop audio preview when leaving page
    if (GW._previewAudio) {
        GW._previewAudio.pause();
        GW._previewAudio = null;
    }
    // Pause clone wizard timers when leaving (state preserved)
    if (GW.currentPage === 'clone' && page !== 'clone') {
        if (typeof CloneWizard !== 'undefined') CloneWizard.pause();
    }
    // Lite tier: block tabs not in whitelist
    if (window._isLite && !LITE_ALLOWED_TABS.includes(page)) {
        showToast('Эта функция доступна в версии Standard', 'warning');
        return;
    }
    GW.currentPage = page;

    // Update active nav item
    document.querySelectorAll('.nav-item').forEach(el => {
        el.classList.toggle('active', el.dataset.page === page);
    });

    // Show/hide action bar (only on dashboard)
    const actionBar = document.getElementById('actionBar');
    if (actionBar) {
        actionBar.style.display = page === 'dashboard' ? 'flex' : 'none';
    }

    // Hide console panel on clone page (clone wizard has its own embedded console)
    const consolePanel = document.getElementById('consolePanel');
    if (consolePanel) {
        consolePanel.style.display = page === 'clone' ? 'none' : '';
    }

    // Render page content
    const content = document.getElementById('contentArea');
    content.innerHTML = '';
    delete content.dataset.page;

    switch (page) {
        case 'dashboard': renderDashboard(content); break;
        case 'project': renderProjectEditor(content, data); loadAvailableMusic(); loadMusicQueue(GW.projects[GW.activeProjectIndex]); break;
        case 'script': renderScriptMode(content); break;
        case 'subtitles': renderSubtitleStudio(content); break;
        case 'thumbnail': renderThumbnailStudio(content); break;
        case 'avatar': renderAvatarStudio(content); break;
        case 'seo': renderSEOTool(content); break;
        case 'settings': renderSettings(content); break;
        case 'studio': renderStudio(content); break;
        case 'queue': renderQueuePage(content); break;
        case 'clone': renderCloneWizard(content); break;
        case 'projects': renderProjectsTab(content); break;
        case 'ai_generator': renderAIGenerator(content); break;
    }

    // Animate page entrance
    content.classList.remove('page-enter');
    void content.offsetWidth; // force reflow
    content.classList.add('page-enter');
}

// ========== DASHBOARD ==========
function renderDashboard(container) {
    let html = `
        <div class="page-header">
            <h1 class="page-title"><span class="accent">⚡ Dashboard</span></h1>
            <p class="page-subtitle">Управление проектами видео</p>
        </div>

        <!-- Quick Tools -->
        <div class="card mb-16">
            <div class="card-title">
                <span class="material-icons-round">apps</span>
                Быстрые инструменты
            </div>
            <div class="tools-grid">
                <div class="tool-card" onclick="navigateTo('thumbnail')">
                    <div class="tool-card-icon"><span class="material-icons-round">image</span></div>
                    <div class="tool-card-title">Превью</div>
                    <div class="tool-card-desc">AI генерация обложек</div>
                </div>
                <div class="tool-card" onclick="navigateTo('avatar')">
                    <div class="tool-card-icon"><span class="material-icons-round">face</span></div>
                    <div class="tool-card-title">Аватарка</div>
                    <div class="tool-card-desc">Генератор аватарок</div>
                </div>
                <div class="tool-card" onclick="navigateTo('subtitles')">
                    <div class="tool-card-icon"><span class="material-icons-round">subtitles</span></div>
                    <div class="tool-card-title">Субтитры</div>
                    <div class="tool-card-desc">POP WORDS стиль</div>
                </div>
                <div class="tool-card" onclick="navigateTo('seo')">
                    <div class="tool-card-icon"><span class="material-icons-round">search</span></div>
                    <div class="tool-card-title">SEO</div>
                    <div class="tool-card-desc">Заголовки и теги</div>
                </div>
                <div class="tool-card" onclick="navigateTo('script')">
                    <div class="tool-card-icon"><span class="material-icons-round">description</span></div>
                    <div class="tool-card-title">Сценарий</div>
                    <div class="tool-card-desc">Auto / Custom</div>
                </div>
            </div>
        </div>

        <!-- Projects List -->
        <div class="flex items-center justify-between mb-16">
            <h2 style="font-size:16px; font-weight:700; color:var(--text-primary);">
                <span class="material-icons-round" style="font-size:18px; vertical-align:middle; color:var(--gold);">folder</span>
                Проекты
                <span style="font-size:12px; color:var(--text-tertiary); font-weight:400; margin-left:8px;">(${GW.projects.length})</span>
            </h2>
            <div class="flex gap-8">
                <button class="btn btn-ghost btn-sm" onclick="pyApi('open_output_dir')" title="Открыть папку со всеми видео">
                    <span class="material-icons-round" style="font-size:16px;">folder_open</span> Папка с видео
                </button>
                <button class="btn btn-ghost btn-sm" onclick="addProject()" ${GW.projects.length >= 30 ? 'disabled style="opacity:0.5"' : ''}>
                    <span class="material-icons-round" style="font-size:16px;">add</span> Добавить (${GW.projects.length}/30)
                </button>
            </div>
        </div>

        <div id="projectsList">
            ${GW.projects.length === 0 ? renderEmptyState() : GW.projects.map((p, i) => renderProjectCard(p, i)).join('')}
        </div>
    `;
    container.innerHTML = html;
}

function renderEmptyState() {
    return `
        <div class="empty-state">
            <div class="empty-state-icon material-icons-round">movie_creation</div>
            <div class="empty-state-title">Нет проектов</div>
            <div class="empty-state-text">Создайте первый проект для генерации AI-видео</div>
            <button class="btn btn-gold" onclick="addProject()">
                <span class="material-icons-round">add</span> Создать проект
            </button>
        </div>
    `;
}

function renderProjectCard(project, index) {
    const statusClass = project.status || 'idle';
    return `
        <div class="project-card" onclick="openProject(${index})">
            <div class="project-card-header">
                <div style="display:flex;align-items:center;gap:8px;">
                    <input type="checkbox" ${project.selected !== false ? 'checked' : ''}
                        onclick="event.stopPropagation(); GW.projects[${index}].selected = this.checked; debouncedPersist();"
                        title="Включить в генерацию"
                        style="width:16px;height:16px;cursor:pointer;accent-color:var(--gold);">
                    <div class="project-number">${index + 1}</div>
                </div>
                <div class="project-topic">${project.topic || '<span style=&quot;color:var(--text-tertiary);font-style:italic;&quot;>Нет темы</span>'}</div>
                <div class="flex gap-8 items-center">
                    <div class="status-dot ${statusClass}"></div>
                    <button class="btn-icon" onclick="event.stopPropagation(); pyApi('open_output_dir')" title="Открыть папку с видео">
                        <span class="material-icons-round" style="font-size:16px; color:var(--text-secondary);">folder_open</span>
                    </button>
                    <button class="btn-icon" onclick="event.stopPropagation(); deleteProject(${index})" title="Удалить">
                        <span class="material-icons-round" style="font-size:16px; color:var(--danger);">delete_outline</span>
                    </button>
                </div>
            </div>
            <div class="project-meta">
                <div class="project-meta-item">
                    <span class="material-icons-round">language</span>
                    ${project.language || 'Русский'}
                </div>
                <div class="project-meta-item">
                    <span class="material-icons-round">timer</span>
                    ${project.duration || '60s'}
                </div>
                <div class="project-meta-item">
                    <span class="material-icons-round">record_voice_over</span>
                    ${project.voice === 'edge_tts' ? 'Edge TTS' : project.voice === 'voicer_api' ? 'ElevenLabs API' : project.voice === 'yoyo_api' ? 'ElevenLabs #2' : project.voice === 'voicer_mat3u' ? 'ElevenLabs #3' : project.voice === 'elevenlabs_web' ? 'ElevenLabs Web' : project.voice || 'Edge TTS'}
                </div>
                <div class="project-meta-item">
                    <span class="material-icons-round">palette</span>
                    ${project.imageGen === 'vertex' ? 'Nano Banana' : project.imageGen === 'banana_gem_pix_2' ? 'Nano Banana Pro' : project.imageGen === 'banana_narwhal' ? 'Nano Banana 2' : project.imageGen === 'banana_imagen3' ? 'Imagen 3' : project.imageGen === 'whisk' ? 'Whisk' : project.imageGen === 'none' ? 'Нет' : project.imageGen || 'Nano Banana Pro'}
                </div>
            </div>
        </div>
    `;
}

// ========== PROJECT EDITOR ==========
function renderProjectEditor(container, data) {
    const p = GW.projects[GW.activeProjectIndex] || getDefaultProject();

    // Миграция старых проектов: elevenlabs/google_tts → edge_tts, Charon → ru-RU-DmitryNeural
    if (p.voice === 'elevenlabs' || p.voice === 'google_tts') p.voice = 'edge_tts';
    if (p.voiceName && !p.voiceName.includes('-') && !p.voiceName.includes('Neural')) {
        p.voiceName = 'ru-RU-DmitryNeural';
    }
    if (!p.edgeLocale) p.edgeLocale = 'ru-RU';

    let html = `
        <div class="page-header">
            <div class="flex items-center gap-12">
                <button class="btn-icon" onclick="navigateTo('dashboard')">
                    <span class="material-icons-round">arrow_back</span>
                </button>
                <div>
                    <h1 class="page-title">Проект <span class="accent">#${GW.activeProjectIndex + 1}</span></h1>
                    <p class="page-subtitle">Настройки генерации видео</p>
                </div>
            </div>
        </div>

        <!-- Пресеты — компактная полоса -->
        <div style="display:flex; align-items:center; gap:10px; padding:8px 14px; margin-bottom:12px; background:var(--bg-card); border:1px solid var(--border); border-radius:10px;">
            <span class="material-icons-round" style="font-size:18px; color:var(--gold);">bookmark</span>
            <span style="font-size:13px; color:var(--text-secondary); white-space:nowrap;">Пресет:</span>
            <select class="form-select" id="projectPresetSelect" style="flex:1; min-width:120px; max-width:260px; padding:6px 10px; font-size:13px;">
                <option value="">Выбрать...</option>
            </select>
            <button class="btn-icon" onclick="loadProjectPreset()" title="Загрузить пресет" style="width:30px;height:30px;">
                <span class="material-icons-round" style="font-size:18px;">download</span>
            </button>
            <button class="btn-icon" onclick="saveProjectPresetDialog()" title="Сохранить как пресет" style="width:30px;height:30px;">
                <span class="material-icons-round" style="font-size:18px;">save</span>
            </button>
            <button class="btn-icon" onclick="deleteProjectPreset()" title="Удалить пресет" style="width:30px;height:30px;color:var(--danger);">
                <span class="material-icons-round" style="font-size:18px;">delete</span>
            </button>
        </div>

        <div class="settings-grid">
            <!-- Основные настройки -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">tune</span> Основные
                </div>
                <div class="form-group">
                    <label class="form-label">Тема видео ${helpIcon('Основа для генерации: AI создаст сценарий, изображения и видео по этой теме')}</label>
                    <input class="form-input" id="projTopic" placeholder="Например: Великие сражения Наполеона"
                           value="${escHtml(p.topic || '')}">
                </div>
                <div class="form-group">
                    <label class="form-label">Язык ${helpIcon('Язык сценария, озвучки и субтитров')}</label>
                    <select class="form-select" id="projLang">
                        ${getLanguageOptions(p.language)}
                    </select>
                </div>
                <div class="form-group">
                    <label class="form-label">Длительность видео ${helpIcon('Длина финального видео. Рекомендуем 5-15 минут.')}</label>
                    <div class="flex gap-8 mb-8" style="flex-wrap:wrap;">
                        <button class="btn btn-ghost btn-sm" onclick="document.getElementById('projDuration').value='0.5'" style="min-width:50px;">30с</button>
                        <button class="btn btn-ghost btn-sm" onclick="document.getElementById('projDuration').value='1'" style="min-width:50px;">1м</button>
                        <button class="btn btn-ghost btn-sm" onclick="document.getElementById('projDuration').value='5'" style="min-width:50px;">5м</button>
                        <button class="btn btn-ghost btn-sm" onclick="document.getElementById('projDuration').value='10'" style="min-width:50px;">10м</button>
                        <button class="btn btn-ghost btn-sm" onclick="document.getElementById('projDuration').value='15'" style="min-width:50px;">15м</button>
                        <button class="btn btn-ghost btn-sm" onclick="document.getElementById('projDuration').value='30'" style="min-width:50px;">30м</button>
                        <button class="btn btn-ghost btn-sm" onclick="document.getElementById('projDuration').value='60'" style="min-width:50px;">60м</button>
                    </div>
                    <input type="number" class="form-input" id="projDuration" min="0.5" max="60" step="0.5" value="${p.duration || 1}" oninput="updateSceneCalc()">
                    <p style="font-size:10px; color:var(--text-tertiary); margin-top:4px;">Введите длительность в минутах (0.5–60)</p>
                </div>
                <!-- Смена кадров -->
                <div class="form-group" style="margin-top:8px;">
                    <label class="form-label" style="display:flex;align-items:center;gap:6px;">
                        <span class="material-icons-round" style="font-size:16px;color:#f59e0b;">warning</span>
                        Смена кадров ${helpIcon('Контролируйте количество изображений на видео. По умолчанию — по сценарию (1 изображение на абзац). В кастомном режиме выберите своё количество или интервал.')}
                    </label>
                    <select class="form-select" id="projSceneMode" onchange="onSceneModeChange()">
                        <option value="default" ${!p.sceneMode || p.sceneMode === 'default' ? 'selected' : ''}>По умолчанию (по сценарию)</option>
                        <option value="custom" ${p.sceneMode === 'custom' ? 'selected' : ''}>Кастом</option>
                    </select>
                    <p style="font-size:10px; color:#f59e0b; margin-top:2px;">⚠️ Для опытных пользователей</p>
                    <div id="projSceneCustomBlock" style="${p.sceneMode === 'custom' ? '' : 'display:none'}; margin-top:8px;">
                        <div style="display:flex; gap:12px; margin-bottom:8px;">
                            <label style="display:flex;align-items:center;gap:4px;cursor:pointer;font-size:12px;">
                                <input type="radio" name="projSceneType" value="count" ${!p.sceneCustomType || p.sceneCustomType === 'count' ? 'checked' : ''} onchange="onSceneTypeChange()"> По количеству
                            </label>
                            <label style="display:flex;align-items:center;gap:4px;cursor:pointer;font-size:12px;">
                                <input type="radio" name="projSceneType" value="interval" ${p.sceneCustomType === 'interval' ? 'checked' : ''} onchange="onSceneTypeChange()"> По интервалу (сек)
                            </label>
                        </div>
                        <input type="number" class="form-input" id="projSceneValue" min="1" step="1"
                            value="${p.sceneCustomValue || 5}"
                            placeholder="${!p.sceneCustomType || p.sceneCustomType === 'count' ? 'Кол-во изображений' : 'Секунд на кадр'}"
                            oninput="onSceneValueChange()">
                        <p id="projSceneCalc" style="font-size:11px; color:var(--gold); margin-top:4px;"></p>
                    </div>
                </div>
                <div class="form-group">
                    <label class="form-label">Формат видео ${helpIcon('16:9 — стандартное видео. 9:16 — Shorts/Reels.')}</label>
                    <select class="form-select" id="projAspect">
                        <option value="16:9" ${p.aspectRatio == '16:9' || !p.aspectRatio ? 'selected' : ''}>🖥️ 16:9 (YouTube)</option>
                        <option value="9:16" ${p.aspectRatio == '9:16' ? 'selected' : ''}>📱 9:16 (Shorts)</option>
                    </select>
                </div>
            </div>

            <!-- Озвучка -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">record_voice_over</span> Озвучка
                </div>
                <div class="form-group" style="display:flex;align-items:center;gap:10px;">
                    <div class="toggle ${p.ttsEnabled !== false ? 'active' : ''}" id="projTtsToggle"
                         role="switch" aria-checked="${p.ttsEnabled !== false}"
                         onclick="onTtsToggle()"></div>
                    <label class="form-label" style="margin:0;cursor:pointer;" onclick="onTtsToggle()">Озвучка ${helpIcon('Включить/выключить генерацию озвучки. Без озвучки — только картинки/видео + фоновая музыка.')}</label>
                </div>
                <div id="ttsSettingsBlock" style="${p.ttsEnabled !== false ? '' : 'display:none'}">
                <div class="form-group">
                    <label class="form-label">Движок озвучки ${helpIcon('Edge TTS — бесплатно, Microsoft. ElevenLabs API — по ключу, высокое качество')}</label>
                    <select class="form-select" id="projVoice" onchange="onVoiceEngineChange()">
                        <option value="edge_tts" ${p.voice == 'edge_tts' || !p.voice ? 'selected' : ''}>Edge TTS (бесплатно)</option>
                        <option value="voicer_api" ${p.voice == 'voicer_api' ? 'selected' : ''}>ElevenLabs API</option>
                        <option value="yoyo_api" ${p.voice == 'yoyo_api' ? 'selected' : ''}>ElevenLabs API #2 (YO-YO)</option>
                        <option value="voicer_mat3u" ${p.voice == 'voicer_mat3u' ? 'selected' : ''}>ElevenLabs API #3 (Voicer mat3u)</option>
                        <option value="elevenlabs_web" ${p.voice == 'elevenlabs_web' ? 'selected' : ''}>ElevenLabs Web (свой аккаунт)</option>
                    </select>
                    <p style="font-size:10px; color:var(--text-tertiary); margin-top:4px;">Edge TTS — бесплатно (Microsoft) · ElevenLabs API / #2 / #3 — по ключу · ElevenLabs Web — свой аккаунт (FREE: 10k символов/мес)</p>
                    <p id="voicerHint" style="font-size:10px; color:#10B981; margin-top:2px; display:${p.voice == 'voicer_api' ? '' : 'none'}">💡 Настройте API-ключ и шаблон: Настройки → ElevenLabs API</p>
                    <p id="yoyoHint" style="font-size:10px; color:#10B981; margin-top:2px; display:${p.voice == 'yoyo_api' ? '' : 'none'}">💡 Настройте API-ключ и шаблон: Настройки → ElevenLabs API #2</p>
                    <p id="voicerMat3uHint" style="font-size:10px; color:#10B981; margin-top:2px; display:${p.voice == 'voicer_mat3u' ? '' : 'none'}">💡 Настройте API-ключ и голос: Настройки → ElevenLabs API #3</p>
                    <p id="elevenWebHint" style="font-size:10px; color:#10B981; margin-top:2px; display:${p.voice == 'elevenlabs_web' ? '' : 'none'}">💡 Войдите в свой аккаунт ElevenLabs: Настройки → ElevenLabs (Web). FREE: 10 000 символов/мес.</p>
                </div>
                <div class="form-group" id="edgeTtsLocaleGroup" style="${p.voice == 'edge_tts' || !p.voice ? '' : 'display:none'}">
                    <label class="form-label">Язык озвучки ${helpIcon('322 голоса на 142 языка. Выберите язык, затем голос.')}</label>
                    <select class="form-select" id="projEdgeLocale" onchange="onEdgeLocaleChange()">
                        <option value="ru-RU" ${(p.edgeLocale || 'ru-RU') == 'ru-RU' ? 'selected' : ''}>Русский</option>
                    </select>
                </div>
                <div class="form-group voice-picker-group" id="voicePickerGroup" style="${p.voice == 'edge_tts' || !p.voice ? '' : 'display:none'}">
                    <label class="form-label">Голос ${helpIcon('Голоса Edge TTS для выбранного языка')}</label>
                    <div class="voice-picker">
                        <select class="form-select" id="projVoiceName" style="flex:1" onchange="autoSaveProject()">
                            <option value="${p.voiceName || 'ru-RU-DmitryNeural'}" selected>${p.voiceName || 'Dmitry'}</option>
                        </select>
                        <button class="btn-voice-preview" onclick="previewVoice()" title="Прослушать голос">
                            <span class="material-icons-round">volume_up</span>
                        </button>
                    </div>
                </div>
                <div class="form-group" id="voicerPickerGroup" style="${p.voice == 'voicer_api' ? '' : 'display:none'}">
                    <label class="form-label">Шаблон ElevenLabs ${helpIcon('Голос для озвучки видео через ElevenLabs API.')}</label>
                    <select class="form-select" id="projVoicerTemplate" onchange="autoSaveProject()">
                        <option value="">Голос не выбран</option>
                    </select>
                    <button class="btn btn-sm" onclick="loadVoicerTemplatesProject()" style="margin-top:4px; font-size:11px;">Загрузить шаблоны</button>
                </div>
                <div class="form-group" id="yoyoPickerGroup" style="${p.voice == 'yoyo_api' ? '' : 'display:none'}">
                    <label class="form-label">Шаблон ElevenLabs #2 ${helpIcon('Голос для озвучки видео через YO-YO ElevenLabs API.')}</label>
                    <select class="form-select" id="projYoyoTemplate" onchange="autoSaveProject()">
                        <option value="">Голос не выбран</option>
                    </select>
                    <button class="btn btn-sm" onclick="loadYoyoTemplatesProject()" style="margin-top:4px; font-size:11px;">Загрузить шаблоны</button>
                </div>
                <div class="form-group" id="voicerMat3uPickerGroup" style="${p.voice == 'voicer_mat3u' ? '' : 'display:none'}">
                    <label class="form-label">Голос ${helpIcon('Голос Voicer mat3u (ElevenLabs #3). Для русских видео берите 🇷🇺-голоса.')}</label>
                    <div style="display:flex; gap:8px;">
                        <select class="form-select" id="projVoicerMat3uVoice" style="flex:1;" onchange="autoSaveProject()"></select>
                        <button type="button" class="btn btn-sm" style="height:36px; padding:0 12px;" onclick="playVoicerMat3uPreview('projVoicerMat3uVoice')">🔊 Прослушать</button>
                    </div>
                </div>
                <div class="form-group" id="elevenWebPickerGroup" style="${p.voice == 'elevenlabs_web' ? '' : 'display:none'}">
                    <label class="form-label">Голос ElevenLabs ${helpIcon('Голос из вашей библиотеки. Откройте Voice Library в Настройках, чтобы добавить новые.')}</label>
                    <div style="display:flex; gap:8px;">
                        <select class="form-select" id="projElevenWebVoice" style="flex:1;" onchange="autoSaveProject && autoSaveProject(); syncElevenWebVoiceToSettings(this.value)">
                            <option value="">— выберите голос —</option>
                        </select>
                        <button type="button" class="btn btn-sm" style="height:36px; padding:0 12px;" onclick="elevenWebRefreshStatus()" title="Обновить голоса и баланс">🔄</button>
                        <button type="button" class="btn btn-sm" style="height:36px; padding:0 12px;" onclick="openElevenWebLibrary()">📚 Библиотека</button>
                        <button type="button" class="btn btn-sm" style="height:36px; padding:0 12px;" onclick="playElevenWebPreview('projElevenWebVoice')">🔊</button>
                    </div>
                    <p class="elevenWebQuotaText" style="font-size:11px; color:var(--text-tertiary); margin-top:4px;">📊 Нажмите 🔄, чтобы загрузить баланс</p>
                    <p id="elevenWebPickerHint" style="font-size:10px; color:var(--text-tertiary); margin-top:4px;"></p>
                </div>
                <div class="form-group" id="ttsUnifiedGroup" style="${['voicer_api','yoyo_api','voicer_mat3u','elevenlabs_web'].includes(p.voice) ? '' : 'display:none'}">
                    <div style="display:flex;align-items:center;gap:10px;">
                        <div class="toggle ${p.ttsUnifiedMode ? 'active' : ''}" id="projTtsUnifiedToggle"
                             role="switch" aria-checked="${p.ttsUnifiedMode ? 'true' : 'false'}"
                             onclick="onTtsUnifiedToggle()"></div>
                        <label class="form-label" style="margin:0;cursor:pointer;" onclick="onTtsUnifiedToggle()">🎙️ Цельная озвучка (плавный голос) ${helpIcon('Один запрос на весь сценарий вместо отдельных сцен. Голос звучит ровнее и живее (правильное дыхание, интонация). Нарезка по сценам делается автоматически по паузам.')}</label>
                    </div>
                    <p style="font-size:10px; color:var(--text-tertiary); margin-top:4px;">⚠️ Работает только для ElevenLabs-провайдеров. При фейле нарезки — fallback на per-scene.</p>
                </div>
                </div><!-- /ttsSettingsBlock -->
            </div>

            <!-- Изображения -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">image</span> Изображения
                </div>
                <div class="form-group">
                    <label class="form-label">Генератор изображений ${helpIcon('Nano Banana Pro — быстрая, стандарт. Nano Banana 2 — медленнее, детальнее. Whisk — стилизация')}</label>
                    <select class="form-select" id="projImageGen" onchange="onImageGenChange()">
                        <option value="banana_gem_pix_2" ${p.imageGen === 'banana_gem_pix_2' || p.imageGen === 'vertex' || !p.imageGen ? 'selected' : ''}>Nano Banana Pro</option>
                            <option value="banana_narwhal" ${p.imageGen === 'banana_narwhal' ? 'selected' : ''}>Nano Banana 2</option>
                            <option value="whisk" ${p.imageGen === 'whisk' ? 'selected' : ''}>Whisk (Style Transfer)</option>
                    </select>
                </div>
                <div class="form-group">
                    <label class="form-label">Стиль изображений ${helpIcon('Дополнение к промпту для всех сцен: realistic, anime, oil painting и т.д.')}</label>
                    <input class="form-input" id="projImageStyle" placeholder="Realistic, cinematic, high quality"
                           value="${escHtml(p.imageStyle || '')}">
                </div>
                <div class="form-group" id="sequentialImagesGroup">
                    <div class="toggle-wrapper">
                        <div class="toggle ${p.sequentialImages ? 'active' : ''}" id="togSequentialImages" role="switch" aria-checked="${!!p.sequentialImages}"
                             onclick="toggleSequentialImages(this)"></div>
                        <span class="toggle-label">Последовательная генерация</span>
                    </div>
                    <p style="font-size:10px;color:var(--text-secondary);margin:2px 0 0 44px;">
                        1 → 2 → 3 → 4 (каждое следующее от предыдущего)
                    </p>
                </div>
                <div class="form-group" id="refImagesGroup" style="display:${p.sequentialImages ? 'none' : ''}">
                    <div id="refImagesGrid"></div>
                    <div id="whiskRefContainer" style="display:none;"></div>
                </div>
            </div>

            <!-- Видео & Эффекты -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">videocam</span> AI Видео & Эффекты
                </div>
                <div class="setting-row" style="margin-bottom:10px">
                    <span class="setting-label">Режим генерации ${helpIcon('Turbo — максимальная скорость (4 параллельно). Normal — баланс (3 параллельно). Safe — стабильность (2 параллельно, больше пауз)')}</span>
                    <select class="form-select" id="projGenerationMode" onchange="updateProjectField('generationMode', this.value)" style="width:160px;padding:4px 8px;font-size:13px;">
                        <option value="turbo" ${p.generationMode === 'turbo' ? 'selected' : ''}>TURBO</option>
                        <option value="normal" ${p.generationMode !== 'safe' && p.generationMode !== 'turbo' ? 'selected' : ''}>NORMAL</option>
                        <option value="safe" ${p.generationMode === 'safe' ? 'selected' : ''}>SAFE</option>
                    </select>
                </div>
                <p id="generationModeHint" style="font-size:10px; color:var(--text-tertiary); margin:-6px 0 10px 0;">
                    ${p.generationMode === 'turbo' ? 'Максимальная скорость. 4 промпта параллельно.' : p.generationMode === 'safe' ? 'Максимальная стабильность. 2 промпта параллельно, больше пауз.' : 'Баланс скорости и стабильности. 3 промпта параллельно.'}
                </p>
                <div class="setting-row" id="veoSettingRow">
                    <span class="setting-label">🎬 Veo 3.1 (Image-to-Video) ${helpIcon('Image-to-Video. PRO-функция. Без Veo — слайдшоу с Ken Burns')} <span id="veoProLabel" style="display:none; font-size:10px; color:var(--gold); margin-left:4px;">PRO</span></span>
                    <div class="toggle ${p.useVeo ? 'active' : ''}" id="togVeo" onclick="toggleVeo(this)"></div>
                </div>
                ${renderVeoModelTierSelect({
                    groupId: 'veoModelTierGroup',
                    selectId: 'projVeoModelTier',
                    currentValue: p.veoModelTier,
                    onchange: "updateProjectField('veoModelTier', this.value)",
                    visible: !!p.useVeo
                })}
                <div class="form-group" id="veoStartFrameGroup" style="margin-left:20px;display:${p.useVeo ? '' : 'none'};">
                    <div class="toggle-wrapper">
                        <div class="toggle ${p.veoStartFrame ? 'active' : ''}"
                             id="togVeoStartFrame" role="switch" aria-checked="${!!p.veoStartFrame}"
                             onclick="toggleVeoStartFrame(this)"></div>
                        <span class="toggle-label">Анимация от первого кадра (Start)</span>
                    </div>
                    <p style="font-size:10px;color:var(--text-secondary);margin:2px 0 0 44px;">
                        Картинка идёт первым кадром видео (i2v Start), а не в «ингредиенты». Работает и на 0-кредитном Lite.
                    </p>
                </div>
                <div class="form-group" id="pairedVeoGroup" style="margin-left:20px;display:${p.useVeo ? '' : 'none'};">
                    <div class="toggle-wrapper">
                        <div class="toggle ${p.pairedVeoFrames ? 'active' : ''} ${!window._isPro && !window._isFarmOwner ? 'disabled' : ''}"
                             id="togPairedVeoFrames" role="switch" aria-checked="${!!p.pairedVeoFrames}"
                             style="${!window._isPro && !window._isFarmOwner ? 'opacity:0.4;cursor:not-allowed;' : ''}"
                             onclick="togglePairedVeoFrames(this)"></div>
                        <span class="toggle-label">Парные кадры (Start + End)</span>
                        ${!window._isPro && !window._isFarmOwner ? '<span style="font-size:10px;color:var(--gold);margin-left:4px;">Pro</span>' : ''}
                    </div>
                    <p style="font-size:10px;color:var(--text-secondary);margin:2px 0 0 44px;">
                        [1+2] → видео, [3+4] → видео, [5+6] → видео
                    </p>
                </div>
                <div class="animation-section" id="projAnimationSection" style="display:none;">
                    <h4>Анимация</h4>
                    <label for="projVideoPercentage">Сколько видео из всех сцен:</label>
                    <div class="animation-slider-row">
                        <input type="range" id="projVideoPercentage" min="0" max="100" step="5" value="${p.videoPercentage ?? 100}">
                        <output id="projVideoPercentageValue">${p.videoPercentage ?? 100}%</output>
                    </div>
                    <fieldset class="distribution-radios">
                        <legend>Распределение:</legend>
                        <label>
                            <input type="radio" name="projVideoDistribution" value="equal" ${(p.videoDistribution ?? 'gradient') === 'equal' ? 'checked' : ''}>
                            Равномерно
                            <span class="hint" title="Видео и фото чередуются через равные интервалы">?</span>
                        </label>
                        <label>
                            <input type="radio" name="projVideoDistribution" value="front" ${(p.videoDistribution ?? 'gradient') === 'front' ? 'checked' : ''}>
                            В начале (резко)
                            <span class="hint" title="Сначала только видео, потом только фото">?</span>
                        </label>
                        <label>
                            <input type="radio" name="projVideoDistribution" value="gradient" ${(p.videoDistribution ?? 'gradient') === 'gradient' ? 'checked' : ''}>
                            Затухание (плавно)
                            <span class="hint" title="Плотно вначале, всё реже к концу">?</span>
                        </label>
                    </fieldset>
                    <div class="animation-preview" id="projAnimationPreview"></div>
                    <div class="animation-estimate" id="projAnimationEstimate"></div>
                </div>
                <div class="setting-row">
                    <span class="setting-label">📷 Ken Burns эффект ${helpIcon('Плавный зум и панорамирование на фото. Работает когда Veo выключен')}</span>
                    <div class="toggle ${p.kenBurns !== false ? 'active' : ''}" id="togKenBurns" onclick="toggleSetting(this, 'kenBurns')"></div>
                </div>
                <div class="setting-row">
                    <span class="setting-label">🕊 Fade Transitions ${helpIcon('Плавные переходы затухания между сценами')}</span>
                    <div class="toggle ${p.fadeTransitions ? 'active' : ''}" id="togFade" onclick="toggleSetting(this, 'fadeTransitions')"></div>
                </div>
                <div class="setting-row">
                    <span class="setting-label">🔊 Audio Normalize ${helpIcon('Выравнивает громкость всех аудиодорожек')}</span>
                    <div class="toggle ${p.normalizeAudio ? 'active' : ''}" id="togNormalize" onclick="toggleSetting(this, 'normalizeAudio')"></div>
                </div>
                <div class="setting-row">
                    <span class="setting-label">🔊 Two Track Audio (Dual) ${helpIcon('Профессиональная функция: разделяет звук видео и озвучку на 2 дорожки для монтажа. Озвучка НЕ слышна при обычном воспроизведении — только в монтажных программах (DaVinci, Premiere Pro).')}</span>
                    <div class="toggle ${p.dualAudioTracks ? 'active' : ''}" id="togDualAudio" onclick="confirmDualAudio(this, 'dualAudioTracks', false)"></div>
                </div>
                <div class="form-group" style="margin-top:8px;">
                    <label class="form-label">🔇 Удаление тишины ${helpIcon('Off рекомендуется. Aggressive может обрезать нужные паузы')}</label>
                    <select class="form-select" id="projSilenceRemoval">
                        <option value="Off" ${p.silenceRemoval == 'Off' || !p.silenceRemoval ? 'selected' : ''}>Выкл (рекомендуется)</option>
                        <option value="Soft" ${p.silenceRemoval == 'Soft' ? 'selected' : ''}>Мягко</option>
                        <option value="Balanced" ${p.silenceRemoval == 'Balanced' ? 'selected' : ''}>Сбалансированно</option>
                        <option value="Aggressive" ${p.silenceRemoval == 'Aggressive' ? 'selected' : ''}>Агрессивно</option>
                    </select>
                </div>
                <div class="form-group" style="margin-top:8px;">
                    <label class="form-label">🎬 Качество видео ${helpIcon('Быстрый — превью. Стандарт — 1080p 30fps. Высокое — 60fps. Ультра — макс')}</label>
                    <select class="form-select" id="projVideoQuality">
                        <option value="fast" ${p.videoQuality == 'fast' ? 'selected' : ''}>⚡ Быстрый (превью)</option>
                        <option value="standard" ${p.videoQuality == 'standard' || !p.videoQuality ? 'selected' : ''}>📺 Стандарт (1080p 30fps)</option>
                        <option value="high" ${p.videoQuality == 'high' ? 'selected' : ''}>🎥 Высокое (1080p 60fps)</option>
                        <option value="ultra" ${p.videoQuality == 'ultra' ? 'selected' : ''}>💎 Ультра (макс. качество)</option>
                    </select>
                    <p style="font-size:10px; color:var(--text-tertiary); margin-top:4px;">Влияет на CRF, битрейт, FPS и скорость кодирования</p>
                </div>
            </div>

            <!-- Фоновая музыка -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">music_note</span> Фоновая музыка
                </div>
                <div class="form-group">
                    <div class="flex" style="justify-content:space-between; align-items:center; margin-bottom:6px;">
                        <label>🎵 Фоновая музыка</label>
                        <div class="flex gap-4">
                            <button onclick="selectMusicFolder()" class="btn btn-sm btn-outline" title="Выбрать папку">📂</button>
                        </div>
                    </div>
                    <div id="musicQueueList" style="max-height:160px; overflow-y:auto; margin-bottom:6px;"></div>
                    <div class="flex gap-4" style="align-items:center;">
                        <select id="musicAddSelect" class="form-select" style="flex:1; height:28px; font-size:11px;"></select>
                        <button onclick="addMusicTrack()" class="btn btn-sm btn-primary" title="Добавить трек">+</button>
                    </div>
                    <div class="flex gap-4" style="align-items:center; margin-top:6px;">
                        <label style="font-size:11px; white-space:nowrap;">🔊 Громкость</label>
                        <input type="number" id="projMusicVol" class="form-input" value="${p.musicVol || 0.1}"
                               min="0.01" max="1" step="0.01" style="width:60px; height:28px; font-size:11px;">
                    </div>
                    <div style="font-size:10px; color:var(--text-muted); margin-top:4px;">
                        Треки играют по порядку. Если видео длиннее — зацикливаются.
                    </div>
                </div>
            </div>

            <!-- Субтитры -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">subtitles</span> Субтитры
                </div>
                <div class="setting-row">
                    <span class="setting-label">Включить субтитры ${helpIcon('Вкл/выкл. Настройте стиль во вкладке Субтитры')}</span>
                    <div class="toggle ${p.subtitles !== false ? 'active' : ''}" id="togSubs" onclick="toggleSetting(this, 'subtitles')"></div>
                </div>
                <button class="btn btn-ghost btn-sm btn-block mt-8" onclick="navigateTo('subtitles')">
                    <span class="material-icons-round" style="font-size:16px;">tune</span> Настроить стиль субтитров
                </button>
            </div>

            <!-- Контент -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">auto_awesome</span> Контент
                </div>
                <div id="scriptStatusBadge" style="padding:10px 14px; margin-bottom:12px; border-radius:10px; font-size:13px; font-weight:600; ${
            p.scriptData && (p.scriptData.scriptText || p.scriptData.whiskPrompts) ?
            'background:rgba(212,175,55,0.1); border:1px solid rgba(212,175,55,0.3); color:var(--gold);' :
            'background:rgba(96,165,250,0.1); border:1px solid rgba(96,165,250,0.3); color:#60A5FA;'
        }">
                    ${p.scriptData && (p.scriptData.scriptText || p.scriptData.whiskPrompts) ?
            '📝 Режим: <b>Custom</b> — ' + ((p.scriptData.scriptText && p.scriptData.scriptText.trim()) ? p.scriptData.scriptText.split(/\n\s*\n/).filter(s => s.trim()).length : (p.scriptData.whiskPrompts || '').split('\n').filter(s => s.trim()).length) + ' сцен' :
            '🤖 Режим: <b>Auto</b> — AI сгенерирует сценарий по теме'
        }
                </div>
                <!-- Script preset selector -->
                <div style="display:flex; align-items:center; gap:8px; margin-bottom:12px;">
                    <select class="form-select" id="projScriptPresetSelect" onchange="onProjScriptPresetChange()" style="flex:1; padding:6px 10px; font-size:13px;">
                        <option value="">Сценарий: Авто (по теме)</option>
                    </select>
                    ${p.scriptData && (p.scriptData.scriptText || p.scriptData.whiskPrompts) ?
            '<button class="btn-icon" onclick="clearProjectScriptData()" title="Сбросить на Авто" style="width:30px;height:30px;color:var(--danger);"><span class="material-icons-round" style="font-size:18px;">close</span></button>' : ''}
                </div>
                <button class="btn btn-ghost btn-block mb-8" onclick="navigateTo('script')">
                    <span class="material-icons-round" style="font-size:16px;">description</span> Настроить сценарий
                </button>
                <button class="btn btn-ghost btn-block mb-8" onclick="aiAutofill()">
                    <span class="material-icons-round" style="font-size:16px;">auto_awesome</span> AI Автозаполнение ${helpIcon('AI заполнит пустые поля проекта на основе темы (через Gemini)')}
                </button>
                <button class="btn btn-ghost btn-block" onclick="aiImprove()">
                    <span class="material-icons-round" style="font-size:16px;">psychology</span> AI Улучшение ${helpIcon('AI оптимизирует существующие настройки для лучшего результата')}
                </button>
            </div>
        </div>

        <div class="glow-line"></div>

        <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:8px;">
            <div style="font-size:12px; padding:4px 10px; border-radius:6px; ${
                p.scriptData && (p.scriptData.scriptText || p.scriptData.whiskPrompts) ?
                'background:rgba(212,175,55,0.15); color:var(--gold);' :
                'background:rgba(96,165,250,0.15); color:#60A5FA;'
            }">
                ${p.scriptData && (p.scriptData.scriptText || p.scriptData.whiskPrompts) ? '📝 Custom сценарий' : '🤖 Авто-сценарий'}
            </div>
        </div>

        <div class="flex gap-12" style="justify-content:flex-end;">
            <button class="btn btn-ghost" onclick="saveProject(); navigateTo('dashboard')">
                <span class="material-icons-round" style="font-size:16px;">save</span> Сохранить
            </button>
            <button class="btn btn-gold" onclick="saveProject(); startGeneration()">
                <span class="material-icons-round" style="font-size:16px;">bolt</span> Генерировать видео
            </button>
        </div>
    `;
    container.innerHTML = html;

    // Lock Veo toggle for Standard users
    updateVeoToggle();

    // Wire Animation section listeners + MutationObserver on togVeo
    // (must be called after DOM is rendered so togVeo and section exist)
    wireAnimationSection('proj');

    // Render reference images grid
    updateRefImageSlots();

    // Load music options
    loadAvailableMusic(); loadMusicQueue(p);
    // Load project presets
    loadProjectPresetsList();
    // Load script presets into project-level selector
    loadProjScriptPresetsList();
    // Auto-load Voicer templates if voice is voicer_api
    if (p.voice === 'voicer_api' && GW.config.voicer_api_key) {
        loadVoicerTemplatesProject(true);
    }
    // Auto-load YO-YO templates if voice is yoyo_api
    if (p.voice === 'yoyo_api' && GW.config.yoyo_api_key) {
        loadYoyoTemplatesProject(true);
    }
    // Auto-load Edge TTS voices
    if (p.voice === 'edge_tts' || !p.voice) {
        loadEdgeTtsVoices(p.edgeLocale || 'ru-RU');
    }
    // Auto-load Voicer mat3u (ElevenLabs #3) voices
    if (p.voice === 'voicer_mat3u') {
        loadVoicerMat3uVoicesProject();
    }
    // Auto-load ElevenLabs Web voices + статус/баланс при открытии проекта.
    // Fix: раньше голоса грузились только из onVoiceEngineChange (onchange-handler),
    // который не срабатывает при открытии существующего проекта → dropdown был пустой.
    if (p.voice === 'elevenlabs_web' && typeof loadMyElevenWebVoices === 'function') {
        loadMyElevenWebVoices('projElevenWebVoice');
        try { elevenWebRefreshStatus(); } catch (e) {}
    }
}

// ========== SCRIPT PRESET IN PROJECT TAB ==========

async function loadProjScriptPresetsList() {
    try {
        const raw = await pyApi('get_script_presets');
        if (raw) {
            GW._scriptPresetsCache = JSON.parse(raw);
            const select = document.getElementById('projScriptPresetSelect');
            if (select) {
                const names = Object.keys(GW._scriptPresetsCache);
                const p = GW.projects[GW.activeProjectIndex] || {};
                const hasCustom = !!(p.scriptData && ((p.scriptData.scriptText && p.scriptData.scriptText.trim()) || (p.scriptData.whiskPrompts && p.scriptData.whiskPrompts.trim())));

                // Find currently loaded preset name (match by scriptText content)
                let currentPresetName = '';
                if (hasCustom && p.scriptData) {
                    for (const [name, preset] of Object.entries(GW._scriptPresetsCache)) {
                        if (preset.scriptText && p.scriptData.scriptText &&
                            preset.scriptText.trim() === p.scriptData.scriptText.trim()) {
                            currentPresetName = name;
                            break;
                        }
                    }
                }

                select.innerHTML = '<option value="">' + (hasCustom && !currentPresetName ? 'Custom (редактировано)' : 'Сценарий: Авто (по теме)') + '</option>' +
                    names.map(n => {
                        const preset = GW._scriptPresetsCache[n];
                        const sceneCount = preset.whiskPrompts ? preset.whiskPrompts.split('\n').filter(s => s.trim()).length : 0;
                        return `<option value="${escHtml(n)}" ${n === currentPresetName ? 'selected' : ''}>${escHtml(n)} (${sceneCount} сцен)</option>`;
                    }).join('');
            }
        }
    } catch (e) {
        if (DEBUG) console.error('Failed to load script presets for project:', e);
    }
}

function onProjScriptPresetChange() {
    const select = document.getElementById('projScriptPresetSelect');
    if (!select) return;
    const name = select.value;
    const p = GW.projects[GW.activeProjectIndex];
    if (!p) return;

    if (!name) {
        // User selected "Auto" — clear custom script data
        clearProjectScriptData(true);
        return;
    }

    const preset = GW._scriptPresetsCache[name];
    if (!preset) {
        showToast('Пресет не найден', 'error');
        return;
    }

    // Load preset into project's scriptData
    p.scriptData = {
        autoInstructions: preset.autoInstructions || '',
        autoScriptText: preset.autoScriptText || '',
        autoScriptDuration: preset.autoScriptDuration || '',
        autoScriptSceneMode: preset.autoScriptSceneMode || '',
        autoScriptSceneValue: preset.autoScriptSceneValue || '',
        scriptText: preset.scriptText || '',
        whiskPrompts: preset.whiskPrompts || '',
        videoPrompts: preset.videoPrompts || ''
    };
    persistProjects();

    // Re-render project editor to update badge and preset selector
    const container = document.getElementById('contentArea');
    if (container) renderProjectEditor(container, {});
    showToast(`📂 Сценарий "${name}" применён`, 'success');
}

function clearProjectScriptData(silent) {
    const p = GW.projects[GW.activeProjectIndex];
    if (!p) return;

    p.scriptData = {
        autoInstructions: '', autoScriptText: '', autoScriptDuration: '', autoScriptSceneMode: '', autoScriptSceneValue: '', scriptText: '', whiskPrompts: '', videoPrompts: ''
    };
    persistProjects();

    // Re-render project editor to update badge
    const container = document.getElementById('contentArea');
    if (container) renderProjectEditor(container, {});
    if (!silent) showToast('Сценарий сброшен на Авто', 'success');
}

// ========== SCRIPT MODE ==========
function renderScriptMode(container) {
    const p = GW.projects[GW.activeProjectIndex] || {};
    const scriptData = p.scriptData || {};
    const hasCustom = !!((scriptData.scriptText && scriptData.scriptText.trim()) || (scriptData.whiskPrompts && scriptData.whiskPrompts.trim()));

    let html = `
        <div class="page-header">
            <h1 class="page-title"><span class="accent">📝 Сценарий</span></h1>
            <p class="page-subtitle">Auto режим или пользовательский сценарий</p>
        </div>

        <div class="tabs">
            <div class="tab ${hasCustom ? '' : 'active'}" data-tab="auto" onclick="switchScriptTab('auto', this)">🤖 Auto</div>
            <div class="tab ${hasCustom ? 'active' : ''}" data-tab="custom" onclick="switchScriptTab('custom', this)">✏️ Custom</div>
        </div>
        <p style="font-size:11px; color:var(--text-tertiary); margin:-4px 0 12px 0;">Auto — AI создаёт всё по теме (массовость). Custom — вы пишете текст и промпты (качество).</p>

        <div id="scriptAutoPanel" ${hasCustom ? 'class="hidden"' : ''}>
            <div class="card">
                <div class="card-title"><span class="material-icons-round">auto_awesome</span> Автоматический сценарий</div>
                <p style="font-size:12px; color:var(--text-secondary); margin:-4px 0 12px 0;">
                    Краткая тема — AI создаст сценарий. Подробный текст — AI разобьёт на сцены и создаст промпты. Чем подробнее — тем лучше.
                </p>

                <div class="form-group">
                    <label class="form-label">Тема / Сценарий *</label>
                    <textarea class="form-textarea" id="autoScriptText" rows="8"
                              placeholder="Опишите тему видео, сюжет или вставьте готовый сценарий..."
                              oninput="autoScriptUpdateCalc()">${escHtml(scriptData.autoScriptText || '')}</textarea>
                </div>

                <div style="display:flex; gap:16px; margin-bottom:16px;">
                    <div class="form-group" style="flex:1">
                        <label class="form-label">Длительность</label>
                        <select class="form-select" id="autoScriptDuration" onchange="autoScriptUpdateCalc()">
                            ${[1,2,3,5,10,15,20,30].map(v => `<option value="${v}" ${String(scriptData.autoScriptDuration || '3') === String(v) ? 'selected' : ''}>${v} мин</option>`).join('')}
                        </select>
                    </div>
                    <div class="form-group" style="flex:1">
                        <label class="form-label">Смена кадров</label>
                        <select class="form-select" id="autoScriptSceneMode" onchange="autoScriptSceneModeChange()">
                            <option value="interval" ${!scriptData.autoScriptSceneMode || scriptData.autoScriptSceneMode === 'interval' ? 'selected' : ''}>По интервалу (сек)</option>
                            <option value="count" ${scriptData.autoScriptSceneMode === 'count' ? 'selected' : ''}>По количеству</option>
                        </select>
                    </div>
                </div>

                <div id="autoScriptSceneValueBlock" style="margin-bottom:8px;">
                    <input type="number" class="form-input" id="autoScriptSceneValue" min="1" step="1"
                        value="${scriptData.autoScriptSceneValue || '5'}"
                        placeholder="${!scriptData.autoScriptSceneMode || scriptData.autoScriptSceneMode === 'interval' ? 'Секунд на кадр' : 'Количество изображений'}"
                        oninput="autoScriptUpdateCalc()"
                        style="margin-top:-8px;">
                </div>

                <div id="autoScriptCalcInfo" class="form-hint" style="margin:-8px 0 16px 0; font-size:12px; color:var(--text-secondary);">
                    Сцен: ~36 | Озвучка: ~12 слов/сцена
                </div>

                <!-- Style section -->
                <div class="form-group">
                    <label class="form-label">Стиль изображений</label>
                    <div class="auto-script-style-radios" style="display:flex; flex-direction:column; gap:8px; margin-bottom:12px;">
                        <label class="radio-label"><input type="radio" name="autoStyleMode" value="none" checked onchange="autoScriptStyleChanged()"> Без стиля (AI выберет)</label>
                        <label class="radio-label"><input type="radio" name="autoStyleMode" value="images" onchange="autoScriptStyleChanged()"> Загрузить скриншоты (до 3 шт)</label>
                        <label class="radio-label"><input type="radio" name="autoStyleMode" value="preset" onchange="autoScriptStyleChanged()"> Из сохранённых стилей</label>
                    </div>

                    <div id="autoStyleImagesBlock" class="hidden" style="margin-bottom:12px;">
                        <div id="autoStyleDropZone" class="style-drop-zone" onclick="autoScriptSelectImages()" ondragover="event.preventDefault(); this.classList.add('drag-over')" ondragleave="this.classList.remove('drag-over')" ondrop="autoScriptDropImages(event)">
                            <span class="material-icons-round" style="font-size:32px; color:var(--text-tertiary);">add_photo_alternate</span>
                            <span style="color:var(--text-secondary); font-size:12px;">Нажмите или перетащите изображения</span>
                        </div>
                        <div id="autoStyleImagePreviews" style="display:flex; gap:8px; margin-top:8px;"></div>
                    </div>

                    <div id="autoStylePresetBlock" class="hidden" style="margin-bottom:12px;">
                        <div style="display:flex; gap:8px; align-items:center;">
                            <select class="form-select" id="autoStylePresetSelect" style="flex:1"></select>
                            <button class="btn btn-sm btn-outline" onclick="deleteAutoStylePreset()" title="Удалить">🗑️</button>
                        </div>
                    </div>
                </div>

                <!-- Stepper (hidden until generation starts) -->
                <div id="autoScriptStepper" class="auto-script-stepper hidden">
                    <div class="stepper-step" data-step="1"><span class="step-icon">○</span> Сценарий</div>
                    <div class="stepper-divider">→</div>
                    <div class="stepper-step" data-step="2"><span class="step-icon">○</span> Стиль</div>
                    <div class="stepper-divider">→</div>
                    <div class="stepper-step" data-step="3"><span class="step-icon">○</span> Промпты</div>
                    <div class="stepper-divider step-4-only hidden">→</div>
                    <div class="stepper-step step-4-only hidden" data-step="4"><span class="step-icon">○</span> Видео</div>
                </div>

                <!-- Action buttons -->
                <div style="display:flex; gap:12px; margin-top:16px;">
                    <button class="btn btn-primary" id="autoScriptGenerateBtn" onclick="autoScriptGenerate()" style="flex:1;" disabled>
                        <span class="material-icons-round">auto_awesome</span> Сгенерировать сценарий
                    </button>
                    <button class="btn btn-danger hidden" id="autoScriptStopBtn" onclick="autoScriptStop()" style="flex:1;">
                        <span class="material-icons-round">stop</span> Остановить
                    </button>
                </div>
            </div>
        </div>

        <div id="scriptCustomPanel" ${hasCustom ? '' : 'class="hidden"'}>
            <div style="padding:10px 14px; margin-bottom:12px; border-radius:8px; background:rgba(212,175,55,0.1); border:1px solid rgba(212,175,55,0.2); font-size:12px; color:var(--text-secondary);">
                ⚠️ <b>Важно:</b> Кол-во строк в каждом поле должно совпадать!<br>
                Каждая строка = 1 сцена. Пустая строка между блоками = разделитель сцен в тексте.
            </div>

            <div class="card mb-16">
                <div class="card-title"><span class="material-icons-round">edit_note</span> Текст сценария (озвучка) ${helpIcon('Каждый блок = 1 сцена. Пустая строка = разделитель')}</div>
                <p style="font-size:12px; color:var(--text-tertiary); margin-bottom:12px;">
                    Каждый блок текста (разделённый пустой строкой) = 1 сцена
                </p>
                <textarea class="form-textarea" id="scriptText" rows="8" oninput="updateScriptCounters()"
                          placeholder="Сцена 1: текст озвучки...&#10;&#10;Сцена 2: текст озвучки...&#10;&#10;Сцена 3: текст озвучки...">${escHtml(scriptData.scriptText || '')}</textarea>
            </div>

            <div class="card mb-16">
                <div class="card-title"><span class="material-icons-round">image</span> Промпты для изображений ${helpIcon('1 строка = 1 промпт для 1 сцены. Количество = кол-во сцен')}</div>
                <p style="font-size:12px; color:var(--text-tertiary); margin-bottom:8px;">
                    1 строка = 1 промпт для 1 сцены. Кол-во строк должно = кол-ву сцен.
                </p>
                <textarea class="form-textarea" id="scriptWhiskPrompts" rows="6" oninput="updateScriptCounters()"
                          placeholder="Промпт для изображения сцены 1&#10;Промпт для изображения сцены 2&#10;Промпт для изображения сцены 3">${escHtml(scriptData.whiskPrompts || '')}</textarea>
            </div>

            <div class="card mb-16">
                <div class="card-title"><span class="material-icons-round">videocam</span> Промпты для видео (Veo 3.1) ${helpIcon('Оставьте пустым, если видео не нужно. Требует PRO')}</div>
                <p style="font-size:12px; color:var(--text-tertiary); margin-bottom:8px;">
                    1 строка = 1 промпт для 1 сцены. Оставьте пустым, если видео не нужно.
                </p>
                <textarea class="form-textarea" id="scriptVideoPrompts" rows="6" oninput="updateScriptCounters()"
                          placeholder="Промпт для видео сцены 1&#10;Промпт для видео сцены 2&#10;Промпт для видео сцены 3">${escHtml(scriptData.videoPrompts || '')}</textarea>
            </div>

            <div id="scriptCounters" style="padding:10px 14px; border-radius:8px; background:var(--bg-input); font-size:12px; color:var(--text-secondary); margin-bottom:12px;"></div>
        </div>


        <div class="card mb-16" style="padding:12px 16px;">
            <div class="card-title" style="margin-bottom:8px;"><span class="material-icons-round">bookmark</span> Пресеты сценария</div>
            <div class="flex gap-8" style="align-items:center; flex-wrap:wrap;">
                <select class="form-select" id="scriptPresetSelect" style="height:36px; font-size:13px; flex:1; min-width:200px; padding:6px 28px 6px 12px;">
                    <option value="">Выбрать пресет...</option>
                </select>
                <button class="btn btn-ghost btn-sm" onclick="loadScriptPreset()" title="Загрузить">
                    <span class="material-icons-round" style="font-size:16px;">download</span> Загрузить
                </button>
                <button class="btn btn-ghost btn-sm" onclick="refreshScriptPresets()" title="Обновить список пресетов">
                    <span class="material-icons-round" style="font-size:16px;">refresh</span>
                </button>
                <button class="btn btn-ghost btn-sm" onclick="saveScriptPresetDialog()" title="Сохранить как пресет">
                    <span class="material-icons-round" style="font-size:16px;">save</span> Сохранить
                </button>
                <button class="btn btn-ghost btn-sm" onclick="deleteScriptPreset()" title="Удалить" style="color:var(--danger);">
                    <span class="material-icons-round" style="font-size:16px;">delete</span>
                </button>
            </div>
        </div>

        <div class="glow-line"></div>
        <div class="flex gap-12" style="justify-content:flex-end;">
            <button class="btn btn-ghost" onclick="clearAllScriptFields()" style="color:var(--danger); margin-right:auto;">
                <span class="material-icons-round" style="font-size:16px;">delete_sweep</span> Очистить всё
            </button>
            <button class="btn btn-ghost" onclick="navigateTo('project')">
                <span class="material-icons-round" style="font-size:16px;">arrow_back</span> Назад
            </button>
            <button class="btn btn-gold" onclick="saveScriptData()">
                <span class="material-icons-round" style="font-size:16px;">save</span> Сохранить сценарий
            </button>
        </div>
    `;
    container.innerHTML = html;
    updateScriptCounters();
    // Load presets into dropdown
    loadScriptPresetsList();
    // Enable generate button if autoScriptText is pre-filled
    autoScriptUpdateCalc();
}

function switchScriptTab(tab, el) {
    document.querySelectorAll('.tabs .tab').forEach(t => t.classList.remove('active'));
    el.classList.add('active');
    document.getElementById('scriptAutoPanel').classList.toggle('hidden', tab !== 'auto');
    document.getElementById('scriptCustomPanel').classList.toggle('hidden', tab !== 'custom');
}

function autoScriptUpdateCalc() {
    const textEl = document.getElementById('autoScriptText');
    const durEl = document.getElementById('autoScriptDuration');
    const modeEl = document.getElementById('autoScriptSceneMode');
    const valueEl = document.getElementById('autoScriptSceneValue');
    const infoEl = document.getElementById('autoScriptCalcInfo');
    const genBtn = document.getElementById('autoScriptGenerateBtn');

    if (!durEl) return;

    const duration = parseInt(durEl.value) || 3;
    const sceneMode = modeEl ? modeEl.value : 'interval';
    const sceneValue = parseInt(valueEl?.value) || 5;
    const totalSec = duration * 60;

    let targetScenes;
    if (sceneMode === 'count') {
        targetScenes = Math.max(1, sceneValue);
    } else {
        targetScenes = Math.max(2, Math.floor(totalSec / Math.max(1, sceneValue)));
    }

    const wordsPerScene = Math.round((totalSec / targetScenes) * 2.5);

    if (infoEl) {
        if (sceneMode === 'count') {
            const secPerImage = Math.round(totalSec / targetScenes);
            infoEl.textContent = `Сцен: ${targetScenes} | ~${secPerImage} сек/кадр | Озвучка: ~${wordsPerScene} слов/сцена`;
        } else {
            infoEl.textContent = `Сцен: ~${targetScenes} | Озвучка: ~${wordsPerScene} слов/сцена`;
        }
    }

    if (genBtn) {
        genBtn.disabled = !(textEl && textEl.value.trim());
    }
}

function autoScriptSceneModeChange() {
    const mode = document.getElementById('autoScriptSceneMode')?.value || 'interval';
    const input = document.getElementById('autoScriptSceneValue');
    if (input) {
        input.placeholder = mode === 'count' ? 'Количество изображений' : 'Секунд на кадр';
        if (!input.value || input.value === '0') input.value = mode === 'count' ? '20' : '5';
    }
    autoScriptUpdateCalc();
}

function autoScriptStyleChanged() {
    const mode = document.querySelector('input[name="autoStyleMode"]:checked')?.value || 'none';
    const imagesBlock = document.getElementById('autoStyleImagesBlock');
    const presetBlock = document.getElementById('autoStylePresetBlock');

    if (imagesBlock) imagesBlock.classList.toggle('hidden', mode !== 'images');
    if (presetBlock) presetBlock.classList.toggle('hidden', mode !== 'preset');

    if (mode === 'preset') {
        loadAutoStylePresets();
    }
}

// _autoStylePresetsCache — moved to GW

async function loadAutoStylePresets() {
    try {
        const raw = await pyApi('get_style_presets');
        GW._autoStylePresetsCache = JSON.parse(raw || '{}');
        const sel = document.getElementById('autoStylePresetSelect');
        if (!sel) return;
        sel.innerHTML = '<option value="">Выберите стиль...</option>';
        for (const name of Object.keys(GW._autoStylePresetsCache)) {
            const opt = document.createElement('option');
            opt.value = name;
            opt.textContent = name;
            sel.appendChild(opt);
        }
    } catch (e) {
        console.error('Failed to load style presets:', e);
    }
}

async function deleteAutoStylePreset() {
    const sel = document.getElementById('autoStylePresetSelect');
    if (!sel || !sel.value) return;
    const name = sel.value;
    if (!confirm(`Удалить стиль "${name}"?`)) return;
    await pyApi('delete_style_preset', name);
    await loadAutoStylePresets();
    showToast(`Стиль "${name}" удалён`);
}

// _autoStyleImages — moved to GW

async function autoScriptSelectImages() {
    try {
        const raw = await pyApi('auto_script_upload_style_images');
        const paths = JSON.parse(raw || '[]');
        if (paths.length > 0) {
            GW._autoStyleImages = paths.slice(0, 3);
            renderAutoStylePreviews();
        }
    } catch (e) {
        console.error('Failed to select images:', e);
    }
}

function autoScriptDropImages(event) {
    event.preventDefault();
    event.currentTarget.classList.remove('drag-over');
    const files = event.dataTransfer?.files;
    if (!files || files.length === 0) return;
    const paths = [];
    for (let i = 0; i < Math.min(files.length, 3); i++) {
        if (files[i].path) paths.push(files[i].path);
    }
    if (paths.length > 0) {
        GW._autoStyleImages = paths;
        renderAutoStylePreviews();
    }
}

async function renderAutoStylePreviews() {
    const container = document.getElementById('autoStyleImagePreviews');
    if (!container) return;
    // file:// URLs are blocked by pywebview — use base64 data URIs
    const thumbs = [];
    for (let i = 0; i < GW._autoStyleImages.length; i++) {
        const p = GW._autoStyleImages[i];
        let src = '';
        try {
            src = await pyApi('get_file_base64', p) || '';
        } catch { /* ignore */ }
        const fname = p.split('/').pop().split('\\').pop();
        thumbs.push(`<div class="style-preview-thumb">
            ${src ? `<img src="${src}" style="width:60px; height:60px; object-fit:cover; border-radius:6px;" title="${escHtml(fname)}">` : `<div style="width:60px;height:60px;background:var(--bg-secondary);border-radius:6px;display:flex;align-items:center;justify-content:center;font-size:10px;color:var(--text-tertiary);">${escHtml(fname)}</div>`}
            <button class="style-preview-remove" onclick="GW._autoStyleImages.splice(${i},1); renderAutoStylePreviews();">×</button>
        </div>`);
    }
    container.innerHTML = thumbs.join('');
}

// _autoScriptGenerating — moved to GW

async function autoScriptGenerate() {
    const textEl = document.getElementById('autoScriptText');
    if (!textEl || !textEl.value.trim()) {
        showToast('Введите тему или сценарий', 'warning');
        return;
    }

    const duration = parseInt(document.getElementById('autoScriptDuration')?.value) || 3;
    const sceneMode = document.getElementById('autoScriptSceneMode')?.value || 'interval';
    const sceneValue = parseInt(document.getElementById('autoScriptSceneValue')?.value) || 5;
    const styleMode = document.querySelector('input[name="autoStyleMode"]:checked')?.value || 'none';
    const stylePresetName = document.getElementById('autoStylePresetSelect')?.value || '';

    const settings = {
        text: textEl.value.trim(),
        duration: duration,
        sceneMode: sceneMode,
        sceneValue: sceneValue,
        styleMode: styleMode,
        styleImages: GW._autoStyleImages || [],
        stylePresetName: stylePresetName,
    };

    GW._autoScriptGenerating = true;
    const stepper = document.getElementById('autoScriptStepper');
    const genBtn = document.getElementById('autoScriptGenerateBtn');
    const stopBtn = document.getElementById('autoScriptStopBtn');

    if (stepper) {
        stepper.classList.remove('hidden');
        stepper.querySelectorAll('.step-icon').forEach(el => { el.textContent = '○'; el.className = 'step-icon'; });

        const step4Els = stepper.querySelectorAll('.step-4-only');
        const isPro = window._isPro || window._isFarmOwner;
        step4Els.forEach(el => el.classList.toggle('hidden', !isPro));
    }
    if (genBtn) genBtn.classList.add('hidden');
    if (stopBtn) stopBtn.classList.remove('hidden');

    document.querySelectorAll('#scriptAutoPanel input, #scriptAutoPanel select, #scriptAutoPanel textarea').forEach(el => el.disabled = true);

    try {
        await pyApi('auto_generate_script', JSON.stringify(settings));
    } catch (e) {
        autoScriptFinished(null, String(e));
    }
}

async function autoScriptStop() {
    try {
        await pyApi('auto_script_stop');
    } catch (e) {
        console.error('Stop error:', e);
    }
}

function autoScriptUpdateStep(stepNum, status) {
    const stepper = document.getElementById('autoScriptStepper');
    if (!stepper) return;
    const stepEl = stepper.querySelector(`.stepper-step[data-step="${stepNum}"]`);
    if (!stepEl) return;
    const icon = stepEl.querySelector('.step-icon');
    if (!icon) return;

    icon.className = 'step-icon';
    if (status === 'active') {
        icon.textContent = '⏳';
        icon.classList.add('step-active');
    } else if (status === 'done') {
        icon.textContent = '✅';
        icon.classList.add('step-done');
    } else if (status === 'error') {
        icon.textContent = '❌';
        icon.classList.add('step-error');
    } else {
        icon.textContent = '○';
    }
}

function autoScriptFinished(result, error) {
    GW._autoScriptGenerating = false;

    document.querySelectorAll('#scriptAutoPanel input, #scriptAutoPanel select, #scriptAutoPanel textarea').forEach(el => el.disabled = false);

    const genBtn = document.getElementById('autoScriptGenerateBtn');
    const stopBtn = document.getElementById('autoScriptStopBtn');
    if (genBtn) { genBtn.classList.remove('hidden'); genBtn.innerHTML = '<span class="material-icons-round">refresh</span> Сгенерировать заново'; }
    if (stopBtn) stopBtn.classList.add('hidden');

    if (error === 'stopped') {
        const count = result?.scenes?.length || 0;
        showToast(`Генерация остановлена. Частичный результат: ${count} сцен`, 'warning');
        if (!result || !result.scenes || result.scenes.length === 0) return;
    } else if (error) {
        showToast(`Ошибка: ${error}`, 'error');
        return;
    }

    if (!result || !result.scenes || result.scenes.length === 0) {
        showToast('Нет результатов генерации', 'warning');
        return;
    }

    const scriptTextEl = document.getElementById('scriptText');
    const whiskEl = document.getElementById('scriptWhiskPrompts');
    const videoEl = document.getElementById('scriptVideoPrompts');

    if (scriptTextEl) {
        // Replace internal \n\n within each narration with single \n
        // so only scene separators are double newlines
        scriptTextEl.value = result.scenes.map(s => (s.narration || '').replace(/\n\s*\n/g, '\n')).join('\n\n');
    }
    if (whiskEl) {
        whiskEl.value = result.scenes.map(s => s.visual_prompt || '').join('\n');
    }
    if (videoEl) {
        videoEl.value = result.scenes.map(s => s.video_prompt || '').join('\n');
    }

    saveScriptData(true);
    updateScriptCounters();

    const customTab = document.querySelector('.tab[data-tab="custom"]');
    if (customTab) switchScriptTab('custom', customTab);

    refreshScriptPresets();

    const sceneCount = result.scenes.length;
    const presetName = 'Auto: ' + (document.getElementById('autoScriptText')?.value || '').substring(0, 30).trim();
    showToast(`✅ Сценарий готов: ${sceneCount} сцен. Пресет "${presetName}" сохранён`);

    if (result.style_mode === 'images' && result.style_card) {
        setTimeout(() => {
            autoScriptOfferSaveStyle(result.style_card, result.style_desc);
        }, 1500);
    }
}

// _pendingStyleData — moved to GW

function autoScriptOfferSaveStyle(styleCard, styleDesc) {
    GW._pendingStyleData = { style_card: styleCard, style_desc: styleDesc };
    showModal('Сохранить стиль?', `
        <p>Стиль проанализирован по скриншотам. Хотите сохранить для повторного использования?</p>
        <div class="form-group" style="margin-top:12px;">
            <input class="form-input" id="autoStyleSaveName" placeholder="Название стиля" value="">
        </div>
        <div style="display:flex; gap:8px; margin-top:16px;">
            <button class="btn btn-primary" onclick="confirmSaveAutoStyle()">Сохранить</button>
            <button class="btn btn-outline" onclick="closeModal()">Пропустить</button>
        </div>
    `);
}

async function confirmSaveAutoStyle() {
    const nameEl = document.getElementById('autoStyleSaveName');
    const name = nameEl ? nameEl.value.trim() : '';
    if (!name) {
        showToast('Введите название стиля', 'warning');
        return;
    }
    if (!GW._pendingStyleData) return;
    const data = {
        style_card: GW._pendingStyleData.style_card,
        style_desc: GW._pendingStyleData.style_desc,
        created: new Date().toISOString().slice(0, 10),
    };
    await pyApi('save_style_preset', name, JSON.stringify(data));
    GW._pendingStyleData = null;
    closeModal();
    showToast(`Стиль "${name}" сохранён`);
}

function updateScriptCounters() {
    const el = document.getElementById('scriptCounters');
    if (!el) return;

    const scriptText = document.getElementById('scriptText')?.value || '';
    const whiskPrompts = document.getElementById('scriptWhiskPrompts')?.value || '';
    const videoPrompts = document.getElementById('scriptVideoPrompts')?.value || '';

    const proj = GW.projects[GW.activeProjectIndex];
    const ttsOn = proj && proj.ttsEnabled !== false;

    const imgCount = whiskPrompts.split('\n').filter(s => s.trim()).length;
    // Если озвучка выключена — считаем сцены по imgPrompts
    const scenes = ttsOn && scriptText.trim()
        ? scriptText.split(/\n\s*\n/).filter(s => s.trim()).length
        : imgCount;
    const vidCount = videoPrompts.split('\n').filter(s => s.trim()).length;

    const pairedVeo = proj && proj.pairedVeoFrames;
    const expectedVidCount = pairedVeo ? Math.ceil(scenes / 2) : scenes;

    const imgMatch = !whiskPrompts.trim() || imgCount === scenes;
    const vidMatch = !videoPrompts.trim() || vidCount === expectedVidCount;

    const warn = (ok) => ok ? '✅' : '⚠️';
    const warnColor = (ok) => ok ? 'var(--text-secondary)' : '#e74c3c';

    el.innerHTML = `
        <div style="display:flex; gap:16px; flex-wrap:wrap;">
            <span>📝 Сцен: <b>${scenes}</b></span>
            <span style="color:${warnColor(imgMatch)}">${warn(imgMatch)} Изображений: <b>${imgCount}</b></span>
            <span style="color:${warnColor(vidMatch)}">${warn(vidMatch)} Видео: <b>${vidCount || 0}</b></span>
        </div>
        ${!imgMatch && whiskPrompts.trim() ? (imgCount > scenes ? '<p style="color:#e74c3c; margin-top:4px; font-size:11px;">❌ Кол-во промптов изображений (' + imgCount + ') > кол-ва сцен (' + scenes + ')</p>' : '<p style="color:var(--gold); margin-top:4px; font-size:11px;">ℹ️ ' + imgCount + ' изображени' + (imgCount === 1 ? 'е' : imgCount < 5 ? 'я' : 'й') + ' будут растянуты на ' + scenes + ' сцен</p>') : ''}
        ${!vidMatch && videoPrompts.trim() ? '<p style="color:#e74c3c; margin-top:4px; font-size:11px;">❌ Кол-во промптов видео (' + vidCount + ') ≠ ожидаемому (' + expectedVidCount + ')' + (pairedVeo ? ' — парные кадры' : '') + '</p>' : ''}
        ${pairedVeo ? '<p style="color:var(--gold); margin-top:4px; font-size:11px;">🎬 Парные кадры: ' + scenes + ' сцен → ' + Math.ceil(scenes / 2) + ' видео</p>' : ''}
    `;
}

// ========== SCRIPT PRESETS ==========
// _scriptPresetsCache — moved to GW

async function loadScriptPresetsList() {
    try {
        const raw = await pyApi('get_script_presets');
        if (raw) {
            GW._scriptPresetsCache = JSON.parse(raw);
            const select = document.getElementById('scriptPresetSelect');
            if (select) {
                const names = Object.keys(GW._scriptPresetsCache);
                select.innerHTML = '<option value="">Выбрать пресет... (' + names.length + ')</option>' +
                    names.map(n => `<option value="${escHtml(n)}">${escHtml(n)}</option>`).join('');
            }
        }
    } catch (e) {
        if (DEBUG) console.error('Failed to load script presets:', e);
    }
}

function loadScriptPreset() {
    const select = document.getElementById('scriptPresetSelect');
    if (!select || !select.value) {
        showToast('Выберите пресет!', 'warning');
        return;
    }
    const name = select.value;
    const preset = GW._scriptPresetsCache[name];
    if (!preset) { showToast('Пресет не найден', 'error'); return; }

    // Fill fields
    const fields = [
        ['scriptAutoInstructions', preset.autoInstructions],
        ['autoScriptText', preset.autoScriptText],
        ['scriptText', preset.scriptText],
        ['scriptWhiskPrompts', preset.whiskPrompts],
        ['scriptVideoPrompts', preset.videoPrompts]
    ];
    fields.forEach(([id, val]) => {
        const el = document.getElementById(id);
        if (el) el.value = val || '';
    });

    // Switch to custom tab if preset has custom text or image prompts
    if ((preset.scriptText && preset.scriptText.trim()) || (preset.whiskPrompts && preset.whiskPrompts.trim())) {
        const customTab = document.querySelector('.tab[data-tab="custom"]');
        if (customTab) switchScriptTab('custom', customTab);
    }

    updateScriptCounters();
    autoScriptUpdateCalc(); // Enable generate button if autoScriptText filled
    saveScriptData(true); // Persist preset data to project
    showToast(`📂 Пресет "${name}" загружен`, 'success');
}

async function refreshScriptPresets() {
    await loadScriptPresetsList();
    const count = Object.keys(GW._scriptPresetsCache).length;
    showToast(`🔄 Список пресетов обновлён (${count})`, 'success');
}

function saveScriptPresetDialog() {
    showModal('💾 Сохранить пресет', `
        <div class="form-group">
            <label class="form-label">Имя пресета</label>
            <input class="form-input" id="presetNameInput" placeholder="Например: Мой сценарий 1">
        </div>
    `, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Сохранить', class: 'btn btn-gold', action: 'confirmSavePreset()' }
    ]);
}

async function confirmSavePreset() {
    const name = document.getElementById('presetNameInput')?.value?.trim();
    if (!name) { showToast('Введите имя пресета!', 'warning'); return; }

    // Warn if overwriting existing preset
    if (GW._scriptPresetsCache[name]) {
        closeModal();
        showModal('⚠️ Перезаписать пресет?', `Пресет <b>"${escHtml(name)}"</b> уже существует. Перезаписать?`, [
            { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
            { text: 'Перезаписать', class: 'btn btn-gold', action: `_doSaveScriptPreset('${name.replace(/'/g, "\\'")}')` }
        ]);
        return;
    }

    await _doSaveScriptPreset(name);
}

async function _doSaveScriptPreset(name) {
    const val = id => { const el = document.getElementById(id); return el ? el.value : ''; };
    const data = {
        autoInstructions: val('scriptAutoInstructions'),
        scriptText: val('scriptText'),
        whiskPrompts: val('scriptWhiskPrompts'),
        videoPrompts: val('scriptVideoPrompts')
    };

    closeModal();
    const result = await pyApi('save_script_preset', name, JSON.stringify(data));
    if (result === null) { showToast('Ошибка сохранения пресета', 'error'); return; }
    showToast(`✅ Пресет "${name}" сохранён`, 'success');
    loadScriptPresetsList(); // Refresh
}

async function deleteScriptPreset() {
    const select = document.getElementById('scriptPresetSelect');
    if (!select || !select.value) {
        showToast('Выберите пресет для удаления!', 'warning');
        return;
    }
    const name = select.value;
    showModal('🗑 Удалить пресет?', `Вы уверены, что хотите удалить пресет <b>"${escHtml(name)}"</b>?`, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Удалить', class: 'btn btn-danger', action: `confirmDeletePreset('${name.replace(/'/g, "\\'")}')` }
    ]);
}

async function confirmDeletePreset(name) {
    closeModal();
    const result = await pyApi('delete_script_preset', name);
    if (result === null) { showToast('Ошибка удаления пресета', 'error'); return; }
    showToast(`🗑 Пресет "${name}" удалён`, 'success');
    loadScriptPresetsList(); // Refresh
}

function clearAllScriptFields() {
    showModal('🗑 Очистить все поля?', 'Все текстовые поля сценария будут очищены.', [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Очистить', class: 'btn btn-danger', action: 'confirmClearAllScript()' }
    ]);
}

function confirmClearAllScript() {
    closeModal();
    ['scriptAutoInstructions', 'autoScriptText', 'scriptText', 'scriptWhiskPrompts', 'scriptVideoPrompts'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    updateScriptCounters();
    // Update project data and persist
    if (GW.projects[GW.activeProjectIndex]) {
        GW.projects[GW.activeProjectIndex].scriptData = {
            autoInstructions: '', autoScriptText: '', autoScriptDuration: '', autoScriptSceneMode: '', autoScriptSceneValue: '', scriptText: '', whiskPrompts: '', videoPrompts: ''
        };
        persistProjects();
    }
    showToast('🗑 Все поля очищены', 'success');
}

function copyToClipboard(elementId) {
    const el = document.getElementById(elementId);
    if (!el) return;
    const text = el.innerText || el.textContent || '';
    navigator.clipboard.writeText(text).then(() => {
        showToast('📋 Скопировано!', 'success');
    }).catch(() => {
        // Fallback for older browsers
        const textarea = document.createElement('textarea');
        textarea.value = text;
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
        showToast('📋 Скопировано!', 'success');
    });
}

function copyAllSEO() {
    const title = document.getElementById('seoTitle')?.innerText || '';
    const desc = document.getElementById('seoDescription')?.innerText || '';
    const tags = document.getElementById('seoTags')?.innerText || '';
    const hashtags = document.getElementById('seoHashtags')?.innerText || '';

    let allText = `${title}\n\n${desc}`;
    if (tags) allText += `\n\nТеги: ${tags}`;
    if (hashtags) allText += `\n\n${hashtags}`;
    navigator.clipboard.writeText(allText).then(() => {
        showToast('📋 Всё скопировано!', 'success');
    }).catch(() => {
        const textarea = document.createElement('textarea');
        textarea.value = allText;
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
        showToast('📋 Всё скопировано!', 'success');
    });
}

// ========== SUBTITLE STUDIO ==========
function renderSubtitleStudio(container) {
    const p = GW.projects[GW.activeProjectIndex] || {};
    const subs = p.subtitleSettings || {};

    // Migrate old whisperFromVideo -> whisper (backward compat)
    if (subs.whisperFromVideo !== undefined && subs.whisper === undefined) {
        subs.whisper = subs.whisperFromVideo;
        delete subs.whisperFromVideo;
    }

    let html = `
        <div class="page-header">
            <h1 class="page-title"><span class="accent">🎬 Subtitle Studio</span></h1>
            <p class="page-subtitle">Настройка стиля субтитров с live preview</p>
        </div>

        <div style="display:grid; grid-template-columns: 1fr 1fr; gap:24px;">
            <!-- Left: Settings -->
            <div class="card">
                <div class="card-title"><span class="material-icons-round">tune</span> Параметры</div>

                <div class="form-group">
                    <label class="form-label">Шрифт</label>
                    <input class="form-input" id="subFontSearch" placeholder="🔍 Поиск шрифта..." oninput="filterFonts(this.value)" style="margin-bottom:6px;">
                    <select class="form-select" id="subFont" onchange="updateSubtitlePreview()" size="6" style="height:auto;">
                        <option value="Impact">Impact</option>
                    </select>
                </div>
                <div class="form-group">
                    <label class="form-label">Размер шрифта</label>
                    <input class="form-input" type="number" id="subFontSize" value="${subs.fontSize || 48}" min="12" max="120" oninput="updateSubtitlePreview()">
                </div>
                <div class="form-group">
                    <label class="form-label">Цвет текста</label>
                    <div class="flex gap-8 items-center">
                        <input type="color" id="subColor" value="${subs.color || '#FFFFFF'}" style="width:40px;height:32px;border:none;background:none;cursor:pointer;" oninput="document.getElementById('subColorHex').value=this.value; updateSubtitlePreview()">
                        <input class="form-input" id="subColorHex" value="${subs.color || '#FFFFFF'}" style="flex:1;" oninput="document.getElementById('subColor').value=this.value; updateSubtitlePreview()">
                    </div>
                </div>
                <div class="form-group">
                    <label class="form-label">Цвет акцента (караоке) ${helpIcon('Цвет подсветки текущего слова при караоке')}</label>
                    <div class="flex gap-8 items-center">
                        <input type="color" id="subAccentColor" value="${subs.accentColor || '#FFD700'}" style="width:40px;height:32px;border:none;background:none;cursor:pointer;" oninput="document.getElementById('subAccentHex').value=this.value; updateSubtitlePreview()">
                        <input class="form-input" id="subAccentHex" value="${subs.accentColor || '#FFD700'}" style="flex:1;" oninput="document.getElementById('subAccentColor').value=this.value; updateSubtitlePreview()">
                    </div>
                    <p style="font-size:10px; color:var(--text-tertiary); margin-top:4px;">Цвет подсветки текущего слова при караоке</p>
                </div>
                <div class="form-group">
                    <label class="form-label">Цвет обводки</label>
                    <div class="flex gap-8 items-center">
                        <input type="color" id="subOutlineColor" value="${subs.outlineColor || '#000000'}" style="width:40px;height:32px;border:none;background:none;cursor:pointer;" oninput="document.getElementById('subOutlineColorHex').value=this.value; updateSubtitlePreview()">
                        <input class="form-input" id="subOutlineColorHex" value="${subs.outlineColor || '#000000'}" style="flex:1;" oninput="document.getElementById('subOutlineColor').value=this.value; updateSubtitlePreview()">
                    </div>
                </div>
                <div class="form-group">
                    <label class="form-label">Толщина обводки ${helpIcon('Контур текста. 0 = нет, 3 = стандарт')}</label>
                    <input class="form-input" type="number" id="subOutline" value="${subs.outline ?? 3}" min="0" max="10" oninput="updateSubtitlePreview()">
                </div>
                <div class="form-group">
                    <label class="form-label">Тень ${helpIcon('Тень под текстом. 0 = без тени')}</label>
                    <input class="form-input" type="number" id="subShadow" value="${subs.shadow || 0}" min="0" max="5" oninput="updateSubtitlePreview()">
                </div>
                <div class="form-group">
                    <label class="form-label">Отступ снизу (margin) ${helpIcon('Пиксели от нижнего края (для 1920×1080)')}</label>
                    <input class="form-input" type="number" id="subMarginV" value="${subs.marginV || 140}" min="10" max="500" oninput="updateSubtitlePreview()">
                    <p style="font-size:10px; color:var(--text-tertiary); margin-top:4px;">В пикселях от края (разрешение 1920×1080)</p>
                </div>
                <div class="form-group">
                    <label class="form-label">Позиция</label>
                    <select class="form-select" id="subPosition" onchange="updateSubtitlePreview()">
                        <option value="2" ${(subs.position || 2) == 2 ? 'selected' : ''}>Снизу по центру</option>
                        <option value="5" ${subs.position == 5 ? 'selected' : ''}>По центру</option>
                        <option value="8" ${subs.position == 8 ? 'selected' : ''}>Сверху по центру</option>
                    </select>
                </div>

                <div class="setting-row">
                    <span class="setting-label">Жирный</span>
                    <div class="toggle ${subs.bold !== false ? 'active' : ''}" id="togSubBold" onclick="toggleSetting(this, 'subBold'); updateSubtitlePreview()"></div>
                </div>
                <div class="setting-row">
                    <span class="setting-label">Курсив</span>
                    <div class="toggle ${subs.italic ? 'active' : ''}" id="togSubItalic" onclick="toggleSetting(this, 'subItalic'); updateSubtitlePreview()"></div>
                </div>
                <div class="setting-row">
                    <span class="setting-label">ПРОПИСНЫЕ БУКВЫ</span>
                    <div class="toggle ${subs.uppercase !== false ? 'active' : ''}" id="togSubUppercase" onclick="toggleSetting(this, 'subUppercase'); updateSubtitlePreview()"></div>
                </div>
                <div class="setting-row">
                    <span class="setting-label">POP WORDS режим ${helpIcon('Эффект караоке: слова по группам, ключевые акцентным цветом')}</span>
                    <div class="toggle ${subs.popWords ? 'active' : ''}" id="togSubPopWords" onclick="toggleSetting(this, 'subPopWords'); updateSubtitlePreview()"></div>
                </div>
                <div class="setting-row" style="margin-top:4px;">
                    <span class="setting-label">Слов на строку ${helpIcon('Сколько слов показывать одновременно. 1 = караоке, 2-3 = читабельнее')}</span>
                    <select class="form-select" id="selSubWordsPerLine" style="width:70px; height:32px; font-size:13px;" onchange="updateSubtitlePreview()">
                        <option value="1" ${(subs.wordsPerLine || 2) == 1 ? 'selected' : ''}>1</option>
                        <option value="2" ${(subs.wordsPerLine || 2) == 2 ? 'selected' : ''}>2</option>
                        <option value="3" ${(subs.wordsPerLine || 2) == 3 ? 'selected' : ''}>3</option>
                        <option value="4" ${(subs.wordsPerLine || 2) == 4 ? 'selected' : ''}>4</option>
                    </select>
                </div>
                <div class="setting-row" style="margin-top:4px;">
                    <span class="setting-label">Whisper ${helpIcon('Транскрибирует озвучку (TTS) или видео (VEO) для точных субтитров')}</span>
                    <div class="toggle ${subs.whisper ? 'active' : ''}" id="togSubWhisper" onclick="toggleSetting(this, 'subWhisper'); onWhisperToggle(); updateSubtitlePreview()"></div>
                </div>
                <p style="font-size:10px; color:var(--text-tertiary); margin-top:2px; margin-bottom:4px;">
                    Есть озвучка -- синхронизация по TTS. Нет -- по видео.
                </p>
                <div class="setting-row" id="rowSubAccent" style="margin-top:4px; ${subs.whisper ? '' : 'opacity:0.35; pointer-events:none;'}">
                    <span class="setting-label">Акцент (караоке) ${helpIcon('Текущее произносимое слово подсвечивается акцентным цветом. Требует Whisper.')}</span>
                    <div class="toggle ${subs.accent ? 'active' : ''}" id="togSubAccent" onclick="toggleSetting(this, 'subAccent'); updateSubtitlePreview()"></div>
                </div>

                <div class="form-group" style="margin-bottom:16px; padding:12px; background:var(--bg-input); border-radius:8px;">
                    <label class="form-label">Пресеты субтитров</label>
                    <select class="form-select mb-8" id="subtitlePresetSelect" onchange="loadSubtitlePreset(this.value)">
                        <option value="">— Выберите пресет —</option>
                    </select>
                    <div class="flex gap-8">
                        <button class="btn btn-ghost btn-sm" onclick="saveSubtitlePresetDialog()" style="flex:1;">
                            <span class="material-icons-round" style="font-size:14px;">save</span> Сохранить
                        </button>
                        <button class="btn btn-ghost btn-sm" onclick="deleteSubtitlePreset()" style="flex:1;">
                            <span class="material-icons-round" style="font-size:14px;">delete</span> Удалить
                        </button>
                    </div>
                </div>

                <button class="btn btn-gold btn-block mt-16" onclick="saveSubtitleSettings()">
                    <span class="material-icons-round" style="font-size:16px;">save</span> Сохранить настройки
                </button>
            </div>

            <!-- Right: Preview -->
            <div class="card" style="display:flex; flex-direction:column;">
                <div class="card-title"><span class="material-icons-round">preview</span> Предпросмотр</div>
                <div class="flex gap-8 mb-8">
                    <button class="btn btn-ghost btn-sm active" id="arBtn16" onclick="setSubPreviewRatio('16:9')">16:9</button>
                    <button class="btn btn-ghost btn-sm" id="arBtn9" onclick="setSubPreviewRatio('9:16')">9:16</button>
                </div>
                <div id="subtitlePreview" class="sub-preview-box" style="aspect-ratio:16/9;">
                    <div class="sub-preview-bg"></div>
                    <div class="sub-preview-scanlines"></div>
                    <div id="previewText" class="sub-preview-text">
                        Пример <span class="sub-accent">субтитров</span>
                    </div>
                </div>
            </div>
        </div>
    `;
    container.innerHTML = html;
    // Load system fonts into select
    loadFontsForSubtitleStudio(subs.font || 'Impact');
    // Apply initial preview
    updateSubtitlePreview();
    loadSubtitlePresetsList();
}

async function loadSubtitlePresetsList() {
    const raw = await pyApi('get_subtitle_presets');
    if (!raw) return;
    const presets = typeof raw === 'string' ? JSON.parse(raw) : raw;
    const sel = document.getElementById('subtitlePresetSelect');
    if (!sel) return;
    sel.innerHTML = '<option value="">— Выберите пресет —</option>';
    for (const name of Object.keys(presets)) {
        const opt = document.createElement('option');
        opt.value = name;
        opt.textContent = name;
        sel.appendChild(opt);
    }
}

async function loadSubtitlePreset(name) {
    if (!name) return;
    const raw = await pyApi('get_subtitle_presets');
    if (!raw) return;
    const presets = typeof raw === 'string' ? JSON.parse(raw) : raw;
    const preset = presets[name];
    if (!preset) return;

    // Map Python snake_case → JS camelCase field names
    const setVal = (id, v) => { const el = document.getElementById(id); if (el && v !== undefined) el.value = v; };
    setVal('subFont', preset.font_name || preset.font || 'Impact');
    setVal('subFontSize', preset.font_size || preset.fontSize || 48);
    setVal('subColor', preset.primary_color || preset.color || '#FFFFFF');
    setVal('subColorHex', preset.primary_color || preset.color || '#FFFFFF');
    setVal('subAccentColor', preset.accent_color || preset.accentColor || '#FFD700');
    setVal('subAccentHex', preset.accent_color || preset.accentColor || '#FFD700');
    setVal('subOutlineColor', preset.outline_color || preset.outlineColor || '#000000');
    setVal('subOutlineColorHex', preset.outline_color || preset.outlineColor || '#000000');
    setVal('subOutline', preset.outline_size || preset.outline || 3);
    setVal('subShadow', preset.shadow_size || preset.shadow || 0);
    setVal('subMarginV', preset.margin_v || preset.marginV || 140);
    setVal('subPosition', preset.alignment || preset.position || 2);

    // Toggles
    const setToggle = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.classList.toggle('active', !!val);
    };
    setToggle('togSubBold', preset.bold !== false);
    setToggle('togSubItalic', !!preset.italic);
    setToggle('togSubUppercase', preset.uppercase !== false);
    setToggle('togSubPopWords', preset.subs_mode === 'pop_words' || !!preset.popWords);
    setToggle('togSubWhisper', !!preset.whisper || !!preset.whisperFromVideo);
    setToggle('togSubAccent', !!preset.accent);
    // Update accent row enable/disable state
    onWhisperToggle();

    updateSubtitlePreview();
    showToast(`Пресет "${name}" применён`, 'success');
}

function saveSubtitlePresetDialog() {
    showModal('Сохранить пресет субтитров', `
        <div class="form-group">
            <label class="form-label">Имя пресета</label>
            <input class="form-input" id="subtitlePresetNameInput" placeholder="Например: YouTube Shorts">
        </div>
    `, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Сохранить', class: 'btn btn-gold', action: 'confirmSaveSubtitlePreset()' }
    ]);
}

async function confirmSaveSubtitlePreset() {
    const name = document.getElementById('subtitlePresetNameInput')?.value?.trim();
    if (!name) { showToast('Введите имя пресета!', 'warning'); return; }
    closeModal();

    // Collect current settings with Python-compatible field names
    const val = id => { const el = document.getElementById(id); return el ? el.value : ''; };
    const settings = {
        font_name: val('subFont'),
        font_size: parseInt(val('subFontSize')) || 48,
        primary_color: val('subColorHex'),
        accent_color: val('subAccentHex'),
        outline_color: val('subOutlineColorHex'),
        outline_size: parseInt(val('subOutline')) || 3,
        shadow_size: parseInt(val('subShadow')) || 0,
        margin_v: parseInt(val('subMarginV')) || 140,
        alignment: parseInt(val('subPosition')) || 2,
        bold: document.getElementById('togSubBold')?.classList.contains('active') ?? true,
        italic: document.getElementById('togSubItalic')?.classList.contains('active') ?? false,
        uppercase: document.getElementById('togSubUppercase')?.classList.contains('active') ?? true,
        subs_mode: document.getElementById('togSubPopWords')?.classList.contains('active') ? 'pop_words' : 'standard',
        whisper: document.getElementById('togSubWhisper')?.classList.contains('active') ?? false,
        accent: document.getElementById('togSubAccent')?.classList.contains('active') ?? false,
    };

    await pyApi('save_subtitle_preset', name, JSON.stringify(settings));
    loadSubtitlePresetsList();
    showToast(`Пресет "${name}" сохранён!`, 'success');
}

async function deleteSubtitlePreset() {
    const sel = document.getElementById('subtitlePresetSelect');
    const name = sel?.value;
    if (!name) { showToast('Сначала выберите пресет!', 'warning'); return; }
    window._pendingDeleteSubPreset = name;
    showModal('Удалить пресет?', `Удалить пресет <b>"${escHtml(name)}"</b>?`, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Удалить', class: 'btn btn-danger', action: 'confirmDeleteSubtitlePreset(window._pendingDeleteSubPreset)' }
    ]);
}

async function confirmDeleteSubtitlePreset(name) {
    closeModal();
    const result = await pyApi('delete_subtitle_preset', name);
    if (result === null) {
        showToast('Не удалось удалить пресет (встроенные пресеты нельзя удалить)', 'warning');
        return;
    }
    loadSubtitlePresetsList();
    showToast(`Пресет "${name}" удалён`, 'info');
}

function updateSubtitlePreview() {
    const el = document.getElementById('previewText');
    const box = document.getElementById('subtitlePreview');
    if (!el || !box) return;

    const font = document.getElementById('subFont')?.value || 'Impact';
    const size = parseInt(document.getElementById('subFontSize')?.value) || 48;
    const color = document.getElementById('subColor')?.value || '#FFFFFF';
    const accent = document.getElementById('subAccentColor')?.value || '#FFD700';
    const outlineColor = document.getElementById('subOutlineColor')?.value || '#000000';
    const outlineRaw = parseInt(document.getElementById('subOutline')?.value);
    const outline = isNaN(outlineRaw) ? 3 : outlineRaw;
    const shadow = parseInt(document.getElementById('subShadow')?.value) || 0;
    const position = document.getElementById('subPosition')?.value || '2';
    const isBold = document.getElementById('togSubBold')?.classList.contains('active') ?? true;
    const isItalic = document.getElementById('togSubItalic')?.classList.contains('active') ?? false;
    const isUppercase = document.getElementById('togSubUppercase')?.classList.contains('active') ?? true;
    const isPopWords = document.getElementById('togSubPopWords')?.classList.contains('active') ?? false;
    const isAccent = document.getElementById('togSubAccent')?.classList.contains('active') ?? false;
    const isWhisper = document.getElementById('togSubWhisper')?.classList.contains('active') ?? false;

    // Scale font size for preview (48 -> ~28px in preview)
    const previewSize = Math.max(14, Math.round(size * 0.55));
    const outlinePx = Math.max(0, Math.round(outline * 1.2));
    const shadowPx = Math.max(0, Math.round(shadow * 1.5));

    el.style.fontFamily = `'${font}', Impact, sans-serif`;
    el.style.fontSize = previewSize + 'px';
    el.style.color = color;
    el.style.fontWeight = isBold ? 'bold' : 'normal';
    el.style.fontStyle = isItalic ? 'italic' : 'normal';
    el.style.textTransform = isUppercase ? 'uppercase' : 'none';

    // Text shadow: outline + shadow
    let tsShadow = 'none';
    if (outlinePx > 0) {
        tsShadow = `${outlinePx}px ${outlinePx}px 0 ${outlineColor}, -${outlinePx}px -${outlinePx}px 0 ${outlineColor}, ${outlinePx}px -${outlinePx}px 0 ${outlineColor}, -${outlinePx}px ${outlinePx}px 0 ${outlineColor}, 0 ${outlinePx}px 0 ${outlineColor}, 0 -${outlinePx}px 0 ${outlineColor}, ${outlinePx}px 0 0 ${outlineColor}, -${outlinePx}px 0 0 ${outlineColor}`;
    }
    if (shadowPx > 0) {
        const shadowStr = `${shadowPx}px ${shadowPx}px ${shadowPx}px rgba(0,0,0,0.8)`;
        tsShadow = tsShadow !== 'none' ? tsShadow + ', ' + shadowStr : shadowStr;
    }
    el.style.textShadow = tsShadow;

    // Clear previous karaoke animation
    if (window._karaokeInterval) {
        clearInterval(window._karaokeInterval);
        window._karaokeInterval = null;
    }

    // Update preview text based on mode
    if (isPopWords && isWhisper && isAccent) {
        // Karaoke mode: cycling word highlight
        el.innerHTML = '<span class="sub-word">ПРИМЕР</span> <span class="sub-word sub-accent-active">КРАСИВЫХ</span> <span class="sub-word">СУБТИТРОВ</span>';
        const words = el.querySelectorAll('.sub-word');
        if (words.length > 0) {
            let activeIdx = 1; // Start with middle word highlighted
            // Set initial colors
            words.forEach((w, i) => {
                w.style.color = (i === activeIdx) ? accent : color;
                w.style.transition = 'color 0.15s ease';
            });
            window._karaokeInterval = setInterval(() => {
                activeIdx = (activeIdx + 1) % words.length;
                words.forEach((w, i) => {
                    w.style.color = (i === activeIdx) ? accent : color;
                });
            }, 800);
        }
    } else if (isPopWords) {
        // Pop Words mode: static accent on middle word
        el.innerHTML = 'Пример <span class="sub-accent">субтитров</span>';
        const accentSpan = el.querySelector('.sub-accent');
        if (accentSpan) accentSpan.style.color = accent;
    } else {
        // Standard mode
        el.innerHTML = 'Пример <span class="sub-accent">субтитров</span>';
        const accentSpan = el.querySelector('.sub-accent');
        if (accentSpan) accentSpan.style.color = color;
    }

    // Position
    box.style.alignItems = position === '8' ? 'flex-start' : position === '5' ? 'center' : 'flex-end';
}

function onWhisperToggle() {
    const whisperOn = document.getElementById('togSubWhisper')?.classList.contains('active') ?? false;
    const accentRow = document.getElementById('rowSubAccent');
    if (accentRow) {
        if (whisperOn) {
            accentRow.style.opacity = '1';
            accentRow.style.pointerEvents = 'auto';
        } else {
            // Deactivate accent toggle and disable row (per D-07)
            const accentToggle = document.getElementById('togSubAccent');
            if (accentToggle) accentToggle.classList.remove('active');
            accentRow.style.opacity = '0.35';
            accentRow.style.pointerEvents = 'none';
        }
    }
}

function setSubPreviewRatio(ratio) {
    const box = document.getElementById('subtitlePreview');
    if (!box) return;
    const btn16 = document.getElementById('arBtn16');
    const btn9 = document.getElementById('arBtn9');
    if (ratio === '9:16') {
        box.style.aspectRatio = '9/16';
        box.style.maxHeight = '400px';
        box.style.width = 'auto';
        if (btn16) btn16.classList.remove('active');
        if (btn9) btn9.classList.add('active');
    } else {
        box.style.aspectRatio = '16/9';
        box.style.maxHeight = '300px';
        box.style.width = '100%';
        if (btn16) btn16.classList.add('active');
        if (btn9) btn9.classList.remove('active');
    }
}

// ========== THUMBNAIL STUDIO ==========
function renderThumbnailStudio(container) {
    let html = `
        <div class="page-header">
            <h1 class="page-title"><span class="accent">🖼 Thumbnail Studio</span></h1>
            <p class="page-subtitle">AI-генерация обложек для видео</p>
        </div>

        <div style="display:grid; grid-template-columns: 1fr 1fr; gap:24px;">
            <div class="card">
                <div class="card-title"><span class="material-icons-round">auto_awesome</span> Генерация превью</div>

                <div class="form-group">
                    <label class="form-label">Референс изображение ${helpIcon('AI возьмёт стиль за основу')}</label>
                    <div class="flex gap-8">
                        <input class="form-input" id="thumbRef" placeholder="Выберите референс..." readonly style="flex:1;">
                        <button class="btn btn-ghost btn-sm" onclick="selectThumbRef()">
                            <span class="material-icons-round" style="font-size:16px;">upload_file</span>
                        </button>
                    </div>
                </div>

                <!-- Reference preview -->
                <div id="thumbRefPreview" class="preview-ref-box" style="display:none;"></div>

                <div class="form-group">
                    <label class="form-label">Текст на превью <span style="color:var(--text-tertiary);font-weight:400;">(оставьте пустым для генерации без текста)</span></label>
                    <input class="form-input" id="thumbText" placeholder="Текст для обложки (или пусто)...">
                </div>

                <div class="form-group">
                    <label class="form-label">Язык текста</label>
                    <select class="form-select" id="thumbLang">
                        <option value="русский">Русский</option>
                        <option value="английский">Английский</option>
                        <option value="испанский">Испанский</option>
                    </select>
                </div>

                <div class="form-group">
                    <label class="form-label">Модель генерации ${helpIcon('Nano Banana Pro — быстрая. Nano Banana 2 — детальнее')}</label>
                    <select class="form-select" id="thumbModel">
                        <option value="GEM_PIX_2" selected>Nano Banana Pro</option>
                        <option value="NARWHAL">Nano Banana 2</option>
                    </select>
                </div>

                <div class="form-group">
                    <label class="form-label">Инструкции для генерации <span style="color:var(--text-tertiary);font-weight:400;">(необязательно)</span></label>
                    <textarea class="form-textarea" id="thumbInstructions" rows="3" placeholder="Опишите что изменить: стиль, фон, персонаж, цвета..."></textarea>
                </div>

                <button class="btn btn-ghost btn-block mb-8" onclick="analyzeThumbRef()" id="btnThumbAnalyze">
                    <span class="material-icons-round" style="font-size:16px;">auto_awesome</span> Анализ и промт ${helpIcon('AI анализирует референс + тему → генерирует промпт (10–30 сек)')}
                </button>

                <div class="form-group">
                    <label class="form-label">Промт для генерации</label>
                    <textarea class="form-textarea" id="thumbPrompt" rows="5" placeholder="Введите промт вручную или нажмите «Анализ и промт»..." oninput="document.getElementById('btnThumbRender').disabled = !this.value.trim()"></textarea>
                </div>

                <div id="thumbStatus" style="font-size:12px; color:var(--text-tertiary); margin-bottom:12px;"></div>

                <button class="btn btn-gold btn-block btn-lg" onclick="generateThumbnail()" id="btnThumbRender" disabled>
                    <span class="material-icons-round" style="font-size:18px;">image</span> ГЕНЕРАЦИЯ ПРЕВЬЮ
                </button>
            </div>

            <div class="card" style="display:flex; flex-direction:column;">
                <div class="card-title"><span class="material-icons-round">collections</span> Результаты</div>
                <div id="thumbResult" style="flex:1; min-height:200px; background:#080808; border-radius:12px; display:flex; align-items:center; justify-content:center; margin-bottom:16px; overflow:hidden;">
                    <div style="text-align:center; color:var(--text-tertiary);">
                        <span class="material-icons-round" style="font-size:48px; opacity:0.3;">image</span>
                        <p style="margin-top:8px; font-size:13px;">Сгенерированное превью появится здесь</p>
                    </div>
                </div>
                <div class="card-title" style="font-size:13px; margin-top:4px; display:flex; align-items:center; justify-content:space-between;"><span><span class="material-icons-round" style="font-size:16px;">history</span> История</span><span class="material-icons-round" style="font-size:18px; cursor:pointer; opacity:0.6;" onclick="pyApi('open_output_folder','thumbnails')" title="Открыть папку с превью">folder_open</span></div>
                <div id="thumbGallery" class="preview-gallery"></div>
            </div>
        </div>
    `;
    container.innerHTML = html;
    loadThumbnailGallery();
    setTimeout(() => thumbRestoreState(), 100);
}

async function loadThumbnailGallery() {
    const gallery = document.getElementById('thumbGallery');
    if (!gallery) return;
    const raw = await pyApi('get_thumbnails');
    if (!raw) { gallery.innerHTML = '<span style="font-size:12px;color:var(--text-tertiary);">Нет сохранённых превью</span>'; return; }
    let items;
    try { items = JSON.parse(raw); } catch (e) { gallery.innerHTML = '<span style="font-size:12px;color:var(--text-tertiary);">Ошибка загрузки</span>'; return; }
    if (items.length === 0) { gallery.innerHTML = '<span style="font-size:12px;color:var(--text-tertiary);">Нет сохранённых превью</span>'; return; }
    gallery.innerHTML = items.map(it => `
        <div class="preview-img-wrap" title="${escHtml(it.name)}" onclick="inspLightbox(this.querySelector('img').src, this.title)">
            <img src="${it.data}" alt="${escHtml(it.name)}" class="preview-img">
        </div>
    `).join('');
}

// Save Thumbnail Studio form state before leaving page
function thumbSaveFormState() {
    const ref = document.getElementById('thumbRef');
    if (ref) window._thumbSavedRef = ref.value;
    const text = document.getElementById('thumbText');
    if (text) window._thumbSavedText = text.value;
    const lang = document.getElementById('thumbLang');
    if (lang) window._thumbSavedLang = lang.value;
    const instr = document.getElementById('thumbInstructions');
    if (instr) window._thumbSavedInstructions = instr.value;
    const prompt = document.getElementById('thumbPrompt');
    if (prompt) window._thumbSavedPrompt = prompt.value;
    const model = document.getElementById('thumbModel');
    if (model) window._thumbSavedModel = model.value;
}

// Restore Thumbnail Studio state when returning to page
function thumbRestoreState() {
    // Restore form fields
    const ref = document.getElementById('thumbRef');
    if (ref && window._thumbSavedRef) ref.value = window._thumbSavedRef;
    const text = document.getElementById('thumbText');
    if (text && window._thumbSavedText) text.value = window._thumbSavedText;
    const lang = document.getElementById('thumbLang');
    if (lang && window._thumbSavedLang) lang.value = window._thumbSavedLang;
    const instr = document.getElementById('thumbInstructions');
    if (instr && window._thumbSavedInstructions) instr.value = window._thumbSavedInstructions;
    const prompt = document.getElementById('thumbPrompt');
    if (prompt && window._thumbSavedPrompt) {
        prompt.value = window._thumbSavedPrompt;
        // Enable generate button if prompt exists
        const btn = document.getElementById('btnThumbRender');
        if (btn) btn.disabled = false;
    }
    const model = document.getElementById('thumbModel');
    if (model && window._thumbSavedModel) model.value = window._thumbSavedModel;

    // Restore last result
    if (window._thumbLastResult) {
        const resultDiv = document.getElementById('thumbResult');
        if (resultDiv && window._thumbLastResult.b64) {
            resultDiv.innerHTML = `<img src="${window._thumbLastResult.b64}" style="width:100%; display:block; border-radius:12px; cursor:pointer;" onclick="inspLightbox(this.src, 'Превью')">`;
        }
    }

    // Show in-progress state
    if (window._thumbGenerating) {
        const btn = document.getElementById('btnThumbRender');
        const status = document.getElementById('thumbStatus');
        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<span class="spinner"></span> Генерация...';
        }
        if (status) {
            status.innerHTML = '⏳ Генерация превью...';
            status.style.color = 'var(--accent)';
        }
    }
}

// ========== AVATAR STUDIO ==========
function renderAvatarStudio(container) {
    let html = `
        <div class="page-header">
            <h1 class="page-title"><span class="accent">🧑 Avatar Studio</span></h1>
            <p class="page-subtitle">AI-генерация аватарок 1:1</p>
        </div>

        <div style="display:grid; grid-template-columns: 1fr 1fr; gap:24px;">
            <div class="card">
                <div class="card-title"><span class="material-icons-round">face</span> Генератор аватарок</div>

                <div class="form-group">
                    <label class="form-label">Промт для аватарки ${helpIcon('На английском для лучших результатов. Минимум 5 символов')}</label>
                    <textarea class="form-textarea" id="avatarPrompt" rows="4" 
                              placeholder="Опишите аватарку на английском для лучших результатов..." 
                              oninput="checkAvatarPrompt()"></textarea>
                </div>

                <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:16px;">
                    💡 Введите промт на английском для лучших результатов
                </p>

                <div class="form-group">
                    <label class="form-label">Модель генерации ${helpIcon('Nano Banana Pro — быстрая. Nano Banana 2 — детальнее')}</label>
                    <select class="form-select" id="avatarModel">
                        <option value="GEM_PIX_2" selected>Nano Banana Pro</option>
                        <option value="NARWHAL">Nano Banana 2</option>
                    </select>
                </div>

                <div id="avatarStatus" style="font-size:12px; color:var(--text-tertiary); margin-bottom:12px;"></div>

                <button class="btn btn-success btn-block btn-lg" onclick="generateAvatar()" id="btnAvatarRender" disabled>
                    <span class="material-icons-round" style="font-size:18px;">face</span> ГЕНЕРАЦИЯ АВАТАРКИ
                </button>
            </div>

            <div class="card">
                <div class="card-title"><span class="material-icons-round">collections</span> Результаты</div>
                <div style="display:flex; justify-content:center; margin-top:12px;">
                    <div id="avatarResult1" class="avatar-result-slot" style="width:200px;height:200px;">
                        <span class="material-icons-round" style="font-size:32px; opacity:0.2;">face</span>
                        <span style="font-size:12px; color:var(--text-tertiary); margin-top:4px;">Аватарка</span>
                    </div>
                </div>

                <div class="card-title" style="font-size:13px; margin-top:20px; display:flex; align-items:center; justify-content:space-between;"><span><span class="material-icons-round" style="font-size:16px;">history</span> Галерея аватарок</span><span class="material-icons-round" style="font-size:18px; cursor:pointer; opacity:0.6;" onclick="pyApi('open_output_folder','avatars')" title="Открыть папку с аватарками">folder_open</span></div>
                <div id="avatarGallery" class="preview-gallery"></div>
            </div>
        </div>
    `;
    container.innerHTML = html;
    loadAvatarGallery();
    setTimeout(() => avatarRestoreState(), 100);
}

async function loadAvatarGallery() {
    const gallery = document.getElementById('avatarGallery');
    if (!gallery) return;
    const raw = await pyApi('get_avatars');
    if (!raw) { gallery.innerHTML = '<span style="font-size:12px;color:var(--text-tertiary);">Нет сохранённых аватарок</span>'; return; }
    let items;
    try { items = JSON.parse(raw); } catch (e) { gallery.innerHTML = '<span style="font-size:12px;color:var(--text-tertiary);">Ошибка загрузки</span>'; return; }
    if (items.length === 0) { gallery.innerHTML = '<span style="font-size:12px;color:var(--text-tertiary);">Нет сохранённых аватарок</span>'; return; }
    gallery.innerHTML = items.map(it => `
        <div class="preview-img-wrap avatar-thumb" title="${escHtml(it.name)}" onclick="inspLightbox(this.querySelector('img').src, this.title)">
            <img src="${it.data}" alt="${escHtml(it.name)}" class="preview-img">
        </div>
    `).join('');
}

// Save Avatar form state before leaving page
function avatarSaveFormState() {
    const prompt = document.getElementById('avatarPrompt');
    if (prompt) window._avatarSavedPrompt = prompt.value;
    const model = document.getElementById('avatarModel');
    if (model) window._avatarSavedModel = model.value;
}

// Restore Avatar state when returning to page
function avatarRestoreState() {
    // Restore prompt
    const prompt = document.getElementById('avatarPrompt');
    if (prompt && window._avatarSavedPrompt) {
        prompt.value = window._avatarSavedPrompt;
        // Enable button if prompt is long enough
        const btn = document.getElementById('btnAvatarRender');
        if (btn) btn.disabled = window._avatarSavedPrompt.trim().length < 5;
    }

    // Restore model selection
    const model = document.getElementById('avatarModel');
    if (model && window._avatarSavedModel) model.value = window._avatarSavedModel;

    // Restore last results
    if (window._avatarLastResults && window._avatarLastResults.length > 0) {
        for (let i = 0; i < window._avatarLastResults.length; i++) {
            const item = window._avatarLastResults[i];
            const slot = document.getElementById(`avatarResult${i + 1}`);
            if (slot && item.b64) {
                const safePath = item.file_path ? item.file_path.replace(/\\/g, '/') : '';
                slot.innerHTML = `<img src="${item.b64}" style="width:100%;height:100%;object-fit:cover;border-radius:12px;cursor:pointer;" onclick="pyApi('open_file','${safePath.replace(/'/g, "\\'")}')">`;
            }
        }
    }

    // Show in-progress state
    if (window._avatarGenerating) {
        const btn = document.getElementById('btnAvatarRender');
        const status = document.getElementById('avatarStatus');
        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<span class="spinner"></span> Генерирую...';
        }
        if (status) {
            status.innerHTML = '🧑 Генерация аватарки...';
            status.style.color = 'var(--warning)';
        }
    }
}

// ========== SEO TOOL ==========
function seoSaveFormState() {
    const topic = document.getElementById('seoTopic');
    if (topic) window._seoSavedTopic = topic.value;
    const lang = document.getElementById('seoLang');
    if (lang) window._seoSavedLang = lang.value;
}

function seoRestoreState() {
    const topic = document.getElementById('seoTopic');
    if (topic && window._seoSavedTopic) topic.value = window._seoSavedTopic;
    const lang = document.getElementById('seoLang');
    if (lang && window._seoSavedLang) lang.value = window._seoSavedLang;

    // Restore last result
    if (window._seoLastResult) {
        const resultsDiv = document.getElementById('seoResults');
        if (resultsDiv) resultsDiv.classList.remove('hidden');
        const titleEl = document.getElementById('seoTitle');
        const descEl = document.getElementById('seoDescription');
        if (titleEl) titleEl.textContent = window._seoLastResult.title || '';
        if (descEl) descEl.textContent = window._seoLastResult.description || '';
    }
}

function renderSEOTool(container) {
    let html = `
        <div class="page-header">
            <h1 class="page-title"><span class="accent">🔍 SEO Generator</span></h1>
            <p class="page-subtitle">AI-генерация заголовков и описаний</p>
        </div>

        <div class="card mb-16">
            <div class="card-title"><span class="material-icons-round">edit</span> Настройки SEO</div>
            <div class="form-group">
                <label class="form-label">Тема видео</label>
                <input class="form-input" id="seoTopic" placeholder="О чём видео?" value="${escHtml((GW.projects[GW.activeProjectIndex] || {}).topic || '')}">
            </div>
            <div class="form-group">
                <label class="form-label">Язык</label>
                <select class="form-select" id="seoLang">
                    ${getLanguageOptions((GW.projects[GW.activeProjectIndex] || {}).language)}
                </select>
            </div>
            <button class="btn btn-gold btn-block" onclick="generateSEO()" id="btnSeoGenerate">
                <span class="material-icons-round" style="font-size:16px;">auto_awesome</span> Сгенерировать SEO
            </button>
        </div>

        <div id="seoResults" class="hidden">
            <div class="card mb-16">
                <div style="display:flex; align-items:center; justify-content:space-between;">
                    <div class="card-title" style="margin-bottom:0;"><span class="material-icons-round">title</span> Заголовок</div>
                    <button class="btn btn-ghost btn-sm" onclick="copyToClipboard('seoTitle')" title="Копировать">
                        <span class="material-icons-round" style="font-size:14px;">content_copy</span>
                    </button>
                </div>
                <div id="seoTitle" style="font-size:16px; font-weight:600; color:var(--text-primary); padding:12px; background:var(--bg-input); border-radius:8px; margin-top:8px; user-select:text; cursor:text;"></div>
            </div>
            <div class="card mb-16">
                <div style="display:flex; align-items:center; justify-content:space-between;">
                    <div class="card-title" style="margin-bottom:0;"><span class="material-icons-round">description</span> Описание</div>
                    <button class="btn btn-ghost btn-sm" onclick="copyToClipboard('seoDescription')" title="Копировать">
                        <span class="material-icons-round" style="font-size:14px;">content_copy</span>
                    </button>
                </div>
                <div id="seoDescription" style="font-size:13px; color:var(--text-secondary); padding:12px; background:var(--bg-input); border-radius:8px; white-space:pre-wrap; margin-top:8px; user-select:text; cursor:text;"></div>
            </div>
            <button class="btn btn-gold btn-block" onclick="copyAllSEO()">
                <span class="material-icons-round" style="font-size:16px;">content_copy</span> Копировать всё
            </button>
        </div>
    `;
    container.innerHTML = html;
    setTimeout(() => seoRestoreState(), 100);
}

async function generateSEO() {
    const topic = document.getElementById('seoTopic')?.value?.trim();
    const lang = document.getElementById('seoLang')?.value || 'Русский';
    if (!topic || topic.length < 3) {
        showToast('Введите тему видео (минимум 3 символа)!', 'warning');
        return;
    }
    seoSaveFormState();
    const btn = document.getElementById('btnSeoGenerate');
    if (btn) { btn.disabled = true; btn.textContent = '⏳ Генерация...'; }
    logToConsole('🔍 Генерация SEO для: ' + topic);

    try {
        const raw = await pyApi('generate_seo', topic, lang);
        if (!raw) {
            showToast('Ошибка генерации SEO', 'error');
            return;
        }
        let data;
        try { data = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) { data = { title: raw, description: '' }; }

        const resultsDiv = document.getElementById('seoResults');
        if (resultsDiv) resultsDiv.classList.remove('hidden');

        const titleEl = document.getElementById('seoTitle');
        if (titleEl) titleEl.textContent = data.title || '—';

        const descEl = document.getElementById('seoDescription');
        if (descEl) descEl.textContent = data.description || '—';

        // Cache result for tab-switch persistence
        window._seoLastResult = { title: data.title || '', description: data.description || '' };

        showToast('SEO сгенерирован!', 'success');
    } catch (e) {
        showToast('Ошибка: ' + e.message, 'error');
        logToConsole('❌ SEO ошибка: ' + e.message);
    } finally {
        if (btn) { btn.disabled = false; btn.innerHTML = '<span class="material-icons-round" style="font-size:16px;">auto_awesome</span> Сгенерировать SEO'; }
    }
}

// ========== SETTINGS ==========

function renderSettings(container) {
    let html = `
        <div class="page-header">
            <h1 class="page-title"><span class="accent">⚙ Настройки</span></h1>
            <p class="page-subtitle">Конфигурация приложения</p>
        </div>

        <div class="settings-grid">
            <!-- Поддержка (наверху для быстрого доступа) -->
            <div class="settings-section" style="background: linear-gradient(135deg, rgba(235,203,139,0.06), rgba(235,203,139,0.01)); border: 1px solid rgba(235,203,139,0.12);">
                <div class="settings-section-title">
                    <span class="material-icons-round">support_agent</span> Поддержка
                </div>
                <button class="btn btn-sm" onclick="showOnboarding()" style="width:100%; margin-bottom:10px; background:rgba(235,203,139,0.1); border:1px solid rgba(235,203,139,0.3); color:var(--gold, #EBCB8B); display:flex; align-items:center; justify-content:center; gap:6px;">
                    <span class="material-icons-round" style="font-size:16px;">school</span>
                    Пройти обучение заново
                </button>
                <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:10px;">
                    Опишите проблему и отправьте отчёт — логи приложатся автоматически
                </p>
                <div class="form-group" style="margin-bottom:10px;">
                    <textarea class="form-input" id="settingsErrorDesc" rows="2"
                        placeholder="Опишите проблему (необязательно)"></textarea>
                </div>
                <div style="display:flex; gap:8px;">
                    <button class="btn btn-sm" onclick="sendErrorReportFromSettings()" style="flex:1; background:rgba(235,203,139,0.1); border:1px solid rgba(235,203,139,0.3); color:var(--gold); display:flex; align-items:center; justify-content:center; gap:6px;">
                        <span class="material-icons-round" style="font-size:16px;">send</span>
                        Отправить отчёт
                    </button>
                    <button class="btn btn-sm" onclick="exportLogs()" style="flex:1; background:rgba(235,203,139,0.1); border:1px solid rgba(235,203,139,0.3); color:var(--gold, #EBCB8B); display:flex; align-items:center; justify-content:center; gap:6px;">
                        <span class="material-icons-round" style="font-size:16px;">save</span>
                        Сохранить логи
                    </button>
                </div>
            </div>

            <!-- Google Аккаунт -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">account_circle</span> Google Аккаунт
                </div>
                <button class="btn btn-sm btn-block mb-8" onclick="pyApi('import_chrome_cookies')" style="background:rgba(59,130,246,0.1); border:1px solid rgba(59,130,246,0.3); color:#3B82F6;">
                    🌐 Импортировать из Chrome
                </button>
                <div id="browserLoginForm" style="background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.08); border-radius:12px; padding:14px; margin-bottom:8px;">
                    <div style="font-size:11px; font-weight:700; letter-spacing:0.8px; text-transform:uppercase; color:var(--gold); margin-bottom:12px;">
                        🔑 Добавить Google аккаунт
                    </div>
                    <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:10px;">
                        Откроется браузер — войдите в Google аккаунт. Куки сохранятся автоматически.
                    </p>
                    <button class="btn btn-sm btn-block" onclick="addGoogleAccountBrowser()" id="addAccountBtn"
                            style="background:linear-gradient(135deg, var(--gold, #EBCB8B), var(--gold-dim, #D4AF37)); color:#000; font-weight:700; border:none;">
                        🌐 Войти через Google
                    </button>
                    <div id="browserLoginStatus" style="margin-top:8px; font-size:11px; display:none;"></div>
                </div>
                <div id="autoLoginForm" style="background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.08); border-radius:12px; padding:14px; margin-top:8px; margin-bottom:8px;">
                    <div style="font-size:11px; font-weight:700; letter-spacing:0.8px; text-transform:uppercase; color:var(--gold); margin-bottom:12px;">
                        Автологин
                    </div>
                    <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:10px;">
                        Введите данные Google аккаунтов. 2FA секрет — необязательно.
                    </p>
                    <div id="autoLoginEntries"></div>
                    <button class="btn btn-sm btn-block" onclick="addAutoLoginEntry()"
                            style="background:rgba(255,255,255,0.05); border:1px dashed rgba(255,255,255,0.2); color:var(--text-secondary); font-size:11px; margin-bottom:8px;">
                        + Добавить ещё аккаунт
                    </button>
                    <button class="btn btn-sm btn-block" onclick="autoLoginAccounts()" id="autoLoginBtn"
                            style="background:linear-gradient(135deg, #4CAF50, #45a049); color:#fff; font-weight:700; border:none;">
                        Войти во все аккаунты
                    </button>
                    <div id="autoLoginStatus" style="margin-top:8px; font-size:11px; display:none;"></div>
                </div>
                <div id="accountsListContainer" style="margin-top:10px;"></div>
                <button class="btn btn-sm btn-block" onclick="checkAccountsHealth()" id="checkAccountsBtn"
                        style="background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.1); color:var(--text-secondary); margin-top:8px; font-size:11px;">
                    🔍 Проверить аккаунты
                </button>
                <button class="btn btn-sm btn-block" onclick="restoreAllAccounts()" id="restoreAccountsBtn"
                        style="background:rgba(76,175,80,0.1); border:1px solid rgba(76,175,80,0.3); color:#4CAF50; margin-top:4px; font-size:11px; display:none;">
                    Восстановить все аккаунты
                </button>
                <div id="restoreStatus" style="margin-top:4px; font-size:11px; display:none;"></div>
                <button class="btn btn-sm btn-block" onclick="pyApi('open_buy_account')" style="background:rgba(212,175,55,0.1); border:1px solid rgba(212,175,55,0.3); color:var(--gold); margin-top:10px;">
                    🛒 Купить аккаунт у администратора
                </button>
            </div>

            <!-- Озвучка -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">record_voice_over</span> Озвучка (TTS)
                </div>

                <!-- ElevenLabs API -->
                <p style="font-size:12px; font-weight:600; margin-bottom:4px; opacity:0.5;">ElevenLabs API ${helpIcon('Ключ для ElevenLabs TTS. Для Edge TTS (бесплатно) ключ не нужен.')}</p>
                <p style="font-size:11px; color:#EF4444; margin-bottom:8px;">
                    Временно недоступен — используйте ElevenLabs API #2 ниже
                </p>
                <div class="form-group" style="margin-bottom:8px;">
                    <label class="form-label">API-ключ</label>
                    <div style="display:flex; gap:6px; align-items:center;">
                        <input type="password" class="form-input" id="settVoicerApiKey" value="${GW.config.voicer_api_key || ''}" placeholder="Вставьте API-ключ..." style="flex:1; min-width:0;">
                        <button class="btn btn-sm" onclick="checkVoicerKey()" style="white-space:nowrap; height:36px; padding:0 12px;">Проверить</button>
                    </div>
                    <p id="voicerBalanceInfo" style="font-size:11px; color:var(--text-tertiary); margin-top:4px;"></p>
                </div>
                <div class="form-group" style="margin-bottom:8px;">
                    <label class="form-label">Шаблон голоса ${helpIcon('Голос для озвучки видео через ElevenLabs API.')}</label>
                    <div style="display:flex; gap:6px; align-items:center;">
                        <select class="form-select" id="settVoicerTemplate" style="flex:1; min-width:0;" onchange="updateVoicerSettingsPreview()">
                            <option value="">Голос не выбран</option>
                        </select>
                        <button class="btn btn-sm" onclick="loadVoicerTemplatesSettings()" style="white-space:nowrap; height:36px; padding:0 12px;">Загрузить</button>
                    </div>
                </div>
                <div id="voicerTemplatePreview" style="font-size:10px; color:var(--text-tertiary);"></div>

                <!-- YO-YO ElevenLabs API #2 -->
                <div style="margin-top:16px; padding-top:12px; border-top:1px solid var(--border-color);">
                <p style="font-size:12px; font-weight:600; margin-bottom:4px;">ElevenLabs API #2 (YO-YO) ${helpIcon('Второй провайдер ElevenLabs TTS через YO-YO Service. Другой бот, другой ключ.')}</p>
                <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:8px;">
                    Получите API-ключ в Telegram-боте
                </p>
                <button class="btn btn-sm btn-block mb-8" onclick="pyApi('open_external_url', 'https://t.me/yoyo_studio_bot')" style="background:rgba(16,185,129,0.1); border:1px solid rgba(16,185,129,0.3); color:#10B981;">
                    🤖 Получить ключ в Telegram (@yoyo_studio_bot)
                </button>
                <div class="form-group" style="margin-bottom:8px;">
                    <label class="form-label">API-ключ #2</label>
                    <div style="display:flex; gap:6px; align-items:center;">
                        <input type="password" class="form-input" id="settYoyoApiKey" value="${GW.config.yoyo_api_key || ''}" placeholder="Вставьте API-ключ YO-YO..." style="flex:1; min-width:0;">
                        <button class="btn btn-sm" onclick="checkYoyoKey()" style="white-space:nowrap; height:36px; padding:0 12px;">Проверить</button>
                    </div>
                    <p id="yoyoBalanceInfo" style="font-size:11px; color:var(--text-tertiary); margin-top:4px;"></p>
                </div>
                <div class="form-group" style="margin-bottom:8px;">
                    <label class="form-label">Шаблон голоса #2 ${helpIcon('Голос для озвучки видео через YO-YO ElevenLabs API.')}</label>
                    <div style="display:flex; gap:6px; align-items:center;">
                        <select class="form-select" id="settYoyoTemplate" style="flex:1; min-width:0;" onchange="updateYoyoSettingsPreview()">
                            <option value="">Голос не выбран</option>
                        </select>
                        <button class="btn btn-sm" onclick="loadYoyoTemplatesSettings()" style="white-space:nowrap; height:36px; padding:0 12px;">Загрузить</button>
                    </div>
                </div>
                <div id="yoyoTemplatePreview" style="font-size:10px; color:var(--text-tertiary);"></div>
                </div>

                <!-- ─── ElevenLabs API #3 (Voicer mat3u) ─────────────────── -->
                <div style="margin-top:16px; padding-top:12px; border-top:1px solid var(--border-color);">
                <p style="font-size:12px; font-weight:600; margin-bottom:4px;">ElevenLabs API #3 (Voicer mat3u) ${helpIcon('Третий провайдер ElevenLabs TTS через Voicer mat3u. Отдельный сервис, отдельный ключ.')}</p>
                <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:8px;">
                    Получите API-ключ на voicer.mat3u.com
                </p>
                <button class="btn btn-sm btn-block mb-8" onclick="pyApi('open_external_url', 'https://voicer.mat3u.com')" style="background:rgba(16,185,129,0.1); border:1px solid rgba(16,185,129,0.3); color:#10B981;">
                    🌐 Получить ключ (voicer.mat3u.com)
                </button>
                <div class="form-group" style="margin-bottom:8px;">
                    <label class="form-label">API-ключ #3</label>
                    <div style="display:flex; gap:6px; align-items:center;">
                        <input type="password" class="form-input" id="settVoicerMat3uApiKey" value="${GW.config.voicer_mat3u_api_key || ''}" placeholder="Вставьте API-ключ Voicer mat3u..." style="flex:1; min-width:0;">
                        <button class="btn btn-sm" onclick="checkVoicerMat3uKey()" style="white-space:nowrap; height:36px; padding:0 12px;">Проверить ключ</button>
                    </div>
                    <p id="voicerMat3uBalanceInfo" style="font-size:11px; color:var(--text-tertiary); margin-top:4px;"></p>
                </div>
                <div class="form-group" style="margin-bottom:8px;">
                    <label class="form-label" for="settVoicerMat3uVoice">Голос ${helpIcon('Голос для озвучки. Для русских видео берите 🇷🇺-голоса.')}</label>
                    <p style="font-size:11px; color:#10B981; margin-top:4px; margin-bottom:4px;">
                        💡 Не знаете что выбрать? Возьмите "🇷🇺 Мужской — Диктор" — универсально.
                    </p>
                    <div style="display:flex; gap:6px; align-items:center;">
                        <select class="form-select" id="settVoicerMat3uVoice" style="flex:1; min-width:0;" onchange="saveSettings()"></select>
                        <button class="btn btn-sm" onclick="playVoicerMat3uPreview('settVoicerMat3uVoice')" style="white-space:nowrap; height:36px; padding:0 12px;">🔊 Прослушать</button>
                    </div>
                    <p id="voicerMat3uPreviewStatus" style="font-size:11px; color:var(--text-tertiary); margin-top:4px;"></p>
                </div>
                <details style="margin-top:12px;">
                    <summary style="cursor:pointer; font-size:12px; color:var(--text-secondary); padding:8px 0;">⚙️ Расширенные настройки</summary>
                    <div style="padding-top:8px;">
                        <div class="form-group">
                            <label class="form-label" for="settVoicerMat3uCustomVoiceId">Custom voice_id ${helpIcon('Свой ElevenLabs voice_id, если нужного голоса нет в списке. 20-значный ID.')}</label>
                            <input type="text" class="form-input" id="settVoicerMat3uCustomVoiceId" value="" placeholder="например, AB9XsbSA4eLG12t2myjN" onchange="saveSettings()">
                        </div>
                        <div class="form-group">
                            <label class="form-label" for="settVoicerMat3uModelId">Модель ElevenLabs</label>
                            <select class="form-select" id="settVoicerMat3uModelId" onchange="saveSettings()">
                                <option value="eleven_multilingual_v2">eleven_multilingual_v2 (рекомендуется)</option>
                                <option value="eleven_turbo_v2_5">eleven_turbo_v2_5 (быстрее)</option>
                                <option value="eleven_flash_v2_5">eleven_flash_v2_5 (ультра-быстро)</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label class="form-label" for="settVoicerMat3uStability">Стабильность (<span id="voicerMat3uStabilityValue">0.5</span>)</label>
                            <input type="range" id="settVoicerMat3uStability" min="0" max="1" step="0.05" value="0.5"
                                   oninput="document.getElementById('voicerMat3uStabilityValue').textContent=this.value;"
                                   onchange="saveSettings()">
                        </div>
                        <div class="form-group">
                            <label class="form-label" for="settVoicerMat3uSimilarity">Схожесть с оригиналом (<span id="voicerMat3uSimilarityValue">0.75</span>)</label>
                            <input type="range" id="settVoicerMat3uSimilarity" min="0" max="1" step="0.05" value="0.75"
                                   oninput="document.getElementById('voicerMat3uSimilarityValue').textContent=this.value;"
                                   onchange="saveSettings()">
                        </div>
                        <div class="form-group">
                            <label class="form-label" for="settVoicerMat3uStyle">Стиль (<span id="voicerMat3uStyleValue">0.0</span>)</label>
                            <input type="range" id="settVoicerMat3uStyle" min="0" max="1" step="0.05" value="0"
                                   oninput="document.getElementById('voicerMat3uStyleValue').textContent=this.value;"
                                   onchange="saveSettings()">
                        </div>
                        <div class="form-group">
                            <label class="form-label" for="settVoicerMat3uSpeed">Скорость (<span id="voicerMat3uSpeedValue">1.0</span>x)</label>
                            <input type="range" id="settVoicerMat3uSpeed" min="0.5" max="2" step="0.05" value="1.0"
                                   oninput="document.getElementById('voicerMat3uSpeedValue').textContent=this.value;"
                                   onchange="saveSettings()">
                        </div>
                    </div>
                </details>
                </div>

                <!-- ─── ElevenLabs Direct Web (5-й TTS) ─────────────────── -->
                <div style="margin-top:16px; padding-top:12px; border-top:1px solid var(--border-color);">
                <p style="font-size:12px; font-weight:600; margin-bottom:4px;">ElevenLabs (Web) ${helpIcon('Прямой ElevenLabs через ваш аккаунт. FREE: 10 000 символов/мес. Войдите — и работайте с любыми голосами из публичной библиотеки.')}</p>
                <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:8px;">
                    Свой аккаунт ElevenLabs (Google или email+пароль). Без посредников, своя квота.
                </p>

                <!-- Login state (показывается если не залогинен) -->
                <div id="elevenWebLoginPanel" style="display:${(GW.config.elevenlabs_web_refresh_token||'').trim() ? 'none' : 'block'}">
                    <button class="btn btn-sm btn-block" onclick="openElevenWebLogin()" style="background:rgba(16,185,129,0.1); border:1px solid rgba(16,185,129,0.3); color:#10B981;">
                        🔑 Войти в ElevenLabs
                    </button>
                    <details style="margin-top:8px;">
                        <summary style="cursor:pointer; font-size:11px; color:var(--text-secondary);">Не получается? Ввести refresh token вручную</summary>
                        <div style="padding-top:6px;">
                            <textarea id="elevenWebManualRT" class="form-input" rows="3" placeholder='Вставьте JSON из localStorage: DevTools → Application → LocalStorage → ключ начинается с "firebase:authUser:". Скопируйте всё значение.' style="font-family:monospace; font-size:11px;"></textarea>
                            <button class="btn btn-sm" onclick="elevenWebSubmitManualRT()" style="margin-top:6px;">💾 Сохранить</button>
                        </div>
                    </details>
                </div>

                <!-- Logged-in state -->
                <div id="elevenWebStatusPanel" style="display:${(GW.config.elevenlabs_web_refresh_token||'').trim() ? 'block' : 'none'}">
                    <p style="font-size:11px; color:#10B981;">✅ Вошли как: <span id="elevenWebEmail">${GW.config.elevenlabs_web_email || ''}</span></p>
                    <p id="elevenWebQuota" style="font-size:11px; color:var(--text-tertiary); margin-top:4px;">Загрузка лимита...</p>
                    <div style="display:flex; gap:6px; margin-top:8px;">
                        <button class="btn btn-sm" onclick="openElevenWebLibrary()" style="flex:1;">📚 Voice Library</button>
                        <button class="btn btn-sm" onclick="elevenWebRefreshStatus()" style="flex:0 0 auto;" title="Обновить лимит">🔄</button>
                        <button class="btn btn-sm" onclick="elevenWebLogout()" style="flex:0 0 auto;" title="Выйти">🚪</button>
                    </div>

                    <!-- My voices dropdown (settings) -->
                    <div class="form-group" style="margin-top:12px;">
                        <label class="form-label">Голос для TTS</label>
                        <div style="display:flex; gap:6px;">
                            <select class="form-select" id="settElevenWebVoice" style="flex:1;" onchange="saveSettings()">
                                <option value="">— нет добавленных голосов —</option>
                            </select>
                            <button class="btn btn-sm" onclick="playElevenWebPreview('settElevenWebVoice')" title="Прослушать" style="white-space:nowrap; height:36px; padding:0 12px;">🔊</button>
                            <button class="btn btn-sm" onclick="removeMyVoiceFromSettings()" title="Удалить выбранный голос" style="white-space:nowrap; height:36px; padding:0 12px;">🗑</button>
                        </div>
                        <p id="elevenWebVoiceStatus" style="font-size:10px; color:var(--text-tertiary); margin-top:2px;">
                            Откройте Voice Library, чтобы добавить голоса.
                        </p>
                    </div>

                    <details style="margin-top:12px;">
                        <summary style="cursor:pointer; font-size:12px; color:var(--text-secondary); padding:8px 0;">⚙️ Расширенные настройки</summary>
                        <div style="padding-top:8px;">
                            <!-- Model dropdown -->
                            <div class="form-group">
                                <label class="form-label">Модель ElevenLabs</label>
                                <select class="form-select" id="settElevenWebModel" onchange="saveSettings()">
                                    <option value="eleven_v3" ${(GW.config.elevenlabs_web_default_model||'eleven_v3') === 'eleven_v3' ? 'selected' : ''}>eleven_v3 (рекомендуется, выразительная)</option>
                                    <option value="eleven_multilingual_v2" ${GW.config.elevenlabs_web_default_model === 'eleven_multilingual_v2' ? 'selected' : ''}>eleven_multilingual_v2 (стабильная)</option>
                                    <option value="eleven_turbo_v2_5" ${GW.config.elevenlabs_web_default_model === 'eleven_turbo_v2_5' ? 'selected' : ''}>eleven_turbo_v2_5 (быстрая)</option>
                                    <option value="eleven_flash_v2_5" ${GW.config.elevenlabs_web_default_model === 'eleven_flash_v2_5' ? 'selected' : ''}>eleven_flash_v2_5 (ультра-быстрая)</option>
                                </select>
                            </div>
                            <!-- Sliders -->
                            <div class="form-group">
                                <label class="form-label" for="settElevenWebStability">Стабильность (<span id="elevenWebStabilityValue">${(GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.stability) ?? 0.5}</span>)</label>
                                <input type="range" id="settElevenWebStability" min="0" max="1" step="0.05" value="${(GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.stability) ?? 0.5}"
                                       oninput="document.getElementById('elevenWebStabilityValue').textContent=this.value;"
                                       onchange="saveSettings()">
                            </div>
                            <div class="form-group">
                                <label class="form-label" for="settElevenWebSimilarity">Similarity Boost (<span id="elevenWebSimilarityValue">${(GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.similarity_boost) ?? 0.75}</span>)</label>
                                <input type="range" id="settElevenWebSimilarity" min="0" max="1" step="0.05" value="${(GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.similarity_boost) ?? 0.75}"
                                       oninput="document.getElementById('elevenWebSimilarityValue').textContent=this.value;"
                                       onchange="saveSettings()">
                            </div>
                            <div class="form-group">
                                <label class="form-label" for="settElevenWebStyle">Style (<span id="elevenWebStyleValue">${(GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.style) ?? 0.0}</span>)</label>
                                <input type="range" id="settElevenWebStyle" min="0" max="1" step="0.05" value="${(GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.style) ?? 0.0}"
                                       oninput="document.getElementById('elevenWebStyleValue').textContent=this.value;"
                                       onchange="saveSettings()">
                            </div>
                            <div class="form-group">
                                <label class="form-label" for="settElevenWebSpeed">Скорость (<span id="elevenWebSpeedValue">${(GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.speed) ?? 1.0}</span>x)</label>
                                <input type="range" id="settElevenWebSpeed" min="0.7" max="1.2" step="0.05" value="${(GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.speed) ?? 1.0}"
                                       oninput="document.getElementById('elevenWebSpeedValue').textContent=this.value;"
                                       onchange="saveSettings()">
                            </div>
                            <div class="setting-row" style="margin-top:8px;">
                                <span class="setting-label">Speaker Boost</span>
                                <input type="checkbox" id="settElevenWebSpeakerBoost" ${((GW.config.elevenlabs_web_voice_settings && GW.config.elevenlabs_web_voice_settings.use_speaker_boost) ?? true) ? 'checked' : ''} onchange="saveSettings()">
                            </div>
                        </div>
                    </details>
                </div>
                </div>
            </div>

            <!-- System Dependencies -->
            <div class="settings-section" style="background: linear-gradient(135deg, rgba(16,185,129,0.06), rgba(16,185,129,0.01)); border: 1px solid rgba(16,185,129,0.12);">
                <div class="settings-section-title">
                    <span class="material-icons-round">extension</span> Системные зависимости
                </div>
                <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:10px;">
                    Полная диагностика: Python-пакеты, CLI-инструменты, браузеры
                </p>
                <div id="depsStatusContainer" style="margin-bottom:10px; font-size:12px; color:var(--text-secondary); max-height:250px; overflow-y:auto;">
                    <span style="color:var(--text-tertiary);">Нажмите "Проверить" для диагностики</span>
                </div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    <button class="btn btn-sm" onclick="checkDependencies()" id="btnCheckDeps" style="font-size:12px; padding:4px 12px; background:rgba(16,185,129,0.1); border:1px solid rgba(16,185,129,0.3); color:#10B981;">
                        <span class="material-icons-round" style="font-size:14px; vertical-align:middle;">search</span> Проверить
                    </button>
                    <button class="btn btn-sm" onclick="installDependencies()" id="btnInstallDeps" style="font-size:12px; padding:4px 12px; background:rgba(235,203,139,0.1); border:1px solid rgba(235,203,139,0.3); color:var(--gold);">
                        <span class="material-icons-round" style="font-size:14px; vertical-align:middle;">download</span> Установить всё
                    </button>
                </div>
            </div>

            <!-- Диагностика сети -->
            <div class="settings-section" style="background: linear-gradient(135deg, rgba(96,165,250,0.06), rgba(96,165,250,0.01)); border: 1px solid rgba(96,165,250,0.12);">
                <div class="settings-section-title">
                    <span class="material-icons-round">network_check</span> Диагностика сети
                </div>
                <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:10px;">
                    Проверка IP, доступности Google, reCAPTCHA и браузера. Результат в консоли.
                </p>
                <div id="netDiagResult" style="margin-bottom:10px; font-size:12px; color:var(--text-secondary);"></div>
                <button class="btn btn-sm" onclick="runNetworkDiagnostic()" id="btnNetDiag" style="font-size:12px; padding:4px 12px; background:rgba(96,165,250,0.1); border:1px solid rgba(96,165,250,0.3); color:#60A5FA; display:flex; align-items:center; gap:6px;">
                    <span class="material-icons-round" style="font-size:14px;">network_check</span> Запустить диагностику
                </button>
            </div>

            <!-- Видео кодек -->
            <div class="settings-section">
                <div class="settings-section-title">
                    <span class="material-icons-round">videocam</span> Видео кодек ${helpIcon('Кодек для финального видео. Авто выбирает лучший доступный (H.265 → H.264).')}
                </div>
                <p style="font-size:11px; color:var(--text-tertiary); margin-bottom:8px;">
                    Кодек для сборки финального видео. Авто = лучший доступный
                </p>
                <select class="form-select" id="selVideoCodec" onchange="GW.config.video_codec = this.value" style="width:100%; padding:8px; background:var(--bg-primary); color:var(--text-primary); border:1px solid var(--border); border-radius:8px; font-size:13px;">
                    <option value="auto" ${(GW.config.video_codec || 'auto') === 'auto' ? 'selected' : ''}>Авто (рекомендуется)</option>
                    <option value="libx264" ${GW.config.video_codec === 'libx264' ? 'selected' : ''}>H.264 (CPU)</option>
                    <option value="libx265" ${GW.config.video_codec === 'libx265' ? 'selected' : ''}>H.265 / HEVC (CPU)</option>
                    <option value="libaom-av1" ${GW.config.video_codec === 'libaom-av1' ? 'selected' : ''}>AV1 (CPU, медленный)</option>
                    <option value="libvpx-vp9" ${GW.config.video_codec === 'libvpx-vp9' ? 'selected' : ''}>VP9 (CPU)</option>
                    <option value="h264_nvenc" ${GW.config.video_codec === 'h264_nvenc' ? 'selected' : ''}>H.264 NVENC (NVIDIA GPU)</option>
                    <option value="hevc_nvenc" ${GW.config.video_codec === 'hevc_nvenc' ? 'selected' : ''}>H.265 NVENC (NVIDIA GPU)</option>
                </select>
            </div>

        </div>

        <div class="glow-line"></div>

        <div class="flex gap-12" style="justify-content:flex-end;">
            <button class="btn btn-gold btn-lg" onclick="saveSettings()">
                <span class="material-icons-round" style="font-size:16px;">save</span> Сохранить настройки
            </button>
        </div>
    `;
    container.innerHTML = html;
    loadAccountsList();
    initAutoLoginForm();
}

// ═══════════════════════════════════════════════════════════
// Queue tab — batch prompts via QueueService
// ═══════════════════════════════════════════════════════════

// queuePollTimer, queueReferences — moved to GW
const QUEUE_FORM_KEY = 'queue_form_state_v1';

function renderQueuePage(container) {
    container.innerHTML = `
        <div class="card" style="padding:16px;">
            <h3 style="margin-top:0;">Очередь</h3>
            <p class="text-muted" style="font-size:12px;">
                Введи список промптов — каждый на новой строке. Они сгенерируются пачкой через тот же движок, что в Проекте. Результаты — в отдельную папку.
            </p>

            <div class="form-row" style="gap:12px; margin-bottom:12px;">
                <label><input type="radio" name="queueCategory" value="images" checked onchange="queueCategoryChanged()"> Картинки</label>
                <label><input type="radio" name="queueCategory" value="videos" onchange="queueCategoryChanged()"> Видео <span id="queueVideoProBadge" class="badge-pro" style="display:none;">PRO</span></label>
            </div>

            <div id="queueImagesParams" class="queue-params">
                <div class="form-row" style="gap:8px; margin-bottom:8px;">
                    <label style="flex:1;">Модель
                        <select id="queueImgModel" class="form-select" onchange="queueCategoryChanged(); queueSaveFormToLocalStorage();">
                            <option value="banana:GEM_PIX_2">Banana (GEM_PIX_2)</option>
                            <option value="banana:NARWHAL">Banana (NARWHAL)</option>
                            <option value="imagen:IMAGEN_3_5">Imagen 3.5</option>
                            <option value="whisk:">Whisk</option>
                        </select>
                    </label>
                    <label style="flex:1;">Aspect ratio
                        <select id="queueImgAspect" class="form-select" onchange="queueSaveFormToLocalStorage()">
                            <option>16:9</option>
                            <option>9:16</option>
                            <option>1:1</option>
                        </select>
                    </label>
                    <label style="flex:1;">Режим
                        <select id="queueImgSpeed" class="form-select" onchange="queueSaveFormToLocalStorage()">
                            <option value="turbo">Turbo</option>
                            <option value="normal">Normal</option>
                            <option value="safe">Safe</option>
                        </select>
                    </label>
                </div>
            </div>

            <div id="queueVideosParams" class="queue-params" style="display:none;">
                <div class="form-row" style="gap:8px; margin-bottom:8px;">
                    <label style="flex:1;">Тип
                        <select id="queueVidMode" class="form-select" onchange="queueCategoryChanged(); queueSaveFormToLocalStorage();">
                            <option value="t2v">Text-to-Video (t2v)</option>
                            <option value="i2v">Image-to-Video (i2v)</option>
                        </select>
                    </label>
                    <label style="flex:1;">Aspect ratio
                        <select id="queueVidAspect" class="form-select" onchange="queueSaveFormToLocalStorage()">
                            <option>16:9</option>
                            <option>9:16</option>
                        </select>
                    </label>
                    <label style="flex:1;">Режим
                        <select id="queueVidSpeed" class="form-select" onchange="queueSaveFormToLocalStorage()">
                            <option value="turbo">Turbo</option>
                            <option value="normal">Normal</option>
                            <option value="safe">Safe</option>
                        </select>
                    </label>
                    <label style="flex:1;">Модель Veo
                        <select id="queueVidTier" class="form-select" onchange="queueSaveFormToLocalStorage()">
                            <option value="lite" selected>Lite (0 кредитов)</option>
                            <option value="fast">Fast (10 кредитов)</option>
                        </select>
                    </label>
                </div>
            </div>

            <div id="queueRefsSection" style="margin-bottom:12px;">
                <label style="display:block; margin-bottom:4px;">
                    Референсы <span id="queueRefsHint" class="text-muted" style="font-size:11px;">(опционально)</span>
                </label>
                <button class="btn btn-outline" onclick="queueUploadReference()">+ Добавить картинку</button>
                <div id="queueRefsList" style="display:flex; flex-wrap:wrap; gap:8px; margin-top:8px;"></div>
            </div>

            <label style="display:block; margin-bottom:4px;">Промпты (один на строку):</label>
            <textarea id="queuePrompts" rows="8" class="form-control" style="font-family:monospace; font-size:12px;" oninput="queueSaveFormToLocalStorage(); queueUpdateCount();"></textarea>
            <div class="form-row" style="justify-content:space-between; margin-top:4px;">
                <div>
                    <button class="btn btn-outline btn-sm" onclick="queueImportPrompts()">Импорт .txt</button>
                    <button class="btn btn-outline btn-sm" onclick="queueInsertTemplate()">Шаблон</button>
                </div>
                <div class="text-muted" style="font-size:12px;">Промптов: <span id="queuePromptCount">0</span></div>
            </div>

            <div class="form-row" style="gap:8px; margin-top:16px;">
                <button class="btn btn-gold" id="queueStartBtn" onclick="queueStart()">&#9654; Запустить</button>
                <button class="btn btn-outline" id="queuePauseBtn" onclick="queuePause()" disabled>&#9646;&#9646; Пауза</button>
                <button class="btn btn-outline" id="queueResumeBtn" onclick="queueResume()" style="display:none;">&#9654; Продолжить</button>
                <button class="btn btn-outline" id="queueStopBtn" onclick="queueStop()" disabled>&#9646; Стоп</button>
                <button class="btn btn-outline" onclick="queueOpenOutputFolder()">&#128193; Папка</button>
            </div>

            <div id="queueProgress" style="margin-top:16px; display:none;">
                <div style="display:flex; justify-content:space-between; font-size:12px; margin-bottom:4px;">
                    <span id="queueProgressText">Готово 0 / 0</span>
                    <span id="queueProgressStatus" class="text-muted"></span>
                </div>
                <div class="progress-bar"><div class="progress-fill" id="queueProgressFill" style="width:0%;"></div></div>
            </div>

            <div style="margin-top:16px;">
                <table class="queue-table" style="width:100%; font-size:12px;">
                    <thead>
                        <tr>
                            <th style="width:36px;">#</th>
                            <th style="width:60px;">Превью</th>
                            <th>Промпт</th>
                            <th style="width:90px;">Статус</th>
                            <th style="width:50px;">Retry</th>
                            <th>Ошибка</th>
                        </tr>
                    </thead>
                    <tbody id="queueResultsBody"></tbody>
                </table>
            </div>
        </div>
    `;

    queueLoadFormFromLocalStorage();
    queueApplyProTier();
    queueCategoryChanged();
    queueUpdateCount();
    queueRenderReferences();
    // Kick an initial state fetch in case there's an in-progress batch
    queueRefreshState();
}

function queueApplyProTier() {
    // Disable video radio if not PRO
    try {
        const isPro = window._isPro || window._isFarmOwner;
        const videosRadio = document.querySelector('input[name="queueCategory"][value="videos"]');
        const proBadge = document.getElementById('queueVideoProBadge');
        if (videosRadio) {
            if (!isPro) {
                videosRadio.disabled = true;
                videosRadio.title = 'Доступно в PRO';
                if (proBadge) proBadge.style.display = 'inline';
            } else {
                videosRadio.disabled = false;
                videosRadio.title = '';
                if (proBadge) proBadge.style.display = 'none';
            }
        }
    } catch (e) {
        console.warn('queueApplyProTier failed:', e);
    }
}

function queueCategoryChanged() {
    const category = document.querySelector('input[name="queueCategory"]:checked')?.value || 'images';
    const imgParams = document.getElementById('queueImagesParams');
    const vidParams = document.getElementById('queueVideosParams');
    if (imgParams) imgParams.style.display = category === 'images' ? '' : 'none';
    if (vidParams) vidParams.style.display = category === 'videos' ? '' : 'none';

    // Reference requirement hint
    const hint = document.getElementById('queueRefsHint');
    if (hint) {
        let text = '(опционально)';
        if (category === 'images') {
            const mdl = document.getElementById('queueImgModel')?.value || '';
            if (mdl.startsWith('whisk')) text = '(обязательно для Whisk)';
        } else {
            const vm = document.getElementById('queueVidMode')?.value || '';
            if (vm === 'i2v') text = '(обязательно для i2v — одна картинка)';
            else text = '(не используется для t2v)';
        }
        hint.textContent = text;
    }
    queueSaveFormToLocalStorage();
}

function queueUpdateCount() {
    const txt = document.getElementById('queuePrompts')?.value || '';
    const n = txt.split('\n').filter(s => s.trim()).length;
    const el = document.getElementById('queuePromptCount');
    if (el) el.textContent = n;
}

function queueSaveFormToLocalStorage() {
    try {
        const data = {
            category: document.querySelector('input[name="queueCategory"]:checked')?.value,
            imgModel: document.getElementById('queueImgModel')?.value,
            imgAspect: document.getElementById('queueImgAspect')?.value,
            imgSpeed: document.getElementById('queueImgSpeed')?.value,
            vidMode: document.getElementById('queueVidMode')?.value,
            vidAspect: document.getElementById('queueVidAspect')?.value,
            vidSpeed: document.getElementById('queueVidSpeed')?.value,
            vidTier: document.getElementById('queueVidTier')?.value,
            prompts: document.getElementById('queuePrompts')?.value,
        };
        localStorage.setItem(QUEUE_FORM_KEY, JSON.stringify(data));
    } catch (e) {
        console.warn('queueSaveFormToLocalStorage failed', e);
    }
}

function queueLoadFormFromLocalStorage() {
    try {
        const raw = localStorage.getItem(QUEUE_FORM_KEY);
        if (!raw) return;
        const data = JSON.parse(raw);
        if (data.category) {
            const r = document.querySelector(`input[name="queueCategory"][value="${data.category}"]`);
            if (r && !r.disabled) r.checked = true;
        }
        const setVal = (id, val) => {
            const el = document.getElementById(id);
            if (el && val !== undefined && val !== null) el.value = val;
        };
        setVal('queueImgModel', data.imgModel);
        setVal('queueImgAspect', data.imgAspect);
        setVal('queueImgSpeed', data.imgSpeed);
        setVal('queueVidMode', data.vidMode);
        setVal('queueVidAspect', data.vidAspect);
        setVal('queueVidSpeed', data.vidSpeed);
        setVal('queueVidTier', data.vidTier);
        setVal('queuePrompts', data.prompts);
    } catch (e) {
        console.warn('queueLoadFormFromLocalStorage failed', e);
    }
}

function queueInsertTemplate() {
    const ta = document.getElementById('queuePrompts');
    if (!ta) return;
    const sample = [
        'кот в скафандре на марсе',
        'собака-самурай в японском саду',
        'лиса-хакер в киберпанк-городе',
    ].join('\n');
    ta.value = (ta.value ? ta.value + '\n' : '') + sample;
    queueUpdateCount();
    queueSaveFormToLocalStorage();
}

async function queueImportPrompts() {
    try {
        // Use a hidden <input type="file"> trick — no pyApi round trip needed
        const inp = document.createElement('input');
        inp.type = 'file';
        inp.accept = '.txt,.csv,.json';
        inp.onchange = async () => {
            const file = inp.files?.[0];
            if (!file) return;
            const text = await file.text();
            let lines = [];
            if (file.name.endsWith('.json')) {
                try {
                    const j = JSON.parse(text);
                    if (Array.isArray(j)) lines = j.map(String);
                    else if (Array.isArray(j.prompts)) lines = j.prompts.map(String);
                } catch { /* fallthrough to text */ }
            }
            if (!lines.length) {
                lines = text.split(/\r?\n/);
            }
            const ta = document.getElementById('queuePrompts');
            if (ta) ta.value = lines.filter(s => s.trim()).join('\n');
            queueUpdateCount();
            queueSaveFormToLocalStorage();
        };
        inp.click();
    } catch (e) {
        alert('Не удалось импортировать: ' + e.message);
    }
}

// ── Reference upload / management ──

async function queueUploadReference() {
    try {
        const raw = await pyApi('queue_upload_reference');
        const res = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!res.ok) {
            if (res.error !== 'Файл не выбран') alert('Ошибка: ' + res.error);
            return;
        }
        GW.queueReferences.push({ name: res.name, data_b64: res.data_b64 });
        queueRenderReferences();
    } catch (e) {
        alert('Не удалось загрузить: ' + e.message);
    }
}

function queueRemoveReference(idx) {
    GW.queueReferences.splice(idx, 1);
    queueRenderReferences();
}

function queueRenderReferences() {
    const host = document.getElementById('queueRefsList');
    if (!host) return;
    host.innerHTML = GW.queueReferences.map((r, i) => `
        <div class="ref-chip" style="display:flex; align-items:center; gap:4px; padding:4px 8px; background:#2a2a2a; border-radius:4px; font-size:11px;">
            <img src="data:image/png;base64,${r.data_b64}" style="width:32px; height:32px; object-fit:cover; border-radius:2px;">
            <span style="max-width:120px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${queueEscapeHtml(r.name)}</span>
            <button class="btn btn-outline btn-sm" onclick="queueRemoveReference(${i})" style="padding:2px 6px;">×</button>
        </div>
    `).join('');
}

function queueEscapeHtml(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({
        '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
    }[c]));
}

// ── Start / pause / resume / stop / open folder ──

async function queueStart() {
    const category = document.querySelector('input[name="queueCategory"]:checked')?.value || 'images';
    const promptsRaw = document.getElementById('queuePrompts')?.value || '';
    const prompts = promptsRaw.split('\n').map(s => s.trim()).filter(Boolean);

    if (!prompts.length) {
        alert('Введите хотя бы один промпт');
        return;
    }
    if (prompts.length > 200) {
        alert('Слишком много промптов (максимум 200)');
        return;
    }

    let queueConfig;
    if (category === 'images') {
        const [mode, modelKey] = (document.getElementById('queueImgModel')?.value || 'banana:GEM_PIX_2').split(':');
        queueConfig = {
            category: 'images',
            mode,
            model_key: modelKey || '',
            aspect_ratio: document.getElementById('queueImgAspect')?.value || '16:9',
            speed_mode: document.getElementById('queueImgSpeed')?.value || 'turbo',
            prompts,
            reference_images_b64: GW.queueReferences.map(r => r.data_b64),
        };
        if (mode === 'whisk' && !queueConfig.reference_images_b64.length) {
            alert('Whisk требует хотя бы одну референсную картинку');
            return;
        }
    } else {
        const vm = document.getElementById('queueVidMode')?.value || 't2v';
        const vTier = document.getElementById('queueVidTier')?.value || 'lite';
        queueConfig = {
            category: 'videos',
            mode: vm,
            model_key: '',
            aspect_ratio: document.getElementById('queueVidAspect')?.value || '16:9',
            speed_mode: document.getElementById('queueVidSpeed')?.value || 'turbo',
            prompts,
            reference_images_b64: vm === 'i2v' ? GW.queueReferences.slice(0, 1).map(r => r.data_b64) : [],
            model_tier: (vTier === 'fast') ? 'fast' : 'lite',
        };
        if (vm === 'i2v' && !queueConfig.reference_images_b64.length) {
            alert('i2v требует одну референсную картинку');
            return;
        }
    }

    try {
        const raw = await pyApi('queue_start', JSON.stringify(queueConfig));
        const res = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!res.ok) {
            alert('Не удалось запустить: ' + res.error);
            return;
        }
        queueRenderState(res.state);
        queueStartPolling();
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function queuePause() {
    try {
        const raw = await pyApi('queue_pause');
        const res = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!res.ok) alert('Ошибка: ' + res.error);
        else queueRenderState(res.state);
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function queueResume() {
    try {
        const raw = await pyApi('queue_resume');
        const res = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!res.ok) alert('Ошибка: ' + res.error);
        else queueRenderState(res.state);
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function queueStop() {
    if (!confirm('Остановить очередь? Незавершённые промпты будут отменены.')) return;
    try {
        const raw = await pyApi('queue_stop');
        const res = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!res.ok) alert('Ошибка: ' + res.error);
        else {
            queueRenderState(res.state);
            queueStopPolling();
        }
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

async function queueOpenOutputFolder() {
    try {
        const raw = await pyApi('queue_open_output_folder');
        const res = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!res.ok) alert('Папка пока не создана или недоступна: ' + res.error);
    } catch (e) {
        alert('Ошибка: ' + e.message);
    }
}

// ── Polling + render ──

function queueStartPolling() {
    queueStopPolling();
    GW.queuePollTimer = setInterval(queueRefreshState, 1000);
}

function queueStopPolling() {
    if (GW.queuePollTimer) {
        clearInterval(GW.queuePollTimer);
        GW.queuePollTimer = null;
    }
}

async function queueRefreshState() {
    try {
        const raw = await pyApi('queue_get_state');
        const state = typeof raw === 'string' ? JSON.parse(raw) : raw;
        queueRenderState(state);
        if (state.status === 'idle' || state.status === 'stopped') {
            queueStopPolling();
        }
    } catch (e) {
        console.warn('queueRefreshState failed', e);
    }
}

function queueRenderState(state) {
    if (!state) return;
    const status = state.status || 'idle';
    const total = state.total || 0;
    const done = state.done || 0;
    const failed = state.failed || 0;

    // Buttons
    const startBtn = document.getElementById('queueStartBtn');
    const pauseBtn = document.getElementById('queuePauseBtn');
    const resumeBtn = document.getElementById('queueResumeBtn');
    const stopBtn = document.getElementById('queueStopBtn');
    if (startBtn) startBtn.disabled = status === 'running' || status === 'paused';
    if (pauseBtn) {
        pauseBtn.disabled = status !== 'running';
        pauseBtn.style.display = status === 'paused' ? 'none' : '';
    }
    if (resumeBtn) resumeBtn.style.display = status === 'paused' ? '' : 'none';
    if (stopBtn) stopBtn.disabled = status === 'idle' || status === 'stopped';

    // Progress
    const progBox = document.getElementById('queueProgress');
    if (progBox) progBox.style.display = total > 0 ? '' : 'none';
    const text = document.getElementById('queueProgressText');
    if (text) text.textContent = `Готово ${done} / ${total}` + (failed ? `, ${failed} ошибок` : '');
    const fill = document.getElementById('queueProgressFill');
    if (fill) {
        const pct = total > 0 ? Math.round(((done + failed) / total) * 100) : 0;
        fill.style.width = pct + '%';
    }
    const st = document.getElementById('queueProgressStatus');
    if (st) {
        const cfg = state.config || {};
        st.textContent = status.toUpperCase() + (cfg.speed_mode ? ` · ${cfg.speed_mode}` : '');
    }

    // Results table
    const tbody = document.getElementById('queueResultsBody');
    if (tbody) {
        tbody.innerHTML = (state.items || []).map(it => {
            const isImage = it.save_path && /\.(png|jpg|jpeg|webp)$/i.test(it.save_path);
            const isVideo = it.save_path && /\.mp4$/i.test(it.save_path);
            let preview = '—';
            if (isImage) {
                preview = '🖼️';
            } else if (isVideo) {
                preview = '🎬';
            }
            const statusCls = { ok: 'status-ok', failed: 'status-fail', running: 'status-run', pending: 'status-pending' }[it.status] || '';
            return `
                <tr class="${statusCls}">
                    <td>${it.idx + 1}</td>
                    <td>${preview}</td>
                    <td style="max-width:300px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${queueEscapeHtml(it.prompt)}">${queueEscapeHtml(it.prompt)}</td>
                    <td>${queueEscapeHtml(it.status)}</td>
                    <td>${it.retries || 0}</td>
                    <td style="color:#e55;">${queueEscapeHtml(it.error || '')}</td>
                </tr>
            `;
        }).join('');
    }
}

// Studio generation state
window._studioGenerating = false;
window._studioSavedPrompt = '';
window._studioSavedAspect = '16:9';
window._studioLastResults = null;
window._studioLastVideos = null;
// SEO Tool saved state
window._seoSavedTopic = '';
window._seoSavedLang = '';
window._seoLastResult = null;  // {title, description}
// Avatar Studio saved state
window._avatarSavedPrompt = '';
window._avatarLastResults = null;  // [{b64, file_path}, ...]
window._avatarGenerating = false;
// Thumbnail Studio saved state
window._thumbSavedRef = '';
window._thumbSavedText = '';
window._thumbSavedLang = 'русский';
window._thumbSavedInstructions = '';
window._thumbSavedPrompt = '';
window._thumbLastResult = null;  // {b64, file_path}
window._thumbGenerating = false;

// ========== PROJECT MANAGEMENT ==========
function getDefaultProject() {
    return {
        topic: '',
        youtubeUrl: '',
        language: 'Русский',
        duration: '1',
        aspectRatio: '16:9',
        ttsEnabled: true,
        voice: 'edge_tts',
        voiceName: 'ru-RU-DmitryNeural',
        edgeLocale: 'ru-RU',
        voicerTemplate: '',
        yoyoTemplate: '',
        voicerMat3uVoice: '',
        // По умолчанию — выкл: галочка управляет однозначно, без undefined.
        ttsUnifiedMode: false,
        imageGen: 'banana_gem_pix_2',
        imageStyle: '',
        referenceImages: [],
        whiskReferences: { subject: [], scene: [], style: [] },
        generationMode: 'normal',
        useVeo: false,
        veoModelTier: 'lite',
        veoStartFrame: false,
        sequentialImages: false,
        pairedVeoFrames: false,
        kenBurns: true,
        fadeTransitions: false,
        normalizeAudio: false,
        silenceRemoval: 'Off',
        musicTrack: 'None',
        musicTracks: [],
        musicVol: '0.1',
        subtitles: true,
        popWords: false,
        dualAudioTracks: false,
        status: 'idle',
        scriptData: {},
        selected: true,
        subtitleSettings: {}
    };
}

function addProject() {
    const MAX_PROJECTS = 30;
    if (GW.projects.length >= MAX_PROJECTS) {
        showToast(`Максимум ${MAX_PROJECTS} проектов`, 'warning');
        return;
    }
    GW.projects.push(getDefaultProject());
    if (GW.currentPage === 'dashboard') {
        navigateTo('dashboard');
    }
    showToast(`Проект #${GW.projects.length} создан`, 'success');
}

function deleteProject(index) {
    showModal('Удалить проект?', `Проект #${index + 1} будет удалён. Это нельзя отменить.`, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Удалить', class: 'btn btn-danger', action: `confirmDeleteProject(${index})` }
    ]);
}

function confirmDeleteProject(index) {
    GW.projects.splice(index, 1);
    // Скорректировать GW.activeProjectIndex после удаления
    if (GW.projects.length === 0) {
        GW.activeProjectIndex = 0;
    } else {
        GW.activeProjectIndex = Math.min(GW.activeProjectIndex, GW.projects.length - 1);
    }
    persistProjects();
    closeModal();
    navigateTo('dashboard');
    showToast('Проект удалён', 'warning');
}

function openProject(index) {
    GW.activeProjectIndex = index;
    navigateTo('project');
}

function saveProject(silent) {
    if (!GW.projects[GW.activeProjectIndex]) return;
    const p = GW.projects[GW.activeProjectIndex];

    const val = id => { const el = document.getElementById(id); return el ? el.value : ''; };

    // Only update from DOM if elements exist (we're on project page)
    const topicEl = document.getElementById('projTopic');
    if (topicEl) {
        p.topic = val('projTopic');
        p.language = val('projLang');
        p.duration = val('projDuration');
        p.aspectRatio = val('projAspect');
        p.voice = val('projVoice');
        p.voiceName = val('projVoiceName') || p.voiceName || 'ru-RU-DmitryNeural';
        p.edgeLocale = val('projEdgeLocale') || p.edgeLocale || 'ru-RU';
        p.voicerTemplate = val('projVoicerTemplate') || p.voicerTemplate || '';
        p.yoyoTemplate = val('projYoyoTemplate') || p.yoyoTemplate || '';
        p.imageGen = val('projImageGen');
        p.imageStyle = val('projImageStyle');
        p.silenceRemoval = val('projSilenceRemoval');
        p.videoQuality = val('projVideoQuality') || 'standard';
        p.generationMode = val('projGenerationMode') || 'normal';
        p.musicTracks = [...GW.musicQueue];
        p.musicTrack = GW.musicQueue.length > 0 ? GW.musicQueue[0] : 'None';
        p.musicVol = val('projMusicVol');
        // dualAudioTracks is saved via toggleSetting, no DOM element to read here
        p.sceneMode = val('projSceneMode') || 'default';
        p.sceneCustomType = document.querySelector('input[name="projSceneType"]:checked')?.value || 'count';
        p.sceneCustomValue = parseInt(val('projSceneValue')) || 5;
        p.videoPercentage = parseInt(val('projVideoPercentage')) || 100;
        p.videoDistribution = document.querySelector('input[name="projVideoDistribution"]:checked')?.value || 'gradient';
    }

    // Persist to disk
    persistProjects();

    if (!silent) showToast('✅ Проект сохранён', 'success');
}

async function persistProjects() {
    await pyApi('save_projects', JSON.stringify(GW.projects));
}

// Вызывается из Python (pipeline_orchestrator._run_pipeline) сразу после
// того как пайплайн решил в какую папку класть файлы проекта. Сохраняем
// путь на запись проекта и persist'им — при следующем «Сгенерировать»
// тот же project_dir уедет обратно в Python, скан подхватит старые
// картинки/озвучку и догенерит только недостающее.
window.onProjectDirResolved = function(idx, path) {
    try {
        if (!Array.isArray(GW.projects)) return;
        if (idx < 0 || idx >= GW.projects.length) return;
        if (!path) return;
        GW.projects[idx].projectDir = path;
        debouncedPersist();
    } catch (e) {
        console.warn('onProjectDirResolved failed:', e);
    }
};

// Debounced version for UI-triggered saves (checkbox clicks, toggles)
const debouncedPersist = (() => {
    let t;
    return () => { clearTimeout(t); t = setTimeout(persistProjects, 500); };
})();

function autoSaveProject() {
    clearTimeout(GW._autoSaveTimer);
    GW._autoSaveTimer = setTimeout(() => {
        saveProject(true);
    }, 800);
}

function onTtsToggle() {
    if (!GW.projects[GW.activeProjectIndex]) return;
    const p = GW.projects[GW.activeProjectIndex];
    const toggle = document.getElementById('projTtsToggle');
    const block = document.getElementById('ttsSettingsBlock');
    if (!toggle) return;
    const isActive = toggle.classList.contains('active');
    if (isActive) {
        toggle.classList.remove('active');
        toggle.setAttribute('aria-checked', 'false');
        p.ttsEnabled = false;
        if (block) block.style.display = 'none';
    } else {
        toggle.classList.add('active');
        toggle.setAttribute('aria-checked', 'true');
        p.ttsEnabled = true;
        if (block) block.style.display = '';
    }
    autoSaveProject();
}

function onTtsUnifiedToggle() {
    if (!GW.projects[GW.activeProjectIndex]) return;
    const p = GW.projects[GW.activeProjectIndex];
    const toggle = document.getElementById('projTtsUnifiedToggle');
    if (!toggle) return;
    const isActive = toggle.classList.contains('active');
    if (isActive) {
        toggle.classList.remove('active');
        toggle.setAttribute('aria-checked', 'false');
        p.ttsUnifiedMode = false;
    } else {
        toggle.classList.add('active');
        toggle.setAttribute('aria-checked', 'true');
        p.ttsUnifiedMode = true;
    }
    autoSaveProject();
}

function onSceneModeChange() {
    const mode = document.getElementById('projSceneMode')?.value || 'default';
    const block = document.getElementById('projSceneCustomBlock');
    if (block) block.style.display = mode === 'custom' ? '' : 'none';
    updateSceneCalc();
    autoSaveProject();
}

function onSceneTypeChange() {
    const type = document.querySelector('input[name="projSceneType"]:checked')?.value || 'count';
    const input = document.getElementById('projSceneValue');
    if (input) {
        input.placeholder = type === 'count' ? 'Кол-во изображений' : 'Секунд на кадр';
        if (!input.value) input.value = type === 'count' ? '5' : '30';
    }
    updateSceneCalc();
    autoSaveProject();
}

function onSceneValueChange() {
    updateSceneCalc();
    autoSaveProject();
}

function updateSceneCalc() {
    const calcEl = document.getElementById('projSceneCalc');
    if (!calcEl) return;
    const mode = document.getElementById('projSceneMode')?.value || 'default';
    if (mode !== 'custom') { calcEl.textContent = ''; return; }

    const type = document.querySelector('input[name="projSceneType"]:checked')?.value || 'count';
    const value = parseInt(document.getElementById('projSceneValue')?.value) || 0;
    const duration = parseFloat(document.getElementById('projDuration')?.value) || 1;
    const totalSec = duration * 60;

    if (value <= 0) { calcEl.textContent = ''; return; }

    if (type === 'count') {
        const secPerImage = Math.round(totalSec / value);
        calcEl.textContent = `📊 ~${secPerImage} сек на кадр (для ${duration}-мин видео)`;
    } else {
        const imgCount = Math.max(1, Math.round(totalSec / value));
        calcEl.textContent = `📊 ~${imgCount} изображений (для ${duration}-мин видео)`;
    }
}

// ─── Анимация: распределение видео по сценам ───────────────────────────────

/**
 * Распределяет сцены на видео/фото. Зеркало Python distribute_video_scenes().
 * @param {number} totalScenes
 * @param {number} videoPercentage — 0..100
 * @param {string} distribution — 'equal'|'front'|'gradient'
 * @returns {boolean[]} маска длиной totalScenes (true = видео)
 */
function distributeVideoScenes(totalScenes, videoPercentage, distribution) {
    if (totalScenes <= 0) return [];
    if (videoPercentage <= 0) return new Array(totalScenes).fill(false);
    if (videoPercentage >= 100) return new Array(totalScenes).fill(true);

    let videoCount = Math.round(totalScenes * videoPercentage / 100);
    videoCount = Math.max(1, Math.min(videoCount, totalScenes - 1));

    if (distribution === 'front') {
        return new Array(videoCount).fill(true)
            .concat(new Array(totalScenes - videoCount).fill(false));
    }

    if (distribution === 'equal') {
        const mask = new Array(totalScenes).fill(false);
        const step = totalScenes / videoCount;
        for (let i = 0; i < videoCount; i++) {
            mask[Math.floor(i * step)] = true;
        }
        return mask;
    }

    if (distribution === 'gradient') {
        // 75% видео в первой половине, 25% во второй (совпадает с Python-реализацией)
        const mask = new Array(totalScenes).fill(false);
        const half = Math.floor(totalScenes / 2);
        const secondHalfSize = totalScenes - half;

        let firstHalfVideos = Math.min(Math.round(videoCount * 0.75), half);
        let secondHalfVideos = videoCount - firstHalfVideos;
        if (secondHalfVideos > secondHalfSize) {
            const overflow = secondHalfVideos - secondHalfSize;
            firstHalfVideos += overflow;
            secondHalfVideos = secondHalfSize;
        }

        if (firstHalfVideos > 0 && half > 0) {
            const step1 = half / firstHalfVideos;
            for (let i = 0; i < firstHalfVideos; i++) {
                mask[Math.floor(i * step1)] = true;
            }
        }
        if (secondHalfVideos > 0 && secondHalfSize > 0) {
            const step2 = secondHalfSize / secondHalfVideos;
            for (let i = 0; i < secondHalfVideos; i++) {
                mask[half + Math.floor(i * step2)] = true;
            }
        }
        return mask;
    }

    throw new Error(`distributeVideoScenes: неизвестное распределение "${distribution}"`);
}

/**
 * Оценивает кол-во сцен для превью секции Анимация.
 * @param {'proj'|'clone'} formPrefix
 * @returns {{ estimated: number, isExact: boolean, durationMin?: number }}
 */
function estimateSceneCount(formPrefix) {
    const SCENES_PER_MIN = 12; // ~5 сек/кадр

    if (formPrefix === 'proj') {
        // Custom-режим: данные хранятся в GW.projects[i].scriptData
        // Используем ту же формулу что бейдж "Custom — N сцен" в renderProjectEditor (строка ~814)
        const p = (typeof GW !== 'undefined' && GW.projects && GW.projects[GW.activeProjectIndex]) || null;
        const sd = p?.scriptData || {};
        if (sd.scriptText && sd.scriptText.trim()) {
            const n = sd.scriptText.split(/\n\s*\n/).filter(s => s.trim()).length;
            if (n > 0) return { estimated: n, isExact: true };
        }
        if (sd.whiskPrompts && sd.whiskPrompts.trim()) {
            const n = sd.whiskPrompts.split('\n').filter(s => s.trim()).length;
            if (n > 0) return { estimated: n, isExact: true };
        }
        // Auto-режим (тема): по длительности
        const durationEl = document.getElementById('projDuration');
        const durationMin = parseFloat(durationEl?.value) || 1;
        return { estimated: Math.round(durationMin * SCENES_PER_MIN), isExact: false, durationMin };
    }

    if (formPrefix === 'clone') {
        // Клон хранит duration в CloneWizard.getPhase(3).data.duration
        let durationMin = 5;
        try {
            if (typeof CloneWizard !== 'undefined' && typeof CloneWizard.getPhase === 'function') {
                durationMin = CloneWizard.getPhase(3).data.duration || 5;
            }
        } catch (e) { /* CloneWizard ещё не инициализирован */ }
        return { estimated: Math.round(durationMin * SCENES_PER_MIN), isExact: false, durationMin };
    }

    return { estimated: 0, isExact: false };
}

/**
 * Подключает интерактивность секции «Анимация» для проекта или клона.
 * @param {'proj'|'clone'} prefix
 */
function wireAnimationSection(prefix) {
    const section = document.getElementById(`${prefix}AnimationSection`);
    const slider = document.getElementById(`${prefix}VideoPercentage`);
    const sliderValue = document.getElementById(`${prefix}VideoPercentageValue`);
    const radios = document.querySelectorAll(`input[name="${prefix}VideoDistribution"]`);
    const preview = document.getElementById(`${prefix}AnimationPreview`);
    const estimate = document.getElementById(`${prefix}AnimationEstimate`);

    if (!section || !slider || !sliderValue || !preview || !estimate) {
        if (DEBUG) console.warn(`wireAnimationSection: отсутствуют элементы для prefix=${prefix}`);
        return;
    }

    function refresh() {
        const pct = parseInt(slider.value, 10);
        const dist = document.querySelector(`input[name="${prefix}VideoDistribution"]:checked`)?.value || 'gradient';
        sliderValue.textContent = `${pct}%`;

        const { estimated, isExact, durationMin } = estimateSceneCount(prefix);
        if (estimated <= 0) {
            preview.textContent = '';
            estimate.textContent = '';
            return;
        }

        const mask = distributeVideoScenes(estimated, pct, dist);
        const videoCount = mask.filter(Boolean).length;

        // Мини-превью — макс ~30 квадратов
        const maxSquares = 30;
        const step = Math.max(1, Math.ceil(estimated / maxSquares));
        const stripChars = [];
        for (let i = 0; i < estimated; i += step) {
            stripChars.push(mask[i] ? '■' : '□');
        }
        preview.textContent = stripChars.join('');

        if (isExact) {
            estimate.textContent = `${estimated} сцен · ${videoCount} будет видео`;
        } else if (durationMin) {
            estimate.textContent = `≈ ${estimated} сцен (${durationMin} мин) · ~${videoCount} будет видео`;
        } else {
            estimate.textContent = `≈ ${estimated} сцен · ~${videoCount} будет видео`;
        }
    }

    // Переключение видимости секции при клике на toggle Veo
    // Для проекта (togVeo) и клона (cloneVeoToggle) используем MutationObserver
    // т.к. это div-toggles, а не checkbox
    const veoToggleId = prefix === 'proj' ? 'togVeo' : 'cloneVeoToggle';
    const veoToggle = document.getElementById(veoToggleId);

    function syncVisibility() {
        if (!veoToggle) return;
        const isActive = veoToggle.classList.contains('active');
        section.style.display = isActive ? '' : 'none';
        if (isActive) refresh();
    }

    if (veoToggle) {
        // MutationObserver следит за изменением класса active на div-toggle
        const observer = new MutationObserver(syncVisibility);
        observer.observe(veoToggle, { attributes: true, attributeFilter: ['class'] });
        syncVisibility(); // начальное состояние
    }

    slider.addEventListener('input', refresh);
    radios.forEach(r => r.addEventListener('change', refresh));

    // Обновлять при изменении длительности проекта
    if (prefix === 'proj') {
        document.getElementById('projDuration')?.addEventListener('change', refresh);
        document.getElementById('projDuration')?.addEventListener('input', refresh);
        // При изменении текста сценария
        document.getElementById('scriptText')?.addEventListener('input', refresh);
    }

    // Для клона: обновлять при выборе кнопок длительности
    if (prefix === 'clone') {
        document.querySelectorAll('.duration-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                // Дать CloneWizard обновить данные, потом обновить превью
                setTimeout(refresh, 50);
            });
        });
    }

    refresh(); // инициализация
}

// ─── End: Анимация ─────────────────────────────────────────────────────────

function onVoiceEngineChange() {
    const sel = document.getElementById('projVoice');
    const localeGroup = document.getElementById('edgeTtsLocaleGroup');
    const pickerGroup = document.getElementById('voicePickerGroup');
    const voicerHint = document.getElementById('voicerHint');
    const voicerPicker = document.getElementById('voicerPickerGroup');
    const yoyoHint = document.getElementById('yoyoHint');
    const yoyoPicker = document.getElementById('yoyoPickerGroup');
    const mat3uHint = document.getElementById('voicerMat3uHint');
    const mat3uPicker = document.getElementById('voicerMat3uPickerGroup');
    const elevenWebHint = document.getElementById('elevenWebHint');
    const elevenWebPicker = document.getElementById('elevenWebPickerGroup');
    const unifiedGroup = document.getElementById('ttsUnifiedGroup');
    const isEdge = sel && sel.value === 'edge_tts';
    const isVoicer = sel && sel.value === 'voicer_api';
    const isYoyo = sel && sel.value === 'yoyo_api';
    const isMat3u = sel && sel.value === 'voicer_mat3u';
    const isElevenWeb = sel && sel.value === 'elevenlabs_web';
    const isElevenLabsAny = isVoicer || isYoyo || isMat3u || isElevenWeb;
    if (localeGroup) localeGroup.style.display = isEdge ? '' : 'none';
    if (pickerGroup) pickerGroup.style.display = isEdge ? '' : 'none';
    if (voicerHint) voicerHint.style.display = isVoicer ? '' : 'none';
    if (voicerPicker) voicerPicker.style.display = isVoicer ? '' : 'none';
    if (yoyoHint) yoyoHint.style.display = isYoyo ? '' : 'none';
    if (yoyoPicker) yoyoPicker.style.display = isYoyo ? '' : 'none';
    if (mat3uHint) mat3uHint.style.display = isMat3u ? '' : 'none';
    if (mat3uPicker) mat3uPicker.style.display = isMat3u ? '' : 'none';
    if (elevenWebHint) elevenWebHint.style.display = isElevenWeb ? '' : 'none';
    if (elevenWebPicker) elevenWebPicker.style.display = isElevenWeb ? '' : 'none';
    if (unifiedGroup) unifiedGroup.style.display = isElevenLabsAny ? '' : 'none';
    if (isEdge) loadEdgeTtsVoices();
    if (isYoyo && GW.config.yoyo_api_key) loadYoyoTemplatesProject(true);
    if (isMat3u) loadVoicerMat3uVoicesProject();
    if (isElevenWeb && typeof loadMyElevenWebVoices === 'function') {
        loadMyElevenWebVoices('projElevenWebVoice');
        try { elevenWebRefreshStatus(); } catch (e) {}
    }
}

// ─── Edge TTS: динамическая загрузка голосов ───
// _edgeTtsData — moved to GW

async function loadEdgeTtsVoices(targetLocale) {
    if (GW._edgeTtsData) {
        _fillEdgeLocaleSelect(targetLocale);
        return;
    }
    try {
        const raw = await pyApi('edge_tts_get_voices');
        const res = JSON.parse(raw);
        if (res.ok) {
            GW._edgeTtsData = res.locales;
            window._edgeTtsData = GW._edgeTtsData; // для clone_window.js
            _fillEdgeLocaleSelect(targetLocale);
        }
    } catch (e) { console.warn('loadEdgeTtsVoices error:', e); }
}

function _fillEdgeLocaleSelect(targetLocale) {
    const sel = document.getElementById('projEdgeLocale');
    if (!sel || !GW._edgeTtsData) return;
    const curVal = targetLocale || sel.value || 'ru-RU';
    const sorted = Object.keys(GW._edgeTtsData).sort((a, b) => {
        // Русский первым, потом по label
        if (a === 'ru-RU') return -1;
        if (b === 'ru-RU') return 1;
        return (GW._edgeTtsData[a].label || a).localeCompare(GW._edgeTtsData[b].label || b);
    });
    sel.innerHTML = sorted.map(loc => {
        const d = GW._edgeTtsData[loc];
        const cnt = d.voices ? d.voices.length : 0;
        return `<option value="${loc}" ${loc === curVal ? 'selected' : ''}>${d.label || loc} (${cnt})</option>`;
    }).join('');
    if (!sel.value) sel.value = 'ru-RU';
    onEdgeLocaleChange();
}

function onEdgeLocaleChange() {
    const localeSel = document.getElementById('projEdgeLocale');
    const voiceSel = document.getElementById('projVoiceName');
    if (!localeSel || !voiceSel || !GW._edgeTtsData) return;
    const locale = localeSel.value;
    const voices = (GW._edgeTtsData[locale] || {}).voices || [];
    const p = GW.projects[GW.activeProjectIndex] || {};
    const curVoice = p.voiceName || '';
    voiceSel.innerHTML = voices.map(v => {
        const gIcon = v.gender === 'Male' ? '♂' : v.gender === 'Female' ? '♀' : '';
        const selected = v.id === curVoice ? 'selected' : '';
        return `<option value="${v.id}" ${selected}>${v.name} ${gIcon}</option>`;
    }).join('');
    autoSaveProject();
}

// _previewAudio — moved to GW
function previewVoice() {
    const voiceNameEl = document.getElementById('projVoiceName');
    if (!voiceNameEl) return;
    const btn = document.querySelector('.btn-voice-preview');

    // Toggle: if playing — stop
    if (GW._previewAudio) {
        GW._previewAudio.pause();
        GW._previewAudio = null;
        if (btn) btn.innerHTML = '<span class="material-icons-round">volume_up</span>';
        return;
    }

    const voiceName = voiceNameEl.value;

    if (btn) {
        btn.classList.add('loading');
        btn.innerHTML = '<span class="material-icons-round spin-icon">sync</span>';
    }

    pyApi('get_voice_preview', voiceName).then(data => {
        if (btn) btn.classList.remove('loading');
        if (data) {
            GW._previewAudio = new Audio('data:audio/mp3;base64,' + data);
            GW._previewAudio.play();
            if (btn) btn.innerHTML = '<span class="material-icons-round">stop</span>';
            GW._previewAudio.onended = () => {
                GW._previewAudio = null;
                if (btn) btn.innerHTML = '<span class="material-icons-round">volume_up</span>';
            };
        } else {
            if (btn) btn.innerHTML = '<span class="material-icons-round">volume_up</span>';
            showToast('⚠️ Не удалось загрузить превью', 'warning');
        }
    }).catch(() => {
        if (btn) {
            btn.classList.remove('loading');
            btn.innerHTML = '<span class="material-icons-round">volume_up</span>';
        }
        showToast('❌ Ошибка воспроизведения', 'error');
    });
}

function saveScriptData(silent) {
    if (!GW.projects[GW.activeProjectIndex]) return;
    const p = GW.projects[GW.activeProjectIndex];

    const val = id => { const el = document.getElementById(id); return el ? el.value : ''; };

    // Только обновлять данные если DOM-элементы скрипта существуют (мы на странице script)
    const scriptEl = document.getElementById('autoScriptText') || document.getElementById('scriptAutoInstructions') || document.getElementById('scriptText');
    if (!scriptEl) return;

    p.scriptData = {
        autoInstructions: val('scriptAutoInstructions'),
        autoScriptText: val('autoScriptText'),
        autoScriptDuration: val('autoScriptDuration'),
        autoScriptSceneMode: val('autoScriptSceneMode'),
        autoScriptSceneValue: val('autoScriptSceneValue'),
        scriptText: val('scriptText'),
        whiskPrompts: val('scriptWhiskPrompts'),
        videoPrompts: val('scriptVideoPrompts')
    };

    persistProjects();
    if (!silent) showToast('Сценарий сохранён', 'success');
}

function saveSubtitleSettings(silent) {
    if (!GW.projects[GW.activeProjectIndex]) return;
    const p = GW.projects[GW.activeProjectIndex];
    const val = id => { const el = document.getElementById(id); return el ? el.value : ''; };

    // Только обновлять если DOM-элементы субтитров существуют
    if (!document.getElementById('subFont')) return;

    p.subtitleSettings = {
        font: val('subFont'),
        fontSize: parseInt(val('subFontSize')) || 48,
        color: val('subColorHex'),
        accentColor: val('subAccentHex'),
        outlineColor: val('subOutlineColorHex'),
        outline: (v => isNaN(v) ? 3 : v)(parseInt(val('subOutline'))),
        shadow: parseInt(val('subShadow')) || 0,
        marginV: parseInt(val('subMarginV')) || 140,
        position: parseInt(val('subPosition')) || 2,
        bold: document.getElementById('togSubBold')?.classList.contains('active') ?? true,
        italic: document.getElementById('togSubItalic')?.classList.contains('active') ?? false,
        uppercase: document.getElementById('togSubUppercase')?.classList.contains('active') ?? true,
        popWords: document.getElementById('togSubPopWords')?.classList.contains('active') ?? false,
        wordsPerLine: parseInt(document.getElementById('selSubWordsPerLine')?.value) || 2,
        whisper: document.getElementById('togSubWhisper')?.classList.contains('active') ?? false,
        accent: document.getElementById('togSubAccent')?.classList.contains('active') ?? false
    };

    persistProjects();
    if (!silent) showToast('Настройки субтитров сохранены', 'success');
}

// Обновить поле проекта напрямую из onchange
function updateProjectField(key, value) {
    if (GW.projects[GW.activeProjectIndex]) {
        GW.projects[GW.activeProjectIndex][key] = value;
    }
}

// ========== TOGGLE HELPER ==========
function toggleSetting(el, key) {
    el.classList.toggle('active');

    // Update project state
    // Exclude subtitle-studio keys (subBold, subItalic, etc.) but NOT 'subtitles' toggle
    const _subStudioKeys = ['subBold', 'subItalic', 'subUppercase', 'subPopWords'];
    if (GW.projects[GW.activeProjectIndex] && !_subStudioKeys.includes(key) && key !== 'showBrowsers') {
        GW.projects[GW.activeProjectIndex][key] = el.classList.contains('active');
    }
}

function toggleSettingConfig(el, key) {
    el.classList.toggle('active');
    GW.config[key] = el.classList.contains('active');
    // Auto-save GW.config toggle to Python backend
    pyApi('save_config', JSON.stringify({ [key]: GW.config[key] }));
}


function showChromeAccountPicker(accounts) {
    // Remove existing picker if any
    const existing = document.getElementById('accountPickerOverlay');
    if (existing) existing.remove();

    if (!accounts || accounts.length === 0) {
        showToast('Google аккаунты не найдены в Chrome', 'warning');
        return;
    }

    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.id = 'accountPickerOverlay';

    const statusIcon = (acc) => {
        if (acc.status === 'no_cookies' || acc.status === 'error') return '<span style="color:#F59E0B">⚠️</span>';
        return acc.has_session
            ? '<span style="color:#10B981">✅</span>'
            : '<span style="color:#EF4444">❌</span>';
    };

    const statusText = (acc) => {
        if (acc.status === 'error') return 'Ошибка чтения';
        if (acc.status === 'no_cookies') return 'Email не найден';
        return acc.has_session ? 'Сессия активна' : 'Нет куков';
    };

    const accountsHTML = accounts.map((acc, i) => `
        <label style="display:flex; align-items:center; gap:10px; padding:10px 12px;
               border:1px solid rgba(255,255,255,0.08); border-radius:8px; cursor:pointer;
               margin-bottom:6px; transition: border-color 0.2s;"
               onmouseenter="this.style.borderColor='rgba(235,203,139,0.3)'"
               onmouseleave="this.style.borderColor='rgba(255,255,255,0.08)'">
            <input type="checkbox" class="acc-checkbox" data-index="${i}"
                   ${(acc.status === 'no_cookies' || acc.status === 'error') ? 'disabled' : ''}
                   style="accent-color:var(--gold, #EBCB8B); width:18px; height:18px;">
            <div style="flex:1;">
                <div style="font-weight:600; color:var(--text-primary);">${acc.email}</div>
                <div style="font-size:12px; color:var(--text-secondary);">
                    ${statusIcon(acc)} ${statusText(acc)} · ${acc.profile_name || 'Default'}
                </div>
            </div>
        </label>
    `).join('');

    overlay.innerHTML = `
        <div style="background:var(--bg-surface-2, #111); border:1px solid rgba(235,203,139,0.15);
                    border-radius:16px; padding:28px; max-width:520px; width:90%;
                    max-height:70vh; display:flex; flex-direction:column;">
            <h3 style="color:var(--gold, #EBCB8B); margin:0 0 4px;">Выберите аккаунты</h3>
            <p style="color:var(--text-secondary); font-size:13px; margin:0 0 16px;">
                Найдено ${accounts.length} профилей Chrome
            </p>
            <div style="display:flex; gap:8px; margin-bottom:12px;">
                <button onclick="toggleAllAccounts(true)" style="background:rgba(255,255,255,0.06);
                    border:1px solid rgba(255,255,255,0.12); color:var(--text-secondary);
                    padding:6px 12px; border-radius:6px; cursor:pointer; font-size:12px;">Выбрать все</button>
                <button onclick="toggleAllAccounts(false)" style="background:rgba(255,255,255,0.06);
                    border:1px solid rgba(255,255,255,0.12); color:var(--text-secondary);
                    padding:6px 12px; border-radius:6px; cursor:pointer; font-size:12px;">Снять все</button>
            </div>
            <div style="overflow-y:auto; flex:1; margin-bottom:16px;">
                ${accountsHTML}
            </div>
            <div style="display:flex; gap:10px; justify-content:flex-end;">
                <button onclick="document.getElementById('accountPickerOverlay').remove()"
                        style="background:transparent; border:1px solid rgba(255,255,255,0.15);
                        color:var(--text-secondary); padding:8px 16px; border-radius:8px; cursor:pointer;">Отмена</button>
                <button onclick="importSelectedAccounts()"
                        style="background:linear-gradient(135deg, var(--gold, #EBCB8B), var(--gold-dim, #D4AF37));
                        color:#000; font-weight:700; padding:8px 20px; border-radius:8px; border:none; cursor:pointer;"
                        id="importSelectedBtn">
                    Импортировать выбранные (0)
                </button>
            </div>
        </div>
    `;

    document.body.appendChild(overlay);

    overlay.addEventListener('change', () => {
        const checked = overlay.querySelectorAll('.acc-checkbox:checked').length;
        document.getElementById('importSelectedBtn').textContent =
            `Импортировать выбранные (${checked})`;
    });

    // Close on overlay background click
    overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });

    window._pickerAccounts = accounts;
}

function toggleAllAccounts(selectAll) {
    document.querySelectorAll('.acc-checkbox:not(:disabled)').forEach(cb => {
        cb.checked = selectAll;
    });
    const checked = document.querySelectorAll('.acc-checkbox:checked').length;
    document.getElementById('importSelectedBtn').textContent =
        `Импортировать выбранные (${checked})`;
}

async function importSelectedAccounts() {
    const checkboxes = document.querySelectorAll('.acc-checkbox:checked');
    const indices = Array.from(checkboxes).map(cb => parseInt(cb.dataset.index));
    const accounts = window._pickerAccounts;
    const emails = indices.map(i => accounts[i].email);

    if (emails.length === 0) {
        showToast('Выберите хотя бы один аккаунт', 'warning');
        return;
    }

    const btn = document.getElementById('importSelectedBtn');
    btn.disabled = true;
    btn.textContent = 'Импортирую...';

    const raw = await pyApi('import_chrome_accounts_batch', JSON.stringify(emails));
    const res = JSON.parse(raw);

    document.getElementById('accountPickerOverlay').remove();
    showToast(`Импортировано ${res.success} из ${res.total} аккаунтов`, 'success');
    if (typeof loadAccountsList === 'function') loadAccountsList();
}

// ========== ACCOUNTS LIST ==========
async function loadAccountsList() {
    const container = document.getElementById('accountsListContainer');
    if (!container) return;

    try {
        const raw = await pyApi('get_my_accounts');
        const accounts = JSON.parse(raw || '[]');

        const serverAccs = accounts.filter(a => a.pool_type === 'server' || a.pool_type === 'both');
        const localAccs = accounts.filter(a => a.pool_type === 'local');

        let html = '';

        // Dead accounts banner (local only — server managed by admin)
        const deadLocal = localAccs.filter(a => !a.token_valid);
        if (deadLocal.length > 0) {
            html += `<div style="background:rgba(220,38,38,0.15);border:1px solid #dc2626;border-radius:8px;padding:10px 14px;margin-bottom:12px;color:#fca5a5;font-size:13px;font-weight:600;">
                🔴 ${deadLocal.length} аккаунт(ов) требуют повторного входа
            </div>`;
        }

        // Server/admin accounts
        if (serverAccs.length > 0) {
            html += '<div style="color:#94a3b8;font-size:12px;margin-bottom:6px;">☁️ Аккаунты от администратора:</div>';
            for (const acc of serverAccs) {
                const icon = acc.token_valid ? '✅' : '⚠️';
                html += `<div style="display:flex;justify-content:space-between;align-items:center;padding:6px 10px;background:rgba(255,255,255,0.03);border-radius:6px;margin-bottom:4px;">
                    <span style="font-size:13px;">${acc.email}</span>
                    <span style="display:flex;align-items:center;gap:8px;">
                        <span style="color:#6b7280;font-size:11px;">администратор</span>
                        ${icon}
                    </span>
                </div>`;
            }
        }

        // Local accounts
        html += '<div style="display:flex;justify-content:space-between;align-items:center;color:#94a3b8;font-size:12px;margin:10px 0 6px;">'
              + '<span>💻 Локальные аккаунты:</span>'
              + (localAccs.length > 0
                  ? '<span onclick="cleanupAllProfiles()" title="Освежить браузер-профили всех аккаунтов (помогает при «высокая активность»)" style="cursor:pointer;color:#60a5fa;font-size:11px;padding:2px 6px;border-radius:4px;border:1px solid rgba(96,165,250,0.3);">🧹 Освежить все</span>'
                  : '')
              + '</div>';
        if (localAccs.length > 0) {
            for (const acc of localAccs) {
                const icon = acc.token_valid ? '✅' : '⚠️';
                const escapedEmail = acc.email.replace(/'/g, "\\'");
                html += `<div style="display:flex;justify-content:space-between;align-items:center;padding:6px 10px;background:rgba(255,255,255,0.03);border-radius:6px;margin-bottom:4px;">
                    <span style="font-size:13px;">${acc.email}</span>
                    <span style="display:flex;align-items:center;gap:8px;">
                        ${icon}
                        <span onclick="cleanupAccountProfile('${escapedEmail}','soft')" title="Освежить профиль (cache + labs.google state). Auth остаётся."
                              style="cursor:pointer;color:var(--text-tertiary);font-size:13px;padding:2px 4px;border-radius:4px;transition:color 0.2s;line-height:1;"
                              onmouseover="this.style.color='#60a5fa'" onmouseout="this.style.color='var(--text-tertiary)'"
                        >🧹</span>
                        <span onclick="cleanupAccountProfile('${escapedEmail}','hard')" title="Полный сброс профиля. Потребуется relogin при следующей генерации."
                              style="cursor:pointer;color:var(--text-tertiary);font-size:13px;padding:2px 4px;border-radius:4px;transition:color 0.2s;line-height:1;"
                              onmouseover="this.style.color='#f59e0b'" onmouseout="this.style.color='var(--text-tertiary)'"
                        >🔄</span>
                        <span onclick="deleteAccount('${escapedEmail}')" title="Удалить аккаунт"
                              style="cursor:pointer;color:var(--text-tertiary);font-size:14px;padding:2px 4px;border-radius:4px;transition:color 0.2s;line-height:1;"
                              onmouseover="this.style.color='#EF4444'" onmouseout="this.style.color='var(--text-tertiary)'"
                        >✕</span>
                    </span>
                </div>`;
            }
        } else {
            html += '<div style="color:#6b7280;font-size:12px;padding:6px;">Нет локальных аккаунтов</div>';
        }

        container.innerHTML = html;

        // Show restore button if dead accounts with saved passwords
        const restoreBtn = document.getElementById('restoreAccountsBtn');
        if (restoreBtn) {
            const hasDeadWithPassword = localAccs.some(a => !a.token_valid && a.has_password);
            restoreBtn.style.display = hasDeadWithPassword ? 'block' : 'none';
        }
    } catch (e) {
        if (container) container.innerHTML = '<div style="color:#ef4444;">Ошибка загрузки аккаунтов</div>';
    }
}

async function deleteAccount(email) {
    if (!confirm(`Удалить аккаунт ${email}?`)) return;
    try {
        const raw = await pyApi('delete_my_account', email);
        const res = JSON.parse(raw);
        if (res.success) {
            showToast(`Аккаунт ${email} удалён`, 'info');
            loadAccountsList();
        } else {
            showToast('Ошибка удаления', 'error');
        }
    } catch (e) {
        showToast('Ошибка удаления', 'error');
    }
}

async function cleanupAccountProfile(email, mode) {
    // mode: 'soft' | 'medium' | 'hard'
    if (mode === 'hard') {
        if (!confirm(`Полный сброс профиля ${email}?\n\nВся сессия браузера будет удалена. При следующей генерации произойдёт relogin (нужен сохранённый пароль).`)) return;
    }
    const labels = { soft: 'Освежаю профиль...', medium: 'Очищаю профиль...', hard: 'Полный сброс...' };
    showToast(labels[mode] || 'Очищаю...', 'info');
    try {
        const raw = await pyApi('account_cleanup_profile', email, mode);
        const res = JSON.parse(raw);
        if (res.ok) {
            const mb = Math.round((res.bytes_freed || 0) / (1024 * 1024));
            showToast(`✅ ${email}: профиль очищен (-${mb} МБ, ${res.items_removed || 0} объектов)`, 'success');
        } else if (res.error === 'no_local_profile') {
            showToast(`У ${email} нет локального профиля (server-pool аккаунт)`, 'info');
        } else {
            showToast(`Ошибка очистки: ${res.error || 'неизвестная'}`, 'error');
        }
    } catch (e) {
        showToast('Ошибка очистки профиля', 'error');
    }
}

async function cleanupAllProfiles() {
    if (!confirm('Освежить браузер-профили всех локальных аккаунтов?\n\nЭто чистит кэш и состояние labs.google, помогает при «PUBLIC_ERROR_UNUSUAL_ACTIVITY». Авторизация (google.com cookies) сохраняется.')) return;
    showToast('Освежаю все профили...', 'info');
    try {
        const raw = await pyApi('account_cleanup_all_profiles', 'soft');
        const res = JSON.parse(raw);
        if (res.ok && res.results) {
            const ok = res.results.filter(r => r.ok).length;
            const totalMb = res.results.reduce((s, r) => s + Math.round((r.bytes_freed || 0) / (1024 * 1024)), 0);
            showToast(`✅ Очищено ${ok} профилей, освобождено ${totalMb} МБ`, 'success');
        } else {
            showToast(`Ошибка: ${res.error || 'неизвестная'}`, 'error');
        }
    } catch (e) {
        showToast('Ошибка очистки профилей', 'error');
    }
}

async function checkAccountsHealth() {
    const btn = document.getElementById('checkAccountsBtn');
    const container = document.getElementById('accountsListContainer');
    if (btn) { btn.disabled = true; btn.textContent = '⏳ Проверяю...'; }

    try {
        const raw = await pyApi('check_accounts_health');
        const results = JSON.parse(raw);

        if (results.length === 0) {
            if (container) container.innerHTML = '<p style="font-size:11px; color:var(--text-secondary);">Нет аккаунтов</p>';
            return;
        }

        if (container) {
            container.innerHTML = '<p style="font-size:11px; color:var(--text-secondary); margin-bottom:6px;">Ваши аккаунты:</p>' +
                results.map(acc => {
                    let statusIcon, statusColor, statusText;
                    if (acc.status === 'alive') {
                        statusIcon = '✅'; statusColor = 'var(--success)'; statusText = 'Активен';
                    } else if (acc.status === 'expired') {
                        statusIcon = '⚠️'; statusColor = '#F59E0B'; statusText = 'Токен протух';
                    } else {
                        statusIcon = '❌'; statusColor = 'var(--danger)'; statusText = acc.error || 'Мёртв';
                    }
                    const escapedEmail = acc.email.replace(/'/g, "\\'");
                    return `<div style="display:flex; align-items:center; gap:6px; padding:4px 8px; margin-bottom:4px; background:rgba(255,255,255,0.03); border-radius:6px; font-size:11px;">
                        <span style="flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${acc.email}</span>
                        <span style="color:${statusColor}; font-size:10px; white-space:nowrap;">${statusText}</span>
                        <span title="${statusText}">${statusIcon}</span>
                        <span onclick="deleteAccount('${escapedEmail}')" title="Удалить аккаунт"
                              style="cursor:pointer; color:var(--text-tertiary); font-size:14px; padding:2px 4px; border-radius:4px; transition:color 0.2s; line-height:1;"
                              onmouseover="this.style.color='#EF4444'" onmouseout="this.style.color='var(--text-tertiary)'"
                        >✕</span>
                    </div>`;
                }).join('');
        }

        const alive = results.filter(a => a.status === 'alive').length;
        showToast(`Проверено: ${alive}/${results.length} аккаунтов активны`, alive === results.length ? 'success' : 'warning');

        // Restore normal account list after showing results briefly
        setTimeout(() => loadAccountsList(), 3000);
    } catch (e) {
        showToast('Ошибка проверки: ' + e, 'error');
    } finally {
        if (btn) { btn.disabled = false; btn.textContent = '🔍 Проверить аккаунты'; }
    }
}

async function addGoogleAccountBrowser() {
    const statusDiv = document.getElementById('browserLoginStatus');
    const btn = document.getElementById('addAccountBtn');

    btn.disabled = true;
    btn.textContent = 'Открываю браузер...';
    statusDiv.style.display = 'block';
    statusDiv.style.color = 'var(--text-secondary)';
    statusDiv.textContent = '⏳ Открываю браузер для входа в Google... Войдите в аккаунт в открывшемся окне.';

    try {
        const result = await pyApi('add_google_account_browser');
        const data = JSON.parse(result);
        if (data.success) {
            statusDiv.style.color = 'var(--success)';
            statusDiv.textContent = '✅ ' + (data.message || 'Аккаунт добавлен');
            loadAccountsList();
        } else {
            statusDiv.style.color = 'var(--danger)';
            statusDiv.textContent = '❌ ' + (data.error || 'Ошибка входа');
        }
    } catch (e) {
        statusDiv.style.color = 'var(--danger)';
        statusDiv.textContent = '❌ Ошибка: ' + e;
    } finally {
        btn.disabled = false;
        btn.textContent = '🌐 Войти через Google';
    }
}

// _autoLoginEntryId — moved to GW

function addAutoLoginEntry() {
    const container = document.getElementById('autoLoginEntries');
    if (!container) return;
    const id = GW._autoLoginEntryId++;
    const inputStyle = 'width:100%; padding:7px 10px; border-radius:6px; border:1px solid rgba(255,255,255,0.15); background:rgba(0,0,0,0.2); color:var(--text-primary); font-size:12px; box-sizing:border-box;';
    const entry = document.createElement('div');
    entry.id = 'autoLoginEntry_' + id;
    entry.style.cssText = 'background:rgba(0,0,0,0.15); border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:10px; margin-bottom:6px; position:relative;';
    entry.innerHTML = `
        <div style="display:flex; gap:6px; margin-bottom:6px;">
            <input type="email" class="al-email" placeholder="Email" style="${inputStyle} flex:1;">
            <button onclick="this.closest('[id^=autoLoginEntry]').remove()" style="background:none; border:none; color:var(--danger); cursor:pointer; font-size:16px; padding:0 4px; opacity:0.6;" title="Удалить">&times;</button>
        </div>
        <div style="display:flex; gap:6px;">
            <input type="password" class="al-password" placeholder="Пароль" style="${inputStyle} flex:1;">
            <input type="text" class="al-otp" placeholder="2FA (необяз.)" style="${inputStyle} flex:0.8;">
        </div>
    `;
    container.appendChild(entry);
}

// Создать первую запись при загрузке настроек
function initAutoLoginForm() {
    const container = document.getElementById('autoLoginEntries');
    if (container && container.children.length === 0) {
        addAutoLoginEntry();
    }
}

async function autoLoginAccounts() {
    const container = document.getElementById('autoLoginEntries');
    if (!container) return;
    const entries = container.querySelectorAll('[id^=autoLoginEntry]');

    // Collect accounts from form entries
    const accounts = [];
    for (const entry of entries) {
        const email = entry.querySelector('.al-email').value.trim();
        const password = entry.querySelector('.al-password').value.trim();
        const otp = entry.querySelector('.al-otp').value.trim().replace(/\s+/g, '');
        if (!email || !password) continue;
        accounts.push({ email, password, otp_secret: otp });
    }

    if (accounts.length === 0) {
        showToast('Введите email и пароль хотя бы для одного аккаунта', 'warning');
        return;
    }

    const btn = document.getElementById('autoLoginBtn');
    const status = document.getElementById('autoLoginStatus');
    btn.disabled = true;
    status.style.display = 'block';

    let added = 0, failed = 0;
    const errors = [];

    for (let i = 0; i < accounts.length; i++) {
        const acc = accounts[i];
        btn.textContent = `Вход ${i + 1}/${accounts.length}...`;
        status.innerHTML = '<span style="color:var(--text-secondary);">Вход: ' + acc.email + '...</span>';

        try {
            const result = await pyApi('auto_login_account', JSON.stringify(acc));
            const data = JSON.parse(result);

            if (data.error === 'unsupported_country') {
                status.innerHTML = '<span style="color:var(--warning);">Ваша страна не поддерживается Google Labs. Включите VPN и попробуйте снова.</span>';
                btn.disabled = false;
                btn.textContent = 'Войти во все аккаунты';
                return;
            } else if (data.success) {
                added++;
                // Mark entry as done
                const entryEl = entries[i];
                if (entryEl) entryEl.style.borderColor = 'rgba(76,175,80,0.5)';
            } else {
                failed++;
                errors.push(acc.email + ': ' + (data.error || '?'));
                const entryEl = entries[i];
                if (entryEl) entryEl.style.borderColor = 'rgba(244,67,54,0.5)';
            }
        } catch (e) {
            failed++;
            errors.push(acc.email + ': ' + (e.message || e));
        }
    }

    // Summary
    let summary = '';
    if (added > 0) summary += '<span style="color:var(--success);">Добавлено: ' + added + '</span>';
    if (failed > 0) summary += (summary ? ' | ' : '') + '<span style="color:var(--danger);">Ошибок: ' + failed + '</span>';
    if (errors.length > 0) summary += '<br><span style="color:var(--text-tertiary); font-size:10px;">' + errors.join('<br>') + '</span>';
    status.innerHTML = summary;

    if (added > 0) loadAccountsList();
    btn.disabled = false;
    btn.textContent = 'Войти во все аккаунты';
}

async function restoreAllAccounts() {
    const btn = document.getElementById('restoreAccountsBtn');
    const status = document.getElementById('restoreStatus');
    btn.disabled = true;
    btn.textContent = 'Восстановление...';
    status.style.display = 'block';
    status.innerHTML = '<span style="color:var(--text-secondary);">Восстановление аккаунтов...</span>';

    try {
        const result = await pyApi('restore_all_accounts');
        const data = JSON.parse(result);
        if (data.restored > 0) {
            status.innerHTML = '<span style="color:var(--success);">Восстановлено ' + data.restored + ' из ' + data.total + '</span>';
        } else {
            status.innerHTML = '<span style="color:var(--warning);">Не удалось восстановить аккаунты</span>';
        }
        if (data.failed && data.failed.length > 0) {
            status.innerHTML += '<br><span style="color:var(--warning);">Не удалось: ' + data.failed.join(', ') + '</span>';
        }
        loadAccountsList();
    } catch (e) {
        status.innerHTML = '<span style="color:var(--danger);">Ошибка: ' + e + '</span>';
    } finally {
        btn.disabled = false;
        btn.textContent = 'Восстановить все аккаунты';
    }
}

// ========== PYTHON-BACKED ACTIONS ==========
async function startGeneration() {
    saveProject();
    if (GW.projects.length === 0) {
        showToast('Сначала создайте проект!', 'warning');
        return;
    }
    // Фильтруем: только отмеченные + с заполненной темой
    const selectedProjects = GW.projects.filter(p => p.selected !== false && p.topic && p.topic.trim());
    if (selectedProjects.length === 0) {
        showToast('Нет проектов для генерации. Заполните тему и отметьте проекты.', 'warning');
        _showStopButton(false);
        return;
    }
    logToConsole(`[Client] 📋 Выбрано ${selectedProjects.length} из ${GW.projects.length} проект(ов)`);
    const batchData = selectedProjects.map(p => {
        const d = { ...p };

        // Индекс проекта в GW.projects (не в selectedProjects!) —
        // Python echo'ит его в onProjectDirResolved, чтобы сохранить
        // project_dir именно на нужной записи. Иначе при частичном
        // выделении батча путь записался бы не на тот проект.
        const gwIdx = GW.projects.indexOf(p);
        if (gwIdx >= 0) d.__gw_project_idx = gwIdx;

        // Если у проекта уже сохранён project_dir от прошлого запуска —
        // передаём в pipeline, чтобы он реюзнул папку и не генерил
        // озвучку/картинки с нуля.
        if (p.projectDir) d.project_dir = p.projectDir;

        // duration остаётся в минутах — api_client.py сам конвертирует
        // (ранее здесь была двойная конвертация мин→сек→ещё раз *60)

        // TTS toggle
        d.tts_enabled = d.ttsEnabled !== false;
        // Цельная озвучка (single-shot + back-split). См. pipeline_utils.split_audio_to_scenes
        d.tts_unified_mode = !!d.ttsUnifiedMode;

        // Маппинг голоса (только если озвучка включена)
        if (!d.tts_enabled) {
            d.voice = 'none';
        } else if (d.voice === 'edge_tts') d.voice = 'Edge TTS';
        else if (d.voice === 'voicer_api') { d.voice = 'Voicer API'; d.voicerTemplate = d.voicerTemplate || ''; }
        else if (d.voice === 'yoyo_api') { d.voice = 'YO-YO API'; d.yoyoTemplate = d.yoyoTemplate || ''; }
        else if (d.voice === 'voicer_mat3u') { d.voice = 'Voicer mat3u'; d.voicerMat3uVoice = d.voicerMat3uVoice || ''; }
        else if (d.voice === 'elevenlabs_web') { d.voice = 'ElevenLabs Web'; d.elevenlabsWebVoiceId = d.elevenlabsWebVoiceId || GW.config.elevenlabs_web_active_voice_id || ''; }

        // Маппинг новых настроек в формат pipeline
        d.aspect_ratio = d.aspectRatio || '16:9';
        d.img_style = d.imageStyle || '';
        d.ken_burns = d.kenBurns !== false;
        d.fade_transitions = d.fadeTransitions || false;
        d.normalize_audio = d.normalizeAudio || false;
        d.remove_silence = d.silenceRemoval || 'Off';
        d.music_track = d.musicTrack || 'None';
        d.music_tracks = d.musicTracks || [];
        d.music_vol = d.musicVol || '0.1';
        d.dual_audio_tracks = d.dualAudioTracks || false;
        d.generation_mode = d.generationMode || 'normal';
        // Veo model tier: lite (0 credits) или fast (10 credits). UI default = lite.
        // Защита для проектов без поля: матчит то, что показывает <select>.
        d.veoModelTier = (d.veoModelTier === 'fast') ? 'fast' : 'lite';
        // Veo Start-кадр: картинка = первый кадр видео (i2v) вместо "ингредиентов".
        d.veoStartFrame = !!d.veoStartFrame;
        d.scene_mode = d.sceneMode || 'default';
        d.scene_custom_type = d.sceneCustomType || 'count';
        d.scene_custom_value = parseInt(d.sceneCustomValue) || 5;
        d.use_subs = d.subtitles !== false;

        // snake_case to match backend Python expectations (deliberate)
        d.video_percentage = parseInt(document.querySelector('#projVideoPercentage')?.value, 10) || 100;
        d.video_distribution = document.querySelector('input[name="projVideoDistribution"]:checked')?.value || 'gradient';

        // Маппинг subtitleSettings → subtitle_settings (JS camelCase → Python snake_case)
        if (d.subtitleSettings) {
            const s = d.subtitleSettings;
            d.subtitle_settings = {
                font_name: s.font || 'Impact',
                font_size: parseInt(s.fontSize) || 48,
                primary_color: s.color || '#FFFFFF',
                outline_color: s.outlineColor || '#000000',
                shadow_color: '#000000',
                outline_size: parseInt(s.outline) || 3,
                shadow_size: parseInt(s.shadow) || 0,
                alignment: parseInt(s.position) || 2,
                margin_v: parseInt(s.marginV) || 140,
                margin_l: 10,
                margin_r: 10,
                bold: s.bold !== false,
                italic: s.italic || false,
                uppercase: s.uppercase !== false,
                accent_color: s.accentColor || '#FFD700',
                pop_words: s.popWords || false,
                words_per_line: parseInt(s.wordsPerLine) || 2
            };
            delete d.subtitleSettings;
            logToConsole(`🎬 Subtitle settings applied: ${s.font}, ${s.fontSize}px, color=${s.color}`);

            // Whisper toggle (unified -- per D-01)
            if (s.whisper) {
                d.whisper = true;
            }
            // Accent (karaoke) -- per D-08
            if (s.accent) {
                d.subtitle_settings.accent = true;
            }
        }

        // pop_words toggle — sync from subtitle_settings or project level
        d.use_subs_v2 = !!(d.subtitle_settings?.pop_words) || !!(d.popWords);

        // Маппинг scriptData → формат pipeline
        if (d.scriptData) {
            const sd = d.scriptData;
            if ((sd.scriptText && sd.scriptText.trim()) || (sd.whiskPrompts && sd.whiskPrompts.trim())) {
                d.script_mode = true;
                d.script_mode_mode = 'custom';

                // Разбиваем текст на сцены (пустые строки = разделители)
                const imgPrompts = (sd.whiskPrompts || '').split('\n').filter(s => s.trim());
                const vidPrompts = (sd.videoPrompts || '').split('\n').filter(s => s.trim());
                const ttsOn = d.ttsEnabled !== false;

                // Если озвучка выключена — сцены считаем по imgPrompts, не по scriptText
                let scenes;
                if (ttsOn && sd.scriptText && sd.scriptText.trim()) {
                    scenes = sd.scriptText.split(/\n\s*\n/).filter(s => s.trim());
                } else {
                    // Без озвучки: создаём пустые narration по количеству imgPrompts
                    scenes = imgPrompts.map(() => '');
                }

                d.custom_scenes = scenes.map((narr, i) => ({
                    narration: narr.trim(),
                    whisk_prompt: imgPrompts[i] || imgPrompts[imgPrompts.length - 1] || '',
                    video_prompt: vidPrompts[i] || ''
                }));

                // Количество реальных промптов от пользователя (для растягивания)
                if (imgPrompts.length > 0 && imgPrompts.length < scenes.length) {
                    d._user_img_count = imgPrompts.length;
                    logToConsole(`📝 Custom сценарий: ${scenes.length} сцен, ${imgPrompts.length} изображений (растягивание)`);
                } else {
                    logToConsole(`📝 Custom сценарий: ${d.custom_scenes.length} сцен`);
                }
            } else if (sd.autoInstructions && sd.autoInstructions.trim()) {
                d.rules = (d.rules || '') + '\n' + sd.autoInstructions;
            }
        }

        return d;
    });
    logToConsole('[Client] ▶ Запуск генерации видео...');
    // Show stop button, hide start button BEFORE calling API
    _showStopButton(true);
    await pyApi('start_batch', JSON.stringify(batchData));
    // Note: start_batch returns immediately (spawns thread), buttons are
    // restored via onPipelineFinished() called from Python when done
}

function _showStopButton(show) {
    const stopBtn = document.getElementById('stopBtn');
    const startBtn = document.getElementById('startBtn');
    if (show) {
        if (stopBtn) stopBtn.style.display = '';
        if (startBtn) startBtn.style.display = 'none';
    } else {
        if (stopBtn) stopBtn.style.display = 'none';
        if (startBtn) startBtn.style.display = '';
    }
}

// Called from Python when pipeline finishes (success or stopped)
// _stopRequested — moved to GW
async function onPipelineFinished() {
    GW._stopRequested = false;
    _showStopButton(false);
    const statusEl = document.querySelector('.status-text');
    if (statusEl) {
        statusEl.textContent = 'Готов';
        statusEl.style.color = '';
    }
    // Show daily remaining after generation completes
    try {
        const raw = await pyApi('get_daily_remaining');
        if (raw) {
            const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
            if (data.initialized) {
                logToConsole('[Client] Daily remaining: ' + data.remaining);
            }
        }
    } catch (e) {
        if (DEBUG) console.error('[Client] Failed to get daily remaining:', e);
    }
}

function updateBatchProjectProgress(current, total, topic) {
    const statusEl = document.querySelector('.status-text');
    if (statusEl) {
        statusEl.textContent = `Проект ${current}/${total}: ${topic}`;
        statusEl.style.color = 'var(--gold)';
    }
    logToConsole(`📂 ═══ Проект ${current} из ${total}: ${topic} ═══`);
}

async function stopGeneration() {
    if (GW._stopRequested) {
        logToConsole('[Client] ⏳ Остановка уже запрошена, ожидайте...');
        return;
    }
    GW._stopRequested = true;
    logToConsole('[Client] 🛑 Запрос остановки генерации...');
    const stopBtn = document.getElementById('stopBtn');
    if (stopBtn) {
        stopBtn.disabled = true;
        stopBtn.innerHTML = '<span class="material-icons-round">hourglass_top</span> Останавливаем...';
    }
    await pyApi('stop_pipeline');
    // Button will be fully restored by onPipelineFinished()
}


function updateRefImageSlots() {
    const p = GW.projects[GW.activeProjectIndex];
    if (!p) return;

    const whiskContainer = document.getElementById('whiskRefContainer');
    const oldGrid = document.getElementById('refImagesGrid');

    if (p.imageGen === 'whisk') {
        // Show 3-category Whisk UI, hide old flat grid
        if (whiskContainer) { whiskContainer.style.display = ''; renderWhiskReferences('whiskRefContainer'); }
        if (oldGrid) oldGrid.style.display = 'none';
        return;
    }

    // Non-whisk: show old grid, hide whisk container
    if (whiskContainer) whiskContainer.style.display = 'none';
    if (oldGrid) oldGrid.style.display = '';

    const grid = oldGrid;
    if (!grid) return;

    const maxRefs = REF_IMAGE_LIMITS[p.imageGen] || 3;
    const refs = (p.referenceImages || []).filter(Boolean);
    const serviceNames = {
        'banana_gem_pix_2': 'Nano Banana Pro',
        'banana_narwhal': 'Nano Banana 2',
        'banana_imagen3': 'Imagen 3',
        'whisk': 'Whisk (Style Transfer)'
    };
    const serviceName = serviceNames[p.imageGen] || p.imageGen;

    let html = '<div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:8px;">';
    html += `<span class="form-label" style="margin:0;">Референс изображения (${refs.length}/${maxRefs})</span>`;
    if (refs.length > 0) {
        html += '<button class="btn btn-ghost btn-sm" onclick="clearAllReferenceImages()">Очистить все</button>';
    }
    html += '</div>';
    html += '<div style="display:flex; flex-wrap:wrap; gap:8px;">';

    for (let i = 0; i < refs.length; i++) {
        const fname = refs[i].split(/[/\\]/).pop();
        const fileUrl = 'file://' + encodeURI(refs[i]).replace(/#/g, '%23');
        html += `<div style="position:relative; width:64px; height:64px; border:1px solid var(--border); border-radius:8px; overflow:hidden; display:flex; align-items:center; justify-content:center; background:var(--bg-secondary);" title="${escHtml(refs[i])}">`;
        // Реальное превью: если файл недоступен (перемещён/удалён) — onerror
        // покажет явное предупреждение, а не молчаливо "ок".
        html += `<img src="${fileUrl}" style="width:100%; height:100%; object-fit:cover;" `
              + `onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';">`;
        html += `<span style="display:none; flex-direction:column; align-items:center; justify-content:center; width:100%; height:100%; font-size:9px; text-align:center; padding:2px; word-break:break-all; color:var(--danger);">`
              + `<span class="material-icons-round" style="font-size:18px;">broken_image</span>файл не найден</span>`;
        html += `<button onclick="removeReferenceImage(${i})" style="position:absolute; top:0; right:0; background:rgba(0,0,0,0.5); color:white; border:none; cursor:pointer; width:18px; height:18px; font-size:12px; line-height:18px; text-align:center; border-radius:0 8px 0 4px;">×</button>`;
        html += '</div>';
    }

    if (refs.length < maxRefs) {
        html += '<div onclick="addReferenceImage()" style="width:64px; height:64px; border:1px dashed var(--border); border-radius:8px; display:flex; align-items:center; justify-content:center; cursor:pointer; color:var(--text-secondary);">';
        html += '<span class="material-icons-round" style="font-size:24px;">add</span>';
        html += '</div>';
    }

    html += '</div>';
    html += `<p style="font-size:10px; color:var(--text-tertiary); margin-top:4px;">${serviceName} — макс. ${maxRefs} референсов.</p>`;

    grid.innerHTML = html;
}

function onImageGenChange() {
    const p = GW.projects[GW.activeProjectIndex];
    if (!p) return;
    const newGen = document.getElementById('projImageGen')?.value;
    if (!newGen) return;
    const newMax = REF_IMAGE_LIMITS[newGen] || 3;

    p.imageGen = newGen;

    // Sequential images only for Nano Banana, not Whisk
    const seqGroup = document.getElementById('sequentialImagesGroup');
    if (seqGroup) {
        if (newGen === 'whisk') {
            seqGroup.style.display = 'none';
            p.sequentialImages = false;
            const seqToggle = document.getElementById('togSequentialImages');
            if (seqToggle) { seqToggle.classList.remove('active'); seqToggle.setAttribute('aria-checked', 'false'); }
        } else {
            seqGroup.style.display = '';
        }
    }

    if (p.referenceImages && p.referenceImages.length > newMax) {
        const trimmed = p.referenceImages.length - newMax;
        p.referenceImages = p.referenceImages.slice(0, newMax);
        showToast('Удалено ' + trimmed + ' лишних референсов (макс. ' + newMax + ' для этого сервиса)', 'warning');
    }

    updateRefImageSlots();
    persistProjects();
}

async function addReferenceImage() {
    const p = GW.projects[GW.activeProjectIndex];
    if (!p) return;
    const maxRefs = REF_IMAGE_LIMITS[p.imageGen] || 3;
    const current = (p.referenceImages || []).filter(Boolean);
    if (current.length >= maxRefs) {
        showToast('Максимум ' + maxRefs + ' референсов для этого сервиса', 'warning');
        return;
    }
    const origPath = await pyApi('select_file', 'Выберите референс изображение', '*.png *.jpg *.jpeg *.webp');
    if (origPath) {
        // Копируем в DATA_DIR (как whisk-референсы): иначе исходный путь
        // может перестать резолвиться (файл перемещён, очищен Downloads,
        // iCloud offload, macOS sandbox) → референс молча игнорируется и
        // картинки генерятся из текста. См. copy_reference_image.
        const path = await pyApi('copy_reference_image', origPath) || origPath;
        if (!p.referenceImages) p.referenceImages = [];
        p.referenceImages.push(path);
        updateRefImageSlots();
        persistProjects();
    }
}

function removeReferenceImage(index) {
    const p = GW.projects[GW.activeProjectIndex];
    if (p && p.referenceImages) {
        p.referenceImages.splice(index, 1);
        updateRefImageSlots();
        persistProjects();
    }
}

function clearAllReferenceImages() {
    const p = GW.projects[GW.activeProjectIndex];
    if (p) {
        p.referenceImages = [];
        updateRefImageSlots();
        persistProjects();
        showToast('Все референсы очищены', 'info');
    }
}

// ========== WHISK 3-CATEGORY REFERENCES ==========

function renderWhiskReferences(containerId, getSettingsObj) {
    const obj = getSettingsObj ? getSettingsObj() : (GW.projects[GW.activeProjectIndex] || null);
    if (!obj) return;
    const container = document.getElementById(containerId);
    if (!container) return;
    if (!obj.whiskReferences) obj.whiskReferences = { subject: [], scene: [], style: [] };
    const refs = obj.whiskReferences;

    const cats = [
        { key: 'subject', label: 'Объект', max: 3 },
        { key: 'scene', label: 'Сцена', max: 1 },
        { key: 'style', label: 'Стиль', max: 1 },
    ];

    let html = '<div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:8px;">';
    html += '<span class="form-label" style="margin:0;">Whisk — референс изображения</span>';
    const totalRefs = (refs.subject || []).length + (refs.scene || []).length + (refs.style || []).length;
    if (totalRefs > 0) {
        html += '<button class="btn btn-ghost btn-sm" onclick="clearAllWhiskRefs(\'' + containerId + '\')">Очистить все</button>';
    }
    html += '</div>';

    html += '<div style="display:flex; gap:12px; margin-top:8px;">';
    for (const cat of cats) {
        const items = refs[cat.key] || [];
        html += '<div style="flex:1; min-width:0;">';
        html += '<div style="font-weight:600; font-size:11px; color:var(--text-secondary); margin-bottom:6px; text-align:center;">' + cat.label + ' (' + items.length + '/' + cat.max + ')</div>';

        for (let i = 0; i < items.length; i++) {
            const item = items[i];
            const fname = (item.path || '').split(/[/\\]/).pop() || '?';
            html += '<div style="position:relative; border:1px solid var(--border); border-radius:8px; padding:6px; margin-bottom:6px; background:var(--bg-secondary);">';
            html += '<div style="font-size:10px; color:var(--text-secondary); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="' + escHtml(item.path || '') + '">' + escHtml(fname) + '</div>';
            html += '<button onclick="removeWhiskRef(\'' + containerId + '\', \'' + cat.key + '\', ' + i + ')" style="position:absolute; top:2px; right:2px; background:rgba(231,76,60,0.8); color:white; border:none; cursor:pointer; width:16px; height:16px; font-size:10px; line-height:16px; text-align:center; border-radius:50%;">&times;</button>';
            html += '</div>';
        }

        if (items.length < cat.max) {
            html += '<div onclick="addWhiskRef(\'' + containerId + '\', \'' + cat.key + '\')" style="border:1px dashed var(--border); border-radius:8px; padding:12px; text-align:center; cursor:pointer; color:var(--text-secondary); font-size:11px;">';
            html += '<span class="material-icons-round" style="font-size:20px; vertical-align:middle;">add_photo_alternate</span>';
            html += '<br>Выбрать';
            html += '</div>';
        }
        html += '</div>';
    }
    html += '</div>';
    html += '<p style="font-size:10px; color:var(--text-tertiary); margin-top:4px;">Объект — до 3, Сцена и Стиль — по 1 референсу.</p>';
    container.innerHTML = html;
}

async function addWhiskRef(containerId, catKey) {
    const isClone = containerId === 'cloneWhiskRefContainer';
    const obj = isClone ? _getCloneWhiskSettings() : GW.projects[GW.activeProjectIndex];
    if (!obj) return;
    if (!obj.whiskReferences) obj.whiskReferences = { subject: [], scene: [], style: [] };
    const maxMap = { subject: 3, scene: 1, style: 1 };
    const items = obj.whiskReferences[catKey] || [];
    if (items.length >= (maxMap[catKey] || 1)) {
        showToast('Максимум ' + maxMap[catKey] + ' для этой категории', 'warning');
        return;
    }
    const origPath = await pyApi('select_file', 'Выберите референс изображение', '*.png *.jpg *.jpeg *.webp');
    if (origPath) {
        // Copy to app data dir to avoid macOS sandbox permission issues
        const path = await pyApi('copy_reference_image', origPath) || origPath;
        obj.whiskReferences[catKey].push({ path: path, mediaId: null, caption: '' });
        if (isClone) {
            renderWhiskReferences(containerId, _getCloneWhiskSettings);
        } else {
            renderWhiskReferences(containerId);
            persistProjects();
        }
    }
}

function removeWhiskRef(containerId, catKey, index) {
    const isClone = containerId === 'cloneWhiskRefContainer';
    const obj = isClone ? _getCloneWhiskSettings() : GW.projects[GW.activeProjectIndex];
    if (obj && obj.whiskReferences && obj.whiskReferences[catKey]) {
        obj.whiskReferences[catKey].splice(index, 1);
        if (isClone) {
            renderWhiskReferences(containerId, _getCloneWhiskSettings);
        } else {
            renderWhiskReferences(containerId);
            persistProjects();
        }
    }
}

function clearAllWhiskRefs(containerId) {
    const isClone = containerId === 'cloneWhiskRefContainer';
    const obj = isClone ? _getCloneWhiskSettings() : GW.projects[GW.activeProjectIndex];
    if (obj) {
        obj.whiskReferences = { subject: [], scene: [], style: [] };
        if (isClone) {
            renderWhiskReferences(containerId, _getCloneWhiskSettings);
        } else {
            renderWhiskReferences(containerId);
            persistProjects();
        }
        showToast('Все Whisk референсы очищены', 'info');
    }
}

function _getCloneWhiskSettings() {
    if (typeof CloneWizard === 'undefined') return null;
    // Clone wizard stores settings in phase 3 data
    // Access via internal state — CloneWizard exposes getPhase3Data for this
    if (CloneWizard._phase3Data) return CloneWizard._phase3Data();
    return null;
}

// ========== PROJECT PRESETS ==========
// ВАЖНО: referenceImages и whiskReferences СОЗНАТЕЛЬНО исключены из пресета
// настроек. Это персональный КОНТЕНТ конкретного проекта (фото конкретных
// персонажей пользователя), а не переиспользуемый шаблон настроек. Если их
// сюда вернуть — применение пресета (loadProjectPreset) затирает прикреплённые
// пользователем фото пустыми значениями из пресета (getDefaultProject всегда
// создаёт referenceImages:[] → пресет всегда хранит пустой [] → apply делает
// p.referenceImages = []), и pipeline уходит в text-only генерацию. Это был
// root cause бага "не подгружаются фото-референсы у одного пользователя".
// scriptData тоже исключён по той же причине (сценарий — контент, не настройка;
// для сценариев есть отдельные пресеты сценария).
const _projectPresetsFields = [
    'language', 'duration', 'aspectRatio', 'voice', 'voiceName',
    'imageGen', 'imageStyle', 'sequentialImages', 'useVeo', 'veoModelTier', 'veoStartFrame', 'pairedVeoFrames', 'kenBurns',
    'fadeTransitions', 'normalizeAudio', 'silenceRemoval',
    'musicTrack', 'musicTracks', 'musicVol', 'dualAudioTracks', 'popWords', 'videoQuality',
    'subtitleSettings', 'rules', 'structure', 'style',
    'videoPercentage', 'videoDistribution'
];

// Поля-КОНТЕНТ проекта, которые пресет настроек НИКОГДА не должен затирать,
// даже если они есть в старом пресете на диске (защита от уже сохранённых
// "грязных" пресетов с пустыми referenceImages/whiskReferences/scriptData).
const _projectPresetProtectedContentFields = ['referenceImages', 'whiskReferences', 'scriptData', 'characterImage'];

async function loadProjectPresetsList() {
    try {
        const raw = await pyApi('get_project_presets');
        if (raw) {
            GW._projectPresetsCache = JSON.parse(raw);
            const select = document.getElementById('projectPresetSelect');
            if (select) {
                const names = Object.keys(GW._projectPresetsCache);
                select.innerHTML = '<option value="">Выбрать пресет... (' + names.length + ')</option>' +
                    names.map(n => `<option value="${escHtml(n)}">${escHtml(n)}</option>`).join('');
            }
        }
    } catch (e) {
        if (DEBUG) console.error('Failed to load project presets:', e);
    }
}

function loadProjectPreset() {
    const select = document.getElementById('projectPresetSelect');
    if (!select || !select.value) {
        showToast('Выберите пресет!', 'warning');
        return;
    }
    const name = select.value;
    const preset = GW._projectPresetsCache[name];
    if (!preset) { showToast('Пресет не найден', 'error'); return; }

    const p = GW.projects[GW.activeProjectIndex];
    if (!p) return;

    // Apply all preset fields to current project.
    // Защита: НИКОГДА не затираем поля-контент (фото-референсы, whisk-референсы,
    // сценарий) значениями из пресета. Старые пресеты на диске (сохранённые до
    // фикса) всё ещё содержат referenceImages:[] / whiskReferences:{пустой} —
    // без этой защиты применение такого пресета молча сотрёт прикреплённые
    // пользователем фото и pipeline уйдёт в генерацию из текста.
    _projectPresetsFields.forEach(key => {
        if (_projectPresetProtectedContentFields.indexOf(key) !== -1) return;
        if (preset[key] !== undefined) {
            p[key] = preset[key];
        }
    });
    // Двойная защита: даже если поле-контент случайно осталось в
    // _projectPresetsFields, оно не должно перетирать референсы проекта.
    _projectPresetProtectedContentFields.forEach(key => {
        if (preset[key] === undefined) return;
        const incoming = preset[key];
        const isEmptyArray = Array.isArray(incoming) && incoming.length === 0;
        const isEmptyWhisk = incoming && typeof incoming === 'object' && !Array.isArray(incoming)
            && !((incoming.subject || []).length) && !((incoming.scene || []).length) && !((incoming.style || []).length);
        // Пустое значение из пресета НИКОГДА не затирает существующие данные проекта.
        if (isEmptyArray || isEmptyWhisk) return;
        // Непустой контент в пресете применяем ТОЛЬКО если в проекте этого поля
        // ещё нет (не разрушаем уже прикреплённые пользователем референсы).
        const cur = p[key];
        const curEmpty = cur === undefined || cur === null
            || (Array.isArray(cur) && cur.length === 0)
            || (cur && typeof cur === 'object' && !Array.isArray(cur)
                && !((cur.subject || []).length) && !((cur.scene || []).length) && !((cur.style || []).length));
        if (curEmpty) p[key] = incoming;
    });
    persistProjects();

    // Re-render editor to show updated values (will use p.videoPercentage / p.videoDistribution)
    const container = document.getElementById('contentArea');
    if (container) renderProjectEditor(container, {});

    // Re-wire animation section after DOM replacement, then trigger refresh
    wireAnimationSection('proj');
    document.getElementById('projVideoPercentage')?.dispatchEvent(new Event('input'));

    showToast(`📂 Пресет "${name}" применён`, 'success');
}

function saveProjectPresetDialog() {
    showModal('💾 Сохранить пресет настроек', `
        <div class="form-group">
            <label class="form-label">Имя пресета</label>
            <input class="form-input" id="projectPresetNameInput" placeholder="Например: YouTube Shorts Россия">
        </div>
        <p style="font-size:12px; color:var(--text-secondary); margin-top:8px;">Будут сохранены: язык, голос, стиль, эффекты, субтитры и другие настройки</p>
    `, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Сохранить', class: 'btn btn-gold', action: 'confirmSaveProjectPreset()' }
    ]);
}

async function confirmSaveProjectPreset() {
    const name = document.getElementById('projectPresetNameInput')?.value?.trim();
    if (!name) { showToast('Введите имя пресета!', 'warning'); return; }

    // Warn if overwriting existing preset
    if (GW._projectPresetsCache[name]) {
        closeModal();
        showModal('⚠️ Перезаписать пресет?', `Пресет <b>"${escHtml(name)}"</b> уже существует. Перезаписать?`, [
            { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
            { text: 'Перезаписать', class: 'btn btn-gold', action: `_doSaveProjectPreset('${name.replace(/'/g, "\\'")}')` }
        ]);
        return;
    }

    await _doSaveProjectPreset(name);
}

async function _doSaveProjectPreset(name) {
    saveProject(); // Save current form values first
    const p = GW.projects[GW.activeProjectIndex];
    if (!p) return;

    // Collect preset data from project (exclude topic and scriptData)
    const data = {};
    _projectPresetsFields.forEach(key => {
        if (p[key] !== undefined) data[key] = p[key];
    });

    closeModal();
    const result = await pyApi('save_project_preset', name, JSON.stringify(data));
    if (result === null) { showToast('Ошибка сохранения пресета', 'error'); return; }
    showToast(`✅ Пресет "${name}" сохранён`, 'success');
    loadProjectPresetsList();
}

async function deleteProjectPreset() {
    const select = document.getElementById('projectPresetSelect');
    if (!select || !select.value) {
        showToast('Выберите пресет для удаления!', 'warning');
        return;
    }
    const name = select.value;
    showModal('🗑 Удалить пресет?', `Вы уверены, что хотите удалить пресет <b>"${escHtml(name)}"</b>?`, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Удалить', class: 'btn btn-danger', action: `confirmDeleteProjectPreset('${name.replace(/'/g, "\\\'")}')` }
    ]);
}

async function confirmDeleteProjectPreset(name) {
    closeModal();
    const result = await pyApi('delete_project_preset', name);
    if (result === null) { showToast('Ошибка удаления пресета', 'error'); return; }
    showToast(`🗑 Пресет "${name}" удалён`, 'success');
    loadProjectPresetsList();
}

async function selectThumbRef() {
    const path = await pyApi('select_file', 'Выберите референс изображение', '*.png *.jpg *.jpeg *.webp');
    if (path) {
        document.getElementById('thumbRef').value = path;
        // Show reference preview
        const previewBox = document.getElementById('thumbRefPreview');
        if (previewBox) {
            const b64 = await pyApi('get_file_base64', path);
            if (b64) {
                previewBox.innerHTML = `<img src="${b64}" class="preview-ref-img" alt="Референс">`;
                previewBox.style.display = 'block';
            }
        }
    }
}

async function analyzeThumbRef() {
    const topic = (GW.projects[GW.activeProjectIndex] || {}).topic || '';
    if (!topic || topic.trim().length < 3) {
        showToast('Укажите тему видео в проекте (минимум 3 символа)', 'warning');
        return;
    }
    const ref = document.getElementById('thumbRef')?.value || '';
    const text = document.getElementById('thumbText')?.value || '';
    const lang = document.getElementById('thumbLang')?.value || 'русский';
    const instructions = document.getElementById('thumbInstructions')?.value || '';

    const btn = document.getElementById('btnThumbAnalyze');
    const status = document.getElementById('thumbStatus');

    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Анализирую...';
    status.innerHTML = '🔍 Анализ референса и создание промта...';
    status.style.color = 'var(--warning)';

    let result;
    try {
        result = await pyApi('analyze_thumbnail', topic, ref, text, lang, instructions);
    } finally {
        btn.disabled = false;
        btn.innerHTML = '<span class="material-icons-round" style="font-size:16px;">auto_awesome</span> Анализ и промт';
    }

    if (result) {
        document.getElementById('thumbPrompt').value = result;
        document.getElementById('btnThumbRender').disabled = false;
        status.innerHTML = '✅ Промт готов! Можете отредактировать перед генерацией';
        status.style.color = 'var(--success)';
    } else {
        status.innerHTML = '❌ Ошибка анализа';
        status.style.color = 'var(--danger)';
    }
}

async function generateThumbnail() {
    const prompt = document.getElementById('thumbPrompt')?.value;
    if (!prompt) return;

    window._thumbGenerating = true;
    const ref = document.getElementById('thumbRef')?.value || '';

    const btn = document.getElementById('btnThumbRender');
    const status = document.getElementById('thumbStatus');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner"></span> Генерирую...';
    }
    if (status) {
        status.innerHTML = '🎨 Генерация превью (в фоне, UI не зависнет)...';
        status.style.color = 'var(--warning)';
    }

    // Fire-and-forget — result comes via onThumbnailReady callback
    const model = document.getElementById('thumbModel')?.value || 'GEM_PIX_2';
    await pyApi('generate_thumbnail', prompt, ref, model);
}

// Called from Python background thread when thumbnail is ready
async function onThumbnailReady(resultPath) {
    window._thumbGenerating = false;
    const btn = document.getElementById('btnThumbRender');
    const status = document.getElementById('thumbStatus');
    if (btn) {
        btn.disabled = false;
        btn.innerHTML = '<span class="material-icons-round" style="font-size:18px;">image</span> ГЕНЕРАЦИЯ ПРЕВЬЮ';
    }

    if (resultPath) {
        if (status) {
            status.innerHTML = '✅ Превью готово!';
            status.style.color = 'var(--success)';
        }
        showToast('Превью сгенерировано!', 'success');
        // Show result image
        const b64 = await pyApi('get_file_base64', resultPath);
        const box = document.getElementById('thumbResult');
        if (b64 && box) {
            const img = document.createElement('img');
            img.src = b64;
            img.style.cssText = 'width:100%;height:100%;object-fit:contain;border-radius:12px;cursor:pointer;';
            img.dataset.filePath = resultPath;
            img.addEventListener('click', function() { pyApi('open_file', this.dataset.filePath); });
            box.innerHTML = '';
            box.appendChild(img);
        }
        // Cache result for state persistence
        if (b64) {
            window._thumbLastResult = { b64: b64, file_path: resultPath };
        }
        // Refresh gallery
        loadThumbnailGallery();
    } else {
        if (status) {
            status.innerHTML = '❌ Ошибка генерации';
            status.style.color = 'var(--danger)';
        }
    }
}

function checkAvatarPrompt() {
    const val = document.getElementById('avatarPrompt')?.value || '';
    const btn = document.getElementById('btnAvatarRender');
    if (btn) btn.disabled = val.trim().length < 5;
}

async function generateAvatar() {
    const prompt = document.getElementById('avatarPrompt')?.value;
    if (!prompt || prompt.trim().length < 5) return;

    window._avatarGenerating = true;
    const btn = document.getElementById('btnAvatarRender');
    const status = document.getElementById('avatarStatus');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner"></span> Генерирую...';
    }
    if (status) {
        status.innerHTML = '🧑 Генерация аватарки...';
        status.style.color = 'var(--warning)';
    }

    const model = document.getElementById('avatarModel')?.value || 'GEM_PIX_2';
    const result = await pyApi('generate_avatar', prompt, model);

    // Re-query DOM elements (user may have switched tabs during await)
    const btn2 = document.getElementById('btnAvatarRender');
    const status2 = document.getElementById('avatarStatus');
    if (btn2) {
        btn2.disabled = false;
        btn2.innerHTML = '<span class="material-icons-round" style="font-size:18px;">face</span> ГЕНЕРАЦИЯ АВАТАРКИ';
    }

    if (result) {
        if (status2) {
            status2.innerHTML = '✅ Аватарки готовы!';
            status2.style.color = 'var(--success)';
        }
        showToast('Аватарки сгенерированы!', 'success');
        // Show generated avatars in result slots and cache results
        const cachedResults = [];
        try {
            const paths = JSON.parse(result);
            if (paths[0]) {
                const slot = document.getElementById('avatarResult1');
                const b64 = await pyApi('get_file_base64', paths[0]);
                if (b64 && slot) {
                    const safePath = paths[0].replace(/\\/g, '/');
                    cachedResults.push({ b64, file_path: safePath });
                    slot.innerHTML = `<img src="${b64}" style="width:100%;height:100%;object-fit:cover;border-radius:12px;cursor:pointer;" onclick="pyApi('open_file','${safePath.replace(/'/g, "\\'")}')">`;
                }
            }
        } catch (e) { if (DEBUG) console.warn('Suppressed:', e); }
        window._avatarLastResults = cachedResults.length > 0 ? cachedResults : null;
        // Refresh gallery
        loadAvatarGallery();
    } else {
        if (status2) {
            status2.innerHTML = '❌ Ошибка генерации';
            status2.style.color = 'var(--danger)';
        }
    }
    window._avatarGenerating = false;
}

async function saveSettings() {
    const data = {
        voicer_api_key: document.getElementById('settVoicerApiKey')?.value || '',
        voicer_template_uuid: document.getElementById('settVoicerTemplate')?.value || '',
        yoyo_api_key: document.getElementById('settYoyoApiKey')?.value || '',
        yoyo_template_id: document.getElementById('settYoyoTemplate')?.value || '',
        voicer_mat3u_api_key: document.getElementById('settVoicerMat3uApiKey')?.value || '',
        voicer_mat3u_voice_id: (document.getElementById('settVoicerMat3uVoice')?.value || document.getElementById('settVoicerMat3uCustomVoiceId')?.value || ''),
        voicer_mat3u_voice_label: (() => {
            const s = document.getElementById('settVoicerMat3uVoice');
            if (!s || s.selectedIndex < 0) return '';
            const opt = s.options[s.selectedIndex];
            return opt ? opt.text : '';
        })(),
        voicer_mat3u_model_id: document.getElementById('settVoicerMat3uModelId')?.value || 'eleven_multilingual_v2',
        voicer_mat3u_stability: parseFloat(document.getElementById('settVoicerMat3uStability')?.value) || 0.5,
        voicer_mat3u_similarity_boost: parseFloat(document.getElementById('settVoicerMat3uSimilarity')?.value) || 0.75,
        voicer_mat3u_style: parseFloat(document.getElementById('settVoicerMat3uStyle')?.value) || 0.0,
        voicer_mat3u_speed: parseFloat(document.getElementById('settVoicerMat3uSpeed')?.value) || 1.0,
        // ElevenLabs Web (Phase 13, D-08)
        elevenlabs_web_default_model: document.getElementById('settElevenWebModel')?.value || 'eleven_v3',
        elevenlabs_web_voice_settings: {
            stability: parseFloat(document.getElementById('settElevenWebStability')?.value) || 0.5,
            similarity_boost: parseFloat(document.getElementById('settElevenWebSimilarity')?.value) || 0.75,
            style: parseFloat(document.getElementById('settElevenWebStyle')?.value) || 0.0,
            speed: parseFloat(document.getElementById('settElevenWebSpeed')?.value) || 1.0,
            use_speaker_boost: document.getElementById('settElevenWebSpeakerBoost')?.checked ?? true,
        },
        elevenlabs_web_active_voice_id: document.getElementById('settElevenWebVoice')?.value || GW.config.elevenlabs_web_active_voice_id || '',
        video_codec: document.getElementById('selVideoCodec')?.value || GW.config.video_codec || 'auto',
    };

    await pyApi('save_config', JSON.stringify(data));
    GW.config = { ...GW.config, ...data };
    showToast('Настройки сохранены!', 'success');
}

// ========== VOICER API ==========

async function checkVoicerKey() {
    const keyEl = document.getElementById('settVoicerApiKey');
    const infoEl = document.getElementById('voicerBalanceInfo');
    if (!keyEl || !keyEl.value.trim()) {
        showToast('Введите API-ключ', 'warning');
        return;
    }
    if (infoEl) infoEl.textContent = 'Проверяю...';
    const res = await pyApi('voicer_test_key', keyEl.value.trim());
    if (!res) { if (infoEl) infoEl.textContent = 'Ошибка связи'; return; }
    const data = typeof res === 'string' ? JSON.parse(res) : res;
    if (data.ok) {
        const b = data.balance;
        const balText = b?.balance_text || (b?.balance != null ? `${b.balance} символов` : JSON.stringify(b));
        if (infoEl) infoEl.innerHTML = `<span style="color:#10B981;">✅ Ключ валиден. Баланс: ${balText}</span>`;
        showToast('Ключ подтверждён!', 'success');
        // Автосохранение ключа в GW.config после успешной проверки
        GW.config.voicer_api_key = keyEl.value.trim();
        await pyApi('save_config', JSON.stringify({ voicer_api_key: GW.config.voicer_api_key }));
    } else {
        if (infoEl) infoEl.innerHTML = `<span style="color:#EF4444;">❌ ${data.error}</span>`;
        showToast('Ключ невалиден', 'error');
    }
}

// _voicerTemplatesCache — moved to GW

async function loadVoicerTemplatesSettings() {
    const key = document.getElementById('settVoicerApiKey')?.value?.trim() || '';
    // Автосохранение ключа если введён, но ещё не в GW.config
    if (key && GW.config.voicer_api_key !== key) {
        GW.config.voicer_api_key = key;
        await pyApi('save_config', JSON.stringify({ voicer_api_key: key }));
    }
    const res = await pyApi('voicer_get_templates', key || null);
    if (!res) return;
    const data = typeof res === 'string' ? JSON.parse(res) : res;
    if (!data.ok) { showToast(data.error || 'Ошибка загрузки шаблонов', 'error'); return; }
    GW._voicerTemplatesCache = data.templates || [];
    _fillVoicerSelect('settVoicerTemplate', GW.config.voicer_template_uuid || '');
    showToast(`Загружено ${GW._voicerTemplatesCache.length} шаблонов`, 'success');
}

async function loadVoicerTemplatesProject(silent) {
    if (GW._voicerTemplatesCache.length === 0) {
        const res = await pyApi('voicer_get_templates');
        if (!res) return;
        const data = typeof res === 'string' ? JSON.parse(res) : res;
        if (!data.ok) { if (!silent) showToast(data.error || 'Ошибка загрузки шаблонов', 'error'); return; }
        GW._voicerTemplatesCache = data.templates || [];
    }
    const p = GW.projects[GW.activeProjectIndex];
    _fillVoicerSelect('projVoicerTemplate', p?.voicerTemplate || '');
    if (!silent) showToast(`Загружено ${GW._voicerTemplatesCache.length} шаблонов`, 'success');
}

function _fillVoicerSelect(selectId, selectedUuid) {
    const sel = document.getElementById(selectId);
    if (!sel) return;
    sel.innerHTML = '<option value="">Голос не выбран</option>';
    for (const t of GW._voicerTemplatesCache) {
        const uuid = t.uuid || t.id || '';
        const name = t.name || t.title || uuid;
        const opt = document.createElement('option');
        opt.value = uuid;
        opt.textContent = name;
        if (uuid === selectedUuid) opt.selected = true;
        sel.appendChild(opt);
    }
}

function updateVoicerSettingsPreview() {
    const sel = document.getElementById('settVoicerTemplate');
    const preview = document.getElementById('voicerTemplatePreview');
    if (!sel || !preview) return;
    const uuid = sel.value;
    if (!uuid) { preview.innerHTML = ''; return; }
    const t = GW._voicerTemplatesCache.find(x => (x.uuid || x.id) === uuid);
    if (!t) { preview.innerHTML = ''; return; }
    const parts = [];
    if (t.stability != null) parts.push(`Stability: ${t.stability}`);
    if (t.similarity != null) parts.push(`Similarity: ${t.similarity}`);
    if (t.speed != null) parts.push(`Speed: ${t.speed}`);
    if (t.voice_name) parts.push(`Voice: ${t.voice_name}`);
    preview.innerHTML = parts.length ? parts.join(' · ') : '';
}

// ========== YO-YO API ==========

async function checkYoyoKey() {
    const keyEl = document.getElementById('settYoyoApiKey');
    const infoEl = document.getElementById('yoyoBalanceInfo');
    if (!keyEl || !keyEl.value.trim()) {
        showToast('Введите API-ключ YO-YO', 'warning');
        return;
    }
    if (infoEl) infoEl.textContent = 'Проверяю...';
    const res = await pyApi('yoyo_test_key', keyEl.value.trim());
    if (!res) { if (infoEl) infoEl.textContent = 'Ошибка связи'; return; }
    const data = typeof res === 'string' ? JSON.parse(res) : res;
    if (data.ok) {
        const b = data.balance;
        const balText = b?.total_remaining != null ? `${b.total_remaining} символов` : JSON.stringify(b);
        if (infoEl) infoEl.innerHTML = `<span style="color:#10B981;">✅ Ключ валиден. Баланс: ${balText}</span>`;
        showToast('Ключ YO-YO подтверждён!', 'success');
        GW.config.yoyo_api_key = keyEl.value.trim();
        await pyApi('save_config', JSON.stringify({ yoyo_api_key: GW.config.yoyo_api_key }));
    } else {
        if (infoEl) infoEl.innerHTML = `<span style="color:#EF4444;">❌ ${data.error}</span>`;
        showToast('Ключ YO-YO невалиден', 'error');
    }
}

async function loadYoyoTemplatesSettings() {
    const key = document.getElementById('settYoyoApiKey')?.value?.trim() || '';
    if (key && GW.config.yoyo_api_key !== key) {
        GW.config.yoyo_api_key = key;
        await pyApi('save_config', JSON.stringify({ yoyo_api_key: key }));
    }
    const res = await pyApi('yoyo_get_templates', key || null);
    if (!res) return;
    const data = typeof res === 'string' ? JSON.parse(res) : res;
    if (!data.ok) { showToast(data.error || 'Ошибка загрузки шаблонов YO-YO', 'error'); return; }
    GW._yoyoTemplatesCache = data.templates || [];
    _fillYoyoSelect('settYoyoTemplate', GW.config.yoyo_template_id || '');
    showToast(`Загружено ${GW._yoyoTemplatesCache.length} шаблонов YO-YO`, 'success');
}

async function loadYoyoTemplatesProject(silent) {
    if (GW._yoyoTemplatesCache.length === 0) {
        const res = await pyApi('yoyo_get_templates');
        if (!res) return;
        const data = typeof res === 'string' ? JSON.parse(res) : res;
        if (!data.ok) { if (!silent) showToast(data.error || 'Ошибка загрузки шаблонов YO-YO', 'error'); return; }
        GW._yoyoTemplatesCache = data.templates || [];
    }
    const p = GW.projects[GW.activeProjectIndex];
    _fillYoyoSelect('projYoyoTemplate', p?.yoyoTemplate || '');
    if (!silent) showToast(`Загружено ${GW._yoyoTemplatesCache.length} шаблонов YO-YO`, 'success');
}

function _fillYoyoSelect(selectId, selectedId) {
    const sel = document.getElementById(selectId);
    if (!sel) return;
    sel.innerHTML = '<option value="">Голос не выбран</option>';
    for (const t of GW._yoyoTemplatesCache) {
        const id = t.id || '';
        const name = t.template_name || t.name || id;
        const opt = document.createElement('option');
        opt.value = id;
        opt.textContent = name;
        if (id === selectedId) opt.selected = true;
        sel.appendChild(opt);
    }
}

function updateYoyoSettingsPreview() {
    const sel = document.getElementById('settYoyoTemplate');
    const preview = document.getElementById('yoyoTemplatePreview');
    if (!sel || !preview) return;
    const id = sel.value;
    if (!id) { preview.innerHTML = ''; return; }
    const t = GW._yoyoTemplatesCache.find(x => x.id === id);
    if (!t) { preview.innerHTML = ''; return; }
    const parts = [];
    if (t.stability != null) parts.push(`Stability: ${t.stability}`);
    if (t.similarity != null) parts.push(`Similarity: ${t.similarity}`);
    if (t.speed != null) parts.push(`Speed: ${t.speed}`);
    if (t.model_id) parts.push(`Model: ${t.model_id}`);
    preview.innerHTML = parts.length ? parts.join(' · ') : '';
}

// ─── Voicer mat3u (ElevenLabs API #3) ──────────────────────────

/** PII redaction helper (UI-SPEC.md — error_message может содержать email'ы аккаунтов). */
function redactEmails(s) {
    return (s || '').replace(/\S+@\S+\.\S+/g, '***');
}

/** Форматирование числа с пробелами-разделителями тысяч (ru-RU). */
function fmtNumRu(n) {
    if (n == null) return '?';
    try { return Number(n).toLocaleString('ru-RU'); } catch (e) { return String(n); }
}

/** Проверить API-ключ Voicer mat3u. */
async function checkVoicerMat3uKey() {
    const apiKey = (document.getElementById('settVoicerMat3uApiKey')?.value || '').trim();
    const status = document.getElementById('voicerMat3uBalanceInfo');
    if (!apiKey) {
        if (status) { status.style.color = '#EF4444'; status.textContent = '❌ Введите ключ перед проверкой.'; }
        return;
    }
    if (status) { status.style.color = 'var(--text-tertiary)'; status.textContent = '⏳ Проверяем ключ...'; }
    try {
        const raw = await pyApi('voicer_mat3u_test_key', apiKey);
        const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!data.ok) {
            if (status) status.style.color = '#EF4444';
            const errRaw = data.error || '';
            const err = redactEmails(errRaw).toLowerCase();
            if (err.includes('401') || err.includes('недействительн') || err.includes('invalid')) {
                if (status) status.textContent = '❌ Ключ недействителен. Проверьте и вставьте заново.';
            } else if (err.includes('no_subscription') || err.includes('подписк')) {
                if (status) status.textContent = '❌ На ключе нет активной подписки. Оформите подписку на voicer.mat3u.com.';
            } else if (err.includes('connection') || err.includes('timeout') || err.includes('нет связи')) {
                if (status) status.textContent = '❌ Нет связи с сервером. Проверьте интернет и попробуйте ещё раз.';
            } else {
                if (status) status.textContent = '❌ ' + redactEmails(errRaw || 'Неизвестная ошибка');
            }
            return;
        }
        const subType = data.subscription_type || '';
        if (status) status.style.color = '#10B981';
        if (subType === 'unlimited') {
            if (status) status.textContent = '✅ Подписка безлимитная (тип: unlimited)';
        } else if (subType === 'characters') {
            const remaining = data.remaining_characters || 0;
            const total = data.total_characters || 0;
            if (remaining <= 0) {
                if (status) {
                    status.style.color = '#EF4444';
                    status.textContent = `❌ Квота исчерпана (0 из ${fmtNumRu(total)} символов). Продлите подписку на voicer.mat3u.com.`;
                }
            } else {
                const expires = data.expires_at ? ` (до ${String(data.expires_at).slice(0, 10)})` : '';
                if (status) status.textContent = `✅ Осталось: ${fmtNumRu(remaining)} символов${expires}`;
            }
        } else if (subType === 'no_subscription') {
            if (status) {
                status.style.color = '#EF4444';
                status.textContent = '❌ На ключе нет активной подписки. Оформите подписку на voicer.mat3u.com.';
            }
        } else {
            if (status) status.textContent = `✅ Ключ валиден (тип: ${subType})`;
        }
        // Сохраняем ключ + загружаем голоса
        GW.config.voicer_mat3u_api_key = apiKey;
        await pyApi('save_config', JSON.stringify({ voicer_mat3u_api_key: apiKey }));
        loadVoicerMat3uVoicesSettings();
    } catch (e) {
        if (status) { status.style.color = '#EF4444'; status.textContent = '❌ Нет связи с сервером. Проверьте интернет и попробуйте ещё раз.'; }
    }
}

/** Загрузить KNOWN_VOICES в settings dropdown. */
async function loadVoicerMat3uVoicesSettings() {
    const sel = document.getElementById('settVoicerMat3uVoice');
    await _loadVoicerMat3uVoicesInto(sel);
}

/** Загрузить KNOWN_VOICES в project dropdown. */
async function loadVoicerMat3uVoicesProject() {
    const sel = document.getElementById('projVoicerMat3uVoice');
    await _loadVoicerMat3uVoicesInto(sel);
}

async function _loadVoicerMat3uVoicesInto(sel) {
    if (!sel) return;
    try {
        const raw = await pyApi('voicer_mat3u_get_voices');
        const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!data.ok) return;
        const voices = data.voices || [];
        const ruVoices = voices.filter(v => v.lang === 'ru');
        const enVoices = voices.filter(v => v.lang === 'en');
        const saved = (GW && GW.config && GW.config.voicer_mat3u_voice_id) || sel.value || '';
        let html = '';
        if (ruVoices.length) {
            html += '<optgroup label="🇷🇺 Русские голоса">';
            ruVoices.forEach(v => {
                const selAttr = (v.id === saved) ? ' selected' : '';
                html += `<option value="${v.id}"${selAttr}>${v.label}</option>`;
            });
            html += '</optgroup>';
        }
        if (enVoices.length) {
            html += '<optgroup label="🇬🇧 Английские голоса">';
            enVoices.forEach(v => {
                const selAttr = (v.id === saved) ? ' selected' : '';
                html += `<option value="${v.id}"${selAttr}>${v.label}</option>`;
            });
            html += '</optgroup>';
        }
        sel.innerHTML = html;
    } catch (e) {
        console.warn('loadVoicerMat3uVoices failed:', e);
    }
}

/** Прослушать sample голоса. Использует кеш. */
async function playVoicerMat3uPreview(selectId) {
    const sel = document.getElementById(selectId || 'settVoicerMat3uVoice');
    const voiceId = sel ? sel.value : '';
    const statusEl = document.getElementById('voicerMat3uPreviewStatus');
    if (!voiceId) {
        if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ Выберите голос перед прослушиванием.'; }
        return;
    }
    if (statusEl) { statusEl.style.color = 'var(--text-tertiary)'; statusEl.textContent = '⏳ Генерируем сэмпл... (5-15 сек)'; }
    try {
        const raw = await pyApi('voicer_mat3u_generate_preview', voiceId);
        const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!data.ok || !data.path) {
            if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ Не удалось сгенерировать сэмпл. ' + redactEmails(data.error || 'Проверьте ключ и соединение.'); }
            return;
        }
        if (statusEl) {
            statusEl.style.color = '#10B981';
            statusEl.textContent = data.cached ? '🔊 Воспроизведение (из кэша)' : '🔊 Воспроизведение...';
        }
        try {
            const audio = new Audio('file://' + data.path);
            await audio.play();
        } catch (playErr) {
            if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ Не удалось воспроизвести сэмпл: ' + (playErr && playErr.message ? playErr.message : 'unknown'); }
        }
    } catch (e) {
        if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ Не удалось сгенерировать сэмпл. Проверьте ключ и соединение.'; }
    }
}

// ═══════════════════════════════════════════════════════════════
// ElevenLabs Direct Web (Phase 13, D-02..D-09, D-16)
// ═══════════════════════════════════════════════════════════════

// ─── Login flow (D-02) ────────────────────────────────────────
async function openElevenWebLogin() {
    try {
        const raw = await pyApi('elevenlabs_web_open_login');
        // pywebview окно открывается, ждём callback window.elevenlabsWebLoginSuccess.
        // Ничего больше не делаем — main_webview сам вызовет callback по завершении.
    } catch (e) {
        showToast('Ошибка открытия окна логина: ' + (e && e.message ? e.message : e), 'error');
    }
}

// Глобальные callbacks от main_webview.elevenlabs_web_open_login
window.elevenlabsWebLoginSuccess = async function(email) {
    showToast('✅ Вошли в ElevenLabs как ' + (email || ''), 'success');
    // Refresh state from disk
    try {
        const cfg = await pyApi('get_config');
        if (cfg) GW.config = typeof cfg === 'string' ? JSON.parse(cfg) : cfg;
    } catch (e) { console.warn('get_config after login failed:', e); }
    // Update UI panels
    const loginPanel = document.getElementById('elevenWebLoginPanel');
    const statusPanel = document.getElementById('elevenWebStatusPanel');
    if (loginPanel) loginPanel.style.display = 'none';
    if (statusPanel) statusPanel.style.display = 'block';
    const emailEl = document.getElementById('elevenWebEmail');
    if (emailEl) emailEl.textContent = email || '';
    // Refresh subscription widget + voices (force from API — кеш ещё пустой
    // или содержит данные с прошлого аккаунта). elevenWebRefreshStatus теперь
    // делает force refresh голосов + перерисовку dropdowns одним вызовом.
    try { await elevenWebRefreshStatus(); } catch (e) {}
};

window.elevenlabsWebLoginCancel = function() {
    showToast('Логин ElevenLabs отменён', 'warning');
};

window.elevenlabsWebLoginError = function(err) {
    showToast('Ошибка логина ElevenLabs: ' + (err || 'unknown'), 'error');
};

async function elevenWebLogout() {
    if (!confirm('Выйти из ElevenLabs? Список голосов будет очищен.')) return;
    try {
        await pyApi('elevenlabs_web_logout');
        if (GW.config) {
            GW.config.elevenlabs_web_refresh_token = '';
            GW.config.elevenlabs_web_email = '';
            GW.config.elevenlabs_web_my_voices = [];
            GW.config.elevenlabs_web_active_voice_id = '';
        }
        const loginPanel = document.getElementById('elevenWebLoginPanel');
        const statusPanel = document.getElementById('elevenWebStatusPanel');
        if (loginPanel) loginPanel.style.display = 'block';
        if (statusPanel) statusPanel.style.display = 'none';
        showToast('Вышли из ElevenLabs', 'info');
    } catch (e) {
        showToast('Ошибка logout: ' + (e && e.message ? e.message : e), 'error');
    }
}

// Manual fallback RT (D-16) — копи-паст из firebase localStorage
async function elevenWebSubmitManualRT() {
    const ta = document.getElementById('elevenWebManualRT');
    const raw = (ta && ta.value || '').trim();
    if (!raw) { showToast('Вставьте JSON', 'error'); return; }
    try {
        const data = JSON.parse(raw);
        const sts = data.stsTokenManager || {};
        const refreshToken = sts.refreshToken || data.refresh_token || data.refreshToken;
        if (!refreshToken) {
            showToast('Не нашёл refreshToken в JSON. Скопируйте полностью значение ключа firebase:authUser:*', 'error');
            return;
        }
        const creds = {
            refresh_token: refreshToken,
            access_token: sts.accessToken || data.access_token || data.accessToken || '',
            expiration_time: Math.floor((sts.expirationTime || data.expiration_time || 0) / 1000),
            email: data.email || '',
            uid: data.uid || data.localId || '',
        };
        await pyApi('elevenlabs_web_save_credentials', JSON.stringify(creds));
        if (typeof window.elevenlabsWebLoginSuccess === 'function') {
            window.elevenlabsWebLoginSuccess(creds.email || 'manual');
        }
        if (ta) ta.value = '';
    } catch (e) {
        showToast('Невалидный JSON: ' + (e && e.message ? e.message : e), 'error');
    }
}

// Виджет лимита (D-09). Баланс пишется СРАЗУ в Настройки (#elevenWebQuota) и в
// проект (.elevenWebQuotaText) через общий helper — без дублирования логики.
async function elevenWebRefreshStatus() {
    const quotaEls = [
        document.getElementById('elevenWebQuota'),
        ...document.querySelectorAll('.elevenWebQuotaText'),
    ].filter(Boolean);
    const setQuota = (text, color) => quotaEls.forEach(el => {
        el.textContent = text;
        if (color) el.style.color = color;
    });
    setQuota('Загрузка...');
    try {
        const raw = await pyApi('elevenlabs_web_status');
        const r = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (r && r.ok && r.logged_in) {
            const used = r.character_count || 0;
            const limit = r.character_limit || 10000;
            const pct = limit > 0 ? Math.round((used / limit) * 100) : 0;
            const tier = r.tier || 'free';
            setQuota(
                `📊 ${used.toLocaleString('ru-RU')} / ${limit.toLocaleString('ru-RU')} символов (${pct}%) · Тариф: ${tier}`,
                pct >= 90 ? '#EF4444' : (pct >= 70 ? '#F59E0B' : 'var(--text-tertiary)')
            );
        } else {
            setQuota('⚠️ ' + (r && r.error ? r.error : 'Не удалось получить статус'));
        }
    } catch (e) {
        setQuota('⚠️ Ошибка загрузки лимита');
    }
    // Также force-refresh голосов из API (UAT 2026-05-03 finding: cached
    // get_my_voices(false) пропускает свежедобавленные через web UI голоса).
    try {
        const rawVoices = await pyApi('elevenlabs_web_get_my_voices', true);
        const rv = typeof rawVoices === 'string' ? JSON.parse(rawVoices) : rawVoices;
        if (rv && rv.ok) {
            // Cache в Python обновился — теперь обновляем UI dropdowns
            try { await loadMyElevenWebVoices('settElevenWebVoice'); } catch (e) {}
            try { await loadMyElevenWebVoices('projElevenWebVoice'); } catch (e) {}
        }
    } catch (e) {
        console.warn('elevenWebRefreshStatus: voices refresh failed:', e);
    }
}

// ─── Voice Library (D-04, D-05) ──────────────────────────────
let _elevenWebLibraryPage = 0;
let _elevenWebLibraryHasMore = false;

async function openElevenWebLibrary() {
    const rt = (GW.config && GW.config.elevenlabs_web_refresh_token || '').trim();
    if (!rt) {
        showToast('Сначала войдите в аккаунт: Настройки → ElevenLabs (Web) → Войти', 'warning');
        return;
    }
    const modal = document.getElementById('elevenWebLibraryModal');
    if (!modal) return;
    modal.style.display = 'flex';
    _elevenWebLibraryPage = 0;
    await searchLibrary();
}

function closeElevenWebLibrary() {
    const modal = document.getElementById('elevenWebLibraryModal');
    if (modal) modal.style.display = 'none';
    // Stop any preview playback
    if (window._elevenWebAudio) {
        try { window._elevenWebAudio.pause(); } catch (e) {}
        window._elevenWebAudio = null;
    }
}

async function searchLibrary() {
    _elevenWebLibraryPage = 0;
    const grid = document.getElementById('libGrid');
    if (grid) grid.innerHTML = '';
    await _doLibrarySearch();
}

async function loadMoreLibrary() {
    _elevenWebLibraryPage++;
    await _doLibrarySearch();
}

async function _doLibrarySearch() {
    const statusEl = document.getElementById('libStatus');
    const grid = document.getElementById('libGrid');
    const loadMore = document.getElementById('libLoadMore');
    if (statusEl) statusEl.textContent = 'Загрузка...';
    // Server-side фильтры — все query-params напрямую (Q1 из WAVE0-SMOKE подтвердил)
    const query = {
        language: (document.getElementById('libLanguage') && document.getElementById('libLanguage').value) || 'ru',
        sort: (document.getElementById('libSort') && document.getElementById('libSort').value) || 'trending',
        page: _elevenWebLibraryPage,
        page_size: 30,
    };
    const search = document.getElementById('libSearch') && document.getElementById('libSearch').value && document.getElementById('libSearch').value.trim();
    if (search) query.search = search;
    const gender = document.getElementById('libGender') && document.getElementById('libGender').value;
    if (gender) query.gender = gender;
    const age = document.getElementById('libAge') && document.getElementById('libAge').value;
    if (age) query.age = age;
    const category = document.getElementById('libCategory') && document.getElementById('libCategory').value;
    if (category) query.category = category;
    try {
        const raw = await pyApi('elevenlabs_web_search_library', JSON.stringify(query));
        const r = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!r || !r.ok) {
            if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ ' + (r && r.error ? r.error : 'Ошибка поиска'); }
            return;
        }
        const voices = r.voices || [];
        _elevenWebLibraryHasMore = r.has_more || false;
        if (statusEl) {
            statusEl.style.color = 'var(--text-tertiary)';
            const total = (grid ? grid.children.length : 0) + voices.length;
            statusEl.textContent = `Показано: ${total} ${_elevenWebLibraryHasMore ? '(есть ещё)' : '(всё)'}`;
        }
        if (grid) {
            voices.forEach(v => grid.insertAdjacentHTML('beforeend', renderVoiceCard(v)));
        }
        if (loadMore) loadMore.style.display = _elevenWebLibraryHasMore ? 'block' : 'none';
    } catch (e) {
        if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ ' + (e && e.message ? e.message : e); }
    }
}

function renderVoiceCard(v) {
    const isAdded = v.is_added_by_user || v.added;
    const freeOk = v.free_users_allowed !== false;
    const labels = [];
    if (v.gender) labels.push(v.gender === 'male' ? '♂' : v.gender === 'female' ? '♀' : v.gender);
    if (v.age) labels.push(v.age);
    if (v.accent) labels.push(v.accent);
    if (v.language) labels.push(String(v.language).toUpperCase());
    if (v.category) labels.push(v.category);
    const cardStyle = freeOk ? '' : 'opacity:0.55;';
    const safeName = (v.name || 'Без имени').replace(/</g, '&lt;').slice(0, 60);
    const safePreviewUrl = (v.preview_url || '').replace(/'/g, '&#39;');
    const safeOwnerId = String(v.public_owner_id || '').replace(/'/g, '');
    const safeVoiceId = String(v.voice_id || '').replace(/'/g, '');
    const safeNameEsc = safeName.replace(/'/g, '&#39;');
    let actionBtn;
    if (isAdded) {
        actionBtn = `<button class="btn btn-sm" disabled style="opacity:0.6;">✓ В библиотеке</button>`;
    } else if (freeOk) {
        actionBtn = `<button class="btn btn-sm" onclick="addVoiceFromLibrary('${safeOwnerId}','${safeVoiceId}','${safeNameEsc}')" style="background:rgba(16,185,129,0.15); border:1px solid rgba(16,185,129,0.4); color:#10B981;">+ Добавить</button>`;
    } else {
        actionBtn = `<button class="btn btn-sm" disabled title="Только для платных тарифов">🔒 Premium</button>`;
    }
    return `
        <div class="voice-card" style="border:1px solid var(--border-color, rgba(255,255,255,0.08)); border-radius:8px; padding:12px; ${cardStyle} background:rgba(255,255,255,0.02);">
            <div style="font-weight:600; margin-bottom:4px;">${safeName}</div>
            <div style="font-size:11px; color:var(--text-tertiary); margin-bottom:8px; min-height:14px;">${labels.join(' · ') || '&mdash;'}</div>
            <div style="display:flex; gap:6px;">
                <button class="btn btn-sm" onclick="previewElevenWebSample('${safePreviewUrl}')" style="flex:0 0 auto;" title="Прослушать сэмпл">▶</button>
                <div style="flex:1;"></div>
                ${actionBtn}
            </div>
        </div>
    `;
}

function previewElevenWebSample(previewUrl) {
    if (!previewUrl) { showToast('Превью недоступно для этого голоса', 'warning'); return; }
    if (window._elevenWebAudio) {
        try { window._elevenWebAudio.pause(); } catch (e) {}
    }
    window._elevenWebAudio = new Audio(previewUrl);
    window._elevenWebAudio.play().catch(e => showToast('Ошибка воспроизведения: ' + (e && e.message ? e.message : e), 'error'));
}
// Backward-compat alias for renderVoiceCard inline onclick (renamed from previewVoice to avoid clash with Edge TTS).
window.previewElevenWebSample = previewElevenWebSample;

async function addVoiceFromLibrary(publicOwnerId, voiceId, name) {
    try {
        const raw = await pyApi('elevenlabs_web_add_voice', publicOwnerId, voiceId, name);
        const r = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (r && r.ok) {
            showToast(`✅ Добавлен: ${name}`, 'success');
            // refresh library grid (is_added_by_user обновится)
            try { await searchLibrary(); } catch (e) {}
            try { await loadMyElevenWebVoices('settElevenWebVoice'); } catch (e) {}
            try { await loadMyElevenWebVoices('projElevenWebVoice'); } catch (e) {}
        } else {
            showToast('❌ ' + (r && r.error ? r.error : 'Ошибка добавления'), 'error');
        }
    } catch (e) {
        showToast('Ошибка: ' + (e && e.message ? e.message : e), 'error');
    }
}

async function removeMyVoice(voiceId, name) {
    if (!confirm(`Удалить голос «${name || voiceId}» из вашей библиотеки?`)) return;
    try {
        const raw = await pyApi('elevenlabs_web_remove_voice', voiceId);
        const r = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (r && r.ok) {
            showToast(`Удалён: ${name || voiceId}`, 'info');
            try { await loadMyElevenWebVoices('settElevenWebVoice'); } catch (e) {}
            try { await loadMyElevenWebVoices('projElevenWebVoice'); } catch (e) {}
        } else if (r && r.go_to_website) {
            // Fallback (Q2 из WAVE0-SMOKE): DELETE может вернуть 401/403/422 для определённых типов голосов
            if (confirm('Удаление через программу недоступно. Открыть https://elevenlabs.io/app/voice-lab в браузере?')) {
                try { await pyApi('elevenlabs_web_open_voice_lab_website'); } catch (e) {
                    showToast('Не удалось открыть браузер: ' + e.message, 'error');
                }
            }
        } else {
            showToast('❌ ' + (r && r.error ? r.error : 'Ошибка удаления'), 'error');
        }
    } catch (e) {
        showToast('Ошибка: ' + (e && e.message ? e.message : e), 'error');
    }
}

// Helper для кнопки 🗑 в Settings — удаляет выбранный в dropdown голос
function removeMyVoiceFromSettings() {
    const sel = document.getElementById('settElevenWebVoice');
    if (!sel || !sel.value) { showToast('Выберите голос для удаления', 'warning'); return; }
    const name = sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].text : sel.value;
    removeMyVoice(sel.value, name);
}

async function syncElevenWebVoiceToSettings(voiceId) {
    if (!voiceId) return;
    GW.config.elevenlabs_web_active_voice_id = voiceId;
    try {
        await pyApi('save_config', JSON.stringify({elevenlabs_web_active_voice_id: voiceId}));
        const settSel = document.getElementById('settElevenWebVoice');
        if (settSel && settSel.value !== voiceId) settSel.value = voiceId;
    } catch (e) {
        console.warn('syncElevenWebVoiceToSettings failed:', e);
    }
}

async function loadMyElevenWebVoices(selectId) {
    try {
        const raw = await pyApi('elevenlabs_web_get_my_voices', false);
        const r = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!r || !r.ok) return;
        const voices = r.voices || [];
        const sel = document.getElementById(selectId);
        if (!sel) return;
        const currentVal = sel.value || (GW.config && GW.config.elevenlabs_web_active_voice_id) || '';
        if (voices.length === 0) {
            sel.innerHTML = '<option value="">— нет добавленных голосов —</option>';
        } else {
            const opts = ['<option value="">— выберите голос —</option>'];
            voices.forEach(v => {
                const name = (v.name || v.voice_id).replace(/</g, '&lt;');
                const sel_attr = (v.voice_id === currentVal) ? ' selected' : '';
                opts.push(`<option value="${v.voice_id}"${sel_attr}>${name}</option>`);
            });
            sel.innerHTML = opts.join('');
        }
        // Также синхронизировать clone wizard dropdown, если открыт
        if (selectId === 'settElevenWebVoice') {
            const cloneSel = document.getElementById('cloneElevenWebVoice');
            if (cloneSel && voices.length > 0) {
                const cloneVal = cloneSel.value || currentVal;
                const opts2 = ['<option value="">— выберите —</option>'];
                voices.forEach(v => {
                    const name = (v.name || v.voice_id).replace(/</g, '&lt;');
                    const sel_attr = (v.voice_id === cloneVal) ? ' selected' : '';
                    opts2.push(`<option value="${v.voice_id}"${sel_attr}>${name}</option>`);
                });
                cloneSel.innerHTML = opts2.join('');
            }
        }
    } catch (e) {
        console.warn('loadMyElevenWebVoices failed:', e);
    }
}

async function playElevenWebPreview(selectId) {
    const sel = document.getElementById(selectId || 'settElevenWebVoice');
    const voiceId = sel ? sel.value : '';
    if (!voiceId) { showToast('Сначала выберите голос', 'warning'); return; }
    const statusEl = document.getElementById('elevenWebVoiceStatus');
    if (statusEl) { statusEl.style.color = 'var(--text-tertiary)'; statusEl.textContent = '⏳ Генерируем сэмпл... (3-10 сек)'; }
    try {
        const raw = await pyApi('elevenlabs_web_generate_preview', voiceId);
        const r = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (r && r.ok) {
            // Поддержка двух форматов ответа: preview_url (от ElevenLabs) или path (локальный кеш)
            const url = r.preview_url || (r.path ? 'file://' + r.path : '');
            if (!url) {
                if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ Превью недоступно'; }
                return;
            }
            if (statusEl) { statusEl.style.color = '#10B981'; statusEl.textContent = r.cached ? '🔊 Воспроизведение (из кэша)' : '🔊 Воспроизведение...'; }
            previewElevenWebSample(url);
        } else {
            if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ ' + (r && r.error ? r.error : 'Превью недоступно'); }
        }
    } catch (e) {
        if (statusEl) { statusEl.style.color = '#EF4444'; statusEl.textContent = '❌ Ошибка: ' + (e && e.message ? e.message : e); }
    }
}

// Initial load on page ready (если пользователь уже залогинен)
(function _elevenWebInit() {
    function _doInit() {
        if (!GW || !GW.config) return;
        if ((GW.config.elevenlabs_web_refresh_token || '').trim()) {
            try { elevenWebRefreshStatus(); } catch (e) {}
            try { loadMyElevenWebVoices('settElevenWebVoice'); } catch (e) {}
        }
    }
    // Wait until GW.config loaded — defer to next tick
    if (typeof window !== 'undefined') {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', () => setTimeout(_doInit, 800));
        } else {
            setTimeout(_doInit, 800);
        }
    }
})();

async function loginService(service) {
    logToConsole(`🔑 Вход в ${service}...`);
    showToast(`Открываю ${service}...`, 'info');
    await pyApi('login_service', service);
}

async function openCookieDialog(service) {
    showModal(`🍪 Cookies ${service}`, `
        <div style="margin-bottom:12px;">
            <label class="form-label">Вставьте cookies в формате Netscape</label>
            <textarea class="form-textarea" id="cookieText" rows="10" placeholder="Вставьте cookies сюда..."></textarea>
        </div>
    `, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Сохранить', class: 'btn btn-gold', action: `saveCookies('${service}')` }
    ]);
}

async function saveCookies(service) {
    const text = document.getElementById('cookieText')?.value;
    if (!text) { showToast('Поле пустое!', 'warning'); return; }
    await pyApi('save_cookies', service, text);
    closeModal();
    showToast(`Cookies ${service} сохранены!`, 'success');
}

async function clearBrowserCache() {
    showModal('Очистить кэш?', 'Кэш браузеров будет очищен. Куки и логин сохранятся.', [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Очистить', class: 'btn btn-danger', action: 'confirmClearCache()' }
    ]);
}

async function confirmClearCache() {
    closeModal();
    await pyApi('clear_cache');
    showToast('Кэш очищен!', 'success');
}

// ========== CONSOLE ==========
function toggleConsole() {
    const panel = document.getElementById('consolePanel');
    if (panel.classList.contains('expanded')) return;  // fullscreen игнорирует collapse
    GW.consoleCollapsed = !GW.consoleCollapsed;
    panel.style.height = GW.consoleCollapsed ? '36px' : '180px';
    panel.classList.toggle('collapsed', GW.consoleCollapsed);
}

function _autoFilterLine(line) {
    // Apply current search filter to a freshly added line, если поиск активен
    const inp = document.getElementById('consoleSearchInput');
    const bar = document.getElementById('consoleSearchBar');
    if (!inp || !bar || bar.style.display === 'none') return;
    const q = (inp.value || '').toLowerCase();
    if (q && !line.textContent.toLowerCase().includes(q)) {
        line.classList.add('filtered-out');
    }
}

function _updateConsoleCounter() {
    const body = document.getElementById('consoleBody');
    const counter = document.getElementById('consoleCounter');
    if (body && counter) counter.textContent = body.querySelectorAll('.console-line').length;
}

function logToConsole(msg, type) {
    const body = document.getElementById('consoleBody');
    if (!body) return;
    const line = document.createElement('div');
    line.className = 'console-line' + (type ? ' ' + type : '');
    line.textContent = msg;
    body.appendChild(line);
    _autoFilterLine(line);
    _updateConsoleCounter();
    body.scrollTop = body.scrollHeight;
    // Mirror to detached console window (if open) + buffer for next open.
    // Single source of truth → no duplicates regardless of whether the log
    // originated in Python (_js_log → appendLog → here) or in JS itself.
    try {
        if (window.pywebview && window.pywebview.api && window.pywebview.api.console_window_append) {
            window.pywebview.api.console_window_append(String(msg), type || "");
        }
    } catch (e) { /* best-effort mirror */ }
}

function openConsoleWindow() {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.open_console_window) {
        showToast('Pywebview API недоступен — окно не открыть', 'warning');
        return;
    }
    window.pywebview.api.open_console_window().then(res => {
        if (!res || !res.ok) {
            showToast('Не удалось открыть консоль: ' + ((res && res.error) || 'unknown'), 'error');
        }
    }, err => {
        showToast('Ошибка открытия консоли: ' + err, 'error');
    });
}

function toggleConsoleFullscreen() {
    const panel = document.getElementById('consolePanel');
    const icon = document.getElementById('consoleFullscreenIcon');
    if (!panel) return;
    panel.classList.toggle('expanded');
    const expanded = panel.classList.contains('expanded');
    if (icon) icon.textContent = expanded ? 'close_fullscreen' : 'open_in_full';
    if (expanded) {
        panel.classList.remove('collapsed');
        panel.style.height = '';
        // ensure scroll to bottom
        const body = document.getElementById('consoleBody');
        if (body) body.scrollTop = body.scrollHeight;
    } else {
        panel.style.height = GW.consoleCollapsed ? '36px' : '180px';
    }
}

function _getConsoleText() {
    const body = document.getElementById('consoleBody');
    if (!body) return '';
    return Array.from(body.querySelectorAll('.console-line'))
        .map(l => l.textContent).join('\n');
}

function copyConsoleLog() {
    const text = _getConsoleText();
    if (!text) { showToast('Консоль пуста', 'warning'); return; }
    try {
        navigator.clipboard.writeText(text).then(
            () => showToast('Лог скопирован в буфер обмена', 'success'),
            () => _fallbackCopy(text)
        );
    } catch (e) {
        _fallbackCopy(text);
    }
}

function _fallbackCopy(text) {
    try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
        showToast('Лог скопирован', 'success');
    } catch (e) {
        showToast('Не удалось скопировать: ' + e.message, 'error');
    }
}

function saveConsoleLog() {
    const text = _getConsoleText();
    if (!text) { showToast('Консоль пуста', 'warning'); return; }
    const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    const filename = `goldwork-console-${ts}.txt`;
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast(`Сохранено: ${filename}`, 'success');
}

function clearConsoleLog() {
    const body = document.getElementById('consoleBody');
    if (!body) return;
    body.innerHTML = '';
    _updateConsoleCounter();
    logToConsole('🗑 Консоль очищена');
}

function toggleConsoleSearch() {
    const bar = document.getElementById('consoleSearchBar');
    const inp = document.getElementById('consoleSearchInput');
    if (!bar) return;
    const visible = bar.style.display !== 'none';
    bar.style.display = visible ? 'none' : 'block';
    if (!visible) {
        if (inp) { inp.focus(); inp.select(); }
    } else {
        if (inp) inp.value = '';
        filterConsoleLog('');
    }
}

function filterConsoleLog(query) {
    const q = (query || '').toLowerCase();
    const body = document.getElementById('consoleBody');
    if (!body) return;
    body.querySelectorAll('.console-line').forEach(l => {
        const match = !q || l.textContent.toLowerCase().includes(q);
        l.classList.toggle('filtered-out', !match);
    });
}

// Esc — выход из fullscreen консоли
document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    const panel = document.getElementById('consolePanel');
    if (panel && panel.classList.contains('expanded')) {
        // Не закрываем если в поиске — пусть он сам Esc обработает
        if (document.activeElement && document.activeElement.id === 'consoleSearchInput') return;
        toggleConsoleFullscreen();
    }
});

// Called from Python via evaluate_js
function appendLog(msg, type) {
    logToConsole(msg, type);
    if (type === 'error') {
        showErrorBanner(msg);
        showErrorNotification(msg);
    }
}

// ========== ERROR SOLUTIONS MAP ==========
const _ERROR_SOLUTIONS = [
    {
        patterns: ['connection aborted', 'connectionreseterror', '10054', 'удаленный хост принудительно разорвал', 'удалённый хост принудительно разорвал'],
        title: 'Ошибка соединения',
        solution: 'YouTube блокирует запрос с вашего IP. Смените VPN/прокси на другой сервер и попробуйте снова.'
    },
    {
        patterns: ['заблокировал запрос с вашего ip'],
        title: 'IP заблокирован',
        solution: 'Смените VPN или прокси на другой сервер/страну и попробуйте снова.'
    },
    {
        patterns: ['сессия устарела', 'auth_expired', 'токен устарел', 'cookie', 'аккаунт протух'],
        title: 'Сессия аккаунта устарела',
        solution: 'Обновите cookies аккаунта: Настройки → Аккаунты → обновить сессию.'
    },
    {
        patterns: ['401', 'unauthorized'],
        title: 'Ошибка авторизации',
        solution: 'Сессия аккаунта истекла. Обновите cookies в Настройках → Аккаунты.'
    },
    {
        patterns: ['сервис недоступен', 'service unavailable', '503', 'не удалось подключиться к сервису генерации'],
        title: 'Сервис генерации недоступен',
        solution: 'Google Labs недоступен из вашего региона. Смените VPN (рекомендуется US/EU).'
    },
    {
        patterns: ['слишком много запросов', '429', 'rate limit', 'too many requests', 'resource_exhausted'],
        title: 'Слишком много запросов',
        solution: 'Подождите 30-60 секунд и попробуйте снова. Программа сделает это автоматически.'
    },
    {
        patterns: ['лимит аккаунта', 'quota', 'daily limit'],
        title: 'Лимит аккаунта исчерпан',
        solution: 'Дневной лимит на этом аккаунте исчерпан. Переключитесь на другой аккаунт или подождите до завтра.'
    },
    {
        patterns: ['контент заблокирован', 'unsafe', 'safety', 'blocked', 'content_policy'],
        title: 'Контент заблокирован',
        solution: 'Google заблокировал контент как небезопасный. Измените промпт или описание сцены.'
    },
    {
        patterns: ['капча', 'recaptcha', 'captcha'],
        title: 'Ошибка капчи',
        solution: 'Капча не решена. Программа попробует снова автоматически.'
    },
    {
        patterns: ['timeout', 'timed out', 'превышено время'],
        title: 'Превышено время ожидания',
        solution: 'Сервер не ответил вовремя. Проверьте интернет-соединение и VPN.'
    },
    {
        patterns: ['ошибка сети', 'network', 'connection refused', 'connection error', 'нет подключения'],
        title: 'Ошибка сети',
        solution: 'Проверьте подключение к интернету и работу VPN.'
    },
    {
        patterns: ['не удалось получить транскрипт', 'все методы не сработали'],
        title: 'Не удалось получить транскрипт',
        solution: 'Проверьте доступность YouTube. Если доступен — смените VPN/прокси, ваш IP может быть заблокирован.'
    },
];

function _findErrorSolution(errorMsg) {
    const lower = errorMsg.toLowerCase();
    for (const entry of _ERROR_SOLUTIONS) {
        if (entry.patterns.some(p => lower.includes(p))) {
            return entry;
        }
    }
    return null;
}

// ========== PERSISTENT ERROR NOTIFICATION ==========
// _errorNotificationCount, _lastErrorMsg — moved to GW

function showErrorNotification(errorMsg) {
    const container = document.getElementById('toastContainer');
    if (!container) return;

    const existing = container.querySelector('.error-notification');
    if (existing) {
        // Same error — just increment counter, don't update text
        if (errorMsg === GW._lastErrorMsg) {
            GW._errorNotificationCount++;
            const counter = existing.querySelector('.en-count');
            if (counter) counter.textContent = `×${GW._errorNotificationCount}`;
            return;
        }
        // Different error — replace
        existing.remove();
    }

    GW._lastErrorMsg = errorMsg;
    GW._errorNotificationCount = 1;

    const solution = _findErrorSolution(errorMsg);

    const notif = document.createElement('div');
    notif.className = 'error-notification';

    let solutionHtml = '';
    if (solution) {
        solutionHtml = `<div class="en-solution"><b>Решение</b>${escHtml(solution.solution)}</div>`;
    }

    const title = solution ? solution.title : 'Ошибка';

    notif.innerHTML = `
        <div class="en-header">
            <span class="material-icons-round" style="font-size:18px; color:var(--danger);">error</span>
            <span class="en-title">${escHtml(title)} <span class="en-count"></span></span>
            <button class="en-close" onclick="this.closest('.error-notification').remove(); GW._errorNotificationCount = 0; GW._lastErrorMsg = '';">✓</button>
        </div>
        <div class="en-msg">${escHtml(errorMsg)}</div>
        ${solutionHtml}
        <button class="btn btn-sm btn-gold en-report-btn" onclick="openErrorReportFromBanner(this)">
            Отправить отчёт
        </button>
    `;
    container.appendChild(notif);
}

// ========== TOAST NOTIFICATIONS ==========
function showToast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    const icons = { success: 'check_circle', error: 'error', warning: 'warning', info: 'info' };

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const iconEl = document.createElement('span');
    iconEl.className = 'material-icons-round';
    iconEl.textContent = icons[type] || 'info';
    const msgEl = document.createElement('span');
    msgEl.textContent = message;
    toast.appendChild(iconEl);
    toast.appendChild(msgEl);
    container.appendChild(toast);

    setTimeout(() => {
        toast.classList.add('removing');
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

// ========== MODAL ==========
function showModal(title, content, actions) {
    closeModal(); // Prevent stacking multiple modals
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.id = 'modalOverlay';
    overlay.onclick = (e) => { if (e.target === overlay) closeModal(); };

    const actionsHtml = actions ? actions.map(a =>
        `<button class="${a.class}" onclick="${a.action}">${a.text}</button>`
    ).join('') : '';

    overlay.innerHTML = `
        <div class="modal">
            <div class="modal-title">${title}</div>
            <div class="modal-text">${content}</div>
            <div class="modal-actions">${actionsHtml}</div>
        </div>
    `;

    document.body.appendChild(overlay);
}

function closeModal() {
    const overlay = document.getElementById('modalOverlay');
    if (overlay) overlay.remove();
}

// Подтверждение включения Dual Audio — профессиональная функция для монтажа
function confirmDualAudio(toggleEl, key, isCheckbox) {
    const isEnabling = isCheckbox ? toggleEl.checked : !toggleEl.classList.contains('active');
    if (!isEnabling) {
        // Выключение — без подтверждения
        if (isCheckbox) {
            toggleEl.checked = false;
        } else {
            toggleSetting(toggleEl, key);
        }
        return;
    }
    showModal('🔊 Dual Audio — профессиональная функция',
        `<div style="text-align:left; font-size:13px; line-height:1.6;">
            <p>Эта функция разделяет аудио на <b>2 отдельные дорожки</b>:</p>
            <ul style="margin:8px 0; padding-left:20px;">
                <li><b>Дорожка 1</b> — звук видео (Veo)</li>
                <li><b>Дорожка 2</b> — озвучка (TTS)</li>
            </ul>
            <p style="color:var(--gold); font-weight:600;">⚠️ Важно:</p>
            <ul style="margin:8px 0; padding-left:20px;">
                <li>Озвучка <b>НЕ будет слышна</b> при обычном воспроизведении видео</li>
                <li>Две дорожки видны только в <b>профессиональных монтажных программах</b> (DaVinci Resolve, Premiere Pro, Final Cut и др.)</li>
                <li>CapCut и подобные <b>НЕ поддерживают</b> 2 аудиодорожки</li>
            </ul>
            <p style="margin-top:10px;">Включайте только если планируете монтировать видео в профессиональном редакторе.</p>
        </div>`,
        [
            { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
            { text: 'Понятно, включить', class: 'btn btn-gold', action: `closeModal(); _applyDualAudio('${toggleEl.id}', '${key}', ${isCheckbox})` }
        ]
    );
    // Вернуть checkbox в исходное состояние до подтверждения
    if (isCheckbox) toggleEl.checked = false;
}

function _applyDualAudio(elId, key, isCheckbox) {
    const el = document.getElementById(elId);
    if (!el) return;
    if (isCheckbox) {
        el.checked = true;
        // Обновить данные проекта
        if (GW.projects[GW.activeProjectIndex]) {
            GW.projects[GW.activeProjectIndex][key] = true;
        }
    } else {
        toggleSetting(el, key);
    }
}

// Подтверждение Dual Audio для Clone Wizard
function confirmDualAudioClone(toggleEl) {
    const isEnabling = !toggleEl.classList.contains('active');
    if (!isEnabling) {
        // Выключение — без подтверждения
        CloneWizard.toggleSetting('cloneDualAudio', 'dualAudio');
        return;
    }
    showModal('🔊 Dual Audio — профессиональная функция',
        `<div style="text-align:left; font-size:13px; line-height:1.6;">
            <p>Эта функция разделяет аудио на <b>2 отдельные дорожки</b>:</p>
            <ul style="margin:8px 0; padding-left:20px;">
                <li><b>Дорожка 1</b> — звук видео (Veo)</li>
                <li><b>Дорожка 2</b> — озвучка (TTS)</li>
            </ul>
            <p style="color:var(--gold); font-weight:600;">⚠️ Важно:</p>
            <ul style="margin:8px 0; padding-left:20px;">
                <li>Озвучка <b>НЕ будет слышна</b> при обычном воспроизведении видео</li>
                <li>Две дорожки видны только в <b>профессиональных монтажных программах</b> (DaVinci Resolve, Premiere Pro, Final Cut и др.)</li>
                <li>CapCut и подобные <b>НЕ поддерживают</b> 2 аудиодорожки</li>
            </ul>
            <p style="margin-top:10px;">Включайте только если планируете монтировать видео в профессиональном редакторе.</p>
        </div>`,
        [
            { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
            { text: 'Понятно, включить', class: 'btn btn-gold', action: `closeModal(); CloneWizard.toggleSetting('cloneDualAudio', 'dualAudio')` }
        ]
    );
}

// ========== HELPERS ==========
function escHtml(s) {
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
window.escHtml = escHtml; // expose globally for clone_window.js

function getLanguageOptions(selected) {
    const langs = [
        'Русский', 'English', 'Español', 'Français', 'Deutsch', 'Italiano', 'Português',
        'Nederlands', 'Polski', 'Čeština', 'Українська', 'Türkçe', 'العربية', 'हिंदी',
        '中文', '日本語', '한국어', 'Tiếng Việt', 'ไทย', 'Bahasa Indonesia', 'Filipino',
        'Svenska', 'Norsk', 'Dansk', 'Suomi', 'Română', 'Magyar', 'Български', 'Ελληνικά'
    ];
    return langs.map(l => `<option value="${l}" ${l === selected ? 'selected' : ''}>${l}</option>`).join('');
}

// ─── Help Icon Helper ─────────────────────────────────
function helpIcon(tip) {
    return `<span class="help-tip" data-tip="${tip.replace(/"/g, '&quot;')}">?</span>`;
}

// ─── Veo Model Tier Select (shared between project and clone) ─────
// Единый рендер блока выбора Lite/Fast. Используется и на вкладке Проект,
// и в визарде клона YouTube — НЕ дублировать разметку.
function renderVeoModelTierSelect(opts) {
    const { groupId, selectId, currentValue, onchange, visible } = opts;
    const cur = currentValue || 'lite';
    return `<div class="form-group" id="${groupId}" style="margin-left:20px;display:${visible ? '' : 'none'};">
        <label class="form-label" style="font-size:11px;">Модель Veo ${helpIcon('Lite — бесплатно, без лимита, медленнее. Fast — 10 кредитов за клип, быстрее.')}</label>
        <select class="form-select" id="${selectId}" onchange="${onchange}" style="width:240px;padding:4px 8px;font-size:13px;">
            <option value="lite" ${cur === 'lite' ? 'selected' : ''}>Lite</option>
            <option value="fast" ${cur === 'fast' ? 'selected' : ''}>Fast</option>
        </select>
    </div>`;
}
window.renderVeoModelTierSelect = renderVeoModelTierSelect;

// ─── Tooltip System (position:fixed, не обрезается overflow) ─────
// _tooltipEl — moved to GW

function _initTooltips() {
    document.addEventListener('mouseenter', (e) => {
        if (!e.target || !e.target.closest) return;
        const icon = e.target.closest('.help-tip');
        if (!icon) return;
        const tip = icon.getAttribute('data-tip');
        if (!tip) return;

        if (!GW._tooltipEl) {
            GW._tooltipEl = document.createElement('div');
            GW._tooltipEl.className = 'help-tip-popup';
            document.body.appendChild(GW._tooltipEl);
        }
        GW._tooltipEl.textContent = tip;
        GW._tooltipEl.classList.add('visible');

        // Позиция над иконкой
        const rect = icon.getBoundingClientRect();
        GW._tooltipEl.style.left = '0'; GW._tooltipEl.style.top = '0';
        GW._tooltipEl.style.display = 'block';
        const tw = GW._tooltipEl.offsetWidth;
        const th = GW._tooltipEl.offsetHeight;

        let left = rect.left + rect.width / 2 - tw / 2;
        let top = rect.top - th - 8;

        // Если не влезает сверху — показать снизу
        if (top < 4) top = rect.bottom + 8;
        // Не вылезать за края экрана
        if (left < 4) left = 4;
        if (left + tw > window.innerWidth - 4) left = window.innerWidth - tw - 4;

        GW._tooltipEl.style.left = left + 'px';
        GW._tooltipEl.style.top = top + 'px';
    }, true);

    document.addEventListener('mouseleave', (e) => {
        if (!e.target || !e.target.closest) return;
        const icon = e.target.closest('.help-tip');
        if (!icon || !GW._tooltipEl) return;
        GW._tooltipEl.classList.remove('visible');
    }, true);
}
document.addEventListener('DOMContentLoaded', _initTooltips);

// ===================== GUIDED TOUR ENGINE =====================

const TOUR_STEPS = [
    {
        type: 'welcome',
        title: 'Добро пожаловать в GoldWork Studio!',
        text: 'AI-фабрика для создания видео.<br>Тема → Сценарий → Изображения → Озвучка → Видео — всё автоматически.',
    },
    {
        type: 'spotlight', page: 'dashboard',
        selector: '.tools-grid',
        title: 'Быстрые инструменты',
        text: 'Превью, аватарки, SEO-оптимизация, субтитры, сценарий — дополнительные инструменты для улучшения видео.',
        position: 'bottom',
    },
    {
        type: 'spotlight', page: 'dashboard',
        selector: '[onclick*="addProject"]',
        title: 'Создание проекта',
        text: 'Нажмите "Добавить", чтобы создать новый проект. Заполните тему, язык, длительность и формат.',
        position: 'bottom',
    },
    {
        type: 'spotlight', page: 'project',
        selector: '[onclick*="startGeneration"]',
        title: 'Автоматический режим',
        text: 'Нажмите "Генерировать видео" — программа сделает всё сама: сценарий, изображения, озвучку и финальную сборку.',
        position: 'top',
    },
    {
        type: 'spotlight', page: 'project',
        selector: '[onclick*="navigateTo(\'script\')"]',
        title: 'Ручной режим (Сценарий)',
        text: 'Для тонкой настройки используйте режим сценария — контролируйте текст, промпты для изображений и видео.',
        position: 'bottom',
    },
    {
        type: 'spotlight', page: 'dashboard',
        selector: '.nav-item[data-page="clone"]',
        title: 'Клонирование',
        text: 'Функция клонирования YouTube-видео. Важно: формат Shorts в клонировании не поддерживается.',
        position: 'right',
    },
    // Part 2: Settings — Accounts
    {
        type: 'spotlight', page: 'settings',
        selector: '#settGoogleAccountSection',
        title: 'Google аккаунты',
        text: 'Программа использует <b>серверные аккаунты</b> (включены по умолчанию, количество ограничено) и <b>свои личные</b>.<br><br>' +
              'Для своих нужен <b>Google One AI Ultra</b> (~$20/мес). Обычные аккаунты могут давать ошибки.<br>' +
              'Не знаете где купить — обратитесь к админу.<br><br>' +
              'Чем больше аккаунтов — тем быстрее генерация: программа <b>автоматически ротирует</b> между ними по кругу.',
        position: 'bottom',
    },
    {
        type: 'spotlight', page: 'settings',
        selector: '[onclick*="import_chrome_cookies"]',
        title: 'Импорт из Chrome',
        text: 'Нажмите, чтобы импортировать аккаунты из Chrome. Программа найдёт все профили и покажет список с галочками для выбора.',
        position: 'bottom',
    },
    {
        type: 'spotlight', page: 'settings',
        selector: '#settVoicerTemplate',
        title: 'Шаблон голоса',
        text: 'Выберите голос для озвучки. Нажмите "Загрузить" чтобы получить список шаблонов из ElevenLabs.',
        position: 'bottom',
    },
    // Part 3: Support
    {
        type: 'spotlight', page: 'settings',
        selector: '[onclick*="sendErrorReportFromSettings"]',
        title: 'При ошибках',
        text: 'Если что-то не работает — нажмите "Отправить отчёт". Логи прикладываются автоматически. Опишите проблему — администратор поможет.',
        position: 'top',
    },
    {
        type: 'welcome',
        title: 'Готово!',
        text: 'Вы знаете всё необходимое.<br>Начните с создания первого проекта — нажмите "Добавить" на главной.<br><br>' +
              '<span style="color:var(--text-tertiary); font-size:13px;">' +
              'Совет: для максимальной скорости добавьте несколько аккаунтов — программа ротирует их автоматически.</span>',
    },
];

// _tourStep, _tourActive, _tourResizeHandler, _tourScrollContainer — moved to GW

function startTour() {
    GW._tourStep = 0;
    GW._tourActive = true;
    _renderTourStep();
}

function _cleanupTourListeners() {
    if (GW._tourResizeHandler) {
        window.removeEventListener('resize', GW._tourResizeHandler);
        if (GW._tourScrollContainer) {
            GW._tourScrollContainer.removeEventListener('scroll', GW._tourResizeHandler);
            GW._tourScrollContainer = null;
        }
        GW._tourResizeHandler = null;
    }
}

function _renderTourStep() {
    // Cleanup previous listeners and elements
    _cleanupTourListeners();
    document.querySelectorAll('.tour-overlay, .tour-spotlight, .tour-tooltip, .tour-welcome')
        .forEach(el => el.remove());

    if (GW._tourStep >= TOUR_STEPS.length) {
        _finishTour();
        return;
    }

    const step = TOUR_STEPS[GW._tourStep];
    if (step.type === 'welcome') {
        _renderWelcomeStep(step);
    } else {
        _renderSpotlightStep(step);
    }
}

function _renderWelcomeStep(step) {
    const div = document.createElement('div');
    div.className = 'tour-welcome';
    div.innerHTML = `
        <div class="tour-welcome-card">
            <h1>${step.title}</h1>
            <p style="color:var(--text-secondary); font-size:15px; margin:12px 0 28px;">${step.text}</p>
            ${_tourDotsHTML()}
            <div style="display:flex; gap:10px; justify-content:center; margin-top:16px;">
                <button class="tour-btn-skip" onclick="_skipTour()">Пропустить</button>
                <button class="tour-btn-next" onclick="_nextTourStep()">
                    ${GW._tourStep === TOUR_STEPS.length - 1 ? 'Начать работу' : 'Далее'}
                </button>
            </div>
        </div>
    `;
    document.body.appendChild(div);
}

function _renderSpotlightStep(step) {
    if (step.page) {
        navigateTo(step.page);
    }

    setTimeout(() => {
        // Try multiple selectors separated by comma
        const selectors = step.selector.split(',').map(s => s.trim());
        let target = null;
        for (const sel of selectors) {
            try {
                target = document.querySelector(sel);
                if (target) break;
            } catch(e) { /* invalid selector, skip */ }
        }

        if (!target) {
            console.warn('[Tour] Element not found for step:', step.title, step.selector);
            _nextTourStep();
            return;
        }

        // Scroll to target element first
        target.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });

        // Wait for scroll to finish, then position elements
        setTimeout(() => {
            _buildSpotlightUI(target, step);
        }, 350);

    }, 400);
}

function _buildSpotlightUI(target, step) {
    // Remove any stale elements from previous positioning
    document.querySelectorAll('.tour-spotlight, .tour-tooltip, .tour-overlay')
        .forEach(el => el.remove());

    const rect = target.getBoundingClientRect();
    const pad = 8;

    // Spotlight
    const spotlight = document.createElement('div');
    spotlight.className = 'tour-spotlight';
    spotlight.style.left = (rect.left - pad) + 'px';
    spotlight.style.top = (rect.top - pad) + 'px';
    spotlight.style.width = (rect.width + pad * 2) + 'px';
    spotlight.style.height = (rect.height + pad * 2) + 'px';
    document.body.appendChild(spotlight);

    // Tooltip
    const tooltip = document.createElement('div');
    tooltip.className = 'tour-tooltip';
    tooltip.innerHTML = `
        <h3>${step.title}</h3>
        <p>${step.text}</p>
        ${_tourDotsHTML()}
        <div class="tour-nav">
            <button class="tour-btn-skip" onclick="_skipTour()">Пропустить</button>
            <button class="tour-btn-next" onclick="_nextTourStep()">
                ${GW._tourStep === TOUR_STEPS.length - 1 ? 'Готово' : 'Далее'}
            </button>
        </div>
    `;
    document.body.appendChild(tooltip);
    _positionTooltip(tooltip, rect, step.position || 'bottom');

    // Overlay for clicking outside
    const overlay = document.createElement('div');
    overlay.className = 'tour-overlay active';
    overlay.onclick = (e) => { if (e.target === overlay) _nextTourStep(); };
    document.body.appendChild(overlay);

    // Reposition on resize/scroll
    GW._tourResizeHandler = () => {
        if (!GW._tourActive) return;
        const newRect = target.getBoundingClientRect();
        spotlight.style.left = (newRect.left - pad) + 'px';
        spotlight.style.top = (newRect.top - pad) + 'px';
        spotlight.style.width = (newRect.width + pad * 2) + 'px';
        spotlight.style.height = (newRect.height + pad * 2) + 'px';
        _positionTooltip(tooltip, newRect, step.position || 'bottom');
    };
    window.addEventListener('resize', GW._tourResizeHandler);
    // Also handle scroll on the main content area
    const scrollContainer = document.querySelector('.main-content') || document.querySelector('.content');
    if (scrollContainer) {
        scrollContainer.addEventListener('scroll', GW._tourResizeHandler);
        GW._tourScrollContainer = scrollContainer;
    }
}

function _positionTooltip(tooltip, targetRect, position) {
    const gap = 16;
    // Force layout to get actual dimensions
    tooltip.style.visibility = 'hidden';
    tooltip.style.display = 'block';
    const tw = tooltip.offsetWidth;
    const th = tooltip.offsetHeight;
    tooltip.style.visibility = '';

    let top, left;
    switch (position) {
        case 'bottom':
            top = targetRect.bottom + gap;
            left = targetRect.left + targetRect.width / 2 - tw / 2;
            break;
        case 'top':
            top = targetRect.top - th - gap;
            left = targetRect.left + targetRect.width / 2 - tw / 2;
            break;
        case 'right':
            top = targetRect.top + targetRect.height / 2 - th / 2;
            left = targetRect.right + gap;
            break;
        case 'left':
            top = targetRect.top + targetRect.height / 2 - th / 2;
            left = targetRect.left - tw - gap;
            break;
    }

    // Keep on screen
    left = Math.max(8, Math.min(left, window.innerWidth - tw - 8));
    top = Math.max(8, Math.min(top, window.innerHeight - th - 8));

    tooltip.style.top = top + 'px';
    tooltip.style.left = left + 'px';
}

function _tourDotsHTML() {
    return `<div class="tour-dots">
        ${TOUR_STEPS.map((_, i) => `<div class="dot ${i === GW._tourStep ? 'active' : ''}"></div>`).join('')}
    </div>`;
}

function _nextTourStep() {
    GW._tourStep++;
    _renderTourStep();
}

function _skipTour() {
    _finishTour();
}

function _finishTour() {
    GW._tourActive = false;
    _cleanupTourListeners();
    document.querySelectorAll('.tour-overlay, .tour-spotlight, .tour-tooltip, .tour-welcome')
        .forEach(el => el.remove());
    localStorage.setItem('goldwork_tour_completed', 'true');
    pyApi('set_onboarded');
    navigateTo('dashboard');
}

// showOnboarding() is called from the "Пройти обучение заново" button
function showOnboarding() {
    localStorage.removeItem('goldwork_tour_completed');
    startTour();
}

// ========== INIT ==========
document.addEventListener('DOMContentLoaded', async () => {
    // Load GW.config from Python
    const cfgStr = await pyApi('get_config');
    if (cfgStr) {
        try { GW.config = JSON.parse(cfgStr); } catch (e) { if (DEBUG) console.warn('Suppressed:', e); }
    }

    // Load saved GW.projects from disk
    const projStr = await pyApi('load_projects');
    if (projStr) {
        try {
            const saved = JSON.parse(projStr);
            if (Array.isArray(saved) && saved.length > 0) {
                // Merge with defaults to add any new fields
                GW.projects = saved.map(p => {
                    const proj = { ...getDefaultProject(), ...p };
                    delete proj.clonedScenes;  // legacy cleanup
                    return proj;
                });
                // Migrate characterImage → referenceImages
                GW.projects.forEach(function(p) {
                    if (p.characterImage && (!p.referenceImages || p.referenceImages.length === 0)) {
                        p.referenceImages = [p.characterImage];
                    }
                    if (!p.referenceImages) p.referenceImages = [];
                    delete p.characterImage;
                    // Migrate flat referenceImages → whiskReferences (subject) for whisk
                    if (p.imageGen === 'whisk' && p.referenceImages && p.referenceImages.length > 0
                        && (!p.whiskReferences || (!p.whiskReferences.subject.length && !p.whiskReferences.scene.length && !p.whiskReferences.style.length))) {
                        p.whiskReferences = {
                            subject: p.referenceImages.slice(0, 3).map(function(path) { return {path: path, mediaId: null, caption: ''}; }),
                            scene: [],
                            style: []
                        };
                    }
                    if (!p.whiskReferences) p.whiskReferences = { subject: [], scene: [], style: [] };
                });
                if (DEBUG) console.log(`[init] Loaded ${GW.projects.length} GW.projects from disk`);
            }
        } catch (e) { DEBUG && console.error('[init] Failed to parse saved GW.projects:', e); }
    }

    // If no saved GW.projects, create a new one
    if (GW.projects.length === 0) {
        addProject();
    }

    // Show guided tour for first-time users (check server-side flag, not localStorage)
    try {
        const onboarded = await pyApi('is_onboarded');
        if (!onboarded) {
            startTour();
        }
    } catch (e) {
        // Fallback to localStorage if pyApi not ready
        if (!localStorage.getItem('goldwork_tour_completed')) {
            startTour();
        }
    }

    // Render dashboard
    navigateTo('dashboard');

    // Hide loading screen — UI is now rendered
    const loadingScreen = document.getElementById('loading-screen');
    if (loadingScreen) {
        loadingScreen.style.transition = 'opacity 0.3s';
        loadingScreen.style.opacity = '0';
        setTimeout(() => loadingScreen.remove(), 300);
    }

    // Backup shutdown hook — release client cookies on window close
    window.addEventListener('beforeunload', () => {
        try {
            if (window.pywebview && window.pywebview.api &&
                typeof window.pywebview.api.release_client_resources === 'function') {
                window.pywebview.api.release_client_resources();
            }
        } catch (e) {
            console.error('[Client] Release error:', e);
        }
    });

    // Card hover glow effect (throttled via rAF)
    let _mouseRafPending = false;
    document.addEventListener('mousemove', (e) => {
        if (_mouseRafPending) return;
        _mouseRafPending = true;
        requestAnimationFrame(() => {
            document.querySelectorAll('.card, .project-card, .tool-card').forEach(card => {
                const rect = card.getBoundingClientRect();
                card.style.setProperty('--mouse-x', (e.clientX - rect.left) + 'px');
                card.style.setProperty('--mouse-y', (e.clientY - rect.top) + 'px');
            });
            _mouseRafPending = false;
        });
    });

    // Подключить секцию «Анимация» для проекта и клона
    wireAnimationSection('proj');
    wireAnimationSection('clone');
});

// ========== AI AUTOFILL / IMPROVE / CLONE ==========

function applyAIAutofill(data, projectIndex) {
    if (!GW.projects[projectIndex]) return;
    const p = GW.projects[projectIndex];
    if (data.topic) p.topic = data.topic;
    if (data.language) p.language = data.language;
    if (data.style) p.style = data.style;
    if (data.duration) p.duration = data.duration;
    if (data.img_style) p.imageStyle = data.img_style;
    if (data.structure) p.structure = data.structure;
    if (data.rules) p.rules = data.rules;
    if (data.aspect_ratio) p.aspectRatio = data.aspect_ratio;
    if (data.scriptData) p.scriptData = data.scriptData;
    persistProjects();
    logToConsole('✅ AI заполнил настройки проекта #' + (projectIndex + 1));
    // Re-render current page to show updated values
    if (GW.currentPage === 'project') {
        const container = document.getElementById('contentArea');
        if (container) renderProjectEditor(container, {});
    } else if (GW.currentPage === 'script') {
        const container = document.getElementById('contentArea');
        if (container) renderScriptMode(container);
    }
}

async function aiAutofill() {
    saveProject();
    const p = GW.projects[GW.activeProjectIndex];
    if (!p || !p.topic || !p.topic.trim()) {
        showToast('Сначала укажите тему видео!', 'warning');
        return;
    }
    // Подтверждение перед перезаписью данных
    showModal('Подтвердите действие',
        'AI заменит текущие настройки и сценарий проекта. Продолжить?',
        [
            { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
            { text: 'Продолжить', class: 'btn btn-gold', action: `closeModal(); _doAiAutofill()` }
        ]
    );
}

async function _doAiAutofill() {
    const p = GW.projects[GW.activeProjectIndex];
    if (!p) return;
    logToConsole('🧠 AI анализирует тему: "' + p.topic.substring(0, 40) + '..."');
    showToast('AI генерирует контент...', 'info');
    await pyApi('ai_autofill', p.topic, GW.activeProjectIndex);
}

async function aiImprove() {
    saveProject();
    const p = GW.projects[GW.activeProjectIndex];
    if (!p || !p.topic || !p.topic.trim()) {
        showToast('Сначала укажите тему видео!', 'warning');
        return;
    }
    logToConsole('🔧 AI оптимизирует настройки...');
    showToast('AI анализирует настройки...', 'info');
    const currentData = JSON.stringify({
        topic: p.topic,
        style: p.style || '',
        duration: p.duration || '1',
        img_style: p.imageStyle || '',
        structure: p.structure || '',
        rules: p.rules || ''
    });
    await pyApi('ai_improve', currentData, GW.activeProjectIndex);
}

// ========== YOUTUBE CLONE WIZARD (embedded) ==========
function renderCloneWizard(container) {
    container.dataset.page = 'clone';
    container.innerHTML = `
<div id="cloneWizardContainer">
    <!-- Wizard Stepper (8 phases) -->
    <nav class="wizard-stepper" aria-label="Прогресс wizard">
        <ol class="stepper-list" role="list">
            <li class="stepper-item active" data-step="1" role="listitem">
                <button class="stepper-circle" aria-current="step" aria-label="Фаза 1: Ввод URL">
                    <span class="stepper-number">1</span>
                    <span class="stepper-check material-icons-round">check</span>
                </button>
                <span class="stepper-label">URL</span>
            </li>
            <li class="stepper-connector" role="presentation"><div class="connector-line"></div></li>
            <li class="stepper-item" data-step="2" role="listitem">
                <button class="stepper-circle" aria-label="Фаза 2: Референсы">
                    <span class="stepper-number">2</span>
                    <span class="stepper-check material-icons-round">check</span>
                </button>
                <span class="stepper-label">Референсы</span>
            </li>
            <li class="stepper-connector" role="presentation"><div class="connector-line"></div></li>
            <li class="stepper-item" data-step="3" role="listitem">
                <button class="stepper-circle" aria-label="Фаза 3: Настройки">
                    <span class="stepper-number">3</span>
                    <span class="stepper-check material-icons-round">check</span>
                </button>
                <span class="stepper-label">Настройки</span>
            </li>
            <li class="stepper-connector" role="presentation"><div class="connector-line"></div></li>
            <li class="stepper-item" data-step="4" role="listitem">
                <button class="stepper-circle" aria-label="Фаза 4: Стиль">
                    <span class="stepper-number">4</span>
                    <span class="stepper-check material-icons-round">check</span>
                </button>
                <span class="stepper-label">Стиль</span>
            </li>
            <li class="stepper-connector" role="presentation"><div class="connector-line"></div></li>
            <li class="stepper-item" data-step="5" role="listitem">
                <button class="stepper-circle" aria-label="Фаза 5: Сценарий">
                    <span class="stepper-number">5</span>
                    <span class="stepper-check material-icons-round">check</span>
                </button>
                <span class="stepper-label">Сценарий</span>
            </li>
            <li class="stepper-connector" role="presentation"><div class="connector-line"></div></li>
            <li class="stepper-item" data-step="6" role="listitem">
                <button class="stepper-circle" aria-label="Фаза 6: Генерация">
                    <span class="stepper-number">6</span>
                    <span class="stepper-check material-icons-round">check</span>
                </button>
                <span class="stepper-label">Генерация</span>
            </li>
            <li class="stepper-connector" role="presentation"><div class="connector-line"></div></li>
            <li class="stepper-item" data-step="7" role="listitem">
                <button class="stepper-circle" aria-label="Фаза 7: Сборка">
                    <span class="stepper-number">7</span>
                    <span class="stepper-check material-icons-round">check</span>
                </button>
                <span class="stepper-label">Сборка</span>
            </li>
        </ol>
    </nav>

    <!-- Main Content Area -->
    <main class="wizard-content" id="wizardContent">

        <!-- Phase 1: URL Input / File Upload -->
        <section id="phase-1" class="wizard-phase active" role="region" aria-label="Фаза 1: Источник видео">
            <div class="phase-header" tabindex="-1">
                <h2 class="phase-title">Источник видео</h2>
                <p class="phase-subtitle">Выберите способ загрузки видео для клонирования</p>
            </div>
            <div class="phase-body phase-body--centered">

                <!-- Mode switcher tabs (D-04) -->
                <div class="clone-mode-switcher" role="tablist" aria-label="Способ загрузки">
                    <button class="clone-mode-tab active" id="clone-mode-url" role="tab"
                            aria-selected="true" onclick="CloneWizard.setInputMode('url')">
                        <span class="material-icons-round">link</span>
                        По ссылке
                    </button>
                    <button class="clone-mode-tab" id="clone-mode-file" role="tab"
                            aria-selected="false" onclick="CloneWizard.setInputMode('file')">
                        <span class="material-icons-round">upload_file</span>
                        Загрузить видео
                    </button>
                </div>

                <!-- URL mode content -->
                <div class="clone-mode-content" id="clone-url-content">
                    <div class="url-input-wrapper">
                        <div class="url-input-group">
                            <span class="url-input-icon material-icons-round">link</span>
                            <input type="url" id="urlInput" class="form-input url-input"
                                placeholder="Вставьте ссылку на YouTube-видео..."
                                autocomplete="off" spellcheck="false"
                                aria-label="YouTube URL" aria-describedby="urlError shortsWarning">
                            <div class="url-input-status" id="urlStatus" aria-hidden="true">
                                <span class="url-spinner"></span>
                                <span class="url-valid-icon material-icons-round">check_circle</span>
                                <span class="url-error-icon material-icons-round">error</span>
                            </div>
                        </div>
                        <p class="url-error-message" id="urlError" role="alert" aria-live="polite"></p>
                        <div class="shorts-warning hidden" id="shortsWarning" role="alert">
                            <span class="material-icons-round">warning</span>
                            <span>YouTube Shorts не поддерживаются: отсутствуют субтитры для анализа</span>
                        </div>
                        <div class="language-badge hidden" id="languageBadge">
                            <span class="language-flag" id="langFlag"></span>
                            <span class="language-name" id="langName"></span>
                        </div>
                    </div>
                </div>

                <!-- File mode content (D-05) -->
                <div class="clone-mode-content hidden" id="clone-file-content">
                    <div class="file-upload-wrapper">
                        <button class="btn btn-outline btn-lg file-select-btn" onclick="CloneWizard.selectVideoFile()">
                            <span class="material-icons-round">folder_open</span>
                            Выбрать файл
                        </button>
                        <p class="file-hint">MP4, MOV, AVI, MKV, WebM и другие форматы</p>
                        <div class="file-selected hidden" id="fileSelectedInfo">
                            <span class="material-icons-round">movie</span>
                            <span class="file-selected-name" id="fileSelectedName"></span>
                            <span class="file-selected-check material-icons-round">check_circle</span>
                        </div>
                        <div class="file-processing hidden" id="fileProcessing">
                            <div class="download-progress-header">
                                <span class="download-spinner"></span>
                                <span class="download-text" id="fileProcessingText">Обработка видео...</span>
                            </div>
                            <div class="progress-bar progress-bar--lg">
                                <div class="progress-fill progress-fill--shimmer" style="width: 100%"></div>
                            </div>
                        </div>
                        <p class="file-error-message hidden" id="fileError" role="alert"></p>
                        <div class="language-badge hidden" id="fileLangBadge">
                            <span class="language-flag" id="fileLangFlag"></span>
                            <span class="language-name" id="fileLangName"></span>
                        </div>
                        <div class="format-badge hidden" id="fileFormatBadge">
                            <span class="material-icons-round">aspect_ratio</span>
                            <span id="fileFormatText"></span>
                        </div>
                    </div>
                </div>

                <div class="clone-GW.projects-bar" id="cloneProjectsBar" style="display:none;margin-top:12px;">
                    <button class="btn btn-ghost btn-sm" onclick="CloneWizard.showSavedProjects()" style="gap:4px;">
                        <span class="material-icons-round" style="font-size:18px;">folder_open</span>
                        Мои проекты (<span id="cloneProjectsCount">0</span>)
                    </button>
                </div>
                <div class="clone-GW.projects-list" id="cloneProjectsList" style="display:none;margin-top:8px;max-height:320px;overflow-y:auto;">
                </div>
            </div>
        </section>

        <!-- Phase 2: Auto References -->
        <section id="phase-2" class="wizard-phase" role="region" aria-label="Фаза 2: Авто-референсы">
            <div class="phase-header" tabindex="-1">
                <h2 class="phase-title">Авто-референсы</h2>
                <p class="phase-subtitle">Извлечение кадров из первой минуты видео</p>
            </div>
            <div class="phase-body">
                <div class="download-progress" id="downloadProgress">
                    <div class="download-progress-header">
                        <span class="download-spinner"></span>
                        <span class="download-text" id="downloadText">Скачиваем первую минуту...</span>
                    </div>
                    <div class="progress-bar progress-bar--lg">
                        <div class="progress-fill" id="downloadProgressFill" style="width: 0%"></div>
                    </div>
                    <span class="download-percent" id="downloadPercent">0%</span>
                </div>
                <div class="download-complete hidden" id="downloadComplete">
                    <span class="material-icons-round">check_circle</span>
                    <span>Кадры извлечены</span>
                </div>
                <div class="thumbnail-grid" id="thumbnailGrid" aria-label="Извлеченные кадры">
                    <div class="thumbnail-card skeleton" data-index="0">
                        <div class="thumbnail-image-wrapper">
                            <img class="thumbnail-image" alt="Кадр 1" aria-hidden="true">
                            <div class="thumbnail-skeleton-bg"></div>
                            <span class="thumbnail-timestamp"></span>
                        </div>
                    </div>
                    <div class="thumbnail-card skeleton" data-index="1">
                        <div class="thumbnail-image-wrapper">
                            <img class="thumbnail-image" alt="Кадр 2" aria-hidden="true">
                            <div class="thumbnail-skeleton-bg"></div>
                            <span class="thumbnail-timestamp"></span>
                        </div>
                    </div>
                    <div class="thumbnail-card skeleton" data-index="2">
                        <div class="thumbnail-image-wrapper">
                            <img class="thumbnail-image" alt="Кадр 3" aria-hidden="true">
                            <div class="thumbnail-skeleton-bg"></div>
                            <span class="thumbnail-timestamp"></span>
                        </div>
                    </div>
                </div>
                <div class="inline-error hidden" id="phase2Error" role="alert">
                    <span class="material-icons-round">error</span>
                    <span class="inline-error-message"></span>
                    <button class="btn btn-sm btn-ghost" onclick="CloneWizard.retryPhase2()">Повторить</button>
                </div>
            </div>
        </section>

        <!-- Phase 3: Settings -->
        <section id="phase-3" class="wizard-phase" role="region" aria-label="Фаза 3: Настройки">
            <div class="phase-header" tabindex="-1">
                <div class="phase-header-row">
                    <div>
                        <h2 class="phase-title">Настройки</h2>
                        <p class="phase-subtitle">Настройте параметры генерации</p>
                    </div>
                    <div class="auto-advance-toggle">
                        <div class="auto-advance-label">
                            <span>Авто-продолжение</span>
                            <span class="auto-advance-hint">Автоматически переходить к следующему этапу</span>
                        </div>
                        <div class="toggle" id="cloneAutoAdvance" role="switch" aria-checked="false"
                             onclick="CloneWizard.toggleAutoAdvance()"></div>
                    </div>
                </div>
                <div class="format-indicator" id="cloneFormatIndicator">
                    <span class="material-icons-round">aspect_ratio</span>
                    <span id="cloneFormatBadge" class="hidden">16:9</span>
                </div>
            </div>
            <div class="phase-body phase-body--scrollable">
                <div class="settings-layout">
                    <!-- GROUP 1: Основные (open by default) -->
                    <div class="clone-accordion active" id="accordionBasic">
                        <div class="clone-accordion-header" onclick="CloneWizard.toggleAccordion('accordionBasic')">
                            <span class="material-icons-round">settings</span>
                            <span>Основные</span>
                            <span class="material-icons-round accordion-arrow">expand_more</span>
                        </div>
                        <div class="clone-accordion-body">
                            <div class="form-group">
                                <label class="form-label">Длительность видео</label>
                                <div class="duration-presets" role="radiogroup" aria-label="Выбор длительности">
                                    <button class="duration-btn" data-duration="1" role="radio" aria-checked="false">1м</button>
                                    <button class="duration-btn" data-duration="3" role="radio" aria-checked="false">3м</button>
                                    <button class="duration-btn active" data-duration="5" role="radio" aria-checked="true">5м</button>
                                    <button class="duration-btn" data-duration="10" role="radio" aria-checked="false">10м</button>
                                    <button class="duration-btn" data-duration="20" role="radio" aria-checked="false">20м</button>
                                    <button class="duration-btn" data-duration="60" role="radio" aria-checked="false">60м</button>
                                    <div class="duration-custom">
                                        <input type="number" id="customDuration" class="form-input duration-custom-input"
                                            placeholder="Свой (мин)" min="1" max="120" aria-label="Произвольная длительность в минутах">
                                    </div>
                                </div>
                                <p class="duration-error hidden" id="durationError" role="alert">от 1 до 120 мин</p>
                                <div class="form-group" style="margin-top:12px;">
                                    <label class="form-label" style="display:flex;align-items:center;gap:6px;">
                                        <span class="material-icons-round" style="font-size:16px;color:#f59e0b;">warning</span>
                                        Смена кадров
                                    </label>
                                    <select class="form-select" id="cloneSceneMode" onchange="CloneWizard.onCloneSceneModeChange()">
                                        <option value="default">По умолчанию (5 сек/кадр)</option>
                                        <option value="custom">Кастом</option>
                                    </select>
                                    <p style="font-size:10px; color:#f59e0b; margin-top:2px;">⚠️ Для опытных пользователей</p>
                                    <div id="cloneSceneCustomBlock" style="display:none; margin-top:8px;">
                                        <div style="display:flex; gap:12px; margin-bottom:8px;">
                                            <label style="display:flex;align-items:center;gap:4px;cursor:pointer;font-size:12px;">
                                                <input type="radio" name="cloneSceneType" value="count" checked onchange="CloneWizard.onCloneSceneTypeChange()"> По количеству
                                            </label>
                                            <label style="display:flex;align-items:center;gap:4px;cursor:pointer;font-size:12px;">
                                                <input type="radio" name="cloneSceneType" value="interval" onchange="CloneWizard.onCloneSceneTypeChange()"> По интервалу (сек)
                                            </label>
                                        </div>
                                        <input type="number" class="form-input" id="cloneSceneValue" min="1" step="1" value="5"
                                            placeholder="Кол-во изображений" oninput="CloneWizard.onCloneSceneValueChange()">
                                        <p id="cloneSceneCalc" style="font-size:11px; color:var(--gold); margin-top:4px;"></p>
                                    </div>
                                </div>
                            </div>
                            <div class="form-group">
                                <label class="form-label" for="langSelect">Язык видео</label>
                                <select id="langSelect" class="form-select" aria-label="Язык видео">
                                    <option value="" disabled>Выберите язык</option>
                                    <option value="ru" selected>Русский</option>
                                    <option value="en">English</option>
                                    <option value="es">Espanol</option>
                                    <option value="de">Deutsch</option>
                                    <option value="fr">Francais</option>
                                    <option value="pt">Portugues</option>
                                    <option value="zh">中文</option>
                                    <option value="ja">日本語</option>
                                    <option value="ko">한국어</option>
                                    <option value="ar">العربية</option>
                                    <option value="hi">हिन्दी</option>
                                </select>
                            </div>
                            <!-- Uniquification removed — two-pass generation already produces unique content -->
                        </div>
                    </div>

                    <!-- GROUP 2: Генерация -->
                    <div class="clone-accordion" id="accordionGeneration">
                        <div class="clone-accordion-header" onclick="CloneWizard.toggleAccordion('accordionGeneration')">
                            <span class="material-icons-round">auto_awesome</span>
                            <span>Генерация</span>
                            <span class="material-icons-round accordion-arrow">expand_more</span>
                        </div>
                        <div class="clone-accordion-body">
                            <div class="form-group">
                                <label class="form-label">Генератор изображений</label>
                                <select id="cloneImageGen" class="form-select" onchange="CloneWizard.onSettingChange()">
                                    <option value="banana_gem_pix_2" selected>Nano Banana Pro</option>
                                    <option value="banana_narwhal">Nano Banana 2</option>
                                    <option value="whisk">Whisk (Style Transfer)</option>
                                </select>
                            </div>
                            <div class="form-group" id="cloneWhiskRefGroup" style="display:none;">
                                <div id="cloneWhiskRefContainer"></div>
                            </div>
                            <div class="form-group">
                                <div class="toggle-wrapper">
                                    <div class="toggle" id="cloneSequentialImages" role="switch" aria-checked="false"
                                         onclick="CloneWizard.toggleSequentialImages()"></div>
                                    <span class="toggle-label">Последовательная генерация</span>
                                </div>
                                <p style="font-size:10px;color:var(--text-secondary);margin:2px 0 0 44px;">
                                    1 → 2 → 3 → 4 (каждое следующее от предыдущего)
                                </p>
                            </div>
                            <div class="form-group">
                                <div class="toggle-wrapper">
                                    <div class="toggle ${!window._isPro && !window._isFarmOwner ? 'disabled' : ''}"
                                         id="cloneVeoToggle" role="switch" aria-checked="false"
                                         aria-label="Veo 3.1 видеогенерация" tabindex="0"
                                         style="${!window._isPro && !window._isFarmOwner ? 'opacity:0.4;cursor:not-allowed;' : ''}"
                                         onclick="CloneWizard.toggleVeo()"></div>
                                    <span class="toggle-label">Veo 3.1 (видеогенерация)</span>
                                    ${!window._isPro && !window._isFarmOwner ? '<span style="font-size:10px;color:var(--gold);margin-left:4px;">Доступно только в Pro</span>' : ''}
                                </div>
                            </div>
                            ${renderVeoModelTierSelect({
                                groupId: 'cloneVeoModelTierGroup',
                                selectId: 'cloneVeoModelTier',
                                currentValue: 'lite',
                                onchange: "CloneWizard.onVeoModelTierChange(this.value)",
                                visible: false
                            })}
                            <div class="form-group" id="cloneVeoStartFrameGroup" style="margin-left:20px;display:none;">
                                <div class="toggle-wrapper">
                                    <div class="toggle" id="cloneVeoStartFrame" role="switch" aria-checked="false"
                                         onclick="CloneWizard.toggleVeoStartFrame()"></div>
                                    <span class="toggle-label">Анимация от первого кадра (Start)</span>
                                </div>
                                <p style="font-size:10px;color:var(--text-secondary);margin:2px 0 0 44px;">
                                    Картинка идёт первым кадром видео (i2v Start), а не в «ингредиенты».
                                </p>
                            </div>
                            <div class="form-group" id="clonePairedVeoGroup" style="margin-left:20px;display:none;">
                                <div class="toggle-wrapper">
                                    <div class="toggle ${!window._isPro && !window._isFarmOwner ? 'disabled' : ''}"
                                         id="clonePairedVeoFrames" role="switch" aria-checked="false"
                                         style="${!window._isPro && !window._isFarmOwner ? 'opacity:0.4;cursor:not-allowed;' : ''}"
                                         onclick="CloneWizard.togglePairedVeo()"></div>
                                    <span class="toggle-label">Парные кадры (Start + End)</span>
                                    ${!window._isPro && !window._isFarmOwner ? '<span style="font-size:10px;color:var(--gold);margin-left:4px;">Pro</span>' : ''}
                                </div>
                                <p style="font-size:10px;color:var(--text-secondary);margin:2px 0 0 44px;">
                                    [1+2] → видео, [3+4] → видео, [5+6] → видео
                                </p>
                            </div>
                            <div class="animation-section" id="cloneAnimationSection" style="display:none;">
                                <h4>Анимация</h4>
                                <label for="cloneVideoPercentage">Сколько видео из всех сцен:</label>
                                <div class="animation-slider-row">
                                    <input type="range" id="cloneVideoPercentage" min="0" max="100" step="5" value="100">
                                    <output id="cloneVideoPercentageValue">100%</output>
                                </div>
                                <fieldset class="distribution-radios">
                                    <legend>Распределение:</legend>
                                    <label>
                                        <input type="radio" name="cloneVideoDistribution" value="equal">
                                        Равномерно
                                        <span class="hint" title="Видео и фото чередуются через равные интервалы">?</span>
                                    </label>
                                    <label>
                                        <input type="radio" name="cloneVideoDistribution" value="front">
                                        В начале (резко)
                                        <span class="hint" title="Сначала только видео, потом только фото">?</span>
                                    </label>
                                    <label>
                                        <input type="radio" name="cloneVideoDistribution" value="gradient" checked>
                                        Затухание (плавно)
                                        <span class="hint" title="Плотно вначале, всё реже к концу">?</span>
                                    </label>
                                </fieldset>
                                <div class="animation-preview" id="cloneAnimationPreview"></div>
                                <div class="animation-estimate" id="cloneAnimationEstimate"></div>
                            </div>
                            <div class="form-group">
                                <label class="form-label">Режим генерации</label>
                                <select id="cloneGenMode" class="form-select" onchange="CloneWizard.onSettingChange()">
                                    <option value="turbo">Turbo (максимальная скорость)</option>
                                    <option value="normal" selected>Normal</option>
                                    <option value="safe">Safe (стабильный)</option>
                                </select>
                            </div>
                        </div>
                    </div>

                    <!-- GROUP 3: Озвучка -->
                    <div class="clone-accordion" id="accordionVoice">
                        <div class="clone-accordion-header" onclick="CloneWizard.toggleAccordion('accordionVoice')">
                            <span class="material-icons-round">record_voice_over</span>
                            <span>Озвучка</span>
                            <span class="material-icons-round accordion-arrow">expand_more</span>
                        </div>
                        <div class="clone-accordion-body">
                            <div class="form-group" style="display:flex;align-items:center;gap:10px;">
                                <div class="toggle active" id="cloneTtsToggle"
                                     role="switch" aria-checked="true"
                                     onclick="CloneWizard.onTtsToggle()"></div>
                                <label class="form-label" style="margin:0;cursor:pointer;" onclick="CloneWizard.onTtsToggle()">Озвучка</label>
                            </div>
                            <div id="cloneTtsSettingsBlock">
                            <div class="form-group">
                                <label class="form-label">Движок озвучки</label>
                                <select id="cloneVoice" class="form-select" onchange="CloneWizard.onVoiceChange()">
                                    <option value="edge_tts" selected>Edge TTS (бесплатно)</option>
                                    <option value="voicer_api">ElevenLabs API</option>
                                    <option value="yoyo_api">ElevenLabs API #2 (YO-YO)</option>
                                    <option value="voicer_mat3u">ElevenLabs API #3 (Voicer mat3u)</option>
                                    <option value="elevenlabs_web">ElevenLabs Web (свой аккаунт)</option>
                                </select>
                            </div>
                            <div class="form-group" id="cloneEdgeLocaleGroup">
                                <label class="form-label">Язык озвучки</label>
                                <select id="cloneEdgeLocale" class="form-select" onchange="CloneWizard.onEdgeLocaleChange()">
                                    <option value="ru-RU" selected>Русский (2)</option>
                                </select>
                            </div>
                            <div class="form-group" id="cloneVoiceNameGroup">
                                <label class="form-label">Голос</label>
                                <select id="cloneVoiceName" class="form-select" onchange="CloneWizard.onSettingChange()">
                                    <option value="ru-RU-DmitryNeural" selected>Dmitry ♂</option>
                                    <option value="ru-RU-SvetlanaNeural">Svetlana ♀</option>
                                </select>
                            </div>
                            <div class="form-group" id="cloneVoicerGroup" style="display:none">
                                <label class="form-label">Шаблон ElevenLabs</label>
                                <div style="display:flex;gap:8px">
                                    <select id="cloneVoicerTemplate" class="form-select" onchange="CloneWizard.onSettingChange()">
                                        <option value="">-- Загрузите шаблоны --</option>
                                    </select>
                                    <button class="btn btn-ghost btn-sm" onclick="CloneWizard.loadVoicerTemplates()">Загрузить</button>
                                </div>
                            </div>
                            <div class="form-group" id="cloneYoyoGroup" style="display:none">
                                <label class="form-label">Шаблон ElevenLabs #2</label>
                                <div style="display:flex;gap:8px">
                                    <select id="cloneYoyoTemplate" class="form-select" onchange="CloneWizard.onSettingChange()">
                                        <option value="">-- Загрузите шаблоны --</option>
                                    </select>
                                    <button class="btn btn-ghost btn-sm" onclick="CloneWizard.loadYoyoTemplates()">Загрузить</button>
                                </div>
                            </div>
                            <div class="form-group" id="voicerMat3uGroup" style="display:none">
                                <label class="form-label">Голос ElevenLabs #3 (Voicer mat3u)</label>
                                <div style="display:flex;gap:8px">
                                    <select id="cloneVoicerMat3uVoice" class="form-select" onchange="CloneWizard.onSettingChange()"></select>
                                    <button type="button" class="btn btn-ghost btn-sm" onclick="playVoicerMat3uPreview('cloneVoicerMat3uVoice')">🔊 Прослушать</button>
                                </div>
                                <p style="font-size:11px; color:#10B981; margin-top:4px;">
                                    💡 Настройте API-ключ и голос: Настройки → ElevenLabs API #3
                                </p>
                            </div>
                            <div class="form-group" id="cloneElevenWebGroup" style="display:none">
                                <label class="form-label">Голос ElevenLabs Web</label>
                                <div style="display:flex;gap:8px">
                                    <select id="cloneElevenWebVoice" class="form-select" onchange="CloneWizard.onSettingChange()">
                                        <option value="">— выберите голос —</option>
                                    </select>
                                    <button type="button" class="btn btn-ghost btn-sm" onclick="openElevenWebLibrary()">📚 Библиотека</button>
                                    <button type="button" class="btn btn-ghost btn-sm" onclick="playElevenWebPreview('cloneElevenWebVoice')">🔊</button>
                                </div>
                                <p style="font-size:11px; color:#10B981; margin-top:4px;">
                                    💡 Войдите в свой аккаунт ElevenLabs: Настройки → ElevenLabs (Web)
                                </p>
                            </div>
                            </div><!-- /cloneTtsSettingsBlock -->
                        </div>
                    </div>

                    <!-- GROUP 4: Музыка и аудио -->
                    <div class="clone-accordion" id="accordionAudio">
                        <div class="clone-accordion-header" onclick="CloneWizard.toggleAccordion('accordionAudio')">
                            <span class="material-icons-round">music_note</span>
                            <span>Музыка и аудио</span>
                            <span class="material-icons-round accordion-arrow">expand_more</span>
                        </div>
                        <div class="clone-accordion-body">
                            <div class="form-group">
                                <label class="form-label">Фоновая музыка</label>
                                <div style="display:flex;gap:8px;align-items:center">
                                    <select id="cloneMusic" class="form-select" onchange="CloneWizard.onSettingChange()">
                                        <option value="None">Нет</option>
                                    </select>
                                    <button class="btn btn-ghost btn-sm" onclick="CloneWizard.selectMusicFolder()" title="Выбрать папку">
                                        <span class="material-icons-round" style="font-size:18px">folder_open</span>
                                    </button>
                                </div>
                            </div>
                            <div class="form-group">
                                <label class="form-label">Громкость музыки</label>
                                <input type="number" id="cloneMusicVol" class="form-input"
                                       value="0.10" min="0.01" max="1" step="0.01"
                                       onchange="CloneWizard.onSettingChange()">
                            </div>
                            <div class="form-group">
                                <div class="toggle-wrapper">
                                    <div class="toggle" id="cloneDualAudio" role="switch" aria-checked="false"
                                         onclick="confirmDualAudioClone(this)"></div>
                                    <span class="toggle-label">Dual Audio (2 дорожки) <span style="font-size:10px; color:var(--gold);">PRO</span></span>
                                </div>
                            </div>
                        </div>
                    </div>

                    <!-- GROUP 5: Видео и субтитры -->
                    <div class="clone-accordion" id="accordionVideo">
                        <div class="clone-accordion-header" onclick="CloneWizard.toggleAccordion('accordionVideo')">
                            <span class="material-icons-round">movie</span>
                            <span>Видео и субтитры</span>
                            <span class="material-icons-round accordion-arrow">expand_more</span>
                        </div>
                        <div class="clone-accordion-body">
                            <div class="form-group">
                                <label class="form-label">Качество видео</label>
                                <select id="cloneQuality" class="form-select" onchange="CloneWizard.onSettingChange()">
                                    <option value="fast">Fast (превью)</option>
                                    <option value="standard" selected>Standard (1080p 30fps)</option>
                                    <option value="high">High (1080p 60fps)</option>
                                    <option value="ultra">Ultra (макс)</option>
                                </select>
                            </div>
                            <div class="form-group">
                                <div class="toggle-wrapper">
                                    <div class="toggle active" id="cloneKenBurns" role="switch" aria-checked="true"
                                         onclick="CloneWizard.toggleSetting('cloneKenBurns','kenBurns')"></div>
                                    <span class="toggle-label">Ken Burns (zoom эффект)</span>
                                </div>
                            </div>
                            <div class="form-group">
                                <div class="toggle-wrapper">
                                    <div class="toggle" id="cloneFade" role="switch" aria-checked="false"
                                         onclick="CloneWizard.toggleSetting('cloneFade','fadeTransitions')"></div>
                                    <span class="toggle-label">Fade переходы</span>
                                </div>
                            </div>
                            <div class="form-group">
                                <div class="toggle-wrapper">
                                    <div class="toggle" id="cloneSubs" role="switch" aria-checked="false"
                                         onclick="CloneWizard.toggleSubtitles()"></div>
                                    <span class="toggle-label">Субтитры</span>
                                </div>
                            </div>
                            <!-- Subtitle settings — read from main project's Subtitle Studio -->
                            <div id="cloneSubSettings" class="hidden" style="margin-top:8px;padding:12px;border:1px solid var(--border);border-radius:8px;text-align:center">
                                <p style="margin:0 0 8px;color:var(--text-secondary);font-size:13px">Настройки субтитров берутся из Subtitle Studio</p>
                                <button class="btn btn-ghost btn-sm" onclick="navigateTo('subtitles')">
                                    <span class="material-icons-round" style="font-size:16px">open_in_new</span>
                                    Открыть Subtitle Studio
                                </button>
                            </div>
                        </div>
                    </div>

                    <!-- Settings Summary -->
                    <div class="card settings-summary" id="settingsSummary">
                        <div class="card-header">
                            <div class="card-title">
                                <span class="material-icons-round">summarize</span>
                                Итого
                            </div>
                        </div>
                        <div class="summary-rows">
                            <div class="summary-row"><span class="summary-key">URL</span><span class="summary-value" id="summaryUrl">--</span></div>
                            <div class="summary-row"><span class="summary-key">Язык</span><span class="summary-value" id="summaryLang">Русский</span></div>
                            <div class="summary-row"><span class="summary-key">Длительность</span><span class="summary-value" id="summaryDuration">5 мин</span></div>
                            <div class="summary-row"><span class="summary-key">Изображения</span><span class="summary-value" id="summaryImageGen">Nano Banana Pro</span></div>
                            <div class="summary-row"><span class="summary-key">Видео</span><span class="summary-value" id="summaryVeo">Выкл</span></div>
                            <div class="summary-row"><span class="summary-key">Озвучка</span><span class="summary-value" id="summaryVoice">Google TTS (Charon)</span></div>
                        </div>
                    </div>
                </div>
            </div>
        </section>

        <!-- Phase 4: Style Analysis -->
        <section id="phase-4" class="wizard-phase" role="region" aria-label="Фаза 4: Анализ стиля">
            <div class="phase-header" tabindex="-1">
                <h2 class="phase-title">Анализ стиля</h2>
                <p class="phase-subtitle">AI анализирует визуальный стиль видео</p>
            </div>
            <div class="phase-body">
                <div class="loading-state" id="styleLoading">
                    <div class="loading-spinner"></div>
                    <p class="loading-text">AI анализирует визуальный стиль...</p>
                </div>
                <div class="style-result-layout hidden" id="styleResult">
                    <div class="frame-preview-sidebar">
                        <div class="frame-preview-item"><img class="frame-preview-img" id="framePreview1" alt="Кадр 1"></div>
                        <div class="frame-preview-item"><img class="frame-preview-img" id="framePreview2" alt="Кадр 2"></div>
                        <div class="frame-preview-item"><img class="frame-preview-img" id="framePreview3" alt="Кадр 3"></div>
                    </div>
                    <div class="style-textarea-wrapper">
                        <label class="form-label" for="styleTextarea">Описание стиля (можно редактировать)</label>
                        <textarea id="styleTextarea" class="form-textarea style-textarea"
                            placeholder="Описание визуального стиля появится здесь..." aria-label="Описание визуального стиля"></textarea>
                    </div>
                </div>
                <div class="inline-error hidden" id="phase4Error" role="alert">
                    <span class="material-icons-round">error</span>
                    <span class="inline-error-message"></span>
                    <button class="btn btn-sm btn-ghost" onclick="CloneWizard.retryPhase4()">Повторить</button>
                </div>
            </div>
        </section>

        <!-- Phase 5: Script Editor -->
        <section id="phase-5" class="wizard-phase" role="region" aria-label="Фаза 5: Сценарий">
            <div class="phase-header" tabindex="-1">
                <h2 class="phase-title">Сценарий</h2>
                <p class="phase-subtitle">Генерация и редактирование сцен</p>
            </div>
            <div class="phase-body phase-body--scrollable">
                <div class="loading-state" id="scriptLoading">
                    <div class="loading-spinner"></div>
                    <p class="loading-text">Генерация сценария...</p>
                    <p class="loading-subtext" id="scriptProgress">Сцена 0 / ...</p>
                </div>
                <div class="scene-list hidden" id="sceneList" role="list" aria-label="Список сцен"></div>
                <div class="scene-summary-bar hidden" id="sceneSummaryBar">
                    <div class="scene-summary-info">
                        <span class="material-icons-round">list_alt</span>
                        <span>Всего сцен: <strong id="totalScenes">0</strong></span>
                    </div>
                    <div class="scene-summary-info">
                        <span class="material-icons-round">schedule</span>
                        <span>Ожидаемая длительность: <strong id="estDuration">~0мин 00сек</strong></span>
                    </div>
                    <button class="btn btn-ghost btn-sm" onclick="CloneWizard.openScenarioModal()" style="margin-left: auto;">
                        <span class="material-icons-round">article</span> Посмотреть сценарий
                    </button>
                </div>
                <div class="scenario-modal-overlay hidden" id="scenarioModal">
                    <div class="scenario-modal">
                        <div class="scenario-modal-header">
                            <h3>Сценарий</h3>
                            <button class="btn-icon" onclick="CloneWizard.closeScenarioModal()">
                                <span class="material-icons-round">close</span>
                            </button>
                        </div>
                        <textarea class="scenario-textarea" id="scenarioTextarea" spellcheck="true"></textarea>
                        <div class="scenario-modal-footer">
                            <span class="scenario-status" id="scenarioStatus"></span>
                            <button class="btn btn-gold" onclick="CloneWizard.saveScenarioChanges()">
                                <span class="material-icons-round">save</span> Сохранить изменения
                            </button>
                        </div>
                    </div>
                </div>
                <div class="inline-error hidden" id="phase5Error" role="alert">
                    <span class="material-icons-round">error</span>
                    <span class="inline-error-message"></span>
                    <button class="btn btn-sm btn-ghost" onclick="CloneWizard.retryPhase5()">Повторить</button>
                </div>
            </div>
        </section>

        <!-- Phase 6: Content Generation -->
        <section id="phase-6" class="wizard-phase" role="region" aria-label="Фаза 6: Генерация контента">
            <div class="phase-header" tabindex="-1">
                <h2 class="phase-title">Генерация контента</h2>
                <p class="phase-subtitle">Параллельная генерация изображений, видео и аудио</p>
            </div>
            <div class="phase-body phase-body--scrollable">
                <div class="overall-progress" id="overallProgress">
                    <div class="overall-progress-header">
                        <span class="overall-progress-label">Общий прогресс</span>
                        <span class="overall-progress-pct" id="overallPct">0%</span>
                    </div>
                    <div class="progress-bar progress-bar--lg">
                        <div class="progress-fill progress-fill--shimmer" id="overallProgressFill" style="width: 0%"></div>
                    </div>
                </div>
                <div class="generation-sections">
                    <div class="generation-section" data-section="images" id="genImages">
                        <div class="gen-section-header">
                            <span class="gen-section-icon material-icons-round">image</span>
                            <span class="gen-section-label">Изображения</span>
                            <span class="gen-section-counter" id="genImagesCounter">0 / 0</span>
                            <span class="gen-section-status material-icons-round" id="genImagesStatus"></span>
                        </div>
                        <div class="progress-bar"><div class="progress-fill progress-fill--shimmer" id="genImagesFill" style="width: 0%"></div></div>
                    </div>
                    <div class="generation-section" data-section="video" id="genVideo">
                        <div class="gen-section-header">
                            <span class="gen-section-icon material-icons-round">videocam</span>
                            <span class="gen-section-label">Видео</span>
                            <span class="gen-section-counter" id="genVideoCounter">0 / 0</span>
                            <span class="gen-section-status material-icons-round" id="genVideoStatus"></span>
                        </div>
                        <div class="progress-bar"><div class="progress-fill progress-fill--shimmer" id="genVideoFill" style="width: 0%"></div></div>
                        <div class="gen-pro-notice hidden" id="genProNotice">
                            <span class="material-icons-round">lock</span>
                            <span>Требуется лицензия Pro</span>
                        </div>
                    </div>
                    <div class="generation-section" data-section="audio" id="genAudio">
                        <div class="gen-section-header">
                            <span class="gen-section-icon material-icons-round">mic</span>
                            <span class="gen-section-label">Аудио</span>
                            <span class="gen-section-counter" id="genAudioCounter">0 / 0</span>
                            <span class="gen-section-status material-icons-round" id="genAudioStatus"></span>
                        </div>
                        <div class="progress-bar"><div class="progress-fill progress-fill--shimmer" id="genAudioFill" style="width: 0%"></div></div>
                    </div>
                    <div class="generation-section hidden" data-section="assembly" id="genAssembly">
                        <div class="gen-section-header">
                            <span class="gen-section-icon material-icons-round">movie_filter</span>
                            <span class="gen-section-label">Сборка видео</span>
                            <span class="gen-section-counter" id="genAssemblyCounter">0%</span>
                            <span class="gen-section-status material-icons-round" id="genAssemblyStatus"></span>
                        </div>
                        <div class="progress-bar"><div class="progress-fill progress-fill--shimmer" id="genAssemblyFill" style="width: 0%"></div></div>
                        <div class="gen-section-detail" id="genAssemblyDetail" style="margin-top:6px;font-size:12px;color:var(--text-secondary,#8a8f9a);"></div>
                    </div>
                </div>
                <div class="gen-thumbnails" id="genThumbnails">
                    <div class="gen-thumbnails-grid" id="genThumbnailsGrid"></div>
                </div>
                <div class="gen-stop-wrapper" id="genStopWrapper">
                    <button class="btn btn-danger btn-lg gen-stop-btn" id="genStopBtn" onclick="CloneWizard.stopGeneration()">
                        <span class="material-icons-round">stop</span> Стоп
                    </button>
                </div>
                <div class="gen-resume-wrapper hidden" id="genResumeWrapper" style="text-align:center;margin-top:16px;">
                    <div style="margin-bottom:10px;color:var(--warning, #f0a030);font-size:14px;">
                        <span class="material-icons-round" style="font-size:18px;vertical-align:middle;">warning</span>
                        <span id="genResumeFailedCount">0</span> элементов не удалось сгенерировать
                    </div>
                    <div style="display:flex;gap:10px;justify-content:center;">
                        <button class="btn btn-primary btn-lg" onclick="CloneWizard.resumeGeneration()" style="gap:6px;">
                            <span class="material-icons-round">refresh</span> Продолжить генерацию
                        </button>
                        <button class="btn btn-ghost btn-lg" onclick="CloneWizard.skipToAssembly()" style="gap:6px;">
                            <span class="material-icons-round">skip_next</span> Пропустить и собрать
                        </button>
                    </div>
                </div>
                <div class="gen-open-folder" id="genOpenFolder" style="text-align:center;margin-top:12px;">
                    <button class="btn btn-ghost btn-sm" onclick="CloneWizard.openProjectFolder()" style="gap:6px;">
                        <span class="material-icons-round" style="font-size:18px;">folder_open</span>
                        <span>Открыть папку проекта</span>
                    </button>
                </div>
                <div class="gen-console" id="genConsolePanel">
                    <div class="gen-console-header" onclick="document.getElementById('genConsolePanel').classList.toggle('collapsed')">
                        <div class="gen-console-title">
                            <span class="material-icons-round">terminal</span>
                            CONSOLE
                        </div>
                        <span class="gen-console-toggle material-icons-round">expand_more</span>
                    </div>
                    <div class="gen-console-body" id="genConsoleBody"></div>
                </div>
                <div class="inline-error hidden" id="phase6Error" role="alert">
                    <span class="material-icons-round">error</span>
                    <span class="inline-error-message"></span>
                    <button class="btn btn-sm btn-ghost" onclick="CloneWizard.retryPhase6()">Повторить</button>
                </div>
            </div>
        </section>

        <!-- Phase 7: Assembly & Result -->
        <section id="phase-7" class="wizard-phase" role="region" aria-label="Фаза 7: Сборка и результат">
            <div class="phase-header" tabindex="-1">
                <h2 class="phase-title">Сборка и результат</h2>
                <p class="phase-subtitle">FFmpeg сборка финального видео</p>
            </div>
            <div class="phase-body phase-body--centered">
                <div class="assembly-progress hidden" id="assemblyProgress">
                    <div class="assembly-progress-header">
                        <div class="loading-spinner loading-spinner--sm"></div>
                        <span class="assembly-text" id="assemblyText">Сборка видео...</span>
                        <span class="assembly-pct" id="assemblyPct">0%</span>
                    </div>
                    <div class="progress-bar progress-bar--lg">
                        <div class="progress-fill progress-fill--shimmer" id="assemblyFill" style="width: 0%"></div>
                    </div>
                </div>
                <div class="video-success-wrapper hidden" id="videoPlayerWrapper">
                    <div class="celebration-effect" id="celebrationEffect" aria-hidden="true">
                        <div class="confetti-piece"></div><div class="confetti-piece"></div><div class="confetti-piece"></div>
                        <div class="confetti-piece"></div><div class="confetti-piece"></div><div class="confetti-piece"></div>
                        <div class="confetti-piece"></div><div class="confetti-piece"></div><div class="confetti-piece"></div>
                        <div class="confetti-piece"></div><div class="confetti-piece"></div><div class="confetti-piece"></div>
                    </div>
                    <div class="video-success-card">
                        <div class="video-success-icon">
                            <span class="material-icons-round">movie</span>
                        </div>
                        <div class="video-success-title">Видео готово!</div>
                        <div class="video-success-path" id="videoFilePath"></div>
                        <div class="video-success-size" id="videoFileSize"></div>
                        <button class="btn btn-gold btn-lg video-success-play" onclick="CloneWizard.playVideo()">
                            <span class="material-icons-round">play_arrow</span> Воспроизвести
                        </button>
                    </div>
                </div>
                <div class="result-actions hidden" id="resultActions">
                    <button class="btn btn-ghost btn-lg" onclick="CloneWizard.openFolder()">
                        <span class="material-icons-round">folder_open</span> Открыть папку
                    </button>
                    <button class="btn btn-gold btn-lg" onclick="CloneWizard.newClone()">
                        <span class="material-icons-round">refresh</span> Новое клонирование
                    </button>
                </div>
                <div class="inline-error hidden" id="phase7Error" role="alert">
                    <span class="material-icons-round">error</span>
                    <span class="inline-error-message"></span>
                    <button class="btn btn-sm btn-ghost" onclick="CloneWizard.retryPhase7()">Повторить</button>
                </div>
            </div>
        </section>
    </main>

    <!-- Navigation Footer -->
    <footer class="wizard-footer" id="wizardFooter">
        <button id="btn-back" class="btn btn-ghost" onclick="CloneWizard.goBack()" style="visibility: hidden;">
            <span class="material-icons-round">arrow_back</span> Назад
        </button>
        <button id="btn-next" class="btn btn-gold btn-lg" onclick="CloneWizard.goNext()" disabled>
            Далее <span class="material-icons-round">arrow_forward</span>
        </button>
    </footer>
</div>`;

    // Initialize wizard after DOM is ready
    if (typeof CloneWizard !== 'undefined') {
        CloneWizard.init();
    }

    // Wire Animation section listeners + MutationObserver on cloneVeoToggle
    // (must be called after DOM is rendered so cloneVeoToggle and section exist)
    wireAnimationSection('clone');
}

// _allFonts — moved to GW

async function loadFontsForSubtitleStudio(selectedFont) {
    const select = document.getElementById('subFont');
    if (!select) return;
    try {
        const raw = await pyApi('get_system_fonts');
        if (raw) {
            const fonts = JSON.parse(raw);
            GW._allFonts = fonts;
            select.innerHTML = fonts.map(f =>
                `<option value="${escHtml(f)}" ${f === selectedFont ? 'selected' : ''} style="font-family:'${f}'">${escHtml(f)}</option>`
            ).join('');
        }
    } catch (e) {
        logToConsole('⚠️ Не удалось загрузить шрифты: ' + e);
    }
}

function filterFonts(query) {
    const select = document.getElementById('subFont');
    if (!select || !GW._allFonts.length) return;
    const q = query.toLowerCase().trim();
    const selectedFont = select.value;
    if (!q) {
        select.innerHTML = GW._allFonts.map(f =>
            `<option value="${escHtml(f)}" ${f === selectedFont ? 'selected' : ''} style="font-family:'${f}'">${escHtml(f)}</option>`
        ).join('');
        return;
    }
    const filtered = GW._allFonts.filter(f => f.toLowerCase().includes(q));
    select.innerHTML = filtered.map(f =>
        `<option value="${escHtml(f)}" ${f === selectedFont ? 'selected' : ''} style="font-family:'${f}'">${escHtml(f)}</option>`
    ).join('');
    if (filtered.length > 0 && !filtered.includes(selectedFont)) {
        select.value = filtered[0];
        updateSubtitlePreview();
    }
}

// ─── Music Queue ───
// musicQueue, availableMusicFiles — moved to GW

async function loadAvailableMusic() {
    try {
        const raw = await pyApi('get_music_files');
        if (raw) {
            GW.availableMusicFiles = JSON.parse(raw).filter(f => f !== 'None');
            renderMusicAddDropdown();
        }
    } catch (e) {
        logToConsole('⚠️ Не удалось загрузить музыку: ' + e);
    }
}

function renderMusicAddDropdown() {
    const sel = document.getElementById('musicAddSelect');
    if (!sel) return;
    sel.innerHTML = '<option value="">Выберите трек...</option>' +
        GW.availableMusicFiles.map(f => {
            const label = f.includes('/') || f.includes('\\')
                ? '📂 ' + f.split(/[/\\]/).pop() : f;
            return `<option value="${escHtml(f)}">${escHtml(label)}</option>`;
        }).join('');
}

function renderMusicQueue() {
    const container = document.getElementById('musicQueueList');
    if (!container) return;
    if (GW.musicQueue.length === 0) {
        container.innerHTML = '<div style="font-size:11px; color:var(--text-muted); padding:8px; text-align:center;">Нет треков</div>';
        return;
    }
    container.innerHTML = GW.musicQueue.map((track, i) => {
        const label = track.includes('/') || track.includes('\\')
            ? '📂 ' + track.split(/[/\\]/).pop() : track;
        return `<div class="flex gap-4" style="align-items:center; padding:4px 0; border-bottom:1px solid var(--border);">
            <span style="font-size:11px; flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;"
                  title="${escHtml(track)}">${i + 1}. ${escHtml(label)}</span>
            <button onclick="previewMusicTrack(${i})" class="btn btn-sm btn-ghost" title="Прослушать">▶</button>
            <button onclick="moveMusicTrack(${i}, -1)" class="btn btn-sm btn-ghost" ${i === 0 ? 'disabled' : ''} title="Вверх">↑</button>
            <button onclick="moveMusicTrack(${i}, 1)" class="btn btn-sm btn-ghost" ${i === GW.musicQueue.length - 1 ? 'disabled' : ''} title="Вниз">↓</button>
            <button onclick="removeMusicTrack(${i})" class="btn btn-sm btn-ghost" title="Удалить" style="color:var(--danger);">✕</button>
        </div>`;
    }).join('');
}

function addMusicTrack() {
    const sel = document.getElementById('musicAddSelect');
    if (!sel || !sel.value) return;
    GW.musicQueue.push(sel.value);
    sel.value = '';
    renderMusicQueue();
    saveMusicQueueToProject();
}

function removeMusicTrack(index) {
    GW.musicQueue.splice(index, 1);
    renderMusicQueue();
    saveMusicQueueToProject();
}

function moveMusicTrack(index, direction) {
    const newIndex = index + direction;
    if (newIndex < 0 || newIndex >= GW.musicQueue.length) return;
    [GW.musicQueue[index], GW.musicQueue[newIndex]] = [GW.musicQueue[newIndex], GW.musicQueue[index]];
    renderMusicQueue();
    saveMusicQueueToProject();
}

function previewMusicTrack(index) {
    const track = GW.musicQueue[index];
    if (!track) return;
    logToConsole('▶ Предпросмотр: ' + track);
}

function saveMusicQueueToProject() {
    const p = GW.projects[GW.activeProjectIndex];
    if (p) {
        p.musicTracks = [...GW.musicQueue];
        p.musicTrack = GW.musicQueue.length > 0 ? GW.musicQueue[0] : 'None';
    }
}

function loadMusicQueue(project) {
    if (project?.musicTracks && Array.isArray(project.musicTracks)) {
        GW.musicQueue = [...project.musicTracks];
    } else if (project?.musicTrack && project.musicTrack !== 'None') {
        GW.musicQueue = [project.musicTrack];
    } else {
        GW.musicQueue = [];
    }
    renderMusicQueue();
}

async function selectMusicFolder() {
    const raw = await pyApi('select_music_folder');
    if (raw) {
        try {
            const r = JSON.parse(raw);
            if (r.ok) {
                showToast('Папка музыки обновлена', 'success');
                loadAvailableMusic();
            }
        } catch (e) { if (DEBUG) console.warn('Suppressed:', e); }
    }
}

// ========== BATCH PROGRESS PANEL ==========
function updateBatchProgress(data) {
    // data: {stage, done, failed, total, status, percent}
    const body = document.getElementById('consoleBody');
    if (!body) return;

    // Ensure container exists (flex row for side-by-side panels)
    let container = document.getElementById('batchProgressContainer');
    if (!container) {
        container = document.createElement('div');
        container.id = 'batchProgressContainer';
        container.className = 'batch-progress-container';
        body.insertBefore(container, body.firstChild);
    }

    // Separate panel per stage inside the container
    const panelId = 'batchProgressPanel_' + (data.stage || 'default');
    let panel = document.getElementById(panelId);
    if (!panel) {
        panel = document.createElement('div');
        panel.id = panelId;
        panel.className = 'batch-progress';
        // Order: audio first, images second
        if (data.stage === 'audio' && container.firstChild) {
            container.insertBefore(panel, container.firstChild);
        } else {
            container.appendChild(panel);
        }
    }

    const pct = data.percent || (data.total > 0 ? Math.round((data.done / data.total) * 100) : 0);
    const stageIcons = {
        'pipeline': '🚀',
        'images': '🎨',
        'video': '🎬',
        'audio': '🔊',
        'script': '📝',
        'assembly': '🎞️',
        'batch': '📦'
    };
    const icon = stageIcons[data.stage] || '⚙️';
    const stageName = {
        'pipeline': 'Пайплайн',
        'images': 'Картинки',
        'video': 'Видео',
        'audio': 'Аудио',
        'script': 'Сценарий',
        'assembly': 'Сборка',
        'batch': 'Batch'
    }[data.stage] || data.stage || 'Обработка';

    panel.innerHTML = `
        <div class="bp-header">
            <span class="bp-icon">${icon}</span>
            <span class="bp-stage">${stageName}</span>
            <span class="bp-pct">${pct}%</span>
        </div>
        <div class="bp-bar">
            <div class="bp-fill" style="width: ${pct}%"></div>
        </div>
        <div class="bp-stats">
            <span class="bp-stat bp-done">✅ ${data.done || 0}</span>
            <span class="bp-stat bp-fail">${data.failed > 0 ? '❌ ' + data.failed : ''}</span>
            <span class="bp-stat bp-total">📊 ${data.done || 0}/${data.total || 0}</span>
            <span class="bp-status">${data.status || ''}</span>
        </div>
    `;

    // Auto-expand console if collapsed
    const consolePanel = document.getElementById('consolePanel');
    if (consolePanel && consolePanel.classList.contains('collapsed')) {
        toggleConsole();
    }
}

function batchProgressError(stage, errorMsg) {
    const panel = document.getElementById('batchProgressPanel_' + stage);
    if (panel) {
        panel.classList.add('bp-error');
        const status = panel.querySelector('.bp-status');
        if (status) status.textContent = errorMsg;
        const pct = panel.querySelector('.bp-pct');
        if (pct) pct.textContent = 'ОШИБКА';
    }
}

function hideBatchProgress(stage) {
    if (stage) {
        // Remove specific stage panel
        const panel = document.getElementById('batchProgressPanel_' + stage);
        if (panel) {
            panel.classList.add('bp-done-anim');
            setTimeout(() => {
                panel.remove();
                // Clean up container if empty
                const container = document.getElementById('batchProgressContainer');
                if (container && container.children.length === 0) {
                    container.remove();
                }
            }, 2000);
        }
        return;
    }
    // Remove all progress panels + container
    const container = document.getElementById('batchProgressContainer');
    if (container) {
        container.querySelectorAll('.batch-progress').forEach(p => {
            p.classList.add('bp-done-anim');
        });
        setTimeout(() => container.remove(), 2000);
    }
}


// ========== PREVIEW & INSPECTOR ==========
// _inspectorData — moved to GW

async function openPreview() {
    showToast('👁 Загрузка предпросмотра...', 'info');
    const result = await pyApi('preview_project');
    if (!result) return;

    try {
        GW._inspectorData = JSON.parse(result);
        renderInspectorModal(GW._inspectorData);
    } catch (e) {
        showToast('❌ Ошибка предпросмотра', 'error');
        if (DEBUG) console.error('Preview error:', e);
    }
}

async function openInspector() {
    showToast('🔍 Выберите папку проекта...', 'info');
    const result = await pyApi('open_inspector');
    if (!result) return;

    try {
        GW._inspectorData = JSON.parse(result);
        renderInspectorModal(GW._inspectorData);
    } catch (e) {
        showToast('❌ Ошибка разбора данных инспектора', 'error');
        if (DEBUG) console.error('Inspector parse error:', e);
    }
}

function renderInspectorModal(data) {
    // Remove existing modal
    const existing = document.getElementById('inspectorOverlay');
    if (existing) existing.remove();

    const overlay = document.createElement('div');
    overlay.id = 'inspectorOverlay';
    overlay.className = 'inspector-overlay';

    const finalBadge = data.has_final
        ? '<span class="insp-badge insp-badge-ok">✅ Final.mp4</span>'
        : '<span class="insp-badge insp-badge-warn">⚠️ Нет Final.mp4</span>';

    // Build scene map: group images, audio, videos by index
    const sceneCount = Math.max(data.image_count, data.audio_count, data.video_count);
    const scenes = [];

    // Index images
    const imgMap = {};
    (data.images || []).forEach(img => {
        const idx = inspExtractIndex(img.name, 'img_');
        imgMap[idx] = img;
    });
    // Index audio
    const audioMap = {};
    (data.audio || []).forEach(a => {
        const idx = inspExtractAudioIndex(a.name);
        audioMap[idx] = a;
    });
    // Index videos
    const videoMap = {};
    (data.videos || []).forEach(v => {
        const idx = inspExtractIndex(v.name, 'video_');
        videoMap[idx] = v;
    });

    // Gather all scene indices
    const allIndices = new Set([
        ...Object.keys(imgMap).map(Number),
        ...Object.keys(audioMap).map(Number),
        ...Object.keys(videoMap).map(Number),
    ]);
    const sortedIndices = [...allIndices].sort((a, b) => a - b);

    // Build scene cards
    let scenesHtml = '';
    sortedIndices.forEach(idx => {
        const img = imgMap[idx];
        const aud = audioMap[idx];
        const vid = videoMap[idx];

        const hasAll = img && aud && vid;
        const statusClass = hasAll ? 'scene-complete' : 'scene-incomplete';

        // Image preview (clickable → lightbox)
        let imgHtml;
        if (img && img.data) {
            imgHtml = `<img src="${img.data}" alt="Сцена ${idx + 1}" class="scene-img" loading="lazy"
                        onclick="inspLightbox('${img.data}', 'Сцена ${idx + 1}')">`;
        } else if (img) {
            imgHtml = `<div class="scene-img-ph"><span class="material-icons-round">image</span></div>`;
        } else {
            imgHtml = `<div class="scene-img-ph scene-missing"><span class="material-icons-round">image_not_supported</span></div>`;
        }

        // Video overlay (big play button over the image)
        let videoOverlay = '';
        if (vid) {
            const rawPath = vid.path;
            videoOverlay = `
                <div class="scene-play-overlay" data-path="${rawPath}" onclick="inspPlayVideo(this, event)">
                    <span class="material-icons-round">play_circle</span>
                </div>`;
        }

        // Status badges row
        const imgBadge = img ? `<span class="scene-badge scene-badge-ok" title="Фото">📸</span>`
            : `<span class="scene-badge scene-badge-miss" title="Нет фото">📸</span>`;
        const audBadge = aud ? `<span class="scene-badge scene-badge-ok" title="Аудио">🔊</span>`
            : `<span class="scene-badge scene-badge-miss" title="Нет аудио">🔊</span>`;
        const vidBadge = vid ? `<span class="scene-badge scene-badge-ok" title="Видео">🎬</span>`
            : `<span class="scene-badge scene-badge-miss" title="Нет видео">🎬</span>`;

        // Audio mini-player (only if exists)
        let audioHtml = '';
        if (aud) {
            const filePath = aud.path.replace(/\\/g, '/');
            const encodedPath = encodeURI('file:///' + filePath);
            audioHtml = `
                <div class="scene-audio-mini">
                    <button class="scene-audio-btn" data-src="${encodedPath}" onclick="inspToggleAudio(this, event)" title="Прослушать">
                        <span class="material-icons-round">play_arrow</span>
                    </button>
                    <div class="scene-audio-wave"></div>
                </div>`;
        }

        // Single checkbox per scene — redo image+video together
        const sceneCb = (img || vid) ? `<label class="scene-select-cb" title="Перегенерировать сцену"><input type="checkbox" class="insp-cb" data-type="image" data-idx="${idx}"><span class="material-icons-round">check_circle</span></label>` : '';
        const audCb = aud ? `<label class="scene-select-cb scene-select-cb-audio" title="Перегенерировать аудио"><input type="checkbox" class="insp-cb" data-type="audio" data-idx="${idx}"><span class="material-icons-round">check_circle</span></label>` : '';
        const cbHtml = `<div class="scene-select-cbs">${sceneCb}${audCb}</div>`;

        scenesHtml += `
            <div class="scene-card ${statusClass}" data-scene-idx="${idx}">
                <div class="scene-card-header">
                    <span class="scene-idx">Сцена ${idx + 1}</span>
                    <div class="scene-badges">${imgBadge}${audBadge}${vidBadge}</div>
                </div>
                <div class="scene-preview">
                    ${imgHtml}
                    ${videoOverlay}
                    ${cbHtml}
                </div>
                ${audioHtml}
            </div>`;
    });

    if (!scenesHtml) {
        scenesHtml = '<div class="insp-empty" style="grid-column:1/-1">Нет материалов проекта</div>';
    }

    overlay.innerHTML = `
        <div class="insp-modal insp-modal-wide">
            <div class="insp-header">
                <div class="insp-header-left">
                    <span class="material-icons-round" style="color:var(--info)">manage_search</span>
                    <h2>${data.name}</h2>
                    ${finalBadge}
                </div>
                <button class="btn-icon" onclick="closeInspector()" title="Закрыть">
                    <span class="material-icons-round">close</span>
                </button>
            </div>

            <div class="insp-stats">
                <div class="insp-stat">
                    <div class="insp-stat-val">${data.image_count}</div>
                    <div class="insp-stat-lbl">🖼️ Фото</div>
                </div>
                <div class="insp-stat">
                    <div class="insp-stat-val">${data.audio_count}</div>
                    <div class="insp-stat-lbl">🔊 Аудио</div>
                </div>
                <div class="insp-stat">
                    <div class="insp-stat-val">${data.video_count}</div>
                    <div class="insp-stat-lbl">🎬 Видео</div>
                </div>
                <div class="insp-stat">
                    <div class="insp-stat-val">${sortedIndices.length}</div>
                    <div class="insp-stat-lbl">📋 Сцен</div>
                </div>
            </div>

            <div class="insp-body">
                <div class="insp-section-hdr" style="margin-bottom:12px">
                    <span>🎬 Сцены проекта</span>
                    <div class="flex gap-8">
                        <label class="insp-sel-all"><input type="checkbox" onchange="inspectorToggleAll('image', this.checked)"> Сцены</label>
                        <label class="insp-sel-all"><input type="checkbox" onchange="inspectorToggleAll('audio', this.checked)"> Аудио</label>
                    </div>
                </div>
                <div class="scenes-grid">${scenesHtml}</div>
            </div>

            <div style="padding:12px 20px; border-top:1px solid rgba(255,255,255,0.06); display:flex; align-items:center; gap:12px;">
                <span style="font-size:13px; color:var(--text-secondary);">🎨 Сервис изображений:</span>
                <select id="inspImageGen" class="form-select" style="height:34px; font-size:13px; min-width:180px;">
                    <option value="banana_gem_pix_2">Nano Banana Pro</option>
                    <option value="banana_narwhal">Nano Banana 2</option>
                    <option value="whisk">Whisk (Style Transfer)</option>
                </select>
            </div>

            <div class="insp-settings-panel" style="padding:16px 20px; border-top:1px solid rgba(255,255,255,0.06);">
                <div class="insp-section-hdr" style="margin-bottom:12px">
                    <span>⚙️ Настройки сборки</span>
                </div>
                <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(200px, 1fr)); gap:10px 20px;">
                    <label style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary); cursor:pointer;">
                        <input type="checkbox" id="inspKenBurns" checked style="accent-color:var(--gold);"> 📷 Ken Burns
                    </label>
                    <label style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary); cursor:pointer;">
                        <input type="checkbox" id="inspFade" style="accent-color:var(--gold);"> 🕊 Fade Transitions
                    </label>
                    <label style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary); cursor:pointer;">
                        <input type="checkbox" id="inspSubtitles" checked style="accent-color:var(--gold);"> 💬 Субтитры
                    </label>
                    <label style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary); cursor:pointer;">
                        <input type="checkbox" id="inspPopWords" style="accent-color:var(--gold);"> ✨ Pop Words
                    </label>
                    <label style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary); cursor:pointer;">
                        <input type="checkbox" id="inspWhisperSubs" style="accent-color:var(--gold);" onchange="if(this.checked){document.getElementById('inspSubtitles').checked=true}"> 🎙 Whisper
                    </label>
                    <label style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary); cursor:pointer;">
                        <input type="checkbox" id="inspDualAudio" style="accent-color:var(--gold);" onchange="if(this.checked){confirmDualAudio(this, 'dualAudioTracks', true)}"> 🔊 Two Track Audio <span style="font-size:10px; color:var(--gold);">PRO</span>
                    </label>
                    <div style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary);">
                        <label style="white-space:nowrap;">🎵 Музыка:</label>
                        <select id="inspMusic" class="form-select" style="height:34px; font-size:13px; flex:1; min-width:140px; padding:6px 28px 6px 10px;">
                            <option value="None">Нет</option>
                        </select>
                    </div>
                    <div style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary);">
                        <label style="white-space:nowrap;">🔊 Громкость:</label>
                        <input type="number" id="inspMusicVol" class="form-input" value="0.1" min="0.01" max="1" step="0.01"
                               style="height:34px; font-size:13px; width:75px; padding:6px 8px;">
                    </div>
                    <div style="display:flex; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary);">
                        <label style="white-space:nowrap;">🎬 Качество:</label>
                        <select id="inspQuality" class="form-select" style="height:34px; font-size:13px; flex:1; min-width:150px; padding:6px 28px 6px 10px;">
                            <option value="fast">⚡ Быстрый</option>
                            <option value="standard" selected>📺 Стандарт</option>
                            <option value="high">🎥 Высокое</option>
                            <option value="ultra">💎 Ультра</option>
                        </select>
                    </div>
                </div>
            </div>

            <div class="insp-actions">
                <button class="btn btn-ghost" onclick="inspectorOpenFolder()"
                    style="color:var(--text-secondary);">
                    <span class="material-icons-round">folder_open</span> Открыть папку
                </button>
                <div style="flex:1"></div>
                <button class="btn btn-ghost" onclick="inspectorRedoSelected()"
                    style="color:var(--warning); border-color:rgba(245,158,11,0.3);">
                    <span class="material-icons-round">refresh</span> Перегенерировать
                </button>
                <button class="btn btn-ghost" onclick="inspectorReassemble()"
                    style="color:var(--success); border-color:rgba(16,185,129,0.3);">
                    <span class="material-icons-round">replay</span> Пересборка
                </button>
                <button class="btn btn-gold" onclick="inspectorResume()">
                    <span class="material-icons-round">play_arrow</span> Продолжить
                </button>
            </div>
        </div>`;

    document.body.appendChild(overlay);

    // Load music files into inspector dropdown
    (async () => {
        try {
            const raw = await pyApi('get_music_files');
            const inspSelect = document.getElementById('inspMusic');
            if (raw && inspSelect) {
                const files = JSON.parse(raw);
                inspSelect.innerHTML = files.map(f =>
                    `<option value="${escHtml(f)}">${f === 'None' ? 'Нет' : escHtml(f)}</option>`
                ).join('');
            }
        } catch (e) { DEBUG && console.error('Failed to load music for inspector:', e); }
    })();

    // Sync inspector checkboxes with saved project/checkpoint settings
    if (data.checkpoint && (data.checkpoint.settings || data.checkpoint.data)) {
        const saved = data.checkpoint.settings || data.checkpoint.data;
        const inspKB = document.getElementById('inspKenBurns');
        const inspFade = document.getElementById('inspFade');
        const inspSub = document.getElementById('inspSubtitles');
        const inspPop = document.getElementById('inspPopWords');
        const inspDual = document.getElementById('inspDualAudio');
        const inspQuality = document.getElementById('inspQuality');
        if (inspKB) inspKB.checked = (saved.kenBurns ?? saved.ken_burns) !== false;
        if (inspFade) inspFade.checked = !!(saved.fadeTransitions || saved.fade_transitions);
        if (inspSub) inspSub.checked = (saved.use_subs ?? true);
        if (inspPop) inspPop.checked = !!(saved.popWords || saved.use_subs_v2);
        if (inspDual) inspDual.checked = !!(saved.dualAudioTracks || saved.dual_audio_tracks);
        if (inspQuality && saved.videoQuality) inspQuality.value = saved.videoQuality;
        const inspIG = document.getElementById('inspImageGen');
        if (inspIG && saved.imageGen) inspIG.value = saved.imageGen;
    }

    // Animate in
    requestAnimationFrame(() => {
        requestAnimationFrame(() => overlay.classList.add('active'));
    });

    // Close on background click
    overlay.addEventListener('click', (e) => {
        if (e.target === overlay) closeInspector();
    });

    // Close on Escape
    const escHandler = (e) => {
        if (e.key === 'Escape') {
            closeInspector();
            document.removeEventListener('keydown', escHandler);
        }
    };
    document.addEventListener('keydown', escHandler);
}

function closeInspector() {
    const overlay = document.getElementById('inspectorOverlay');
    if (overlay) {
        overlay.classList.remove('active');
        setTimeout(() => overlay.remove(), 300);
    }
}

function inspLightbox(src, title) {
    const safeTitle = escHtml(title || '');
    const lb = document.createElement('div');
    lb.className = 'insp-lightbox';
    lb.innerHTML = `
        <div class="insp-lb-backdrop" onclick="this.parentElement.remove()"></div>
        <div class="insp-lb-content">
            <img src="${src}" alt="${safeTitle}">
            <div class="insp-lb-title">${safeTitle}</div>
            <button class="insp-lb-close" onclick="this.closest('.insp-lightbox').remove()">
                <span class="material-icons-round">close</span>
            </button>
        </div>`;
    document.body.appendChild(lb);
    requestAnimationFrame(() => lb.classList.add('active'));
    // Escape to close
    const handler = (e) => { if (e.key === 'Escape') { lb.remove(); document.removeEventListener('keydown', handler); } };
    document.addEventListener('keydown', handler);
}

// _inspActiveAudio — moved to GW
function inspToggleAudio(btn, e) {
    e && e.stopPropagation();
    const src = btn.dataset.src;
    const icon = btn.querySelector('.material-icons-round');
    if (GW._inspActiveAudio && !GW._inspActiveAudio.paused) {
        GW._inspActiveAudio.pause();
        GW._inspActiveAudio._btn.querySelector('.material-icons-round').textContent = 'play_arrow';
        if (GW._inspActiveAudio._btn === btn) { GW._inspActiveAudio = null; return; }
    }
    if (!btn._audio) { btn._audio = new Audio(src); }
    btn._audio._btn = btn;
    GW._inspActiveAudio = btn._audio;
    icon.textContent = 'pause';
    btn._audio.play();
    btn._audio.onended = () => { icon.textContent = 'play_arrow'; GW._inspActiveAudio = null; };
}

function inspPlayVideo(overlay, e) {
    e && e.stopPropagation();
    const filePath = overlay.dataset.path;  // original OS path
    const preview = overlay.closest('.scene-preview');

    // Show loading state
    overlay.innerHTML = '<span class="material-icons-round spin">hourglass_top</span>';

    // Load video through Python backend (file:// URLs are blocked by pywebview)
    // Use Blob + createObjectURL to avoid keeping 50MB+ base64 string in DOM
    window.pywebview.api.get_file_base64(filePath).then(dataUri => {
        if (!dataUri) {
            overlay.innerHTML = '<span class="material-icons-round" style="color:#f44">error</span>';
            showToast('Не удалось загрузить видео', 'error');
            return;
        }
        // Convert data URI to Blob for memory-efficient playback
        let blobUrl;
        try {
            const parts = dataUri.split(',');
            const mime = (parts[0].match(/:(.*?);/) || [])[1] || 'video/mp4';
            const raw = atob(parts[1]);
            const u8 = new Uint8Array(raw.length);
            for (let i = 0; i < raw.length; i++) u8[i] = raw.charCodeAt(i);
            const blob = new Blob([u8], { type: mime });
            blobUrl = URL.createObjectURL(blob);
        } catch (convErr) {
            if (DEBUG) console.error('Blob conversion error:', convErr);
            // Fallback to data URI if conversion fails
            blobUrl = dataUri;
        }
        const video = document.createElement('video');
        video.controls = true;
        video.autoplay = true;
        video.className = 'scene-video-inline';
        video.src = blobUrl;
        // Revoke blob URL when video is removed or loaded
        video.addEventListener('emptied', () => { if (blobUrl.startsWith('blob:')) URL.revokeObjectURL(blobUrl); });
        // Replace preview content with video
        preview.innerHTML = '';
        preview.appendChild(video);
        preview.classList.add('scene-preview-playing');
    }).catch(err => {
        if (DEBUG) console.error('Video load error:', err);
        overlay.innerHTML = '<span class="material-icons-round">play_circle</span>';
        showToast('Ошибка загрузки видео', 'error');
    });
}

function inspectorToggleAll(type, checked) {
    document.querySelectorAll(`.insp-cb[data-type="${type}"]`).forEach(cb => {
        cb.checked = checked;
    });
}

function inspGetSelectedIndices(type) {
    const indices = [];
    document.querySelectorAll(`.insp-cb[data-type="${type}"]:checked`).forEach(cb => {
        indices.push(parseInt(cb.dataset.idx));
    });
    return indices;
}

async function inspectorRedoSelected() {
    if (!GW._inspectorData) return;
    const imgSel = inspGetSelectedIndices('image');
    const vidSel = inspGetSelectedIndices('video');
    const audSel = inspGetSelectedIndices('audio');

    if (imgSel.length === 0 && vidSel.length === 0 && audSel.length === 0) {
        showToast('⚠️ Выберите элементы для перегенерации', 'warning');
        return;
    }

    // Merge: any checked scene → redo both image + video for that scene
    const sceneSet = new Set([...imgSel, ...vidSel]);
    const images = sceneSet.size > 0 ? [...sceneSet].sort((a, b) => a - b) : [];
    const videos = sceneSet.size > 0 ? [...sceneSet].sort((a, b) => a - b) : [];
    const audio = audSel;

    const parts = [];
    if (images.length) parts.push(`${images.length} сцен (фото+видео)`);
    if (audio.length) parts.push(`${audio.length} аудио`);
    showToast(`🔄 Перегенерация: ${parts.join(', ')}`, 'info');
    closeInspector();

    await pyApi('redo_selected',
        GW._inspectorData.folder,
        images.length > 0 ? JSON.stringify(images) : null,
        videos.length > 0 ? JSON.stringify(videos) : null,
        audio.length > 0 ? JSON.stringify(audio) : null
    );
}

function getInspectorSettings() {
    const p = GW.projects?.[GW.activeProjectIndex] || {};
    const settings = {
        ken_burns: document.getElementById('inspKenBurns')?.checked ?? true,
        fade_transitions: document.getElementById('inspFade')?.checked ?? false,
        use_subs: document.getElementById('inspSubtitles')?.checked ?? true,
        use_subs_v2: document.getElementById('inspPopWords')?.checked ?? false,
        whisper: document.getElementById('inspWhisperSubs')?.checked ?? false,
        dual_audio_tracks: document.getElementById('inspDualAudio')?.checked ?? false,
        music_track: document.getElementById('inspMusic')?.value || 'None',
        music_tracks: (document.getElementById('inspMusic')?.value && document.getElementById('inspMusic')?.value !== 'None') ? [document.getElementById('inspMusic').value] : [],
        music_vol: parseFloat(document.getElementById('inspMusicVol')?.value) || 0.1,
        videoQuality: document.getElementById('inspQuality')?.value || 'standard',
        imageGen: document.getElementById('inspImageGen')?.value || 'banana_gem_pix_2',
        aspect_ratio: p.aspectRatio || '16:9'
    };
    // Pass saved subtitle_settings from project (snake_case format from initial generation)
    if (p.subtitle_settings) {
        settings.subtitle_settings = p.subtitle_settings;
    } else if (p.subtitleSettings) {
        // Convert camelCase → snake_case if only JS format available
        const s = p.subtitleSettings;
        settings.subtitle_settings = {
            font_name: s.font || 'Impact',
            font_size: parseInt(s.fontSize) || 48,
            primary_color: s.color || '#FFFFFF',
            outline_color: s.outlineColor || '#000000',
            shadow_color: '#000000',
            outline_size: parseInt(s.outline) || 3,
            shadow_size: parseInt(s.shadow) || 0,
            alignment: parseInt(s.position) || 2,
            margin_v: parseInt(s.marginV) || 140,
            margin_l: 10,
            margin_r: 10,
            bold: s.bold !== false,
            italic: s.italic || false,
            uppercase: s.uppercase !== false,
            accent_color: s.accentColor || '#FFD700',
            pop_words: s.popWords || false,
            words_per_line: parseInt(s.wordsPerLine) || 2,
            accent: s.accent || false
        };
    }
    return settings;
}

async function inspectorReassemble() {
    if (!GW._inspectorData) return;
    const settings = getInspectorSettings();
    const folder = GW._inspectorData.folder;
    closeInspector();
    pyApi('reassemble_from_inspector', folder, JSON.stringify(settings));
    // Показываем visual индикатор как в pmReassemble
    if (typeof showReassembleProgress === 'function') {
        showReassembleProgress(folder);
    } else {
        showToast('📦 Пересборка Final.mp4...', 'info');
    }
}

async function inspectorResume() {
    if (!GW._inspectorData) return;
    const settings = getInspectorSettings();
    showToast('▶️ Продолжение генерации...', 'info');
    closeInspector();
    await pyApi('resume_from_inspector', GW._inspectorData.folder, JSON.stringify(settings));
}

async function inspectorOpenFolder() {
    if (!GW._inspectorData || !GW._inspectorData.folder) {
        showToast('Нет данных о папке проекта', 'warning');
        return;
    }
    try {
        const raw = await pyApi('open_project_folder', GW._inspectorData.folder);
        if (raw) {
            const res = JSON.parse(raw);
            if (!res.opened) showToast(res.error || 'Не удалось открыть папку', 'error');
        }
    } catch (e) {
        showToast('Не удалось открыть папку: ' + e, 'error');
        if (DEBUG) console.error('inspectorOpenFolder error:', e);
    }
}

function inspExtractIndex(filename, prefix) {
    const m = filename.match(new RegExp(prefix + '(\\d+)'));
    return m ? parseInt(m[1]) : 0;
}

function inspExtractAudioIndex(filename) {
    let m = filename.match(/(?:^s|audio_|gctts_|voicer_|yoyo_)(\d+)/);
    if (m) return parseInt(m[1]);
    m = filename.match(/eleven_(\d+)_/);
    if (m) return parseInt(m[1]) - 1;
    m = filename.match(/edge_(\d+)_/);
    if (m) return parseInt(m[1]);
    return 0;
}

// ========== ERROR BANNER (inline in console) ==========
function showErrorBanner(errorMsg) {
    const body = document.getElementById('consoleBody');
    if (!body) return;
    // Remove previous banner if exists
    const old = body.querySelector('.console-error-banner');
    if (old) old.remove();

    const banner = document.createElement('div');
    banner.className = 'console-error-banner';
    banner.innerHTML = `
        <div class="ceb-header">
            <span class="material-icons-round" style="font-size:18px; color:var(--danger);">error</span>
            <span class="ceb-title">Произошла ошибка</span>
            <button class="ceb-close" onclick="this.closest('.console-error-banner').remove()">&times;</button>
        </div>
        <div class="ceb-msg">${escHtml(errorMsg)}</div>
        <button class="btn btn-sm btn-gold ceb-report-btn" onclick="openErrorReportFromBanner(this)">
            Сообщить разработчику
        </button>
    `;
    body.insertBefore(banner, body.firstChild);
    // Auto-expand console
    const panel = document.getElementById('consolePanel');
    if (panel && panel.classList.contains('collapsed')) toggleConsole();
}

function openErrorReportFromBanner(btn) {
    showModal('Отправить отчёт', `
        <div class="form-group">
            <label class="form-label">Опишите ваши действия (необязательно)</label>
            <textarea class="form-input" id="errorReportText" rows="3"
                placeholder="Что вы делали перед ошибкой?"></textarea>
        </div>
        <p style="font-size:11px; color:var(--text-tertiary);">
            Логи будут автоматически отправлены разработчику
        </p>
    `, [
        { text: 'Закрыть', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Отправить отчёт', class: 'btn btn-gold', action: 'submitErrorReport()' }
    ]);
}

async function submitErrorReport() {
    const desc = document.getElementById('errorReportText')?.value || '';
    closeModal();
    showToast('Отправка отчёта...', 'info');

    const consoleBody = document.getElementById('consoleBody');
    const jsConsole = consoleBody ? consoleBody.innerText : '';

    // D-10/D-17: Pass JS errors and user actions to Python backend
    const jsErrors = JSON.stringify(window._jsErrors || []);
    const userActions = JSON.stringify(window._userActions || []);

    try {
        const result = await pyApi('send_error_report', desc, jsConsole, jsErrors, userActions);
        if (result) {
            const data = typeof result === 'string' ? JSON.parse(result) : result;
            if (data.success) {
                showToast('Отчёт отправлен! Спасибо за обратную связь', 'success');
            } else {
                showToast('Не удалось отправить отчёт. Сохраните логи вручную.', 'warning');
            }
        }
    } catch (e) {
        showToast('Ошибка отправки отчёта', 'error');
    }
}

async function sendErrorReportFromSettings() {
    const desc = document.getElementById('settingsErrorDesc')?.value || '';
    const consoleBody = document.getElementById('consoleBody');
    const jsConsole = consoleBody ? consoleBody.innerText : '';

    // D-10/D-17: Pass JS errors and user actions to Python backend
    const jsErrors = JSON.stringify(window._jsErrors || []);
    const userActions = JSON.stringify(window._userActions || []);

    showToast('Отправка отчёта...', 'info');
    try {
        const result = await pyApi('send_error_report', desc, jsConsole, jsErrors, userActions);
        if (result) {
            const data = typeof result === 'string' ? JSON.parse(result) : result;
            if (data.success) {
                showToast('Отчёт отправлен! Спасибо за обратную связь', 'success');
                const ta = document.getElementById('settingsErrorDesc');
                if (ta) ta.value = '';
            } else {
                showToast('Не удалось отправить отчёт', 'warning');
            }
        }
    } catch (e) {
        showToast('Ошибка отправки отчёта', 'error');
    }
}

// Expose for Python → JS calls
window.appendLog = appendLog;
window.showToast = showToast;
window.applyAIAutofill = applyAIAutofill;
window.updateBatchProgress = updateBatchProgress;
window.hideBatchProgress = hideBatchProgress;
window.batchProgressError = batchProgressError;
window.onPipelineFinished = onPipelineFinished;
window.onThumbnailReady = onThumbnailReady;
window.showErrorBanner = showErrorBanner;
window.showErrorNotification = showErrorNotification;
window.openErrorReportFromBanner = openErrorReportFromBanner;
window.submitErrorReport = submitErrorReport;
window.sendErrorReportFromSettings = sendErrorReportFromSettings;

// ========== VIDEO DOWNLOAD NOTIFICATION ==========
// _videoDownloadCount — moved to GW
function onVideoDownloaded(shot, filename) {
    GW._videoDownloadCount++;
    // Update counter element if present in UI
    const el = document.getElementById('batch-video-count');
    if (el) el.textContent = GW._videoDownloadCount;
    // Log to console
    appendLog(`   \u2705 \u0412\u0438\u0434\u0435\u043e ${shot}: ${filename}`);
}
function resetVideoDownloadCount() {
    GW._videoDownloadCount = 0;
    const el = document.getElementById('batch-video-count');
    if (el) el.textContent = '0';
}
window.onVideoDownloaded = onVideoDownloaded;
window.resetVideoDownloadCount = resetVideoDownloadCount;

// ========== COINS SYSTEM (deprecated — no-op stubs) ==========
function updateCoinsDisplay() {}
function showInsufficientCoinsToast() {}

window.updateCoinsDisplay = updateCoinsDisplay;
window.showInsufficientCoinsToast = showInsufficientCoinsToast;

// ========== EXPORT LOGS ==========
async function exportLogs() {
    showToast('Сохранение логов...', 'info');
    try {
        // Collect JS console and pass to Python
        const consoleBody = document.getElementById('consoleBody');
        const jsConsole = consoleBody ? consoleBody.innerText : '';
        const raw = await pyApi('export_logs', jsConsole);
        if (raw) {
            const result = typeof raw === 'string' ? JSON.parse(raw) : raw;
            if (result.success) {
                showToast('Логи сохранены! Папка открыта.', 'success');
            } else {
                showToast('Не удалось сохранить логи', 'error');
            }
        }
    } catch (e) {
        showToast('Ошибка сохранения логов', 'error');
        if (DEBUG) console.error('[exportLogs]', e);
    }
}

// ========== USER PROFILE ==========
async function loadUserProfile() {
    try {
        const raw = await pyApi('get_license_info');
        if (raw) {
            const info = typeof raw === 'string' ? JSON.parse(raw) : raw;
            const nameEl = document.getElementById('userDisplayName');
            const tgEl = document.getElementById('userTelegram');
            const tierEl = document.getElementById('userTierBadge');
            if (nameEl) nameEl.textContent = info.user_name || '—';
            if (tgEl) tgEl.textContent = info.telegram || '—';

            // Tier badge
            window._isPro = !!info.is_pro;
            window._isFarmOwner = !!info.is_farm_owner;
            window._isLite = !!info.is_lite;
            if (tierEl) {
                if (info.is_pro) {
                    tierEl.textContent = 'PRO';
                    tierEl.style.cssText = 'display:inline-block; font-size:10px; font-weight:700; padding:2px 8px; border-radius:4px; background:linear-gradient(135deg,#D4AF37,#EBCB8B); color:#000; margin-left:6px;';
                } else if (info.is_lite) {
                    tierEl.textContent = 'LITE';
                    tierEl.style.cssText = 'display:inline-block; font-size:10px; font-weight:700; padding:2px 8px; border-radius:4px; background:linear-gradient(135deg,#CD7F32,#D4A574); color:#000; margin-left:6px;';
                } else {
                    tierEl.textContent = 'Standard';
                    tierEl.style.cssText = 'display:inline-block; font-size:10px; font-weight:600; padding:2px 8px; border-radius:4px; background:rgba(255,255,255,0.08); color:var(--text-tertiary); margin-left:6px;';
                }
            }
            // Update Veo toggle lock state
            updateVeoToggle();
            updateCloneVeoToggle();
            // Lite tier: redirect to thumbnail if on blocked page
            if (window._isLite && !LITE_ALLOWED_TABS.includes(GW.currentPage)) {
                navigateTo('thumbnail');
            }
            // Update sidebar nav items based on tier
            document.querySelectorAll('.nav-item[data-page]').forEach(el => {
                const pg = el.dataset.page;
                if (window._isLite && !LITE_ALLOWED_TABS.includes(pg)) {
                    el.style.opacity = '0.35';
                    el.style.pointerEvents = 'none';
                    el.title = 'Доступно в Standard';
                } else {
                    el.style.opacity = '';
                    el.style.pointerEvents = '';
                    el.title = '';
                }
            });
        }
    } catch (e) {
        if (DEBUG) console.warn('[loadUserProfile] Error:', e);
    }
}

function toggleVeo(el) {
    if (!window._isPro && !window._isFarmOwner) {
        showToast('Veo 3.1 доступен только в Pro версии', 'warning');
        return;
    }
    toggleSetting(el, 'useVeo');
    const active = el.classList.contains('active');
    const pairedGroup = document.getElementById('pairedVeoGroup');
    if (pairedGroup) {
        pairedGroup.style.display = active ? '' : 'none';
        if (!active) {
            const pairedToggle = document.getElementById('togPairedVeoFrames');
            if (pairedToggle) {
                pairedToggle.classList.remove('active');
                pairedToggle.setAttribute('aria-checked', 'false');
                if (GW.projects[GW.activeProjectIndex]) {
                    GW.projects[GW.activeProjectIndex].pairedVeoFrames = false;
                }
            }
        }
    }
    const tierGroup = document.getElementById('veoModelTierGroup');
    if (tierGroup) tierGroup.style.display = active ? '' : 'none';
    const sfGroup = document.getElementById('veoStartFrameGroup');
    if (sfGroup) sfGroup.style.display = active ? '' : 'none';
}

function toggleSequentialImages(el) {
    if (el.classList.contains('disabled')) return;
    el.classList.toggle('active');
    el.setAttribute('aria-checked', el.classList.contains('active'));
    if (GW.projects[GW.activeProjectIndex]) {
        GW.projects[GW.activeProjectIndex].sequentialImages = el.classList.contains('active');
    }
    // Hide/show reference images block
    const refGroup = document.getElementById('refImagesGroup');
    if (refGroup) {
        refGroup.style.display = el.classList.contains('active') ? 'none' : '';
    }
}

function togglePairedVeoFrames(el) {
    if (el.classList.contains('disabled')) return;
    if (!window._isPro && !window._isFarmOwner) return;
    el.classList.toggle('active');
    el.setAttribute('aria-checked', el.classList.contains('active'));
    if (GW.projects[GW.activeProjectIndex]) {
        GW.projects[GW.activeProjectIndex].pairedVeoFrames = el.classList.contains('active');
    }
}

function toggleVeoStartFrame(el) {
    el.classList.toggle('active');
    el.setAttribute('aria-checked', el.classList.contains('active'));
    if (GW.projects[GW.activeProjectIndex]) {
        GW.projects[GW.activeProjectIndex].veoStartFrame = el.classList.contains('active');
    }
}

function updateCloneVeoToggle() {
    const tog = document.getElementById('cloneVeoToggle');
    if (!tog) return;
    const proLabel = tog.parentElement?.querySelector('span[style*="color:var(--gold)"]');
    if (window._isPro || window._isFarmOwner) {
        tog.classList.remove('disabled');
        tog.style.opacity = '1';
        tog.style.cursor = 'pointer';
        if (proLabel) proLabel.style.display = 'none';
    } else {
        tog.classList.add('disabled');
        tog.style.opacity = '0.4';
        tog.style.cursor = 'not-allowed';
        tog.classList.remove('active');
        tog.setAttribute('aria-checked', 'false');
        if (proLabel) proLabel.style.display = 'inline';
    }
}

function updateVeoToggle() {
    const tog = document.getElementById('togVeo');
    const label = document.getElementById('veoProLabel');
    if (!tog) return;
    if (window._isPro || window._isFarmOwner) {
        tog.style.opacity = '1';
        tog.style.cursor = 'pointer';
        if (label) label.style.display = 'none';
    } else {
        tog.style.opacity = '0.4';
        tog.style.cursor = 'not-allowed';
        tog.classList.remove('active');
        if (label) label.style.display = 'inline';
        // Hide Veo-dependent UI when standard tier is detected — Veo
        // должен быть полностью недоступен (toggleVeo блокирует клик,
        // но visible-флаг из state может всё ещё показывать группы).
        const pairedGroup = document.getElementById('pairedVeoGroup');
        if (pairedGroup) pairedGroup.style.display = 'none';
        const tierGroup = document.getElementById('veoModelTierGroup');
        if (tierGroup) tierGroup.style.display = 'none';
    }
}

// Auto-load profile on start
(async () => {
    await waitForApi();
    loadUserProfile();
})();

// ========== STUDIO ==========
// currentStudioTab — moved to GW

function renderStudio(container) {
    const tabs = [
        { id: 'image', label: 'Image Gen', icon: 'image', hint: 'Генерация изображений через Imagen' },
        { id: 't2v', label: 'T2V', icon: 'movie', hint: 'Text-to-Video: видео по текстовому описанию' },
        { id: 'i2v', label: 'I2V', icon: 'photo_camera', hint: 'Image-to-Video: видео из изображения' },
        { id: 'banana', label: 'Banana', icon: 'palette', hint: 'Nano Banana — генерация изображений с референсом' },
        { id: 'whisk', label: 'Whisk', icon: 'blender', hint: 'Whisk — генерация изображений только по тексту' },
        { id: 'extend', label: 'Extend', icon: 'add_circle', hint: 'Продление видео: мин. 6 промптов через ---' },
        { id: 'batch_frame', label: 'Batch Frame', icon: 'view_carousel', hint: 'Видео из серии изображений (overlap/separate)' },
        { id: 'component', label: 'Component', icon: 'dashboard', hint: '[IMAGE_1], [IMAGE_2] в промпте = ваши референсы' }
    ];

    const videoTabs = ['t2v', 'i2v', 'extend', 'batch_frame'];
    const tabsHtml = tabs.map(t => {
        const isVideoTab = videoTabs.includes(t.id);
        const locked = isVideoTab && !window._isPro && !window._isFarmOwner;
        return `<div class="tab ${t.id === GW.currentStudioTab ? 'active' : ''} ${locked ? 'tab-locked' : ''}"
                    data-tab="${t.id}"
                    onclick="${locked ? `showToast('Видеогенерация доступна только в версии Pro', 'warning')` : `switchStudioTab('${t.id}', this)`}">
            <span class="material-icons-round" style="font-size:16px;">${t.icon}</span> ${t.label}${isVideoTab && locked ? ' <span style=\\"font-size:9px;color:var(--gold);margin-left:2px;\\">PRO</span>' : ''} ${helpIcon(t.hint)}
        </div>`;
    }).join('');

    container.innerHTML = `
        <div class="page-header">
            <h1 class="page-title"><span class="accent">Студия</span> <span style="font-size:12px;color:var(--warning);font-weight:600;vertical-align:middle;">BETA</span></h1>
            <p class="page-subtitle">AI генерация изображений и видео · <span style="color:var(--warning);">Экспериментальная функция</span></p>
        </div>

        <div class="tabs" style="flex-wrap:wrap;">${tabsHtml}</div>

        <div style="display:grid; grid-template-columns: 1fr 1fr; gap:24px;">
            <div class="card">
                <div class="card-title">
                    <span class="material-icons-round">tune</span> Параметры
                </div>
                <div id="studioForm">
                    ${getStudioForm(GW.currentStudioTab)}
                </div>
            </div>

            <div class="card" style="display:flex; flex-direction:column;">
                <div class="card-title">
                    <span class="material-icons-round">collections</span> Результаты
                </div>
                <div id="studioResults" class="studio-results-grid">
                    <div style="text-align:center; color:var(--text-tertiary); padding:60px 0;">
                        <span class="material-icons-round" style="font-size:48px; opacity:0.3;">auto_awesome</span>
                        <p style="margin-top:8px; font-size:13px;">Результаты генерации появятся здесь</p>
                    </div>
                </div>
                <div id="studioProgress" class="hidden" style="margin-top:12px;">
                    <div style="display:flex; justify-content:space-between; margin-bottom:6px;">
                        <span style="font-size:12px; color:var(--text-secondary);" id="studioProgressLabel">Генерация...</span>
                        <span style="font-size:12px; color:var(--text-secondary);" id="studioProgressPct">0%</span>
                    </div>
                    <div style="height:4px; background:rgba(255,255,255,0.08); border-radius:2px; overflow:hidden;">
                        <div id="studioProgressBar" style="width:0%; height:100%; background:var(--accent); border-radius:2px; transition:width 0.3s;"></div>
                    </div>
                </div>
            </div>
        </div>

    `;
    // Add locked tab styles if not already present
    if (!document.getElementById('proLockStyles')) {
        const style = document.createElement('style');
        style.id = 'proLockStyles';
        style.textContent = '.tab-locked { opacity: 0.45; cursor: not-allowed !important; }';
        document.head.appendChild(style);
    }
    // Don't reset GW.currentStudioTab — preserve it from previous visit
    // Restore saved form state (prompt, aspect, etc.)
    setTimeout(() => studioRestoreState(), 100);
}

// studioRefImages, _studioTabState — moved to GW

function switchStudioTab(tab, el) {
    // Save current tab state before switching
    const prevTab = GW.currentStudioTab;
    const curPrompt = document.getElementById('studioPrompt');
    const curAspect = document.getElementById('studioAspect');
    GW._studioTabState[prevTab] = {
        prompt: curPrompt ? curPrompt.value : '',
        aspect: curAspect ? curAspect.value : '16:9',
        results: window._studioLastResults,
        refImages: [...GW.studioRefImages],
    };

    GW.currentStudioTab = tab;
    GW.studioRefImages = [];
    document.querySelectorAll('.tabs .tab').forEach(t => t.classList.remove('active'));
    el.classList.add('active');
    document.getElementById('studioForm').innerHTML = getStudioForm(tab);
    document.getElementById('studioProgress').classList.add('hidden');

    // Restore saved state for the new tab if available
    const saved = GW._studioTabState[tab];
    if (saved) {
        window._studioLastResults = saved.results;
        GW.studioRefImages = saved.refImages || [];
        const newPrompt = document.getElementById('studioPrompt');
        if (newPrompt && saved.prompt) newPrompt.value = saved.prompt;
        const newAspect = document.getElementById('studioAspect');
        if (newAspect && saved.aspect) newAspect.value = saved.aspect;
        // Restore results display
        if (saved.results) {
            onStudioResult(JSON.stringify(saved.results));
            return;
        }
    } else {
        window._studioLastResults = null;
    }

    // Show empty results placeholder
    document.getElementById('studioResults').innerHTML = `
        <div style="text-align:center; color:var(--text-tertiary); padding:60px 0;">
            <span class="material-icons-round" style="font-size:48px; opacity:0.3;">auto_awesome</span>
            <p style="margin-top:8px; font-size:13px;">Результаты генерации появятся здесь</p>
        </div>`;
}

// Save Studio form state before leaving page
function studioSaveFormState() {
    const prompt = document.getElementById('studioPrompt');
    if (prompt) window._studioSavedPrompt = prompt.value;
    const aspect = document.getElementById('studioAspect');
    if (aspect) window._studioSavedAspect = aspect.value;
    const count = document.getElementById('studioCount');
    if (count) window._studioSavedCount = count.value;
    const bananaModel = document.getElementById('studioBananaModel');
    if (bananaModel) window._studioSavedBananaModel = bananaModel.value;
    const upscale = document.getElementById('togStudioUpscale');
    if (upscale) window._studioSavedUpscale = upscale.classList.contains('active');
    const batchFrameMode = document.getElementById('studioBatchFrameMode');
    if (batchFrameMode) window._studioSavedBatchFrameMode = batchFrameMode.value;
}

// Restore Studio state when returning to page
function studioRestoreState() {
    // Restore prompt text
    if (window._studioSavedPrompt) {
        const prompt = document.getElementById('studioPrompt');
        if (prompt) prompt.value = window._studioSavedPrompt;
    }
    // Restore aspect ratio
    if (window._studioSavedAspect) {
        const aspect = document.getElementById('studioAspect');
        if (aspect) aspect.value = window._studioSavedAspect;
    }
    // Restore count
    if (window._studioSavedCount) {
        const count = document.getElementById('studioCount');
        if (count) count.value = window._studioSavedCount;
    }
    // Restore banana model
    if (window._studioSavedBananaModel) {
        const bananaModel = document.getElementById('studioBananaModel');
        if (bananaModel) bananaModel.value = window._studioSavedBananaModel;
    }
    // Restore upscale toggle
    if (window._studioSavedUpscale !== undefined) {
        const upscale = document.getElementById('togStudioUpscale');
        if (upscale) upscale.classList.toggle('active', window._studioSavedUpscale);
    }
    // Restore batch frame mode
    if (window._studioSavedBatchFrameMode) {
        const bfm = document.getElementById('studioBatchFrameMode');
        if (bfm) bfm.value = window._studioSavedBatchFrameMode;
    }
    // Restore last results if they exist
    if (window._studioLastResults) {
        const resultJson = JSON.stringify(window._studioLastResults);
        onStudioResult(resultJson);
    }

    // If generation is in progress, show progress UI
    if (window._studioGenerating) {
        studioSetProgress(true, 'Генерация...', 50);
        studioShowStop(true);
        const btn = document.getElementById('btnStudioGen');
        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<span class="material-icons-round" style="font-size:18px;">hourglass_top</span> Генерируется...';
        }
    }
}

function getStudioForm(tab) {
    let html = `
        <div class="form-group">
            <label class="form-label">Промпт</label>
            <textarea class="form-textarea" id="studioPrompt" rows="${tab === 'extend' ? 8 : 4}"
                placeholder="${tab === 'extend' ? 'Промпт 1\n---\nПромпт 2\n---\n...\n---\nПромпт 6 (мин. 6)' : 'Опишите что хотите сгенерировать...'}"
            ></textarea>
        </div>
    `;

    const studioHints = {
        t2v: 'Text-to-Video: генерация видео по текстовому описанию',
        i2v: 'Image-to-Video: загрузите изображение — AI создаст видео. Несколько = batch',
        banana: 'Генерация изображений через Nano Banana Pro / Nano Banana 2',
        whisk: 'Генерация изображений через Whisk (стилизация с референсами)',
        extend: 'Продление видео: минимум 6 промптов через разделитель ---',
        batch_frame: 'Видео из серии изображений. Overlap = плавный переход, Separate = чёткие пары',
        component: 'Генерация с референсами: [IMAGE_1], [IMAGE_2] в промпте — ваши изображения'
    };
    if (studioHints[tab]) {
        html += `<p style="font-size:11px; color:var(--text-tertiary); margin-top:4px;">${studioHints[tab]}</p>`;
    }

    const needsUpload = ['i2v', 'whisk', 'batch_frame', 'component'];
    if (tab === 'banana') {
        html += `
            <div class="form-group">
                <label class="form-label">Reference изображение (опционально)</label>
                <div class="studio-upload-zone" id="studioUploadRef" onclick="studioSelectFile('ref')">
                    <span class="material-icons-round" style="font-size:24px; opacity:0.4;">upload</span>
                    <span style="font-size:12px; color:var(--text-tertiary);">Выберите изображение</span>
                </div>
            </div>
        `;
    }
    if (needsUpload.includes(tab)) {
        if (tab === 'batch_frame') {
            html += `
                <div class="form-group">
                    <label class="form-label">Изображения (2+)</label>
                    <div class="studio-upload-zone" id="studioUploadRef" onclick="studioSelectFile('ref')">
                        <span class="material-icons-round" style="font-size:24px; opacity:0.4;">upload</span>
                        <span style="font-size:12px; color:var(--text-tertiary);">Выберите изображения</span>
                    </div>
                </div>
                <div class="form-group">
                    <label class="form-label">Режим пар</label>
                    <select class="form-select" id="studioBatchFrameMode">
                        <option value="overlap">Overlap (A->B, B->C, C->D)</option>
                        <option value="separate">Separate (A->B, C->D)</option>
                    </select>
                </div>
            `;
        } else {
            const multi = (tab === 'whisk' || tab === 'component' || tab === 'i2v');
            html += `
                <div class="form-group">
                    <label class="form-label">${multi ? 'Изображения (до 10)' : 'Изображение'}${tab === 'i2v' ? ' — несколько = batch' : ''}${tab === 'component' ? ' — [IMAGE_1], [IMAGE_2] в промпте' : ''}</label>
                    <div class="studio-upload-zone" id="studioUploadRef" onclick="studioSelectFile('ref')">
                        <span class="material-icons-round" style="font-size:24px; opacity:0.4;">upload</span>
                        <span style="font-size:12px; color:var(--text-tertiary);">Выберите ${multi ? 'изображения' : 'изображение'}</span>
                    </div>
                </div>
            `;
        }
    }

    html += `
        <div class="form-group">
            <label class="form-label">Aspect Ratio</label>
            <select class="form-select" id="studioAspect">
                <option value="16:9">16:9 (Landscape)</option>
                <option value="9:16">9:16 (Portrait)</option>
                <option value="1:1">1:1 (Square)</option>
            </select>
        </div>
    `;


    if (tab === 'image') {
        html += `
            <div class="form-group">
                <label class="form-label">Количество</label>
                <select class="form-select" id="studioCount">
                    <option value="1">1</option>
                    <option value="2">2</option>
                    <option value="3">3</option>
                    <option value="4" selected>4</option>
                </select>
            </div>
        `;
    }

    if (['t2v', 'i2v'].includes(tab)) {
        html += `
            <div class="form-group">
                <label class="form-label">Количество видео</label>
                <select class="form-select" id="studioCount">
                    <option value="1" selected>1</option>
                    <option value="2">2</option>
                    <option value="3">3</option>
                    <option value="4">4</option>
                </select>
            </div>
        `;
    }

    // Veo model tier для всех video-вкладок Studio (t2v/i2v/extend/batch_frame/component).
    // По умолчанию Lite (бесплатно). Дублировать UI нельзя — используем общий рендерер.
    if (['t2v', 'i2v', 'extend', 'batch_frame', 'component'].includes(tab)) {
        const savedTier = (GW.studioVeoTier === 'fast') ? 'fast' : 'lite';
        html += renderVeoModelTierSelect({
            groupId: 'studioVeoTierGroup',
            selectId: 'studioVeoTier',
            currentValue: savedTier,
            onchange: "GW.studioVeoTier = this.value;",
            visible: true
        });
    }

    if (tab === 'banana') {
        html += `
            <div class="form-group">
                <label class="form-label">Модель</label>
                <select class="form-select" id="studioBananaModel">
                    <option value="GEM_PIX_2" selected>Nano Banana Pro</option>
                    <option value="NARWHAL">Nano Banana 2</option>
                </select>
            </div>
            <div class="setting-row" style="margin-top:8px;">
                <span class="setting-label">Upscale (4K)</span>
                <div class="toggle" id="togStudioUpscale" onclick="toggleSetting(this, 'studioUpscale')"></div>
            </div>
        `;
    }

    html += `
        <button class="btn btn-gold btn-block btn-lg" style="margin-top:16px;" onclick="studioGenerate()" id="btnStudioGen">
            <span class="material-icons-round" style="font-size:18px;">auto_awesome</span> ГЕНЕРИРОВАТЬ
        </button>
        <button class="btn btn-block btn-lg" style="margin-top:8px; display:none; background:rgba(255,82,82,0.15); border:1px solid #ff5252; color:#ff5252;" onclick="studioStopGen()" id="btnStudioStop">
            <span class="material-icons-round" style="font-size:18px;">stop_circle</span> СТОП
        </button>
    `;

    return html;
}

async function studioGenerate() {
    const videoTabs = ['t2v', 'i2v', 'extend', 'batch_frame'];
    if (videoTabs.includes(GW.currentStudioTab) && !window._isPro && !window._isFarmOwner) {
        showToast('Видеогенерация доступна только в версии Pro', 'warning');
        return;
    }
    const prompt = document.getElementById('studioPrompt')?.value?.trim();
    if (!prompt && GW.currentStudioTab !== 'batch_frame') {
        showToast('Введите промпт', 'warning');
        return;
    }

    const settings = {
        aspect_ratio: document.getElementById('studioAspect')?.value || '16:9',
        mode: 'free',
        count: document.getElementById('studioCount')?.value || '4',
        upscale: document.getElementById('togStudioUpscale')?.classList.contains('active') || false,
        banana_model: document.getElementById('studioBananaModel')?.value || 'GEM_PIX_2',
        batch_frame_mode: document.getElementById('studioBatchFrameMode')?.value || 'overlap',
        // Veo Lite/Fast — читаем из формы (для video tabs) либо из GW state.
        veoModelTier: (document.getElementById('studioVeoTier')?.value)
            || (GW.studioVeoTier === 'fast' ? 'fast' : 'lite'),
    };

    const btn = document.getElementById('btnStudioGen');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner"></span> Генерирую...';
    }

    window._studioGenerating = true;
    try {
        await pyApi('studio_generate', GW.currentStudioTab, prompt || '', JSON.stringify(settings), JSON.stringify(GW.studioRefImages));
    } catch (e) {
        window._studioGenerating = false;
        onStudioError(e.message || 'Неизвестная ошибка');
    }
}

async function studioSelectFile(type) {
    const result = await pyApi('studio_select_file', type);
    if (!result) return;

    let paths;
    try { paths = JSON.parse(result); } catch { return; }
    if (!paths.length) return;

    if (type === 'start') {
        GW.studioRefImages[0] = paths[0];
        const zone = document.getElementById('studioUploadStart');
        if (zone) {
            zone.classList.add('has-file');
            zone.innerHTML = `<span style="font-size:12px; color:var(--gold);">${paths[0].split('/').pop().split('\\\\').pop()}</span>`;
        }
    } else if (type === 'end') {
        GW.studioRefImages[1] = paths[0];
        const zone = document.getElementById('studioUploadEnd');
        if (zone) {
            zone.classList.add('has-file');
            zone.innerHTML = `<span style="font-size:12px; color:var(--gold);">${paths[0].split('/').pop().split('\\\\').pop()}</span>`;
        }
    } else {
        GW.studioRefImages = paths;
        const zone = document.getElementById('studioUploadRef');
        if (zone) {
            zone.classList.add('has-file');
            const names = paths.map(p => p.split('/').pop().split('\\\\').pop()).join(', ');
            zone.innerHTML = `<span style="font-size:12px; color:var(--gold);">${names}</span>`;
        }
    }
}

function studioShowStop(show) {
    const btn = document.getElementById('btnStudioStop');
    if (btn) {
        btn.style.display = show ? 'block' : 'none';
        btn.disabled = false;
        btn.innerHTML = '<span class="material-icons-round" style="font-size:18px;">stop_circle</span> СТОП';
    }
}

async function studioStopGen() {
    const btn = document.getElementById('btnStudioStop');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="material-icons-round" style="font-size:18px;">hourglass_top</span> Останавливаю...';
    }
    await pyApi('studio_stop');
}

function studioSetProgress(show, label, pct) {
    const el = document.getElementById('studioProgress');
    if (!el) return;
    if (show) {
        el.classList.remove('hidden');
        const lblEl = document.getElementById('studioProgressLabel');
        const pctEl = document.getElementById('studioProgressPct');
        const barEl = document.getElementById('studioProgressBar');
        if (lblEl) lblEl.textContent = label;
        if (pctEl) pctEl.textContent = pct + '%';
        if (barEl) barEl.style.width = pct + '%';
    } else {
        el.classList.add('hidden');
    }
}

function onStudioResult(resultJson) {
    window._studioGenerating = false;
    const btn = document.getElementById('btnStudioGen');
    if (btn) {
        btn.disabled = false;
        btn.innerHTML = '<span class="material-icons-round" style="font-size:18px;">auto_awesome</span> ГЕНЕРИРОВАТЬ';
    }

    let result;
    try { result = JSON.parse(resultJson); } catch { showToast('Ошибка разбора результата', 'error'); return; }

    window._studioLastResults = result;

    const grid = document.getElementById('studioResults');
    if (!grid) return;

    if (result.type === 'images') {
        grid.innerHTML = result.items.map((item, i) => {
            const src = item.url || item.b64 || item;
            const imgSrc = (typeof src === 'string' && src.startsWith('data:')) ? src
                : (typeof src === 'string' && src.startsWith('http')) ? src
                : `data:image/png;base64,${typeof src === 'string' ? src : ''}`;
            return `<div style="position:relative; border-radius:8px; overflow:hidden;">
                <img src="${imgSrc}" style="width:100%; display:block; border-radius:8px;">
                <button onclick="studioDownload(${i})" style="position:absolute; bottom:6px; right:6px; background:rgba(0,0,0,0.7); border:none; color:#fff; border-radius:6px; padding:4px 8px; cursor:pointer; font-size:11px;">
                    <span class="material-icons-round" style="font-size:14px;">download</span>
                </button>
            </div>`;
        }).join('');
    } else if (result.type === 'video') {
        window._studioLastVideos = result.items;
        grid.innerHTML = result.items.map((item, i) => {
            const src = item.url || '';
            const mid = item.media_generation_id || '';
            const upscaleBtn = mid ? `
                <button onclick="studioUpscale('${mid}')" style="margin-top:8px; margin-left:8px; background:rgba(96,165,250,0.1); border:1px solid rgba(96,165,250,0.3); color:var(--accent); border-radius:8px; padding:6px 16px; cursor:pointer; font-size:12px;">
                    <span class="material-icons-round" style="font-size:14px;">hd</span> Upscale 1080p
                </button>` : '';
            return `<div style="width:100%; text-align:center;">
                <video src="${src}" controls style="max-width:100%; border-radius:8px;"></video>
                <div style="margin-top:8px;">
                    <button onclick="studioDownload(${i})" style="background:rgba(235,203,139,0.1); border:1px solid var(--border-gold); color:var(--gold); border-radius:8px; padding:6px 16px; cursor:pointer; font-size:12px;">
                        <span class="material-icons-round" style="font-size:14px;">download</span> Скачать
                    </button>
                    ${upscaleBtn}
                </div>
            </div>`;
        }).join('');
    }

    // Обновить баланс монет
    if (typeof loadUserProfile === 'function') loadUserProfile();

    setTimeout(() => studioSetProgress(false, '', 0), 2000);
}

function onStudioError(msg) {
    window._studioGenerating = false;
    const btn = document.getElementById('btnStudioGen');
    if (btn) {
        btn.disabled = false;
        btn.innerHTML = '<span class="material-icons-round" style="font-size:18px;">auto_awesome</span> ГЕНЕРИРОВАТЬ';
    }
    showToast(msg || 'Произошла неизвестная ошибка при генерации', 'error');
    studioSetProgress(false, '', 0);
}

async function studioDownload(index) {
    const results = window._studioLastResults;
    if (!results || !results.items || !results.items[index]) {
        showToast('Нет данных для скачивания', 'warning');
        return;
    }
    const item = results.items[index];
    if (item.file_path) {
        // File saved on disk — reveal in explorer
        await pyApi('studio_download', item.file_path);
        showToast('Файл открыт в проводнике');
    } else {
        showToast('Файл не сохранён на диск', 'warning');
    }
}

async function studioUpscale(mediaGenerationId) {
    if (!mediaGenerationId) {
        showToast('Нет media_generation_id для upscale', 'warning');
        return;
    }
    showToast('Запуск Upscale 1080p...', 'info');
    await pyApi('studio_upscale', mediaGenerationId);
}

// ========== FARM CONTROLS ==========

async function farmLoadStatus() {
    try {
        const [timing, accounts] = await Promise.all([
            pyApi('farm_timing_get'),
            pyApi('farm_accounts_stats'),
        ]);
        if (timing && !timing.error) {
            const sel = document.getElementById('selFarmTiming');
            if (sel) sel.value = timing.mode || 'normal';
        }
        if (accounts && !accounts.error) {
            const el = document.getElementById('farmAccountCount');
            if (el) el.textContent = (accounts.active || accounts.total || 0) + ' активных';
        }
    } catch (e) {
        console.warn('Farm status load error:', e);
    }
}

// farmWarpToggle / farmWarpRotate — removed (server-side farm WARP controls)

async function farmTimingSet(mode) {
    try {
        const res = await pyApi('farm_timing_set', mode);
        if (res && !res.error) {
            showToast('Режим: ' + mode.toUpperCase());
        } else {
            showToast('Ошибка: ' + (res?.error || 'unknown'), 'error');
        }
    } catch (e) {
        showToast('Ошибка timing', 'error');
    }
}

async function farmProxyDialog() {
    const text = prompt('Введите прокси (по одному на строку):\nФормат: ip:port или user:pass@ip:port');
    if (!text) return;
    try {
        const res = await pyApi('farm_proxy_add', text);
        if (res && !res.error) {
            showToast('Прокси добавлены: ' + (res.added || 0));
            farmLoadStatus();
        } else {
            showToast('Ошибка: ' + (res?.error || 'unknown'), 'error');
        }
    } catch (e) {
        showToast('Ошибка прокси', 'error');
    }
}

async function farmAccountImport() {
    try {
        const filePath = await pyApi('studio_select_file', 'ref');
        if (!filePath) return;

        const content = await pyApi('farm_accounts_import_file', filePath);
        if (content && !content.error) {
            showToast('Аккаунт импортирован: ' + (content.email || ''));
            farmLoadStatus();
        } else {
            showToast('Ошибка импорта: ' + (content?.error || 'unknown'), 'error');
        }
    } catch (e) {
        showToast('Ошибка импорта', 'error');
    }
}

// ========== SYSTEM DEPENDENCIES ==========
async function checkDependencies() {
    const container = document.getElementById('depsStatusContainer');
    const btn = document.getElementById('btnCheckDeps');
    if (btn) { btn.disabled = true; btn.textContent = 'Проверяю...'; }
    try {
        const raw = await pyApi('check_dependencies');
        const deps = JSON.parse(raw);
        if (deps._error) {
            if (container) container.innerHTML = '<span style="color:#EF4444">Ошибка: ' + deps._error + '</span>';
            return;
        }
        const summary = deps._summary || {};
        let criticalFails = [];
        let optionalFails = [];
        let okCount = 0;
        let totalCount = 0;

        let html = '';
        // Group by type
        const pythonDeps = [];
        const cliDeps = [];
        const browserDeps = [];

        for (const [key, info] of Object.entries(deps)) {
            if (key === '_summary') continue;
            totalCount++;
            if (info.ok) { okCount++; continue; }
            const entry = { key, ...info };
            if (info.severity === 'critical') criticalFails.push(entry);
            else optionalFails.push(entry);
        }

        if (criticalFails.length === 0 && optionalFails.length === 0) {
            html = '<div style="text-align:center; padding:8px;">';
            html += '<span class="material-icons-round" style="font-size:32px; color:#10B981;">check_circle</span>';
            html += '<p style="color:#10B981; font-size:13px; font-weight:600; margin:4px 0 0;">Все зависимости OK</p>';
            html += '<p style="color:var(--text-tertiary); font-size:10px;">' + totalCount + ' компонентов проверено</p>';
            html += '</div>';
        } else {
            // Critical fails
            if (criticalFails.length > 0) {
                html += '<div style="background:rgba(239,68,68,0.08); border:1px solid rgba(239,68,68,0.2); border-radius:6px; padding:6px 8px; margin-bottom:6px;">';
                html += '<p style="color:#EF4444; font-size:11px; font-weight:600; margin-bottom:4px;">Критические (' + criticalFails.length + '):</p>';
                for (const dep of criticalFails) {
                    html += '<span style="color:#EF4444; font-size:10px; display:block;">&#10060; ' + dep.key + '</span>';
                }
                html += '</div>';
            }
            // Optional fails
            if (optionalFails.length > 0) {
                html += '<div style="background:rgba(235,203,139,0.08); border:1px solid rgba(235,203,139,0.2); border-radius:6px; padding:6px 8px; margin-bottom:6px;">';
                html += '<p style="color:var(--gold); font-size:11px; font-weight:600; margin-bottom:4px;">Опциональные (' + optionalFails.length + '):</p>';
                for (const dep of optionalFails) {
                    html += '<span style="color:var(--gold); font-size:10px; display:block;">&#9888; ' + dep.key + '</span>';
                }
                html += '</div>';
            }
            // OK count
            html += '<p style="color:#10B981; font-size:10px; margin-top:4px;">&#9989; ' + okCount + '/' + totalCount + ' компонентов OK</p>';
            html += '<p style="color:#EF4444; font-size:11px; margin-top:4px; font-weight:500;">Нажмите "Установить всё" для исправления</p>';
        }
        if (container) container.innerHTML = html;
    } catch (e) {
        if (container) container.innerHTML = '<span style="color:#EF4444">Ошибка проверки: ' + e.message + '</span>';
    }
    if (btn) { btn.disabled = false; btn.textContent = 'Проверить'; }
}

async function runNetworkDiagnostic() {
    const btn = document.getElementById('btnNetDiag');
    const result = document.getElementById('netDiagResult');
    if (btn) { btn.disabled = true; btn.innerHTML = '<span class="material-icons-round" style="font-size:14px;">hourglass_top</span> Диагностика...'; }
    if (result) result.innerHTML = '<span style="color:#60A5FA;">Запущено — результаты в консоли внизу...</span>';
    try {
        await pyApi('run_network_diagnostic');
        if (result) result.innerHTML = '<span style="color:#10B981;">Диагностика завершена — смотрите консоль</span>';
    } catch (e) {
        if (result) result.innerHTML = '<span style="color:#EF4444;">Ошибка: ' + e.message + '</span>';
    }
    if (btn) { btn.disabled = false; btn.innerHTML = '<span class="material-icons-round" style="font-size:14px;">network_check</span> Запустить диагностику'; }
}

async function installDependencies() {
    const container = document.getElementById('depsStatusContainer');
    const btn = document.getElementById('btnInstallDeps');
    if (btn) { btn.disabled = true; btn.innerHTML = '<span class="material-icons-round" style="font-size:14px; vertical-align:middle;">hourglass_top</span> Устанавливаю...'; }
    if (container) container.innerHTML = '<span style="color:var(--gold); font-size:12px;">Установка библиотек, FFmpeg и браузеров... Это может занять 2-5 минут.</span>';
    try {
        const raw = await pyApi('install_dependencies');
        const res = JSON.parse(raw);
        if (res.error) {
            if (container) container.innerHTML = '<span style="color:#EF4444">' + res.error + '</span>';
            showToast(res.error, 'error');
        } else {
            let html = '';
            if (res.pip) {
                html += res.pip.ok
                    ? '<p style="color:#10B981; font-size:11px;">&#9989; Python-пакеты установлены</p>'
                    : '<p style="color:#EF4444; font-size:11px;">&#10060; Ошибка pip: ' + (res.pip.error || '').slice(0, 200) + '</p>';
            }
            if (res.ffmpeg) {
                html += res.ffmpeg.ok
                    ? '<p style="color:#10B981; font-size:11px;">&#9989; FFmpeg ' + (res.ffmpeg.already ? '(уже установлен)' : 'установлен') + '</p>'
                    : '<p style="color:#EF4444; font-size:11px;">&#10060; FFmpeg: ' + (res.ffmpeg.error || 'не установлен') + '</p>';
            }
            if (res.playwright_browser) {
                html += res.playwright_browser.ok
                    ? '<p style="color:#10B981; font-size:11px;">&#9989; Playwright Chromium установлен</p>'
                    : '<p style="color:#EF4444; font-size:11px;">&#10060; Playwright Chromium: ошибка установки</p>';
            }
            if (res.patchright_browser) {
                html += res.patchright_browser.ok
                    ? '<p style="color:#10B981; font-size:11px;">&#9989; Patchright Chromium установлен</p>'
                    : '<p style="color:#EF4444; font-size:11px;">&#10060; Patchright Chromium: ошибка установки</p>';
            }
            if (container) container.innerHTML = html;
            showToast('Установка завершена! Перезапустите приложение.', 'success');
            // Auto-check after install
            setTimeout(checkDependencies, 2000);
        }
    } catch (e) {
        if (container) container.innerHTML = '<span style="color:#EF4444">Ошибка: ' + e.message + '</span>';
        showToast('Ошибка установки', 'error');
    }
    if (btn) { btn.disabled = false; btn.innerHTML = '<span class="material-icons-round" style="font-size:14px; vertical-align:middle;">download</span> Установить всё'; }
}

// ========== STATUS BAR ==========
setInterval(async () => {
    const raw = await pyApi('get_system_status');
    if (!raw) return;
    try {
        const s = JSON.parse(raw);
        const dot = s.running ? 'var(--warning)' : 'var(--success)';
        const label = s.running ? 'Генерация...' : 'Готов';
        document.getElementById('sbStatus').innerHTML =
            `<span style="width:8px;height:8px;border-radius:50%;background:${dot};"></span> ${label}`;
        document.getElementById('sbMemory').textContent = `Память: ${s.mem_used} / ${s.mem_total} ГБ`;
        document.getElementById('sbQueue').textContent = `Очередь: ${s.queue_count} видео`;
    } catch(e) { if (DEBUG) console.warn('Suppressed:', e); }
}, 5000);

// ========== PROJECT MANAGER TAB ==========
// _projectsList, _selectedProjects, _expandedProject — moved to GW

async function renderProjectsTab(container) {
    container.innerHTML = `
        <h2 class="page-title"><span class="material-icons-round">folder_open</span> Проекты</h2>
        <div class="card mb-16" style="padding:12px 16px;">
            <div class="flex gap-8" style="align-items:center; margin-bottom:12px;">
                <button class="btn btn-ghost btn-sm" onclick="toggleSelectAllProjects()">
                    <span class="material-icons-round" style="font-size:16px;">select_all</span> Выделить всё
                </button>
                <button class="btn btn-ghost btn-sm" onclick="deleteSelectedProjects()" style="color:var(--danger);">
                    <span class="material-icons-round" style="font-size:16px;">delete</span> Удалить выбранные
                </button>
                <div style="flex:1"></div>
                <button class="btn btn-ghost btn-sm" onclick="refreshProjectsList()">
                    <span class="material-icons-round" style="font-size:16px;">refresh</span> Обновить
                </button>
            </div>
            <div id="projectsListContainer">
                <div style="text-align:center; padding:40px; color:var(--text-tertiary);">⏳ Загрузка...</div>
            </div>
        </div>
        <div id="projectPanelContainer"></div>
    `;
    await refreshProjectsList();
}

async function refreshProjectsList() {
    const container = document.getElementById('projectsListContainer');
    if (!container) return;
    try {
        const raw = await pyApi('get_projects_list');
        if (!raw) { throw new Error('Сервер вернул пустой ответ'); }
        GW._projectsList = JSON.parse(raw);
        GW._selectedProjects.clear();
        GW._expandedProject = null;
        const panel = document.getElementById('projectPanelContainer');
        if (panel) panel.innerHTML = '';

        if (GW._projectsList.length === 0) {
            container.innerHTML = '<div style="text-align:center; padding:40px; color:var(--text-tertiary);">Нет проектов. Создайте новый проект на вкладке Проект.</div>';
            return;
        }

        container.innerHTML = `<table style="width:100%; border-collapse:collapse; font-size:12px;">
            <thead><tr style="color:var(--text-tertiary); border-bottom:1px solid rgba(255,255,255,0.06);">
                <th style="width:30px; padding:8px 4px;"></th>
                <th style="text-align:left; padding:8px;">Название</th>
                <th style="text-align:center; padding:8px;">🖼</th>
                <th style="text-align:center; padding:8px;">🔊</th>
                <th style="text-align:center; padding:8px;">🎬</th>
                <th style="text-align:center; padding:8px;">Статус</th>
                <th style="text-align:right; padding:8px;">Дата</th>
            </tr></thead>
            <tbody>${GW._projectsList.map((p, i) => renderProjectRow(p, i)).join('')}</tbody>
        </table>`;
    } catch (e) {
        container.innerHTML = '<div style="color:var(--danger); padding:20px;">Ошибка загрузки: ' + e + '</div>';
    }
}

function renderProjectRow(p, i) {
    const statusMap = {
        'complete': '<span style="color:var(--success);">✅ Готов</span>',
        'video_done': '🎬 Видео',
        'images_done': '🎨 Картинки',
        'audio_done': '🔊 Аудио',
        'script_done': '📝 Скрипт',
        'error': '<span style="color:var(--danger);">⚠️ Ошибка</span>',
        'empty': '<span style="color:var(--text-tertiary);">❌ Пустой</span>',
    };
    const status = p.is_generating
        ? '<span style="color:var(--warning);">🔄 Генерируется</span>'
        : (statusMap[p.stage] || p.stage);
    const date = new Date(p.date_modified * 1000).toLocaleString('ru-RU', {
        day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'
    });
    const rowBg = GW._expandedProject === i
        ? 'rgba(235,203,139,0.08)'
        : (i % 2 === 0 ? 'rgba(255,255,255,0.02)' : 'transparent');

    return `<tr style="cursor:pointer; background:${rowBg}; border-bottom:1px solid rgba(255,255,255,0.03);"
                onclick="expandProject(${i})" id="projRow_${i}">
        <td style="padding:8px 4px; text-align:center;" onclick="event.stopPropagation();">
            <input type="checkbox" onchange="toggleProjectSelection(${i}, this.checked)"
                   ${GW._selectedProjects.has(i) ? 'checked' : ''} style="accent-color:var(--gold);">
        </td>
        <td style="padding:8px; font-weight:600; max-width:300px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
            ${escHtml(p.name)}
        </td>
        <td style="text-align:center; padding:8px;">${p.image_count}</td>
        <td style="text-align:center; padding:8px;">${p.audio_count}</td>
        <td style="text-align:center; padding:8px;">${p.video_count}</td>
        <td style="text-align:center; padding:8px; white-space:nowrap;">${status}</td>
        <td style="text-align:right; padding:8px; color:var(--text-tertiary); white-space:nowrap;">${date}</td>
    </tr>`;
}

function toggleSelectAllProjects() {
    const all = GW._selectedProjects.size === GW._projectsList.length;
    GW._selectedProjects.clear();
    if (!all) GW._projectsList.forEach((_, i) => GW._selectedProjects.add(i));
    // Update checkboxes in DOM without reloading from server
    const checkboxes = document.querySelectorAll('#projectsListContainer input[type="checkbox"]');
    checkboxes.forEach((cb, i) => { cb.checked = GW._selectedProjects.has(i); });
}

function toggleProjectSelection(i, checked) {
    if (checked) GW._selectedProjects.add(i);
    else GW._selectedProjects.delete(i);
}

async function deleteSelectedProjects() {
    if (GW._selectedProjects.size === 0) { showToast('Выберите проекты', 'warning'); return; }
    const folders = [...GW._selectedProjects].map(i => GW._projectsList[i].path);
    const count = folders.length;
    showModal('🗑 Удалить проекты?', `Удалить <b>${count}</b> проект(ов)? Это действие необратимо.`, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Удалить', class: 'btn btn-danger', action: `_confirmDeleteProjects()` }
    ]);
    window._pendingDeleteFolders = folders;
}

async function _confirmDeleteProjects() {
    closeModal();
    const folders = window._pendingDeleteFolders || [];
    if (folders.length === 0) return;
    const raw = await pyApi('delete_projects', JSON.stringify(folders));
    const res = JSON.parse(raw);
    const ok = res.deleted.length;
    const fail = res.failed.length;
    if (fail > 0) showToast(`Удалено ${ok}, ошибок: ${fail}`, 'warning');
    else showToast(`Удалено ${ok} проектов`, 'success');
    window._pendingDeleteFolders = null;
    await refreshProjectsList();
}

// ========== PROJECT MANAGER — PANEL ==========

async function expandProject(i) {
    const panel = document.getElementById('projectPanelContainer');
    if (!panel) return;

    if (GW._expandedProject === i) {
        GW._expandedProject = null;
        panel.innerHTML = '';
        document.querySelectorAll('[id^="projRow_"]').forEach(r => r.style.background = '');
        return;
    }
    GW._expandedProject = i;
    const p = GW._projectsList[i];

    // Highlight selected row
    document.querySelectorAll('[id^="projRow_"]').forEach(r => r.style.background = '');
    const row = document.getElementById('projRow_' + i);
    if (row) row.style.background = 'rgba(235,203,139,0.08)';

    // Load music files
    let musicOptions = '<option value="None">Нет</option>';
    try {
        const mRaw = await pyApi('get_music_files');
        const mFiles = JSON.parse(mRaw);
        musicOptions += mFiles.map(f => `<option value="${escHtml(f)}">${escHtml(f)}</option>`).join('');
    } catch(e) {}

    const serviceLabels = {
        'banana_gem_pix_2': 'Nano Banana Pro',
        'banana_narwhal': 'Nano Banana 2',
        'banana_imagen3': 'Imagen 3',
        'whisk': 'Whisk (Style Transfer)',
    };
    const currentService = p.imageGen || 'banana_gem_pix_2';
    const disabled = p.is_generating ? 'disabled' : '';
    const genWarning = p.is_generating
        ? '<div style="color:var(--warning); font-size:11px; margin-bottom:8px;">🔄 Генерация уже запущена</div>'
        : '';

    panel.innerHTML = `
        <div class="card mb-16" style="padding:16px 20px; border-left:3px solid var(--gold);">
            <div style="font-weight:700; margin-bottom:12px; font-size:14px;">📁 ${escHtml(p.name)}</div>
            ${genWarning}

            <div style="margin-bottom:16px;">
                <div style="font-size:12px; font-weight:600; color:var(--gold); margin-bottom:8px;">Генерация</div>
                <div class="flex gap-8" style="align-items:center; flex-wrap:wrap; margin-bottom:8px;">
                    <label style="font-size:11px;">Сервис:</label>
                    <select id="pmImageGen" class="form-select" style="height:32px; font-size:12px; min-width:160px;" ${disabled}>
                        ${Object.entries(serviceLabels).map(([k,v]) =>
                            `<option value="${k}" ${k===currentService?'selected':''}>${v}</option>`
                        ).join('')}
                    </select>
                    <button class="btn btn-gold btn-sm" onclick="pmResume(${i})" ${disabled}>
                        <span class="material-icons-round" style="font-size:16px;">play_arrow</span> Продолжить
                    </button>
                    <button class="btn btn-ghost btn-sm" onclick="pmToggleRedoScenes(${i})" ${disabled} style="color:var(--warning);">
                        <span class="material-icons-round" style="font-size:16px;">refresh</span> Перегенерировать сцены
                    </button>
                </div>
                <div id="pmRedoScenes" style="display:none;"></div>
            </div>

            <div style="margin-bottom:16px;">
                <div style="font-size:12px; font-weight:600; color:var(--gold); margin-bottom:8px;">Сборка</div>
                <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(180px, 1fr)); gap:6px 16px; font-size:11px; margin-bottom:8px;">
                    <label><input type="checkbox" id="pmKenBurns" checked style="accent-color:var(--gold);"> 📷 Ken Burns</label>
                    <label><input type="checkbox" id="pmFade" style="accent-color:var(--gold);"> 🕊 Fade</label>
                    <label><input type="checkbox" id="pmSubtitles" checked style="accent-color:var(--gold);"> 💬 Субтитры</label>
                    <label><input type="checkbox" id="pmPopWords" style="accent-color:var(--gold);"> ✨ Pop Words</label>
                    <label><input type="checkbox" id="pmWhisperSubs" style="accent-color:var(--gold);" onchange="if(this.checked){document.getElementById('pmSubtitles').checked=true}"> 🎙 Whisper</label>
                    <label><input type="checkbox" id="pmDualAudio" style="accent-color:var(--gold);" onchange="if(this.checked){confirmDualAudio(this, 'dualAudioTracks', true)}"> 🔊 Two Track <span style="font-size:10px; color:var(--gold);">PRO</span></label>
                    <div class="flex gap-4" style="align-items:center;">
                        <label>🎵</label>
                        <select id="pmMusic" class="form-select" style="height:28px; font-size:11px; flex:1;">${musicOptions}</select>
                    </div>
                    <div class="flex gap-4" style="align-items:center;">
                        <label>🔊</label>
                        <input type="number" id="pmMusicVol" class="form-input" value="0.1" min="0.01" max="1" step="0.01"
                               style="width:60px; height:28px; font-size:11px;">
                    </div>
                    <div class="flex gap-4" style="align-items:center;">
                        <label>🎬</label>
                        <select id="pmQuality" class="form-select" style="height:28px; font-size:11px; flex:1;">
                            <option value="fast">Быстрый</option>
                            <option value="standard" selected>Стандарт</option>
                            <option value="high">Высокое</option>
                            <option value="ultra">Ультра</option>
                        </select>
                    </div>
                </div>
                <button class="btn btn-ghost btn-sm" onclick="pmReassemble(${i})" style="color:var(--success);">
                    <span class="material-icons-round" style="font-size:16px;">replay</span> Пересобрать Final.mp4
                </button>
            </div>

            <div class="flex gap-8" style="border-top:1px solid rgba(255,255,255,0.06); padding-top:12px;">
                <button class="btn btn-gold btn-sm" onclick="openTimeline(${i})">
                    <span class="material-icons-round" style="font-size:16px;">timeline</span> Таймлайн
                </button>
                <button class="btn btn-ghost btn-sm" onclick="pmPreview(${i})">
                    <span class="material-icons-round" style="font-size:16px;">visibility</span> Предпросмотр
                </button>
                <button class="btn btn-ghost btn-sm" onclick="pmOpenFolder(${i})">
                    <span class="material-icons-round" style="font-size:16px;">folder_open</span> Открыть папку
                </button>
                <div style="flex:1"></div>
                <button class="btn btn-ghost btn-sm" onclick="pmDelete(${i})" style="color:var(--danger);" ${disabled}>
                    <span class="material-icons-round" style="font-size:16px;">delete</span> Удалить
                </button>
            </div>
        </div>
    `;

    // Sync settings from checkpoint
    try {
        const raw = await pyApi('preview_project_folder', p.path);
        const data = JSON.parse(raw);
        if (data.checkpoint) {
            const s = data.checkpoint.settings || data.checkpoint.data || {};
            if (s.kenBurns !== undefined) document.getElementById('pmKenBurns').checked = s.kenBurns;
            if (s.fadeTransitions !== undefined) document.getElementById('pmFade').checked = s.fadeTransitions;
            if (s.subtitles !== undefined) document.getElementById('pmSubtitles').checked = s.subtitles;
            if (s.popWords !== undefined) document.getElementById('pmPopWords').checked = s.popWords;
            if (s.dualAudioTracks !== undefined) document.getElementById('pmDualAudio').checked = s.dualAudioTracks;
            if (s.musicTrack && s.musicTrack !== 'None') {
                const sel = document.getElementById('pmMusic');
                if (sel) sel.value = s.musicTrack;
            }
            if (s.musicVol !== undefined) document.getElementById('pmMusicVol').value = s.musicVol;
            if (s.videoQuality) document.getElementById('pmQuality').value = s.videoQuality;
        }
    } catch(e) { /* checkpoint sync failed, use defaults */ }
}

async function openTimeline(i) {
    const p = GW._projectsList[i];
    if (!p || !p.path) { showToast('Проект не найден', 'error'); return; }
    try {
        const raw = await pyApi('get_timeline_data', p.path);
        if (!raw) throw new Error('Нет данных');
        const data = JSON.parse(raw);
        if (data.error) { showToast(data.error, 'error'); return; }
        TimelineEditor.open(p.path, data);
    } catch (e) {
        showToast('Ошибка загрузки таймлайна: ' + e, 'error');
    }
}

function pmGetSettings() {
    return {
        ken_burns: document.getElementById('pmKenBurns')?.checked ?? true,
        fade_transitions: document.getElementById('pmFade')?.checked ?? false,
        use_subs: document.getElementById('pmSubtitles')?.checked ?? true,
        use_subs_v2: document.getElementById('pmPopWords')?.checked ?? false,
        whisper: document.getElementById('pmWhisperSubs')?.checked ?? false,
        dual_audio_tracks: document.getElementById('pmDualAudio')?.checked ?? false,
        music_track: document.getElementById('pmMusic')?.value || 'None',
        music_tracks: (document.getElementById('pmMusic')?.value && document.getElementById('pmMusic')?.value !== 'None') ? [document.getElementById('pmMusic').value] : [],
        music_vol: parseFloat(document.getElementById('pmMusicVol')?.value) || 0.1,
        videoQuality: document.getElementById('pmQuality')?.value || 'standard',
    };
}

async function pmResume(i) {
    const p = GW._projectsList[i];
    const imageGen = document.getElementById('pmImageGen')?.value || 'banana_gem_pix_2';
    const settings = pmGetSettings();
    showToast('▶️ Продолжение генерации...', 'info');
    const raw = await pyApi('resume_with_service', p.path, imageGen, JSON.stringify(settings));
    const res = JSON.parse(raw);
    if (res.error) { showToast(res.error, 'error'); return; }
    await refreshProjectsList();
}

async function pmReassemble(i) {
    const p = GW._projectsList[i];
    const settings = pmGetSettings();
    // Запускаем пересборку (бэкграунд thread на бэкенде)
    pyApi('reassemble_from_inspector', p.path, JSON.stringify(settings));
    // Показываем visual прогресс через polling _pipeline_running
    showReassembleProgress(p.path);
}

// Простой модал-индикатор пересборки (без процентов — пайплайн не шлёт их).
// Polling _pipeline_running через get_system_status каждую 1.5с.
// Без этого юзер видит только мимолётный toast и не понимает идёт ли сборка.
function showReassembleProgress(projectPath) {
    // Закрываем предыдущий если был
    const existing = document.getElementById('reassembleProgressModal');
    if (existing) existing.remove();

    const modal = document.createElement('div');
    modal.id = 'reassembleProgressModal';
    modal.className = 'modal-overlay';
    modal.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.7);z-index:9999;display:flex;align-items:center;justify-content:center;';
    modal.innerHTML = `
        <div style="background:var(--bg-card,#1a1a1a);padding:32px;border-radius:12px;min-width:380px;max-width:520px;text-align:center;border:1px solid var(--gold,#d4af37);">
            <div style="font-size:48px;margin-bottom:16px;">🎬</div>
            <h3 style="margin:0 0 8px 0;color:var(--gold,#d4af37);">Пересборка видео</h3>
            <div id="reassembleStatus" style="color:var(--text-secondary,#aaa);margin-bottom:20px;font-size:14px;word-break:break-all;">${projectPath.split(/[\\/]/).pop()}</div>
            <div class="progress-bar" style="height:6px;background:#333;border-radius:3px;overflow:hidden;margin-bottom:16px;">
                <div id="reassembleBar" class="progress-fill--shimmer" style="height:100%;background:linear-gradient(90deg,var(--gold,#d4af37),#f0c14b);width:100%;"></div>
            </div>
            <div style="color:var(--text-secondary,#aaa);font-size:13px;">Идёт FFmpeg обработка... Не закрывайте окно.</div>
            <div id="reassembleElapsed" style="color:var(--text-muted,#666);font-size:12px;margin-top:8px;">0 сек</div>
        </div>
    `;
    document.body.appendChild(modal);

    const startTime = Date.now();
    let pollCount = 0;
    const MAX_POLLS = 600; // 15 минут максимум
    const elapsedEl = document.getElementById('reassembleElapsed');

    const interval = setInterval(async () => {
        pollCount++;
        const elapsed = Math.floor((Date.now() - startTime) / 1000);
        if (elapsedEl) {
            const min = Math.floor(elapsed / 60);
            const sec = elapsed % 60;
            elapsedEl.textContent = min > 0 ? `${min} мин ${sec} сек` : `${sec} сек`;
        }

        try {
            const raw = await pyApi('get_system_status');
            if (raw) {
                const status = typeof raw === 'string' ? JSON.parse(raw) : raw;
                if (!status.running) {
                    clearInterval(interval);
                    modal.remove();
                    showToast('✅ Пересборка завершена!', 'success');
                    // Refresh project list to show updated Final.mp4
                    if (typeof refreshProjectsList === 'function') {
                        refreshProjectsList();
                    }
                    return;
                }
            }
        } catch (e) {
            // Ignore — продолжаем поллить
        }

        if (pollCount >= MAX_POLLS) {
            clearInterval(interval);
            modal.remove();
            showToast('⚠️ Пересборка занимает слишком много времени. Проверьте логи.', 'warning');
        }
    }, 1500);
}

async function pmPreview(i) {
    // D-02: Timeline заменяет Inspector modal — перенаправляем в таймлайн
    if (typeof TimelineEditor !== 'undefined') {
        openTimeline(i);
        return;
    }
    // Fallback: старый Inspector (если timeline_editor.js не загружен)
    const p = GW._projectsList[i];
    try {
        const raw = await pyApi('preview_project_folder', p.path);
        if (raw) {
            GW._inspectorData = JSON.parse(raw);
            renderInspectorModal(GW._inspectorData);
        }
    } catch(e) { showToast('Ошибка предпросмотра: ' + e, 'error'); }
}

async function pmOpenFolder(i) {
    try {
        const raw = await pyApi('open_project_folder', GW._projectsList[i].path);
        if (raw) {
            const res = JSON.parse(raw);
            if (!res.opened) showToast(res.error || 'Не удалось открыть папку', 'error');
        }
    } catch (e) {
        showToast('Не удалось открыть папку: ' + e, 'error');
    }
}

async function pmDelete(i) {
    const p = GW._projectsList[i];
    showModal('🗑 Удалить проект?', `Удалить <b>"${escHtml(p.name)}"</b>? Это действие необратимо.`, [
        { text: 'Отмена', class: 'btn btn-ghost', action: 'closeModal()' },
        { text: 'Удалить', class: 'btn btn-danger', action: `_pmConfirmDelete(${i})` }
    ]);
}

async function _pmConfirmDelete(i) {
    closeModal();
    const p = GW._projectsList[i];
    const raw = await pyApi('delete_projects', JSON.stringify([p.path]));
    const res = JSON.parse(raw);
    if (res.deleted.length > 0) {
        showToast('Проект удалён', 'success');
        GW._expandedProject = null;
        document.getElementById('projectPanelContainer').innerHTML = '';
        await refreshProjectsList();
    } else {
        showToast(res.failed[0]?.error || 'Ошибка удаления', 'error');
    }
}

async function pmToggleRedoScenes(i) {
    const container = document.getElementById('pmRedoScenes');
    if (!container) return;
    if (container.style.display !== 'none') {
        container.style.display = 'none';
        return;
    }

    container.style.display = 'block';
    container.innerHTML = '<div style="padding:8px; color:var(--text-tertiary);">⏳ Загрузка сцен...</div>';

    const p = GW._projectsList[i];
    try {
        const raw = await pyApi('preview_project_folder', p.path);
        const data = JSON.parse(raw);
        if (!data || !data.scenes || data.scenes.length === 0) {
            container.innerHTML = '<div style="padding:8px; color:var(--text-tertiary);">Нет сцен</div>';
            return;
        }

        container.innerHTML = `
            <div style="max-height:300px; overflow-y:auto; border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:8px; margin-top:8px;">
                <div class="flex gap-8" style="margin-bottom:8px; font-size:10px; color:var(--text-tertiary);">
                    <label><input type="checkbox" onchange="pmToggleAllRedo('image', this.checked)"> Все фото</label>
                    <label><input type="checkbox" onchange="pmToggleAllRedo('audio', this.checked)"> Все аудио</label>
                    <label><input type="checkbox" onchange="pmToggleAllRedo('video', this.checked)"> Все видео</label>
                </div>
                ${data.scenes.map((s, si) => `
                    <div style="display:flex; align-items:center; gap:8px; padding:4px 0; font-size:11px; border-bottom:1px solid rgba(255,255,255,0.03);">
                        <span style="color:var(--text-tertiary); min-width:24px;">#${si}</span>
                        <span style="flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escHtml((s.narration || s.text || '').substring(0, 60))}</span>
                        <label title="${s.image ? 'есть' : 'нет'}">
                            <input type="checkbox" class="redo-image" data-idx="${si}"> 🖼${s.image ? '✅' : '❌'}
                        </label>
                        <label title="${s.audio ? 'есть' : 'нет'}">
                            <input type="checkbox" class="redo-audio" data-idx="${si}"> 🔊${s.audio ? '✅' : '❌'}
                        </label>
                        <label title="${s.video ? 'есть' : 'нет'}">
                            <input type="checkbox" class="redo-video" data-idx="${si}"> 🎬${s.video ? '✅' : '❌'}
                        </label>
                    </div>
                `).join('')}
                <button class="btn btn-gold btn-sm" onclick="pmRedoSelected(${i})" style="margin-top:8px; width:100%;">
                    Перегенерировать выбранное
                </button>
            </div>
        `;
    } catch (e) {
        container.innerHTML = '<div style="color:var(--danger); padding:8px;">Ошибка: ' + e + '</div>';
    }
}

function pmToggleAllRedo(type, checked) {
    document.querySelectorAll('.redo-' + type).forEach(cb => cb.checked = checked);
}

async function pmRedoSelected(i) {
    const images = [...document.querySelectorAll('.redo-image:checked')].map(cb => parseInt(cb.dataset.idx));
    const audio = [...document.querySelectorAll('.redo-audio:checked')].map(cb => parseInt(cb.dataset.idx));
    const videos = [...document.querySelectorAll('.redo-video:checked')].map(cb => parseInt(cb.dataset.idx));

    if (images.length + audio.length + videos.length === 0) {
        showToast('Выберите сцены для перегенерации', 'warning');
        return;
    }

    const p = GW._projectsList[i];
    showToast('🔄 Перегенерация...', 'info');
    await pyApi('redo_selected', p.path,
        images.length > 0 ? JSON.stringify(images) : null,
        videos.length > 0 ? JSON.stringify(videos) : null,
        audio.length > 0 ? JSON.stringify(audio) : null
    );
}

// ========== AI GENERATOR (Preset Generator) ==========

// _aiGenMessages .. _aiGenProvider — moved to GW

const AI_PROVIDER_INFO = {
    goldwork: {name: 'GoldWork API', icon: 'cloud', authDesc: 'Включено в PRO/STANDARD подписке', needsNode: false, needsGit: true, kind: 'cli', skipAuth: true},
    claude: {name: 'Claude', icon: 'smart_toy', authDesc: 'Claude (Max или Pro)', needsNode: false, needsGit: true, kind: 'cli'},
    codex:  {name: 'Codex CLI', icon: 'psychology', authDesc: 'OpenAI (Plus или Pro)', needsNode: true, needsGit: false, kind: 'cli'},
    gemini: {name: 'Gemini', icon: 'auto_awesome', authDesc: 'Google аккаунт', needsNode: true, needsGit: false, kind: 'cli'},
    google_api: {name: 'Google AI Studio API', icon: 'vpn_key', authDesc: 'API-ключ из aistudio.google.com', needsNode: false, needsGit: false, kind: 'http'},
};

// GW._aiGenSetupState — moved to GW (initialized below)
GW._aiGenSetupState = {
    node: 'checking',
    git: 'checking',
    provider: 'checking',
    auth: 'checking',
    loginPollTimer: null
};

// --- Главный рендер: решает что показать (setup или чат) ---
async function renderAIGenerator(container) {
    container.dataset.page = 'ai_generator';
    pyApi('ai_gen_set_provider', GW._aiGenProvider);
    const setupKey = `aiGenSetupDone_${GW._aiGenProvider}`;
    const providerInfo = AI_PROVIDER_INFO[GW._aiGenProvider] || {};

    // HTTP-провайдеры (google_api): истина живёт в config на диске,
    // а не в localStorage (pywebview его не всегда персистит между
    // сессиями). Спрашиваем бэкенд напрямую.
    if (providerInfo.kind === 'http') {
        try {
            const r = await pyApi('ai_gen_check_auth', GW._aiGenProvider);
            const data = JSON.parse(r || '{}');
            if (data && data.logged_in) {
                localStorage.setItem(setupKey, 'true');
                renderAIGeneratorChat(container);
                return;
            }
        } catch (e) {
            // Fallthrough — покажем setup.
        }
        localStorage.removeItem(setupKey);
        renderAIGeneratorSetup(container);
        return;
    }

    if (localStorage.getItem(setupKey) === 'true') {
        // Проверяем auth ПЕРЕД рендером чата (не в фоне — иначе race condition:
        // чат рендерится, юзер прикрепляет файлы, auth-проверка завершается
        // и заменяет чат на setup-экран, убивая все вложения)
        try {
            const r = await pyApi('ai_gen_check_auth', GW._aiGenProvider);
            const data = JSON.parse(r || '{}');
            if (data && !data.logged_in && !data.skip_auth) {
                localStorage.removeItem(setupKey);
                renderAIGeneratorSetup(container);
                return;
            }
        } catch (e) {
            // Auth check failed — show setup to be safe
            localStorage.removeItem(setupKey);
            renderAIGeneratorSetup(container);
            return;
        }
        renderAIGeneratorChat(container);
    } else {
        renderAIGeneratorSetup(container);
    }
}

// --- Экран установки (онбординг) ---
function renderAIGeneratorSetup(container) {
    const providerInfo = AI_PROVIDER_INFO[GW._aiGenProvider];
    if (providerInfo && providerInfo.kind === 'http') {
        renderAIGeneratorApiKeySetup(container);
        return;
    }
    const info = AI_PROVIDER_INFO[GW._aiGenProvider];
    container.innerHTML = `
        <div class="ai-gen-wrapper">
            <div style="flex:1; display:flex; align-items:center; justify-content:center;">
                <div style="max-width:420px; text-align:center;">
                    <span class="material-icons-round" style="font-size:64px; color:var(--gold); opacity:0.7;">
                        ${info.icon}
                    </span>
                    <h2 style="color:var(--text-primary); margin:16px 0 8px;">
                        Настройка ${info.name}
                    </h2>
                    <p style="color:var(--text-tertiary); font-size:13px; margin-bottom:32px;">
                        Первый запуск — устанавливаем необходимые компоненты
                    </p>
                    <div style="text-align:left; padding:0 20px;">
                        <div id="aiGenStep_git"></div>
                        <div id="aiGenStep_node"></div>
                        <div id="aiGenStep_provider"></div>
                        <div id="aiGenStep_auth"></div>
                    </div>
                    <div style="margin-top:24px;">
                        <button class="btn btn-ghost btn-sm" onclick="aiGenBackToProviderChoice()"
                            style="font-size:12px; color:var(--text-tertiary);">
                            <span class="material-icons-round" style="font-size:16px; vertical-align:middle;">arrow_back</span>
                            Выбрать другую нейросеть
                        </button>
                    </div>
                </div>
            </div>
        </div>
    `;
    aiGenRunSetup();
}

function renderAIGeneratorApiKeySetup(container) {
    container.innerHTML = ''
        + '<div class="ai-gen-wrapper">'
        +   '<div class="ai-gen-setup" style="max-width:560px; margin:32px auto; padding:24px; background:var(--bg-elevated, #1e1e1e); border-radius:12px;">'
        +     '<h2 style="margin:0 0 8px; color:var(--text-primary);">Google AI Studio API</h2>'
        +     '<p style="color:var(--text-secondary); margin:0 0 20px; font-size:14px;">Прямое подключение к Gemini по твоему API-ключу. Ключ хранится локально.</p>'
        +     '<ol style="padding-left:20px; line-height:1.8;">'
        +       '<li style="margin-bottom:16px;">'
        +         '<div>Открой <a href="#" onclick="pyApi(\'open_external_url\',\'https://aistudio.google.com/apikey\');return false;" style="color:var(--gold);">aistudio.google.com/apikey</a> и создай ключ.</div>'
        +       '</li>'
        +       '<li style="margin-bottom:16px;">'
        +         '<div style="margin-bottom:6px;">Вставь API-ключ:</div>'
        +         '<div style="display:flex; gap:8px;">'
        +           '<input type="password" id="aiGenApiKeyInput" placeholder="AIza..." style="flex:1; padding:10px; background:var(--bg-base, #111); color:var(--text-primary); border:1px solid var(--border, #333); border-radius:6px; font-family:monospace;" />'
        +           '<button class="btn btn-ghost btn-sm" onclick="aiGenApiKeyToggleVisible()">Показать</button>'
        +         '</div>'
        +       '</li>'
        +       '<li style="margin-bottom:16px;">'
        +         '<div style="margin-bottom:6px;">Модель:</div>'
        +         '<select id="aiGenApiKeyModel" style="width:100%; padding:10px; background:var(--bg-base, #111); color:var(--text-primary); border:1px solid var(--border, #333); border-radius:6px;">'
        +           '<option value="gemini-3.1-pro-preview" selected>Gemini 3.1 Pro Preview (рекомендую)</option>'
        +           '<option value="gemini-3-flash-preview">Gemini 3 Flash Preview</option>'
        +           '<option value="gemini-3.1-flash-lite-preview">Gemini 3.1 Flash Lite Preview</option>'
        +         '</select>'
        +       '</li>'
        +     '</ol>'
        +     '<div id="aiGenApiKeyError" style="display:none; padding:10px; background:rgba(255,80,80,0.1); color:#ff8080; border-radius:6px; margin:12px 0; font-size:13px;"></div>'
        +     '<div style="display:flex; gap:8px; margin-top:16px;">'
        +       '<button class="btn btn-primary" id="aiGenApiKeySubmitBtn" onclick="aiGenApiKeySaveAndContinue()">Проверить и продолжить</button>'
        +       '<button class="btn btn-ghost" onclick="aiGenBackToProviderChoice()">← Назад</button>'
        +     '</div>'
        +   '</div>'
        + '</div>';
}

function aiGenApiKeyToggleVisible() {
    const inp = document.getElementById('aiGenApiKeyInput');
    if (!inp) return;
    inp.type = inp.type === 'password' ? 'text' : 'password';
}

async function aiGenApiKeySaveAndContinue() {
    const keyInput = document.getElementById('aiGenApiKeyInput');
    const modelSel = document.getElementById('aiGenApiKeyModel');
    const errEl = document.getElementById('aiGenApiKeyError');
    const btn = document.getElementById('aiGenApiKeySubmitBtn');
    if (!keyInput || !modelSel || !errEl || !btn) return;

    const key = keyInput.value.trim();
    const model = modelSel.value;

    errEl.style.display = 'none';
    if (!key) {
        errEl.textContent = 'Вставь API-ключ';
        errEl.style.display = 'block';
        return;
    }

    btn.disabled = true;
    btn.textContent = 'Проверка...';
    try {
        const testRes = JSON.parse(await pyApi('ai_gen_google_api_test_key', key, model) || '{}');
        if (!testRes.ok) {
            if (testRes.status === 401 || testRes.status === 403) {
                errEl.textContent = 'Неверный API-ключ. Проверь на aistudio.google.com и попробуй ещё раз.';
            } else {
                errEl.textContent = 'Ошибка: ' + (testRes.error || 'неизвестно');
            }
            errEl.style.display = 'block';
            return;
        }
        await pyApi('ai_gen_google_api_save_key', key, model);
        localStorage.setItem('aiGenSetupDone_google_api', 'true');
        const content = document.getElementById('contentArea');
        if (content) renderAIGenerator(content);
    } catch (e) {
        errEl.textContent = 'Ошибка: ' + (e && e.message ? e.message : String(e));
        errEl.style.display = 'block';
    } finally {
        btn.disabled = false;
        btn.textContent = 'Проверить и продолжить';
    }
}

// --- Цепочка проверок: Git → Node.js → Provider CLI → Auth ---
async function aiGenRunSetup() {
    const info = AI_PROVIDER_INFO[GW._aiGenProvider];

    // Шаг 0: Git (только для провайдеров которым нужен, напр. Claude на Windows)
    if (info.needsGit) {
        const gitCheck = JSON.parse(await pyApi('ai_gen_check_git') || '{}');
        if (gitCheck.skip) {
            const gitEl = document.getElementById('aiGenStep_git');
            if (gitEl) gitEl.style.display = 'none';
        } else if (gitCheck.installed) {
            aiGenShowSetupStep('git', 'done');
        } else {
            aiGenShowSetupStep('git', 'installing');
            await pyApi('ai_gen_install_git');
            return; // Цепочка продолжится из колбэка onAiGenSetupProgress
        }
    } else {
        const gitEl = document.getElementById('aiGenStep_git');
        if (gitEl) gitEl.style.display = 'none';
    }

    // Шаг 0.5: Node.js (для npm-установленных провайдеров)
    if (info.needsNode) {
        aiGenShowSetupStep('node', 'checking');
        const nodeCheck = JSON.parse(await pyApi('ai_gen_check_node') || '{}');
        if (nodeCheck.installed) {
            aiGenShowSetupStep('node', 'done', nodeCheck.version);
        } else {
            aiGenShowSetupStep('node', 'error', 'Установите Node.js: https://nodejs.org/ и перезапустите');
            return;
        }
    } else {
        const nodeEl = document.getElementById('aiGenStep_node');
        if (nodeEl) nodeEl.style.display = 'none';
    }

    // Шаг 1: Provider CLI
    await aiGenCheckAndInstallProvider();
}

async function aiGenCheckAndInstallProvider() {
    aiGenShowSetupStep('provider', 'checking');
    const check = JSON.parse(await pyApi('ai_gen_check_provider', GW._aiGenProvider) || '{}');
    if (check.installed) {
        aiGenShowSetupStep('provider', 'done', check.version);
    } else {
        aiGenShowSetupStep('provider', 'installing');
        await pyApi('ai_gen_install_provider', GW._aiGenProvider);
        return; // Цепочка продолжится из колбэка onAiGenSetupProgress
    }

    // Шаг 2: Авторизация
    await aiGenCheckAndLogin();
}

async function aiGenCheckAndLogin() {
    aiGenShowSetupStep('auth', 'checking');
    const authCheck = JSON.parse(await pyApi('ai_gen_check_auth', GW._aiGenProvider) || '{}');
    if (authCheck.logged_in || authCheck.skip_auth) {
        aiGenShowSetupStep('auth', 'done');
        aiGenSetupComplete();
    } else {
        aiGenShowLoginScreen();
    }
}

function aiGenShowLoginScreen() {
    const container = document.getElementById('aiGenStep_auth');
    if (!container) return;
    const info = AI_PROVIDER_INFO[GW._aiGenProvider];
    // Заменяем весь setup-area на экран логина
    const wrapper = container.closest('.ai-gen-wrapper');
    if (!wrapper) return;
    wrapper.querySelector('div[style*="flex:1"]').innerHTML = `
        <div class="ai-gen-login-screen">
            <span class="material-icons-round" style="font-size:56px; color:var(--gold);">
                account_circle
            </span>
            <h3 style="margin:16px 0 8px; color:var(--text-primary);">
                Войдите в аккаунт ${info.name}
            </h3>
            <p style="color:var(--text-tertiary); font-size:13px; max-width:360px; text-align:center;">
                ${GW._aiGenProvider === 'gemini'
                    ? 'Нажмите кнопку ниже. Откроется терминал — выберите "Sign in with Google" и войдите в Google аккаунт.'
                    : `Нажмите кнопку ниже. Откроется браузер — войдите в свой аккаунт (${info.authDesc}).`}
            </p>
            <button class="btn btn-primary" onclick="aiGenDoLogin()"
                style="margin-top:20px; padding:12px 32px; font-size:15px;">
                <span class="material-icons-round" style="font-size:20px; vertical-align:middle;">
                    login
                </span>
                Войти в ${info.name}
            </button>
            <div id="aiGenLoginStatus" style="margin-top:16px; display:none; align-items:center; gap:8px;">
                <div class="ai-gen-typing">
                    <span></span><span></span><span></span>
                </div>
                <span style="color:var(--text-tertiary); font-size:12px;">
                    ${GW._aiGenProvider === 'gemini' ? 'Ожидание входа в терминале...' : 'Ожидание входа в браузере...'}
                </span>
            </div>
            <button class="btn btn-ghost btn-sm" onclick="aiGenLoginBackToProviders()"
                style="margin-top:24px; font-size:12px; color:var(--text-tertiary);">
                <span class="material-icons-round" style="font-size:16px; vertical-align:middle;">arrow_back</span>
                Выбрать другую нейросеть
            </button>
        </div>
    `;
}

async function aiGenDoLogin() {
    await pyApi('ai_gen_start_login', GW._aiGenProvider);
    const statusEl = document.getElementById('aiGenLoginStatus');
    if (statusEl) statusEl.style.display = 'flex';

    GW._aiGenSetupState.loginPollTimer = setInterval(async () => {
        const auth = JSON.parse(await pyApi('ai_gen_poll_auth') || '{}');
        if (auth.logged_in) {
            clearInterval(GW._aiGenSetupState.loginPollTimer);
            aiGenSetupComplete();
        } else if (auth.error) {
            clearInterval(GW._aiGenSetupState.loginPollTimer);
            // Показать ошибку с кнопкой retry
            if (statusEl) {
                statusEl.innerHTML = `
                    <span class="material-icons-round" style="color:var(--error); font-size:18px;">error_outline</span>
                    <span style="color:var(--error); font-size:12px;">${auth.error}</span>
                    <button class="btn btn-primary btn-sm" onclick="aiGenDoLogin()" style="margin-left:8px; font-size:12px;">
                        Попробовать снова
                    </button>
                `;
            }
        }
    }, 3000);
}

// Колбэк из Python (вызывается через evaluate_js)
function onAiGenSetupProgress(component, status, detail) {
    aiGenShowSetupStep(component, status, detail);

    if (component === 'git' && status === 'done') {
        setTimeout(() => aiGenRunSetup(), 500);
    } else if (component === 'provider' && status === 'done') {
        setTimeout(() => aiGenCheckAndLogin(), 500);
    }
}

function aiGenSetupComplete() {
    localStorage.setItem(`aiGenSetupDone_${GW._aiGenProvider}`, 'true');
    const content = document.getElementById('contentArea');
    if (content && content.dataset.page === 'ai_generator') {
        renderAIGeneratorChat(content);
    }
}

function aiGenShowSetupStep(component, status, detail) {
    const el = document.getElementById(`aiGenStep_${component}`);
    if (!el) return;
    const info = AI_PROVIDER_INFO[GW._aiGenProvider];

    const icons = {
        checking: '<span class="ai-gen-spinner"></span>',
        installing: '<span class="ai-gen-spinner"></span>',
        downloading: '<span class="ai-gen-spinner"></span>',
        done: '<span class="material-icons-round" style="color:var(--success);">check_circle</span>',
        error: '<span class="material-icons-round" style="color:var(--danger);">error</span>'
    };

    const labels = {
        git:      { checking: 'Проверяю Git...', downloading: 'Скачиваю Git for Windows...',
                    installing: 'Устанавливаю Git for Windows...', done: 'Git for Windows ✓',
                    error: `Ошибка: ${detail || 'не удалось установить Git'}` },
        node:     { checking: 'Проверяю Node.js...', done: `Node.js ${detail || '✓'}`,
                    error: `Ошибка: ${detail || 'Node.js не найден'}` },
        provider: { checking: `Проверяю ${info.name}...`, downloading: `Скачиваю ${info.name}...`,
                    installing: `Устанавливаю ${info.name}...`, done: `${info.name} ${detail || '✓'}`,
                    error: `Ошибка: ${detail || 'не удалось установить'}` },
        auth:     { checking: 'Проверяю авторизацию...', waiting: 'Ожидание входа...',
                    done: 'Авторизован ✓',
                    error: `Ошибка: ${detail || ''}` },
    };

    const retryBtn = status === 'error' ? `
        <button class="btn btn-ghost btn-sm" onclick="aiGenRunSetup()" style="margin-left:8px; font-size:12px;">
            <span class="material-icons-round" style="font-size:14px; vertical-align:middle;">refresh</span> Повторить
        </button>` : '';

    el.innerHTML = `
        <div style="display:flex; align-items:center; gap:12px; padding:12px 0; flex-wrap:wrap;">
            ${icons[status] || ''}
            <span style="color:${status === 'error' ? 'var(--danger)' : 'var(--text-primary)'}; font-size:14px;">
                ${labels[component]?.[status] || status}
            </span>
            ${retryBtn}
        </div>
    `;
}

// --- Рендер чат-интерфейса ---
// --- GoldWork API: проверка доступа ---
async function fetchGoldworkStatus() {
    try {
        const raw = await pyApi('ai_gen_goldwork_status');
        return JSON.parse(raw || '{}');
    } catch (e) { return { active: false, error: 'parse' }; }
}

function goldworkBannerHtml(st) {
    if (st && st.active) {
        const exp = st.is_admin ? 'бессрочно' : ('до ' + String(st.expires_at || '').slice(0, 10));
        return `<div style="padding:8px 12px;background:rgba(40,180,90,0.12);border-radius:8px;margin:8px 16px;color:var(--text-secondary);font-size:13px;">✅ GoldWork API активен ${exp}</div>`;
    }
    return '';
}

function goldworkNoAccessHtml() {
    return `
    <div style="padding:24px;background:rgba(212,175,55,0.08);border:1px solid rgba(212,175,55,0.3);border-radius:12px;margin:16px;text-align:center;">
        <div style="font-size:18px;color:var(--text-primary);margin-bottom:8px;">🤖 GoldWork API не подключён</div>
        <div style="color:var(--text-secondary);font-size:13px;margin-bottom:16px;">Безлимит Claude/Gemini для сценариев — $60/мес</div>
        <button class="btn btn-gold" onclick="window.open('https://t.me/m/pQPRykd8MzFi','_blank')" style="margin-right:8px;">Оформить</button>
        <button class="btn btn-ghost" onclick="renderAIGenerator(document.getElementById('contentArea'))">Обновить статус</button>
    </div>`;
}

async function renderAIGeneratorChat(container) {
    const pasteKey = navigator.platform.includes('Mac') ? 'Cmd+V' : 'Ctrl+V';

    // GoldWork API провайдер: проверяем доступ перед рендером чата.
    // Активен → зелёный баннер сверху; нет доступа → экран-заглушка вместо чата.
    let goldworkBanner = '';
    if (GW._aiGenProvider === 'goldwork') {
        const st = await fetchGoldworkStatus();
        if (!st || !st.active) {
            container.innerHTML = `
                <div class="ai-gen-wrapper">
                    <div class="ai-gen-header">
                        <div style="display:flex; align-items:center; gap:12px;">
                            <span class="material-icons-round" style="color:var(--gold); font-size:28px;">auto_fix_high</span>
                            <div>
                                <h2 style="margin:0; font-size:18px; color:var(--text-primary);">AI Генератор пресетов</h2>
                                <span style="font-size:12px; color:var(--text-tertiary);">Создавай сценарии через чат с AI</span>
                            </div>
                        </div>
                        <div style="display:flex; gap:6px; align-items:center;">
                            <div class="btn btn-ghost btn-sm" style="padding:0; position:relative; overflow:hidden; min-width:36px; height:36px; display:flex; align-items:center; justify-content:center;">
                                <span class="material-icons-round" style="font-size:18px; pointer-events:none;">smart_toy</span>
                                <select id="aiGenProviderSelect" onchange="aiGenSwitchProvider(this.value)"
                                    style="position:absolute; inset:0; opacity:0; cursor:pointer; width:100%; height:100%;">
                                    <option value="goldwork" ${GW._aiGenProvider === 'goldwork' ? 'selected' : ''}>☁️ GoldWork API</option>
                                    <option value="claude" ${GW._aiGenProvider === 'claude' ? 'selected' : ''}>Claude</option>
                                    <option value="codex" ${GW._aiGenProvider === 'codex' ? 'selected' : ''}>Codex CLI</option>
                                    <option value="gemini" ${GW._aiGenProvider === 'gemini' ? 'selected' : ''}>Gemini</option>
                                    <option value="google_api" ${GW._aiGenProvider === 'google_api' ? 'selected' : ''}>Google AI Studio API</option>
                                </select>
                            </div>
                        </div>
                    </div>
                    ${goldworkNoAccessHtml()}
                </div>
            `;
            return;
        }
        goldworkBanner = goldworkBannerHtml(st);
    }

    container.innerHTML = `
        <div class="ai-gen-wrapper">
            <!-- Заголовок -->
            <div class="ai-gen-header">
                <div style="display:flex; align-items:center; gap:12px;">
                    <span class="material-icons-round" style="color:var(--gold); font-size:28px;">auto_fix_high</span>
                    <div>
                        <h2 style="margin:0; font-size:18px; color:var(--text-primary);">AI Генератор пресетов</h2>
                        <span style="font-size:12px; color:var(--text-tertiary);">Создавай сценарии через чат с AI</span>
                    </div>
                </div>
                <div style="display:flex; gap:6px; align-items:center;">
                    <div class="btn btn-ghost btn-sm" style="padding:0; position:relative; overflow:hidden; min-width:36px; height:36px; display:flex; align-items:center; justify-content:center;">
                        <span class="material-icons-round" style="font-size:18px; pointer-events:none;">smart_toy</span>
                        <select id="aiGenProviderSelect" onchange="aiGenSwitchProvider(this.value)"
                            style="position:absolute; inset:0; opacity:0; cursor:pointer; width:100%; height:100%;">
                            <option value="goldwork" ${GW._aiGenProvider === 'goldwork' ? 'selected' : ''}>☁️ GoldWork API</option>
                            <option value="claude" ${GW._aiGenProvider === 'claude' ? 'selected' : ''}>Claude</option>
                            <option value="codex" ${GW._aiGenProvider === 'codex' ? 'selected' : ''}>Codex CLI</option>
                            <option value="gemini" ${GW._aiGenProvider === 'gemini' ? 'selected' : ''}>Gemini</option>
                            <option value="google_api" ${GW._aiGenProvider === 'google_api' ? 'selected' : ''}>Google AI Studio API</option>
                        </select>
                    </div>
                    <button class="btn btn-ghost btn-sm" onclick="aiGenResetAuth()" title="Сменить аккаунт / переавторизация"
                        style="padding:0; min-width:36px; height:36px; display:flex; align-items:center; justify-content:center;">
                        <span class="material-icons-round" style="font-size:18px;">logout</span>
                    </button>
                    <div class="btn btn-ghost btn-sm" style="padding:0; position:relative; overflow:hidden; min-width:36px; height:36px; display:flex; align-items:center; justify-content:center;">
                        <span class="material-icons-round" style="font-size:18px; pointer-events:none;">tune</span>
                        <select id="aiGenModelSelect" onchange="aiGenSetModel(this.value)"
                            style="position:absolute; inset:0; opacity:0; cursor:pointer; width:100%; height:100%;">
                        </select>
                    </div>
                    <button class="btn btn-ghost btn-sm" onclick="aiGenShowHistory()" title="История диалогов">
                        <span class="material-icons-round" style="font-size:18px;">history</span> История
                    </button>
                    <button class="btn btn-ghost btn-sm" onclick="aiGenNewChat()" title="Новый чат">
                        <span class="material-icons-round" style="font-size:18px;">add</span> Новый
                    </button>
                </div>
            </div>

            ${goldworkBanner}

            <!-- Область чата -->
            <div class="ai-gen-chat" id="aiGenChat">
                <div class="ai-gen-welcome" id="aiGenWelcome">
                    <span class="material-icons-round" style="font-size:48px; color:var(--gold); opacity:0.5;">auto_fix_high</span>
                    <h3 style="color:var(--text-primary); margin:16px 0 8px;">Создай сценарий</h3>
                    <p style="color:var(--text-tertiary); font-size:13px; max-width:400px; text-align:center;">
                        Загрузи видео-референс или опиши нишу. Прикрепляй скрины через ${pasteKey}.
                        AI проанализирует и создаст полный сценарий с промптами.
                    </p>
                    <div style="display:flex; gap:8px; margin-top:16px; flex-wrap:wrap; justify-content:center;">
                        <button class="btn btn-ghost btn-sm" onclick="aiGenQuickAction('Сделай сценарий')">
                            Сделай сценарий
                        </button>
                        <button class="btn btn-ghost btn-sm" onclick="aiGenQuickAction('Проанализируй нишу')">
                            Анализ ниши
                        </button>
                    </div>
                    <div id="aiGenRecentConvs" style="margin-top:24px; width:100%; max-width:420px;"></div>
                </div>
                <div id="aiGenMessages"></div>
            </div>

            <!-- Панель вложений -->
            <div class="ai-gen-attachments" id="aiGenAttachments" style="display:none;"></div>

            <!-- Поле ввода -->
            <div class="ai-gen-input-area">
                <div class="ai-gen-input-row">
                    <button class="btn-icon" onclick="aiGenPickFile()" title="Прикрепить файл">
                        <span class="material-icons-round">attach_file</span>
                    </button>
                    <button class="btn-icon" onclick="aiGenPickVideo()" title="Прикрепить видео">
                        <span class="material-icons-round">videocam</span>
                    </button>
                    <textarea
                        id="aiGenInput"
                        class="ai-gen-textarea"
                        placeholder="Опиши что нужно или вставь скрин (${pasteKey})..."
                        rows="1"
                        onkeydown="aiGenKeyDown(event)"
                        oninput="aiGenAutoResize(this)"
                    ></textarea>
                    <button class="btn-icon ai-gen-send" id="aiGenSendBtn" onclick="aiGenSend()" title="Отправить">
                        <span class="material-icons-round">send</span>
                    </button>
                </div>
                <div id="aiGenUsageBar" class="ai-gen-usage-bar" style="display:none;"></div>
            </div>
        </div>
    `;

    aiGenRenderMessages();
    if (GW._aiGenLastUsage) aiGenRenderUsageBar(GW._aiGenLastUsage);
    document.getElementById('aiGenInput').addEventListener('paste', aiGenHandlePaste);
    // Загрузить список моделей для выбранного провайдера
    aiGenRenderModelSelect();
    // Подгрузить недавние диалоги на welcome-экран
    if (GW._aiGenMessages.length === 0) {
        aiGenLoadRecentList();
    }
}

async function aiGenRenderModelSelect() {
    var select = document.getElementById('aiGenModelSelect');
    if (!select) return;
    var data = JSON.parse(await pyApi('ai_gen_get_models') || '{}');
    var models = data.models || [];
    var selected = data.selected || '';
    var defaultModel = data.default || '';
    var html = '';
    // If there's a default, add "Default" option
    if (defaultModel) {
        html += '<option value=""' + (!selected ? ' selected' : '') + '>По умолчанию (' + defaultModel + ')</option>';
    }
    for (var i = 0; i < models.length; i++) {
        var m = models[i];
        // Skip if same as default (already shown)
        if (m === defaultModel && !selected) continue;
        html += '<option value="' + m + '"' + (m === selected ? ' selected' : '') + '>' + m + '</option>';
    }
    select.innerHTML = html;
}


async function aiGenSetModel(model) {
    await pyApi('ai_gen_set_model', model);
}

// --- Переключение провайдера из dropdown в чате ---
async function aiGenSwitchProvider(provider) {
    if (GW._aiGenStreaming) return;
    GW._aiGenProvider = provider;
    localStorage.setItem('aiGenProvider', provider);
    GW._aiGenMessages = [];
    GW._aiGenSessionId = null;
    GW._aiGenCurrentConvId = null;
    GW._aiGenLastUsage = null;
    pyApi('ai_gen_set_provider', provider);

    const content = document.getElementById('contentArea');
    if (!content) return;

    const setupKey = `aiGenSetupDone_${provider}`;
    const providerInfo = AI_PROVIDER_INFO[provider] || {};

    // HTTP-провайдеры (google_api): источник истины — config на диске,
    // а не localStorage. Всегда спрашиваем бэкенд.
    if (providerInfo.kind === 'http') {
        try {
            const r = await pyApi('ai_gen_check_auth', provider);
            const data = JSON.parse(r || '{}');
            if (data && data.logged_in) {
                localStorage.setItem(setupKey, 'true');
                renderAIGeneratorChat(content);
                return;
            }
        } catch (e) { /* fallthrough */ }
        localStorage.removeItem(setupKey);
        renderAIGeneratorSetup(content);
        return;
    }

    if (localStorage.getItem(setupKey) === 'true') {
        try {
            const r = await pyApi('ai_gen_check_auth', provider);
            const data = JSON.parse(r || '{}');
            if (data && !data.logged_in && !data.skip_auth) {
                localStorage.removeItem(setupKey);
                renderAIGeneratorSetup(content);
                return;
            }
        } catch (e) {
            localStorage.removeItem(setupKey);
            renderAIGeneratorSetup(content);
            return;
        }
        renderAIGeneratorChat(content);
    } else {
        renderAIGeneratorSetup(content);
    }
}

// --- Сброс авторизации текущего провайдера ---
async function aiGenResetAuth() {
    if (GW._aiGenStreaming) return;
    const provider = GW._aiGenProvider || localStorage.getItem('aiGenProvider') || 'claude';

    // Actually logout from provider CLI
    try {
        const r = await pyApi('ai_gen_provider_logout', provider);
        const data = JSON.parse(r || '{}');
        if (data.error) {
            console.warn('Logout error:', data.error);
        }
    } catch (e) {
        console.warn('Logout call failed:', e);
    }

    // Clear local state
    const setupKey = `aiGenSetupDone_${provider}`;
    localStorage.removeItem(setupKey);
    GW._aiGenMessages = [];
    GW._aiGenSessionId = null;
    GW._aiGenCurrentConvId = null;

    // Show setup/login screen
    const content = document.getElementById('contentArea');
    if (content) renderAIGeneratorSetup(content);
}

// --- Экран выбора провайдера (из setup) ---
function aiGenLoginBackToProviders() {
    if (GW._aiGenSetupState.loginPollTimer) {
        clearInterval(GW._aiGenSetupState.loginPollTimer);
        GW._aiGenSetupState.loginPollTimer = null;
    }
    aiGenBackToProviderChoice();
}

function aiGenBackToProviderChoice() {
    const content = document.getElementById('contentArea');
    if (!content) return;
    var html = '<div class="ai-gen-wrapper">';
    html += '<div style="flex:1; display:flex; align-items:center; justify-content:center;">';
    html += '<div style="max-width:480px; text-align:center;">';
    html += '<span class="material-icons-round" style="font-size:64px; color:var(--gold); opacity:0.7;">auto_fix_high</span>';
    html += '<h2 style="color:var(--text-primary); margin:16px 0 24px;">Выберите нейросеть</h2>';
    html += '<div style="display:flex; gap:16px; justify-content:center; flex-wrap:wrap;">';
    var providers = Object.keys(AI_PROVIDER_INFO);
    for (var pi = 0; pi < providers.length; pi++) {
        var pid = providers[pi];
        var pinfo = AI_PROVIDER_INFO[pid];
        var btnClass = GW._aiGenProvider === pid ? 'btn btn-primary' : 'btn btn-ghost';
        html += '<button class="' + btnClass + '" onclick="aiGenSelectProvider(\'' + pid + '\')"';
        html += ' style="flex:1; min-width:120px; padding:20px 16px; flex-direction:column; display:flex; align-items:center; gap:8px; border-radius:12px;">';
        html += '<span class="material-icons-round" style="font-size:32px;">' + pinfo.icon + '</span>';
        html += '<span style="font-size:14px; font-weight:600;">' + pinfo.name + '</span>';
        html += '<span style="font-size:11px; color:var(--text-tertiary);">' + pinfo.authDesc + '</span>';
        html += '</button>';
    }
    html += '</div></div></div></div>';
    content.innerHTML = html;
}

function aiGenSelectProvider(provider) {
    GW._aiGenProvider = provider;
    localStorage.setItem('aiGenProvider', provider);
    pyApi('ai_gen_set_provider', provider);
    const content = document.getElementById('contentArea');
    if (content) renderAIGeneratorSetup(content);
}

async function aiGenLoadRecentList() {
    const container = document.getElementById('aiGenRecentConvs');
    if (!container) return;
    const conversations = JSON.parse(await pyApi('ai_gen_list_conversations') || '[]');
    if (conversations.length === 0) {
        container.innerHTML = '';
        return;
    }
    container.innerHTML = `
        <div style="font-size:12px; color:var(--text-tertiary); margin-bottom:8px; text-align:left;">
            Недавние диалоги
        </div>
        ${conversations.slice(0, 5).map(c => {
            const date = c.updated_at ? new Date(c.updated_at).toLocaleDateString('ru-RU', {
                day: 'numeric', month: 'short'
            }) : '';
            return `
                <div class="ai-gen-recent-item" onclick="aiGenLoadConversation('${c.id}')">
                    <span class="material-icons-round" style="font-size:16px; color:var(--gold); opacity:0.6;">chat</span>
                    <span class="ai-gen-recent-title">${aiGenEscape(c.title)}</span>
                    <span style="font-size:11px; color:var(--text-tertiary); flex-shrink:0;">${date}</span>
                </div>
            `;
        }).join('')}
        ${conversations.length > 5 ? `
            <div style="text-align:center; margin-top:8px;">
                <button class="btn btn-ghost btn-sm" onclick="aiGenShowHistory()" style="font-size:12px;">
                    Все диалоги (${conversations.length})
                </button>
            </div>
        ` : ''}
    `;
}

// --- Cmd+V вставка изображений из буфера ---
async function aiGenHandlePaste(e) {
    const items = e.clipboardData?.items;
    if (!items) return;

    for (const item of items) {
        if (item.type.startsWith('image/')) {
            e.preventDefault();
            const blob = item.getAsFile();
            // Сжимаем до max 1920px (pywebview bridge может не справиться с 4K base64)
            const compressed = await aiGenCompressImage(blob, 1920, 0.85);
            const reader = new FileReader();
            reader.onload = async () => {
                const base64 = reader.result.split(',')[1];
                const tempPath = await pyApi('ai_gen_save_clipboard_image', base64);
                if (tempPath) {
                    GW._aiGenAttachments.push({
                        type: 'image',
                        path: tempPath,
                        preview: reader.result
                    });
                    aiGenRenderAttachments();
                }
            };
            reader.readAsDataURL(compressed);
        }
    }
}

function aiGenCompressImage(blob, maxSize, quality) {
    return new Promise(resolve => {
        const img = new Image();
        img.onload = () => {
            const canvas = document.createElement('canvas');
            let w = img.width, h = img.height;
            if (w > maxSize || h > maxSize) {
                const ratio = Math.min(maxSize / w, maxSize / h);
                w *= ratio; h *= ratio;
            }
            canvas.width = w; canvas.height = h;
            canvas.getContext('2d').drawImage(img, 0, 0, w, h);
            canvas.toBlob(b => resolve(b || blob), 'image/jpeg', quality);
        };
        img.onerror = () => resolve(blob);
        img.src = URL.createObjectURL(blob);
    });
}

// --- Выбор файлов ---
async function aiGenPickFile() {
    const path = await pyApi('ai_gen_pick_file', 'image');
    if (path) {
        GW._aiGenAttachments.push({ type: 'image', path: path, preview: null });
        aiGenRenderAttachments();
    }
}

async function aiGenPickVideo() {
    const path = await pyApi('ai_gen_pick_file', 'video');
    if (path) {
        GW._aiGenAttachments.push({ type: 'video', path: path, preview: null });
        aiGenRenderAttachments();
    }
}

// --- Рендер вложений ---
function aiGenRenderAttachments() {
    const container = document.getElementById('aiGenAttachments');
    if (!container) return;

    if (GW._aiGenAttachments.length === 0) {
        container.style.display = 'none';
        return;
    }
    container.style.display = 'flex';
    container.innerHTML = GW._aiGenAttachments.map((a, i) => `
        <div class="ai-gen-attachment-preview">
            ${a.type === 'image' && a.preview
                ? `<img src="${a.preview}">`
                : `<div style="display:flex;align-items:center;justify-content:center;width:100%;height:100%;font-size:20px;background:var(--bg-surface-3);color:var(--text-tertiary);">
                    <span class="material-icons-round">videocam</span>
                   </div>`}
            <button class="ai-gen-attachment-remove" onclick="aiGenRemoveAttachment(${i})">×</button>
        </div>
    `).join('');
}

function aiGenRemoveAttachment(index) {
    GW._aiGenAttachments.splice(index, 1);
    aiGenRenderAttachments();
}

// --- Таймер "Думает..." ---
function aiGenStartThinkingTimer() {
    aiGenStopThinkingTimer();
    GW._aiGenThinkingStart = Date.now();
    _aiGenUpdateThinkingDisplay();
    GW._aiGenThinkingTimer = setInterval(_aiGenUpdateThinkingDisplay, 1000);
}

function aiGenStopThinkingTimer() {
    if (GW._aiGenThinkingTimer) {
        clearInterval(GW._aiGenThinkingTimer);
        GW._aiGenThinkingTimer = null;
    }
}

function _aiGenUpdateThinkingDisplay() {
    const el = document.getElementById('aiGenThinkingTimer');
    if (!el) return;
    const elapsed = Math.floor((Date.now() - GW._aiGenThinkingStart) / 1000);
    const silent = Math.floor((Date.now() - GW._aiGenLastActivity) / 1000);
    const label = GW._aiGenGotFirstChunk ? 'Пишет' : 'Думает';

    if (!GW._aiGenProcessAlive) {
        el.textContent = `⚠ Процесс остановился`;
        el.style.color = 'var(--danger, #e74c3c)';
    } else if (GW._aiGenCurrentTool) {
        el.textContent = `${label}... ${elapsed}с — ${GW._aiGenCurrentTool}`;
        el.style.color = '';
    } else if (silent > 30) {
        el.textContent = `${label}... ${elapsed}с (обрабатывает запрос)`;
        el.style.color = '';
    } else {
        el.textContent = `${label}... ${elapsed}с`;
        el.style.color = '';
    }
    el.style.display = 'inline';
}

// --- Отправка сообщения ---
async function aiGenSend() {
    const input = document.getElementById('aiGenInput');
    const text = input.value.trim();
    if (!text && GW._aiGenAttachments.length === 0) return;
    if (GW._aiGenStreaming) return;

    // Добавить сообщение юзера в UI
    GW._aiGenMessages.push({
        role: 'user',
        content: text,
        attachments: [...GW._aiGenAttachments]
    });

    // Очистить ввод
    input.value = '';
    aiGenAutoResize(input);
    const attachments = [...GW._aiGenAttachments];
    GW._aiGenAttachments = [];
    aiGenRenderAttachments();

    // Подготовить пустое сообщение AI для стриминга
    GW._aiGenMessages.push({
        role: 'assistant',
        content: '',
        streaming: true
    });
    aiGenRenderMessages();

    // Показать индикатор + запустить таймер
    GW._aiGenStreaming = true;
    GW._aiGenGotFirstChunk = false;
    GW._aiGenLastActivity = Date.now();
    GW._aiGenProcessAlive = true;
    GW._aiGenCurrentTool = '';
    aiGenStartThinkingTimer();
    aiGenUpdateSendButton();
    const provSel = document.getElementById('aiGenProviderSelect');
    if (provSel) provSel.disabled = true;
    const mdlSel = document.getElementById('aiGenModelSelect');
    if (mdlSel) mdlSel.disabled = true;

    // Вызов Python → Claude CLI (стриминг через колбэки)
    const attachmentPaths = attachments.map(a => a.path);
    await pyApi('ai_gen_send_message', text, JSON.stringify(attachmentPaths));
}

// --- Колбэки стриминга (вызываются из Python через evaluate_js) ---

function onAiGenStreamChunk(text) {
    // Фильтруем служебные теги Claude CLI
    text = text.replace(/<waiting for background agents to complete>/g, '');
    text = text.replace(/<[^>]*agent[^>]*>/gi, '');
    if (!text.trim() && !text.includes('\n')) return; // Пустой чанк — пропускаем

    // Обновить время последней активности
    GW._aiGenLastActivity = Date.now();
    GW._aiGenCurrentTool = ''; // Текст пришёл — инструмент завершён
    // Первый реальный текст — переключить таймер на "Пишет..."
    if (!GW._aiGenGotFirstChunk) {
        GW._aiGenGotFirstChunk = true;
        _aiGenUpdateThinkingDisplay();
    }

    const lastMsg = GW._aiGenMessages[GW._aiGenMessages.length - 1];
    if (lastMsg && lastMsg.role === 'assistant') {
        lastMsg.content += text;
        lastMsg._lastChunkTime = Date.now();
    }
    // Обновить только последнее сообщение (не перерендеривать всё)
    const msgEl = document.getElementById('aiGenStreamingMsg');
    if (msgEl) {
        msgEl.innerHTML = aiGenMarkdown(lastMsg.content);
    }
    // Auto-scroll
    const chat = document.getElementById('aiGenChat');
    if (chat) chat.scrollTop = chat.scrollHeight;
}

function onAiGenHeartbeat() {
    GW._aiGenLastActivity = Date.now();
}

function onAiGenProcessAlive(silentSec) {
    GW._aiGenProcessAlive = true;
    // Show thinking duration if AI is silent for >30s
    if (silentSec > 30 && GW._aiGenStreaming) {
        const mins = Math.floor(silentSec / 60);
        const secs = silentSec % 60;
        const timeStr = mins > 0 ? `${mins}м ${secs}с` : `${secs}с`;
        const statusEl = document.getElementById('aiGenStreamStatus');
        if (statusEl) {
            statusEl.textContent = `AI думает... (${timeStr})`;
            statusEl.style.display = 'block';
        }
    }
}

function onAiGenStreamStatus(statusText) {
    GW._aiGenLastActivity = Date.now();
    GW._aiGenCurrentTool = statusText || '';
    const statusEl = document.getElementById('aiGenStreamStatus');
    if (statusEl) {
        statusEl.textContent = statusText;
        statusEl.style.display = 'block';
    }
}

function aiGenFmtNum(n) {
    n = Number(n || 0);
    if (n >= 1_000_000) return (n / 1_000_000).toFixed(2) + 'M';
    if (n >= 1_000) return (n / 1_000).toFixed(1) + 'K';
    return String(n);
}

function aiGenFmtCost(usd) {
    usd = Number(usd || 0);
    if (usd === 0) return '$0';
    if (usd < 0.01) return '<$0.01';
    if (usd < 1) return '$' + usd.toFixed(3);
    return '$' + usd.toFixed(2);
}

function aiGenRenderUsageBar(usage) {
    const bar = document.getElementById('aiGenUsageBar');
    if (!bar || !usage) return;
    const turn = usage.turn || {};
    const session = usage.session || {};
    const prompt = Number(turn.prompt_tokens || 0);
    const limit = Number(usage.context_limit || 1_000_000);
    const pct = Math.min(100, Math.round((prompt / limit) * 100));
    const free = !!usage.free;
    const costPart = free
        ? '<span class="ai-gen-usage-free">FREE (preview)</span>'
        : `≈ ${aiGenFmtCost(session.cost_usd)} за сессию`;
    const tooltip = [
        `Последний ответ:`,
        `  вход: ${Number(turn.prompt_tokens || 0).toLocaleString('ru-RU')} токенов`,
        `  выход: ${Number(turn.output_tokens || 0).toLocaleString('ru-RU')} токенов`,
        `  кэш: ${Number(turn.cached_tokens || 0).toLocaleString('ru-RU')} токенов`,
        `  стоимость: ${free ? 'FREE' : aiGenFmtCost(turn.cost_usd)}`,
        ``,
        `За сессию:`,
        `  вход: ${Number(session.prompt_tokens || 0).toLocaleString('ru-RU')}`,
        `  выход: ${Number(session.output_tokens || 0).toLocaleString('ru-RU')}`,
        `  кэш: ${Number(session.cached_tokens || 0).toLocaleString('ru-RU')}`,
    ].join('\n');
    bar.innerHTML = `
        <span class="material-icons-round">psychology</span>
        <span>${aiGenFmtNum(prompt)} / ${aiGenFmtNum(limit)} · ${pct}%</span>
        <span class="ai-gen-usage-sep">·</span>
        <span>${costPart}</span>
        <span class="ai-gen-usage-model">${usage.model || ''}</span>
    `;
    bar.title = tooltip;
    bar.style.display = 'flex';
}

function onAiGenStreamDone(payload) {
    aiGenStopThinkingTimer();
    GW._aiGenStreaming = false;
    const provSel2 = document.getElementById('aiGenProviderSelect');
    if (provSel2) provSel2.disabled = false;
    const mdlSel2 = document.getElementById('aiGenModelSelect');
    if (mdlSel2) mdlSel2.disabled = false;
    // Backward-compat: CLI providers pass a plain array of files,
    // google_api passes { files, usage }.
    let createdFiles = [];
    let usage = null;
    if (Array.isArray(payload)) {
        createdFiles = payload;
    } else if (payload && typeof payload === 'object') {
        createdFiles = Array.isArray(payload.files) ? payload.files : [];
        usage = payload.usage || null;
    }
    const lastMsg = GW._aiGenMessages[GW._aiGenMessages.length - 1];
    if (lastMsg) {
        lastMsg.streaming = false;
        lastMsg.files = createdFiles;
        if (!lastMsg.content.trim() && lastMsg.files.length > 0) {
            lastMsg.content = '✅ Готово! Файлы создан: ' + lastMsg.files.join(', ');
        }
    }
    if (usage) {
        GW._aiGenLastUsage = usage;
        aiGenRenderUsageBar(usage);
    }
    aiGenRenderMessages();
    aiGenUpdateSendButton();
    aiGenAutoSave();
}

function onAiGenStreamError(error) {
    aiGenStopThinkingTimer();
    GW._aiGenStreaming = false;
    // Normalize error: some backends pass a string, others pass an object.
    if (error && typeof error === 'object') {
        error = error.message || error.error || JSON.stringify(error);
    } else if (typeof error !== 'string') {
        error = String(error == null ? 'Unknown error' : error);
    }
    const provSel2 = document.getElementById('aiGenProviderSelect');
    if (provSel2) provSel2.disabled = false;
    const mdlSel2 = document.getElementById('aiGenModelSelect');
    if (mdlSel2) mdlSel2.disabled = false;
    const lastMsg = GW._aiGenMessages[GW._aiGenMessages.length - 1];
    if (lastMsg && lastMsg.role === 'assistant') {
        // If assistant already has content, add error as separate block
        if (lastMsg.content.trim()) {
            lastMsg.content += `\n\n---\n\n${error}`;
        } else {
            // No content yet — just show error as the message
            lastMsg.content = error;
        }
        lastMsg.streaming = false;
    } else {
        // No assistant message — create one with the error
        GW._aiGenMessages.push({
            role: 'assistant',
            content: error,
            streaming: false
        });
    }
    aiGenRenderMessages();
    aiGenUpdateSendButton();
    // Auto-save so error is preserved in history
    aiGenAutoSave();
}

// --- Кнопка Стоп ---
async function aiGenStop() {
    await pyApi('ai_gen_stop');
    aiGenStopThinkingTimer();
    GW._aiGenStreaming = false;
    const lastMsg = GW._aiGenMessages[GW._aiGenMessages.length - 1];
    if (lastMsg && lastMsg.role === 'assistant') {
        lastMsg.streaming = false;
    }
    aiGenRenderMessages();
    aiGenUpdateSendButton();
}

// --- Сбросить чат (= Новый чат) ---
async function aiGenResetChat() {
    // Сначала убить текущий процесс если стримит
    if (GW._aiGenStreaming) {
        await pyApi('ai_gen_stop');
    }
    GW._aiGenStreaming = false;
    GW._aiGenMessages = [];
    GW._aiGenAttachments = [];
    GW._aiGenSessionId = null;
    await pyApi('ai_gen_reset_chat');
    aiGenUpdateSendButton();
    const content = document.getElementById('contentArea');
    if (content && content.dataset.page === 'ai_generator') {
        renderAIGeneratorChat(content);
    }
}

// --- Переключение кнопки Отправить/Стоп ---
function aiGenUpdateSendButton() {
    const btn = document.getElementById('aiGenSendBtn');
    if (!btn) return;
    if (GW._aiGenStreaming) {
        btn.innerHTML = '<span class="material-icons-round">stop</span>';
        btn.onclick = aiGenStop;
        btn.title = 'Остановить';
        btn.style.color = 'var(--danger)';
    } else {
        btn.innerHTML = '<span class="material-icons-round">send</span>';
        btn.onclick = aiGenSend;
        btn.title = 'Отправить';
        btn.style.color = '';
    }
}

// --- Рендер сообщений ---
function aiGenRenderMessages() {
    const container = document.getElementById('aiGenMessages');
    const welcome = document.getElementById('aiGenWelcome');
    if (!container) return;

    if (GW._aiGenMessages.length > 0 && welcome) welcome.style.display = 'none';

    container.innerHTML = GW._aiGenMessages.map((msg, i) => {
        const isUser = msg.role === 'user';
        const attachHtml = (msg.attachments || []).map(a => {
            if (a.type === 'image' && a.preview) {
                return `<img src="${a.preview}" class="ai-gen-attach-thumb">`;
            }
            if (a.type === 'video') {
                return `<div class="ai-gen-attach-video"><span class="material-icons-round" style="font-size:14px;vertical-align:middle;">videocam</span> ${a.path.split(/[\\/]/).pop()}</div>`;
            }
            return '';
        }).join('');

        // Стримящееся сообщение AI с typing-индикатором и таймером
        if (msg.streaming) {
            return `
                <div class="ai-gen-msg ai-gen-msg-ai">
                    <div class="ai-gen-msg-text" id="aiGenStreamingMsg">${aiGenMarkdown(msg.content)}</div>
                    <div class="ai-gen-stream-status" id="aiGenStreamStatus" style="display:none;
                        font-size:11px; color:var(--text-tertiary); margin-top:4px;"></div>
                    <div class="ai-gen-typing-row" style="display:flex; align-items:center; gap:8px; margin-top:4px;">
                        <div class="ai-gen-typing">
                            <span></span><span></span><span></span>
                        </div>
                        <span id="aiGenThinkingTimer" class="ai-gen-thinking-timer"></span>
                    </div>
                </div>
            `;
        }

        return `
            <div class="ai-gen-msg ${isUser ? 'ai-gen-msg-user' : 'ai-gen-msg-ai'}">
                ${attachHtml}
                <div class="ai-gen-msg-text">${isUser ? aiGenEscape(msg.content) : aiGenMarkdown(msg.content)}</div>
                ${(msg.files || []).length ? `
                    <div class="ai-gen-msg-files">
                        ${msg.files.map(f => `<span class="ai-gen-file-badge">${aiGenEscape(f)}</span>`).join('')}
                    </div>
                ` : ''}
            </div>
        `;
    }).join('');

    // Auto-scroll
    const chat = document.getElementById('aiGenChat');
    if (chat) chat.scrollTop = chat.scrollHeight;
}

function aiGenEscape(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// --- Markdown рендеринг для AI ответов ---
function aiGenMarkdown(text) {
    if (!text) return '';
    let html = text;

    // Экранируем HTML
    html = html.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

    // Блоки кода (```)
    html = html.replace(/```(\w*)\n([\s\S]*?)```/g, (_, lang, code) =>
        `<pre class="ai-gen-code"><code>${code.trim()}</code></pre>`
    );

    // Таблицы
    html = html.replace(/((?:^\|.+\|[ \t]*\n)+)/gm, (tableBlock) => {
        const rows = tableBlock.trim().split('\n').filter(r => r.trim());
        if (rows.length < 2) return tableBlock;
        // Пропускаем separator строку (|---|---|)
        const dataRows = rows.filter(r => !/^\|[\s\-:|]+\|$/.test(r.trim()));
        if (dataRows.length === 0) return tableBlock;
        let t = '<table class="ai-gen-table">';
        dataRows.forEach((row, i) => {
            const cells = row.split('|').slice(1, -1).map(c => c.trim());
            const tag = i === 0 ? 'th' : 'td';
            t += '<tr>' + cells.map(c => `<${tag}>${aiGenInlineMarkdown(c)}</${tag}>`).join('') + '</tr>';
        });
        t += '</table>';
        return t;
    });

    // Разделитель ---
    html = html.replace(/^---+$/gm, '<hr class="ai-gen-hr">');

    // Заголовки
    html = html.replace(/^#### (.+)$/gm, '<h4 class="ai-gen-h">$1</h4>');
    html = html.replace(/^### (.+)$/gm, '<h3 class="ai-gen-h">$1</h3>');
    html = html.replace(/^## (.+)$/gm, '<h2 class="ai-gen-h">$1</h2>');
    html = html.replace(/^# (.+)$/gm, '<h1 class="ai-gen-h">$1</h1>');

    // Цитаты
    html = html.replace(/^&gt; (.+)$/gm, '<blockquote class="ai-gen-quote">$1</blockquote>');
    // Объединяем последовательные blockquote
    html = html.replace(/<\/blockquote>\n<blockquote class="ai-gen-quote">/g, '<br>');

    // Списки (- и *)
    html = html.replace(/((?:^[\-\*] .+\n?)+)/gm, (block) => {
        const items = block.trim().split('\n').map(l => l.replace(/^[\-\*] /, ''));
        return '<ul class="ai-gen-list">' + items.map(i => `<li>${aiGenInlineMarkdown(i)}</li>`).join('') + '</ul>';
    });
    // Нумерованные списки
    html = html.replace(/((?:^\d+\. .+\n?)+)/gm, (block) => {
        const items = block.trim().split('\n').map(l => l.replace(/^\d+\. /, ''));
        return '<ol class="ai-gen-list">' + items.map(i => `<li>${aiGenInlineMarkdown(i)}</li>`).join('') + '</ol>';
    });

    // Inline markdown для оставшегося текста (строки не в блоках)
    html = html.split('\n').map(line => {
        // Пропускаем строки уже обработанные в блоки
        if (line.startsWith('<')) return line;
        return aiGenInlineMarkdown(line);
    }).join('\n');

    // Параграфы: двойной перенос → <p>
    html = html.replace(/\n\n+/g, '</p><p>');
    html = '<p>' + html + '</p>';
    // Убираем пустые <p></p>
    html = html.replace(/<p>\s*<\/p>/g, '');
    // Одинарные переносы внутри параграфов → <br>
    html = html.replace(/([^>])\n([^<])/g, '$1<br>$2');

    return html;
}

function aiGenInlineMarkdown(text) {
    // Inline code
    text = text.replace(/`([^`]+)`/g, '<code class="ai-gen-inline-code">$1</code>');
    // Bold
    text = text.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    // Italic
    text = text.replace(/\*(.+?)\*/g, '<em>$1</em>');
    return text;
}

// --- Enter для отправки, Shift+Enter для новой строки ---
function aiGenKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        aiGenSend();
    }
}

// --- Автоматический resize textarea ---
function aiGenAutoResize(el) {
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 150) + 'px';
}

// --- Быстрые действия ---
function aiGenQuickAction(text) {
    const input = document.getElementById('aiGenInput');
    if (input) input.value = text;
    aiGenSend();
}

// --- Экспорт пресета ---
async function aiGenExportPreset() {
    // Проверяем есть ли вообще чат с контентом
    if (GW._aiGenMessages.length === 0) {
        showToast('Сначала создай сценарий через чат с AI', 'warning');
        return;
    }
    // Проверяем есть ли ответ от AI
    const hasAiResponse = GW._aiGenMessages.some(m => m.role === 'assistant' && m.content && m.content.trim());
    if (!hasAiResponse) {
        showToast('Дождись ответа AI — пока нечего сохранять', 'warning');
        return;
    }
    if (GW._aiGenStreaming) {
        showToast('Дождись завершения генерации', 'warning');
        return;
    }
    showToast('Сохраняю пресет...', 'info');
    const result = JSON.parse(await pyApi('ai_gen_apply_preset') || '{}');
    if (result.success) {
        showToast('Пресет сохранён! Перейди на вкладку Сценарий.', 'success');
        // Обновить кеш пресетов на обеих вкладках
        loadScriptPresetsList();
        loadProjScriptPresetsList();
    } else {
        showToast('Не удалось сохранить: ' + (result.error || 'AI ещё не создал файлы сценария'), 'error');
    }
}

// --- Автосохранение диалога ---
async function aiGenAutoSave() {
    if (GW._aiGenMessages.length === 0) return;
    // Убираем preview (base64) из вложений — они раздувают файл
    const cleanMessages = GW._aiGenMessages.map(m => {
        const clean = { role: m.role, content: m.content };
        if (m.attachments && m.attachments.length > 0) {
            clean.attachments = m.attachments.map(a => ({
                type: a.type,
                path: a.path
            }));
        }
        if (m.files && m.files.length > 0) clean.files = m.files;
        return clean;
    });
    const result = JSON.parse(
        await pyApi('ai_gen_save_conversation', GW._aiGenCurrentConvId || '', JSON.stringify(cleanMessages), '') || '{}'
    );
    if (result.id) {
        GW._aiGenCurrentConvId = result.id;
    }
}

// --- Новый чат (сохранить текущий + очистить) ---
async function aiGenNewChat() {
    if (GW._aiGenStreaming) return;
    // Сохранить текущий диалог если есть
    if (GW._aiGenMessages.length > 0) {
        await aiGenAutoSave();
    }
    // Очистить состояние
    await pyApi('ai_gen_reset_chat');
    GW._aiGenMessages = [];
    GW._aiGenAttachments = [];
    GW._aiGenSessionId = null;
    GW._aiGenCurrentConvId = null;
    GW._aiGenLastUsage = null;
    const content = document.getElementById('contentArea');
    if (content && content.dataset.page === 'ai_generator') {
        renderAIGeneratorChat(content);
    }
}

// --- Показать историю диалогов ---
async function aiGenShowHistory() {
    const wrapper = document.querySelector('.ai-gen-wrapper');
    if (!wrapper) return;

    // Toggle: если панель уже открыта — закрыть
    let panel = document.getElementById('aiGenHistoryPanel');
    if (panel) {
        panel.remove();
        return;
    }

    const conversations = JSON.parse(await pyApi('ai_gen_list_conversations') || '[]');

    panel = document.createElement('div');
    panel.id = 'aiGenHistoryPanel';
    panel.className = 'ai-gen-history-panel';

    if (conversations.length === 0) {
        panel.innerHTML = `
            <div class="ai-gen-history-header">
                <span style="font-weight:600; color:var(--text-primary);">История диалогов</span>
                <button class="btn-icon" onclick="document.getElementById('aiGenHistoryPanel').remove()" title="Закрыть">
                    <span class="material-icons-round" style="font-size:20px;">close</span>
                </button>
            </div>
            <div style="padding:40px 20px; text-align:center; color:var(--text-tertiary); font-size:13px;">
                <span class="material-icons-round" style="font-size:36px; opacity:0.3; display:block; margin-bottom:12px;">history</span>
                Пока нет сохранённых диалогов.<br>Начни чат — он сохранится автоматически.
            </div>
        `;
    } else {
        panel.innerHTML = `
            <div class="ai-gen-history-header">
                <span style="font-weight:600; color:var(--text-primary);">История диалогов</span>
                <button class="btn-icon" onclick="document.getElementById('aiGenHistoryPanel').remove()" title="Закрыть">
                    <span class="material-icons-round" style="font-size:20px;">close</span>
                </button>
            </div>
            <div class="ai-gen-history-list">
                ${conversations.map(c => {
                    const date = c.updated_at ? new Date(c.updated_at).toLocaleDateString('ru-RU', {
                        day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'
                    }) : '';
                    const isActive = c.id === GW._aiGenCurrentConvId;
                    return `
                        <div class="ai-gen-history-item ${isActive ? 'active' : ''}" onclick="aiGenLoadConversation('${c.id}')">
                            <div class="ai-gen-history-item-content">
                                <div class="ai-gen-history-title">${aiGenEscape(c.title)}</div>
                                <div class="ai-gen-history-meta">
                                    <span>${c.message_count} сообщ.</span>
                                    <span>${date}</span>
                                </div>
                            </div>
                            <button class="btn-icon ai-gen-history-delete" onclick="event.stopPropagation(); aiGenDeleteConversation('${c.id}')" title="Удалить">
                                <span class="material-icons-round" style="font-size:16px;">delete_outline</span>
                            </button>
                        </div>
                    `;
                }).join('')}
            </div>
        `;
    }

    wrapper.style.position = 'relative';
    wrapper.appendChild(panel);
}

// --- Загрузить диалог ---
async function aiGenLoadConversation(convId) {
    if (GW._aiGenStreaming) return;

    // Сохранить текущий диалог если есть
    if (GW._aiGenMessages.length > 0 && GW._aiGenCurrentConvId !== convId) {
        await aiGenAutoSave();
    }

    const data = JSON.parse(await pyApi('ai_gen_load_conversation', convId) || '{}');
    if (data.error) {
        showToast('Ошибка: ' + data.error, 'error');
        return;
    }

    GW._aiGenCurrentConvId = data.id;
    GW._aiGenSessionId = data.session_id;
    GW._aiGenMessages = (data.messages || []).map(m => ({
        role: m.role,
        content: m.content,
        attachments: m.attachments || [],
        files: m.files || [],
        streaming: false
    }));
    GW._aiGenAttachments = [];

    // Убрать панель истории и перерендерить
    const panel = document.getElementById('aiGenHistoryPanel');
    if (panel) panel.remove();
    aiGenRenderMessages();

    showToast('Диалог загружен', 'success');
}

// --- Удалить диалог ---
async function aiGenDeleteConversation(convId) {
    const result = JSON.parse(await pyApi('ai_gen_delete_conversation', convId) || '{}');
    if (result.success) {
        // Если удалили текущий — сбросить
        if (convId === GW._aiGenCurrentConvId) {
            GW._aiGenCurrentConvId = null;
        }
        // Обновить панель
        aiGenShowHistory(); // Закроет
        setTimeout(() => aiGenShowHistory(), 50); // Откроет заново с обновлённым списком
    }
}
