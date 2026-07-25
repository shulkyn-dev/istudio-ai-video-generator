/* ================================
   GoldWork Studio -- Clone Wizard JS
   State machine, API calls, progress updates.
   Embedded in main window as a page section.
   Uses global pyApi() and showToast() from app.js.
================================ */

window.CloneWizard = (function() {
    'use strict';

    // ========== WIZARD STATE ==========

    const PHASE_TRANSITION_MS = 300;

    const wizardState = {
        currentPhase: 1,
        phases: [
            { id: 1, status: 'active',  data: { url: '', videoId: '', language: '', valid: false, mode: 'url', filePath: '', aspectRatio: '16:9' } },
            { id: 2, status: 'pending', data: { frames: [] } },
            { id: 3, status: 'pending', data: {
                duration: 5, language: 'ru',
                imageGen: 'banana_gem_pix_2', useVeo: false, veoModelTier: 'lite', veoStartFrame: false, genMode: 'normal',
                sequentialImages: false, pairedVeoFrames: false,
                whiskReferences: { subject: [], scene: [], style: [] },
                ttsEnabled: true, voice: 'edge_tts', voiceName: 'ru-RU-DmitryNeural', edgeLocale: 'ru-RU', voicerTemplate: '', yoyoTemplate: '', voicerMat3uVoice: '', elevenlabsWebVoiceId: '',
                musicTrack: 'None', musicVol: 0.10, dualAudio: false,
                quality: 'standard', kenBurns: false, fadeTransitions: false,
                subtitlesEnabled: false,
                sceneMode: 'default',
                sceneCustomType: 'count',
                sceneCustomValue: 5,
            } },
            { id: 4, status: 'pending', data: { styleDescription: '' } },
            { id: 5, status: 'pending', data: { scenes: [], totalScenes: 0, estimatedDuration: 0 } },
            { id: 6, status: 'pending', data: { progress: {} } },
            { id: 7, status: 'pending', data: { outputPath: '', projectDir: '' } }
        ],
        generating: false,
        generationInterval: null,
        restored: false,
        autoAdvance: false
    };

    let _urlValidateTimeout = null;
    let _urlValidating = false;  // guard: prevents concurrent validateUrl calls

    function getPhase(n) {
        return wizardState.phases[n - 1];
    }

    // ========== UTILITY ==========

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    function truncateUrl(url, maxLen) {
        if (url.length <= maxLen) return url;
        return url.substring(0, maxLen - 3) + '...';
    }

    // ========== CONSOLE LOG ==========

    function logToConsole(msg, type) {
        const timestamp = new Date().toLocaleTimeString('en-US', { hour12: false });

        // Log to main window console (hidden on clone page, but keeps history)
        const body = document.getElementById('consoleBody');
        if (body) {
            const line = document.createElement('div');
            line.className = 'console-line' + (type ? ' ' + type : '');
            line.textContent = `[${timestamp}] [Clone] ${msg}`;
            body.appendChild(line);
            body.scrollTop = body.scrollHeight;
        }

        // Log to embedded clone console (always, accumulates across phases)
        const genBody = document.getElementById('genConsoleBody');
        if (genBody) {
            const genLine = document.createElement('div');
            genLine.className = 'console-line' + (type ? ' ' + type : '');
            genLine.textContent = `[${timestamp}] ${msg}`;
            genBody.appendChild(genLine);
            genBody.scrollTop = genBody.scrollHeight;
        }
    }

    // ========== INLINE PHASE ERRORS ==========

    function showPhaseError(errorElId, message) {
        const errorEl = document.getElementById(errorElId);
        if (!errorEl) return;
        errorEl.classList.remove('hidden');
        const msgEl = errorEl.querySelector('.inline-error-message');
        if (msgEl) msgEl.textContent = message;
        logToConsole(`Ошибка: ${message}`, 'error');
    }

    // ========== PHASE NAVIGATION ==========

    async function goNext() {
        const current = wizardState.currentPhase;
        if (!canGoNext()) return;

        // Clear restored flag — user is explicitly navigating forward
        wizardState.restored = false;

        getPhase(current).status = 'completed';

        // Auto-save session on every phase transition
        await autoSaveSession();

        const next = current + 1;
        if (next > 7) return;

        goToPhase(next, 'forward');

        setTimeout(() => {
            triggerPhaseEntry(next);
        }, PHASE_TRANSITION_MS + 50);
    }

    function goBack() {
        const current = wizardState.currentPhase;
        if (current <= 1) return;

        if (wizardState.generating) {
            showToast('Нельзя вернуться во время генерации', 'warning');
            return;
        }

        // Clear restored flag — user is explicitly navigating back
        wizardState.restored = false;

        // Disable auto-advance — user took manual control
        wizardState.autoAdvance = false;
        const autoToggle = document.getElementById('cloneAutoAdvance');
        if (autoToggle) {
            autoToggle.classList.remove('active');
            autoToggle.setAttribute('aria-checked', 'false');
        }

        goToPhase(current - 1, 'back');
    }

    function tryAutoAdvance() {
        if (!wizardState.autoAdvance) return;
        if (wizardState.currentPhase >= 7) return;
        setTimeout(() => {
            if (canGoNext()) goNext();
        }, 500);
    }

    function goToPhase(n, direction) {
        if (n < 1 || n > 7) return;

        const oldPhase = wizardState.currentPhase;
        wizardState.currentPhase = n;
        getPhase(n).status = 'active';

        if (direction) {
            transitionPhase(oldPhase, n, direction);
        } else {
            document.querySelectorAll('.wizard-phase').forEach(el => {
                el.classList.remove('active', 'phase-enter-forward', 'phase-enter-back',
                    'phase-exit-forward', 'phase-exit-back');
            });
            const target = document.getElementById(`phase-${n}`);
            if (target) target.classList.add('active');
        }

        updateStepper();
        updateFooter();
    }

    function canGoNext() {
        const phase = wizardState.currentPhase;
        switch (phase) {
            case 1: return getPhase(1).data.valid;
            case 2: return getPhase(2).data.frames.length > 0;
            case 3: return getPhase(3).data.duration >= 1 && getPhase(3).data.duration <= 120;
            case 4: return getPhase(4).data.styleDescription.trim().length > 0;
            case 5: return getPhase(5).data.scenes.length > 0;
            case 6: return !wizardState.generating;
            case 7: return false;
            default: return false;
        }
    }

    function updateStepper() {
        const items = document.querySelectorAll('.stepper-item[data-step]');
        items.forEach(item => {
            const step = parseInt(item.dataset.step);
            const phaseData = getPhase(step);
            item.classList.remove('active', 'completed');
            if (step === wizardState.currentPhase) {
                item.classList.add('active');
            } else if (phaseData.status === 'completed') {
                item.classList.add('completed');
            }
        });
    }

    function updateFooter() {
        const phase = wizardState.currentPhase;
        const backBtn = document.getElementById('btn-back');
        const nextBtn = document.getElementById('btn-next');
        if (!backBtn || !nextBtn) return;

        if (phase <= 1 || wizardState.generating) {
            backBtn.style.visibility = 'hidden';
        } else {
            backBtn.style.visibility = 'visible';
        }

        if (phase >= 6) {
            nextBtn.style.display = 'none';
        } else {
            nextBtn.style.display = '';
            nextBtn.disabled = !canGoNext();

            if (phase === 3) {
                nextBtn.innerHTML = 'Анализ стиля <span class="material-icons-round">arrow_forward</span>';
            } else if (phase === 5) {
                nextBtn.innerHTML = 'Генерация <span class="material-icons-round">arrow_forward</span>';
            } else {
                nextBtn.innerHTML = 'Далее <span class="material-icons-round">arrow_forward</span>';
            }
        }
    }

    // ========== PHASE TRANSITIONS (ANIMATIONS) ==========

    function transitionPhase(from, to, direction) {
        const fromEl = document.getElementById(`phase-${from}`);
        const toEl = document.getElementById(`phase-${to}`);
        if (!fromEl || !toEl) return;

        const isForward = direction === 'forward';
        fromEl.classList.add(isForward ? 'phase-exit-forward' : 'phase-exit-back');

        setTimeout(() => {
            fromEl.classList.remove('active', 'phase-exit-forward', 'phase-exit-back');
            toEl.classList.add('active', isForward ? 'phase-enter-forward' : 'phase-enter-back');

            setTimeout(() => {
                toEl.classList.remove('phase-enter-forward', 'phase-enter-back');
            }, PHASE_TRANSITION_MS);

            const header = toEl.querySelector('.phase-header');
            if (header) header.focus();
        }, PHASE_TRANSITION_MS);
    }

    // ========== AUTO-ACTIONS ON PHASE ENTRY ==========

    /**
     * Restore phase DOM from already-loaded state data (for session restore).
     * Returns true if phase data was restored and action can be skipped.
     */
    function tryRestorePhaseFromState(phase) {
        switch (phase) {
            case 2: {
                const frames = getPhase(2).data.frames;
                if (frames && frames.length > 0) {
                    // Check if file mode -- use showPreExtractedFrames which has onerror guards
                    if (getPhase(1).data.mode === 'file') {
                        showPreExtractedFrames();
                        logToConsole('Восстановлено ' + frames.length + ' кадров из сессии (файл)');
                        return true;
                    }
                    // URL mode -- render frames with onerror guard (consistent with extractFrames)
                    const gridEl = document.getElementById('thumbnailGrid');
                    const progressEl = document.getElementById('downloadProgress');
                    const completeEl = document.getElementById('downloadComplete');
                    if (progressEl) progressEl.classList.add('hidden');
                    if (completeEl) completeEl.classList.remove('hidden');
                    const cards = gridEl ? gridEl.querySelectorAll('.thumbnail-card') : [];
                    let loadedCount = 0;
                    let failedCount = 0;
                    const totalFrames = frames.length;
                    frames.forEach((framePath, idx) => {
                        if (idx < cards.length) {
                            const card = cards[idx];
                            const img = card.querySelector('.thumbnail-image');
                            if (img) {
                                img.src = framePath.startsWith('data:') ? framePath : (framePath.startsWith('file://') ? framePath : `file://${framePath}`);
                                img.onload = () => {
                                    card.classList.remove('skeleton');
                                    card.classList.add('loaded');
                                    loadedCount++;
                                    if (loadedCount === totalFrames && failedCount === 0) {
                                        document.getElementById('btn-next').disabled = false;
                                    }
                                };
                                img.onerror = () => {
                                    card.classList.remove('skeleton');
                                    card.classList.add('error');
                                    failedCount++;
                                    showPhaseError('phase2Error', 'Не удалось загрузить ' + failedCount + ' кадр(ов)');
                                };
                            }
                        }
                    });
                    logToConsole('Восстановлено ' + frames.length + ' кадров из сессии');
                    return true;
                }
                return false;
            }
            case 4: {
                const desc = getPhase(4).data.styleDescription;
                if (desc && desc.trim().length > 0) {
                    const loadingEl = document.getElementById('styleLoading');
                    const resultEl = document.getElementById('styleResult');
                    if (loadingEl) loadingEl.classList.add('hidden');
                    if (resultEl) resultEl.classList.remove('hidden');
                    const textarea = document.getElementById('styleTextarea');
                    if (textarea) textarea.value = desc;
                    // Render frame previews
                    const frames = getPhase(2).data.frames;
                    for (let i = 0; i < 3; i++) {
                        const img = document.getElementById(`framePreview${i + 1}`);
                        if (img && frames[i]) {
                            img.src = frames[i].startsWith('file://') ? frames[i] : `file://${frames[i]}`;
                        }
                    }
                    document.getElementById('btn-next').disabled = false;
                    logToConsole('Стиль восстановлен из сессии');
                    return true;
                }
                return false;
            }
            case 5: {
                const scenes = getPhase(5).data.scenes;
                if (scenes && scenes.length > 0) {
                    const loadingEl = document.getElementById('scriptLoading');
                    const sceneListEl = document.getElementById('sceneList');
                    const summaryBar = document.getElementById('sceneSummaryBar');
                    if (loadingEl) loadingEl.classList.add('hidden');
                    if (sceneListEl) sceneListEl.classList.remove('hidden');
                    if (summaryBar) summaryBar.classList.remove('hidden');
                    renderSceneCards(scenes);
                    const totalEl = document.getElementById('totalScenes');
                    if (totalEl) totalEl.textContent = scenes.length;
                    const estSec = getPhase(5).data.estimatedDuration || 0;
                    const estMin = Math.floor(estSec / 60);
                    const estRemSec = estSec % 60;
                    const durEl = document.getElementById('estDuration');
                    if (durEl) durEl.textContent = `~${estMin}мин ${String(estRemSec).padStart(2, '0')}сек`;
                    document.getElementById('btn-next').disabled = false;
                    logToConsole(`Восстановлено ${scenes.length} сцен из сессии`);
                    return true;
                }
                return false;
            }
            default:
                return false;
        }
    }

    function triggerPhaseEntry(phase) {
        // If session was just restored and phase data exists — render without re-running
        if (wizardState.restored && tryRestorePhaseFromState(phase)) {
            return;
        }

        switch (phase) {
            case 2:
                if (getPhase(1).data.mode === 'file') {
                    showPreExtractedFrames();
                } else {
                    extractFrames();
                }
                break;
            case 3:
                // Show format badge in Phase 3 (D-11: display only, no toggle)
                (function() {
                    const aspectRatio = getPhase(1).data.aspectRatio || '16:9';
                    const formatBadgeEl = document.getElementById('cloneFormatBadge');
                    if (formatBadgeEl) {
                        formatBadgeEl.textContent = aspectRatio === '9:16' ? 'Вертикальное (9:16)' : 'Горизонтальное (16:9)';
                        formatBadgeEl.classList.remove('hidden');
                    }
                })();
                break;
            case 4: analyzeStyle(); break;
            case 5: generateScript(); break;
            case 6: startGeneration(); break;
            case 7: assembleVideo(); break;
        }
    }

    // ========== PHASE 1: URL INPUT ==========

    /** Set URL validation state on both statusEl and parent .url-input-group
     *  so CSS selectors like .url-input-group.validating work correctly. */
    function setUrlState(state) {
        const statusEl = document.getElementById('urlStatus');
        const groupEl = statusEl ? statusEl.closest('.url-input-group') : null;
        // Update statusEl class
        statusEl.className = 'url-input-status' + (state ? ' ' + state : '');
        // Mirror validation state on parent group for CSS icon visibility
        if (groupEl) {
            groupEl.classList.remove('validating', 'valid', 'error');
            if (state) groupEl.classList.add(state);
        }
    }

    async function validateUrl() {
        // Guard: prevent concurrent/duplicate calls (paste+input, enter+input)
        if (_urlValidating) return;
        _urlValidating = true;

        const input = document.getElementById('urlInput');
        const errorEl = document.getElementById('urlError');
        const shortsEl = document.getElementById('shortsWarning');
        const badgeEl = document.getElementById('languageBadge');
        const nextBtn = document.getElementById('btn-next');

        const url = (input.value || '').trim();

        setUrlState('');
        errorEl.textContent = '';
        shortsEl.classList.add('hidden');
        badgeEl.classList.add('hidden');
        getPhase(1).data.valid = false;
        nextBtn.disabled = true;

        if (!url) { _urlValidating = false; return; }

        setUrlState('validating');
        logToConsole('Проверка URL...');

        try {
            const raw = await pyApi('clone_validate_youtube_url', url);
            if (!raw) {
                setUrlState('error');
                errorEl.textContent = 'Ошибка соединения';
                return;
            }

            let result;
            try {
                result = typeof raw === 'string' ? JSON.parse(raw) : raw;
            } catch {
                setUrlState('error');
                errorEl.textContent = 'Некорректный ответ';
                return;
            }

            if (result.is_shorts) {
                setUrlState('error');
                shortsEl.classList.remove('hidden');
                return;
            }

            if (!result.valid) {
                setUrlState('error');
                errorEl.textContent = result.error || 'Неверная ссылка';
                return;
            }

            setUrlState('valid');
            getPhase(1).data.url = url;
            getPhase(1).data.videoId = result.video_id;
            getPhase(1).data.language = result.language || '';
            getPhase(1).data.valid = true;

            if (result.language) showLanguageBadge(result.language);
            nextBtn.disabled = false;
            logToConsole(`URL проверен: ${result.video_id} (${result.language})`);
            await autoSaveSession();
        } finally {
            _urlValidating = false;
        }
    }

    function showLanguageBadge(langCode) {
        const badgeEl = document.getElementById('languageBadge');
        const flagEl = document.getElementById('langFlag');
        const nameEl = document.getElementById('langName');

        const langNames = {
            'ru': 'Русский', 'en': 'Английский', 'es': 'Испанский',
            'de': 'Немецкий', 'fr': 'Французский', 'pt': 'Португальский',
            'zh': 'Китайский', 'ja': 'Японский', 'ko': 'Корейский',
            'ar': 'Арабский', 'hi': 'Хинди'
        };
        const langFlags = {
            'ru': '\uD83C\uDDF7\uD83C\uDDFA', 'en': '\uD83C\uDDFA\uD83C\uDDF8',
            'es': '\uD83C\uDDEA\uD83C\uDDF8', 'de': '\uD83C\uDDE9\uD83C\uDDEA',
            'fr': '\uD83C\uDDEB\uD83C\uDDF7', 'pt': '\uD83C\uDDE7\uD83C\uDDF7',
            'zh': '\uD83C\uDDE8\uD83C\uDDF3', 'ja': '\uD83C\uDDEF\uD83C\uDDF5',
            'ko': '\uD83C\uDDF0\uD83C\uDDF7', 'ar': '\uD83C\uDDF8\uD83C\uDDE6',
            'hi': '\uD83C\uDDEE\uD83C\uDDF3'
        };

        flagEl.textContent = langFlags[langCode] || '';
        nameEl.textContent = langNames[langCode] || langCode;
        badgeEl.classList.remove('hidden');
    }

    function onUrlInput() {
        clearTimeout(_urlValidateTimeout);
        _urlValidateTimeout = setTimeout(() => {
            validateUrl();
        }, 600);
    }

    // ========== PHASE 1: FILE UPLOAD ==========

    function setInputMode(mode) {
        getPhase(1).data.mode = mode;
        getPhase(1).data.valid = false;
        document.getElementById('btn-next').disabled = true;

        // Toggle tab active state
        document.getElementById('clone-mode-url').classList.toggle('active', mode === 'url');
        document.getElementById('clone-mode-file').classList.toggle('active', mode === 'file');
        document.getElementById('clone-mode-url').setAttribute('aria-selected', mode === 'url');
        document.getElementById('clone-mode-file').setAttribute('aria-selected', mode === 'file');

        // Toggle content visibility
        document.getElementById('clone-url-content').classList.toggle('hidden', mode !== 'url');
        document.getElementById('clone-file-content').classList.toggle('hidden', mode !== 'file');

        // If switching back to URL mode and URL was already validated, restore valid state
        if (mode === 'url' && getPhase(1).data.url && getPhase(1).data.videoId) {
            getPhase(1).data.valid = true;
            document.getElementById('btn-next').disabled = false;
        }
        // If switching to file mode and file was already processed, restore valid state
        if (mode === 'file' && getPhase(1).data.filePath && getPhase(2).data.frames.length > 0) {
            getPhase(1).data.valid = true;
            document.getElementById('btn-next').disabled = false;
        }
    }

    async function selectVideoFile() {
        const errorEl = document.getElementById('fileError');
        const selectedEl = document.getElementById('fileSelectedInfo');
        const processingEl = document.getElementById('fileProcessing');
        errorEl.classList.add('hidden');
        errorEl.textContent = '';
        errorEl.style.color = '';  // Reset warning color

        const raw = await pyApi('clone_select_video_file');
        if (!raw) return;

        let result;
        try { result = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch { return; }

        if (!result.path) return;  // User cancelled dialog

        const filePath = result.path;
        const fileName = filePath.split(/[\\/]/).pop();

        // Show selected file
        document.getElementById('fileSelectedName').textContent = fileName;
        selectedEl.classList.remove('hidden');

        // Start processing -- D-07: show Whisper download hint
        processingEl.classList.remove('hidden');
        document.getElementById('fileProcessingText').textContent =
            'Извлечение кадров и транскрипция... При первом запуске модель Whisper скачивается (~250MB)';
        logToConsole('Обработка файла: ' + fileName);

        const raw2 = await pyApi('clone_process_local_file', filePath);
        processingEl.classList.add('hidden');

        if (!raw2) {
            errorEl.textContent = 'Ошибка соединения';
            errorEl.classList.remove('hidden');
            return;
        }

        let result2;
        try { result2 = typeof raw2 === 'string' ? JSON.parse(raw2) : raw2; } catch {
            errorEl.textContent = 'Некорректный ответ';
            errorEl.classList.remove('hidden');
            return;
        }

        if (result2.error) {
            errorEl.textContent = result2.error;
            errorEl.classList.remove('hidden');
            return;
        }

        // Show warning (non-blocking, e.g. Whisper unavailable)
        if (result2.warning) {
            errorEl.textContent = result2.warning;
            errorEl.style.color = 'var(--warning, #f0ad4e)';
            errorEl.classList.remove('hidden');
        }

        // Success -- store data (explicitly set mode to 'file' as safety net)
        getPhase(1).data.mode = 'file';
        getPhase(1).data.filePath = filePath;
        getPhase(1).data.valid = true;
        getPhase(1).data.aspectRatio = result2.aspect_ratio || '16:9';

        // Show language badge if language detected
        if (result2.language) {
            const langBadge = document.getElementById('fileLangBadge');
            const langFlag = document.getElementById('fileLangFlag');
            const langName = document.getElementById('fileLangName');
            const langNames = {
                'ru': 'Русский', 'en': 'Английский', 'es': 'Испанский',
                'de': 'Немецкий', 'fr': 'Французский', 'pt': 'Португальский',
                'zh': 'Китайский', 'ja': 'Японский', 'ko': 'Корейский',
                'ar': 'Арабский', 'hi': 'Хинди'
            };
            const langFlags = {
                'ru': '\uD83C\uDDF7\uD83C\uDDFA', 'en': '\uD83C\uDDFA\uD83C\uDDF8',
                'es': '\uD83C\uDDEA\uD83C\uDDF8', 'de': '\uD83C\uDDE9\uD83C\uDDEA',
                'fr': '\uD83C\uDDEB\uD83C\uDDF7', 'pt': '\uD83C\uDDE7\uD83C\uDDF7',
                'zh': '\uD83C\uDDE8\uD83C\uDDF3', 'ja': '\uD83C\uDDEF\uD83C\uDDF5',
                'ko': '\uD83C\uDDF0\uD83C\uDDF7', 'ar': '\uD83C\uDDF8\uD83C\uDDE6',
                'hi': '\uD83C\uDDEE\uD83C\uDDF3'
            };
            if (langFlag) langFlag.textContent = langFlags[result2.language] || '';
            if (langName) langName.textContent = langNames[result2.language] || result2.language;
            if (langBadge) langBadge.classList.remove('hidden');
        }

        // Show format badge
        if (result2.aspect_ratio) {
            const formatBadge = document.getElementById('fileFormatBadge');
            document.getElementById('fileFormatText').textContent =
                result2.aspect_ratio === '9:16' ? 'Вертикальное (9:16)' : 'Горизонтальное (16:9)';
            formatBadge.classList.remove('hidden');
        }

        // Store frames for Phase 2 (skip download step)
        getPhase(2).data.frames = result2.frames || [];

        document.getElementById('btn-next').disabled = false;
        logToConsole('Файл обработан: ' + (result2.frames ? result2.frames.length : 0) + ' кадров, формат ' + (result2.aspect_ratio || '16:9'));
        await autoSaveSession();
    }

    // ========== PHASE 2: AUTO REFERENCES ==========

    async function extractFrames() {
        // Safety: if in file mode, redirect to showPreExtractedFrames
        if (getPhase(1).data.mode === 'file') {
            showPreExtractedFrames();
            return;
        }

        const progressEl = document.getElementById('downloadProgress');
        const completeEl = document.getElementById('downloadComplete');
        const gridEl = document.getElementById('thumbnailGrid');
        const errorEl = document.getElementById('phase2Error');

        progressEl.classList.remove('hidden');
        completeEl.classList.add('hidden');
        errorEl.classList.add('hidden');
        resetThumbnailCards();

        const textEl = document.getElementById('downloadText');
        textEl.textContent = 'Скачивание первой минуты...';
        // No intermediate progress available — show indeterminate bar
        const dlFill = document.getElementById('downloadProgressFill');
        const dlPct = document.getElementById('downloadPercent');
        if (dlFill) { dlFill.style.width = '100%'; dlFill.classList.add('progress-fill--shimmer'); }
        if (dlPct) dlPct.textContent = '';
        logToConsole('Извлечение референсных кадров...');

        const url = getPhase(1).data.url;
        const raw = await pyApi('clone_extract_reference_frames', url);

        if (!raw) {
            showPhaseError('phase2Error', 'Ошибка соединения');
            progressEl.classList.add('hidden');
            return;
        }

        let result;
        try {
            result = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch {
            showPhaseError('phase2Error', 'Некорректный ответ');
            progressEl.classList.add('hidden');
            return;
        }

        if (result.error) {
            showPhaseError('phase2Error', result.error);
            progressEl.classList.add('hidden');
            return;
        }

        const frames = result.frames || [];
        if (frames.length === 0) {
            showPhaseError('phase2Error', 'Кадры не извлечены');
            progressEl.classList.add('hidden');
            return;
        }

        getPhase(2).data.frames = frames;
        progressEl.classList.add('hidden');
        completeEl.classList.remove('hidden');

        let loadedCount = 0;
        let failedCount = 0;
        const totalFrames = frames.length;
        document.getElementById('btn-next').disabled = true;

        const cards = gridEl.querySelectorAll('.thumbnail-card');
        frames.forEach((framePath, idx) => {
            if (idx < cards.length) {
                const card = cards[idx];
                const img = card.querySelector('.thumbnail-image');
                img.src = framePath.startsWith('data:') ? framePath : (framePath.startsWith('file://') ? framePath : `file://${framePath}`);
                img.onload = () => {
                    card.classList.remove('skeleton');
                    card.classList.add('loaded');
                    loadedCount++;
                    if (loadedCount === totalFrames && failedCount === 0) {
                        document.getElementById('btn-next').disabled = false;
                    }
                };
                img.onerror = () => {
                    card.classList.remove('skeleton');
                    card.classList.add('error');
                    failedCount++;
                    showPhaseError('phase2Error',
                        failedCount === 1
                            ? 'Не удалось загрузить кадр. Проверьте VPN/сеть.'
                            : `Не удалось загрузить ${failedCount} кадр(ов). Проверьте VPN/сеть.`
                    );
                };
            }
        });
        logToConsole(`Извлечено ${frames.length} кадров`);
        await autoSaveSession();
    }

    function retryPhase2() {
        if (getPhase(1).data.mode === 'file') {
            showPreExtractedFrames();
        } else {
            extractFrames();
        }
    }

    function showPreExtractedFrames() {
        // Frames already extracted in Phase 1 (file mode)
        const frames = getPhase(2).data.frames;
        if (!frames || frames.length === 0) {
            showPhaseError('phase2Error', 'Кадры не найдены. Вернитесь и выберите файл заново.');
            return;
        }

        const progressEl = document.getElementById('downloadProgress');
        const completeEl = document.getElementById('downloadComplete');
        const gridEl = document.getElementById('thumbnailGrid');

        progressEl.classList.add('hidden');
        completeEl.classList.remove('hidden');
        resetThumbnailCards();

        let loadedCount = 0;
        let failedCount = 0;
        const totalFrames = frames.length;
        const cards = gridEl.querySelectorAll('.thumbnail-card');

        frames.forEach((framePath, idx) => {
            if (idx < cards.length) {
                const card = cards[idx];
                const img = card.querySelector('.thumbnail-image');
                img.src = framePath.startsWith('data:') ? framePath : (framePath.startsWith('file://') ? framePath : `file://${framePath}`);
                img.onload = () => {
                    card.classList.remove('skeleton');
                    card.classList.add('loaded');
                    loadedCount++;
                    if (loadedCount === totalFrames && failedCount === 0) {
                        document.getElementById('btn-next').disabled = false;
                    }
                };
                img.onerror = () => {
                    card.classList.remove('skeleton');
                    card.classList.add('error');
                    failedCount++;
                    showPhaseError('phase2Error', 'Не удалось загрузить ' + failedCount + ' кадр(ов)');
                };
            }
        });

        logToConsole('Показаны ' + frames.length + ' кадров из файла');
    }

    function resetThumbnailCards() {
        const cards = document.querySelectorAll('.thumbnail-card');
        cards.forEach(card => {
            card.classList.add('skeleton');
            card.classList.remove('loaded');
            card.classList.remove('error');
            const img = card.querySelector('.thumbnail-image');
            if (img) {
                img.onload = null;
                img.onerror = null;
                img.src = '';
            }
        });
    }

    // ========== PHASE 3: SETTINGS ==========

    function selectDuration(minutes) {
        document.querySelectorAll('.duration-btn').forEach(btn => {
            btn.classList.remove('active');
            btn.setAttribute('aria-checked', 'false');
        });
        const selectedBtn = document.querySelector(`.duration-btn[data-duration="${minutes}"]`);
        if (selectedBtn) {
            selectedBtn.classList.add('active');
            selectedBtn.setAttribute('aria-checked', 'true');
        }

        const customInput = document.getElementById('customDuration');
        if (customInput) customInput.value = '';

        getPhase(3).data.duration = parseInt(minutes);
        updateCloneSceneCalc();
        updateSettingsSummary();
        updateFooter();
        document.getElementById('durationError').classList.add('hidden');
    }

    function onCustomDuration() {
        const input = document.getElementById('customDuration');
        const value = parseInt(input.value);
        const errorEl = document.getElementById('durationError');

        document.querySelectorAll('.duration-btn').forEach(btn => {
            btn.classList.remove('active');
            btn.setAttribute('aria-checked', 'false');
        });

        if (isNaN(value) || value < 1 || value > 120) {
            errorEl.classList.remove('hidden');
            getPhase(3).data.duration = 0;
        } else {
            errorEl.classList.add('hidden');
            getPhase(3).data.duration = value;
        }
        updateCloneSceneCalc();
        updateSettingsSummary();
        updateFooter();
    }

    function onCloneSceneModeChange() {
        const mode = document.getElementById('cloneSceneMode')?.value || 'default';
        const block = document.getElementById('cloneSceneCustomBlock');
        if (block) block.style.display = mode === 'custom' ? '' : 'none';
        getPhase(3).data.sceneMode = mode;
        updateCloneSceneCalc();
        updateSettingsSummary();
    }

    function onCloneSceneTypeChange() {
        const type = document.querySelector('input[name="cloneSceneType"]:checked')?.value || 'count';
        const input = document.getElementById('cloneSceneValue');
        if (input) {
            input.placeholder = type === 'count' ? 'Кол-во изображений' : 'Секунд на кадр';
            if (!input.value) input.value = type === 'count' ? '5' : '30';
        }
        getPhase(3).data.sceneCustomType = type;
        updateCloneSceneCalc();
        updateSettingsSummary();
    }

    function onCloneSceneValueChange() {
        const val = parseInt(document.getElementById('cloneSceneValue')?.value) || 5;
        getPhase(3).data.sceneCustomValue = val;
        updateCloneSceneCalc();
        updateSettingsSummary();
    }

    function updateCloneSceneCalc() {
        const calcEl = document.getElementById('cloneSceneCalc');
        if (!calcEl) return;
        const p3 = getPhase(3).data;
        if (p3.sceneMode !== 'custom') { calcEl.textContent = ''; return; }

        const type = p3.sceneCustomType || 'count';
        const value = p3.sceneCustomValue || 5;
        const duration = p3.duration || 5;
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

    function toggleUnique() {
        // Uniquification removed — function kept for backward compatibility
    }

    function onLanguageChange() {
        const select = document.getElementById('langSelect');
        getPhase(3).data.language = select.value;
        updateSettingsSummary();
    }

    function updateSettingsSummary() {
        const phase1 = getPhase(1).data;
        const phase3 = getPhase(3).data;

        const summaryUrl = document.getElementById('summaryUrl');
        const summaryLang = document.getElementById('summaryLang');
        const summaryDuration = document.getElementById('summaryDuration');
        if (!summaryUrl) return;

        summaryUrl.textContent = phase1.url ? truncateUrl(phase1.url, 40) : '--';
        summaryUrl.title = phase1.url || '';

        const langNames = {
            'ru': 'Русский', 'en': 'Английский', 'es': 'Испанский',
            'de': 'Немецкий', 'fr': 'Французский', 'pt': 'Португальский',
            'zh': 'Китайский', 'ja': 'Японский', 'ko': 'Корейский',
            'ar': 'Арабский', 'hi': 'Хинди'
        };
        summaryLang.textContent = langNames[phase3.language] || phase3.language || '--';
        summaryDuration.textContent = phase3.duration > 0 ? `${phase3.duration} мин` : '--';

        const summaryImageGen = document.getElementById('summaryImageGen');
        const summaryVeo = document.getElementById('summaryVeo');
        const summaryVoice = document.getElementById('summaryVoice');

        const imageGenNames = {
            'banana_gem_pix_2': 'Nano Banana 2',
            'banana_imagen3': 'Banana (Imagen 3)',
            'whisk': 'Whisk'
        };
        const voiceDisplayNames = {
            'edge_tts': 'Edge TTS',
            'voicer_api': 'ElevenLabs API',
            'yoyo_api': 'ElevenLabs #2 (YO-YO)',
            'voicer_mat3u': 'ElevenLabs #3 (Voicer mat3u)',
            'elevenlabs_web': 'ElevenLabs Web (свой аккаунт)'
        };

        if (summaryImageGen) summaryImageGen.textContent = imageGenNames[phase3.imageGen] || phase3.imageGen || 'Nano Banana 2';
        if (summaryVeo) summaryVeo.textContent = phase3.useVeo ? 'Вкл (Veo 3.1)' : 'Выкл';
        if (summaryVoice) {
            if (phase3.ttsEnabled === false) {
                summaryVoice.textContent = 'Выкл';
            } else {
                let voiceText = voiceDisplayNames[phase3.voice] || phase3.voice || 'Edge TTS';
                if (phase3.voice === 'edge_tts' && phase3.voiceName) {
                    voiceText += ` (${phase3.voiceName})`;
                }
                summaryVoice.textContent = voiceText;
            }
        }
    }

    function onSettingChange() {
        const phase3 = getPhase(3).data;
        const read = (id, key, fallback) => {
            const el = document.getElementById(id);
            if (el) phase3[key] = el.value || fallback;
        };
        read('cloneImageGen', 'imageGen', 'banana_gem_pix_2');
        read('cloneVoiceName', 'voiceName', 'ru-RU-DmitryNeural');
        read('cloneEdgeLocale', 'edgeLocale', 'ru-RU');
        read('cloneGenMode', 'genMode', 'normal');
        read('cloneVoicerTemplate', 'voicerTemplate', '');
        read('cloneYoyoTemplate', 'yoyoTemplate', '');
        read('cloneVoicerMat3uVoice', 'voicerMat3uVoice', '');
        read('cloneElevenWebVoice', 'elevenlabsWebVoiceId', '');
        read('cloneMusic', 'musicTrack', 'None');
        read('cloneQuality', 'quality', 'standard');

        const volEl = document.getElementById('cloneMusicVol');
        if (volEl) phase3.musicVol = parseFloat(volEl.value) || 0.1;

        const vpEl = document.getElementById('cloneVideoPercentage');
        if (vpEl) phase3.videoPercentage = parseInt(vpEl.value, 10) || 100;
        const vdEl = document.querySelector('input[name="cloneVideoDistribution"]:checked');
        phase3.videoDistribution = vdEl ? vdEl.value : 'gradient';

        // Show/hide Whisk 3-category references container
        const whiskGroup = document.getElementById('cloneWhiskRefGroup');
        if (whiskGroup) {
            if (phase3.imageGen === 'whisk') {
                whiskGroup.style.display = '';
                if (!phase3.whiskReferences) phase3.whiskReferences = { subject: [], scene: [], style: [] };
                if (typeof renderWhiskReferences === 'function') {
                    renderWhiskReferences('cloneWhiskRefContainer', function() { return getPhase(3).data; });
                }
            } else {
                whiskGroup.style.display = 'none';
            }
        }

        // Sequential images only for Nano Banana, not Whisk
        const seqEl = document.getElementById('cloneSequentialImages');
        if (seqEl) {
            const seqWrapper = seqEl.closest('.form-group');
            if (phase3.imageGen === 'whisk') {
                if (seqWrapper) seqWrapper.style.display = 'none';
                phase3.sequentialImages = false;
                seqEl.classList.remove('active');
                seqEl.setAttribute('aria-checked', 'false');
            } else {
                if (seqWrapper) seqWrapper.style.display = '';
            }
        }

        updateSettingsSummary();
    }

    function onTtsToggle() {
        const toggle = document.getElementById('cloneTtsToggle');
        const block = document.getElementById('cloneTtsSettingsBlock');
        if (!toggle) return;
        const isActive = toggle.classList.contains('active');
        if (isActive) {
            toggle.classList.remove('active');
            toggle.setAttribute('aria-checked', 'false');
            getPhase(3).data.ttsEnabled = false;
            if (block) block.style.display = 'none';
        } else {
            toggle.classList.add('active');
            toggle.setAttribute('aria-checked', 'true');
            getPhase(3).data.ttsEnabled = true;
            if (block) block.style.display = '';
        }
        updateSettingsSummary();
    }

    function onVoiceChange() {
        const voice = document.getElementById('cloneVoice');
        if (!voice) return;
        getPhase(3).data.voice = voice.value;
        const edgeLocaleGroup = document.getElementById('cloneEdgeLocaleGroup');
        const voiceNameGroup = document.getElementById('cloneVoiceNameGroup');
        const voicerGroup = document.getElementById('cloneVoicerGroup');
        const yoyoGroup = document.getElementById('cloneYoyoGroup');
        const mat3uGroup = document.getElementById('voicerMat3uGroup');
        const elevenWebGroup = document.getElementById('cloneElevenWebGroup');
        const isEdge = voice.value === 'edge_tts';
        if (edgeLocaleGroup) edgeLocaleGroup.style.display = isEdge ? '' : 'none';
        if (voiceNameGroup) voiceNameGroup.style.display = isEdge ? '' : 'none';
        if (voicerGroup) voicerGroup.style.display = voice.value === 'voicer_api' ? '' : 'none';
        if (yoyoGroup) yoyoGroup.style.display = voice.value === 'yoyo_api' ? '' : 'none';
        if (mat3uGroup) mat3uGroup.style.display = voice.value === 'voicer_mat3u' ? '' : 'none';
        if (elevenWebGroup) elevenWebGroup.style.display = voice.value === 'elevenlabs_web' ? '' : 'none';
        if (isEdge) _loadCloneEdgeVoices();
        if (voice.value === 'yoyo_api' && GW.config.yoyo_api_key) loadYoyoTemplatesClone();
        if (voice.value === 'voicer_mat3u') loadVoicerMat3uVoicesClone();
        if (voice.value === 'elevenlabs_web') loadElevenWebVoicesClone();
        updateSettingsSummary();
    }

    // Edge TTS voice loading for Clone Wizard
    async function _loadCloneEdgeVoices(targetLocale) {
        if (!window._edgeTtsData) {
            // Reuse main loadEdgeTtsVoices if available, or load directly
            if (typeof loadEdgeTtsVoices === 'function') {
                await loadEdgeTtsVoices(targetLocale);
            }
        }
        if (!window._edgeTtsData) return;
        const sel = document.getElementById('cloneEdgeLocale');
        if (!sel) return;
        const curVal = targetLocale || sel.value || 'ru-RU';
        const sorted = Object.keys(window._edgeTtsData).sort((a, b) => {
            if (a === 'ru-RU') return -1;
            if (b === 'ru-RU') return 1;
            return (window._edgeTtsData[a].label || a).localeCompare(window._edgeTtsData[b].label || b);
        });
        sel.innerHTML = sorted.map(loc => {
            const d = window._edgeTtsData[loc];
            const cnt = d.voices ? d.voices.length : 0;
            return `<option value="${loc}" ${loc === curVal ? 'selected' : ''}>${d.label || loc} (${cnt})</option>`;
        }).join('');
        if (!sel.value) sel.value = 'ru-RU';
        onEdgeLocaleChange();
    }

    function onEdgeLocaleChange() {
        const localeSel = document.getElementById('cloneEdgeLocale');
        const voiceSel = document.getElementById('cloneVoiceName');
        if (!localeSel || !voiceSel || !window._edgeTtsData) return;
        const locale = localeSel.value;
        const voices = (window._edgeTtsData[locale] || {}).voices || [];
        const d = getPhase(3).data;
        const curVoice = d.voiceName || '';
        voiceSel.innerHTML = voices.map(v => {
            const gIcon = v.gender === 'Male' ? '♂' : v.gender === 'Female' ? '♀' : '';
            const selected = v.id === curVoice ? 'selected' : '';
            return `<option value="${v.id}" ${selected}>${v.name} ${gIcon}</option>`;
        }).join('');
        d.edgeLocale = locale;
        updateSettingsSummary();
    }

    function cloneToggleVeo() {
        if (!window._isPro && !window._isFarmOwner) {
            showToast('Veo 3.1 доступен только в версии Pro', 'warning');
            return;
        }
        const toggle = document.getElementById('cloneVeoToggle');
        const isActive = toggle.classList.contains('active');
        if (isActive) {
            toggle.classList.remove('active');
            toggle.setAttribute('aria-checked', 'false');
            getPhase(3).data.useVeo = false;
        } else {
            toggle.classList.add('active');
            toggle.setAttribute('aria-checked', 'true');
            getPhase(3).data.useVeo = true;
        }
        // Show/hide paired VEO sub-toggle
        const clonePairedGroup = document.getElementById('clonePairedVeoGroup');
        if (clonePairedGroup) {
            clonePairedGroup.style.display = toggle.classList.contains('active') ? '' : 'none';
            if (!toggle.classList.contains('active')) {
                const pf = document.getElementById('clonePairedVeoFrames');
                if (pf) { pf.classList.remove('active'); pf.setAttribute('aria-checked', 'false'); }
                getPhase(3).data.pairedVeoFrames = false;
            }
        }
        // Show/hide Veo model tier select (Lite/Fast)
        const cloneTierGroup = document.getElementById('cloneVeoModelTierGroup');
        if (cloneTierGroup) cloneTierGroup.style.display = toggle.classList.contains('active') ? '' : 'none';
        // Show/hide "Анимация от первого кадра (Start)" toggle
        const cloneSfGroupTog = document.getElementById('cloneVeoStartFrameGroup');
        if (cloneSfGroupTog) cloneSfGroupTog.style.display = toggle.classList.contains('active') ? '' : 'none';
        updateSettingsSummary();
    }

    function cloneOnVeoModelTierChange(value) {
        const v = (value === 'fast') ? 'fast' : 'lite';
        getPhase(3).data.veoModelTier = v;
        updateSettingsSummary();
    }

    function cloneToggleSequentialImages() {
        const el = document.getElementById('cloneSequentialImages');
        if (!el || el.classList.contains('disabled')) return;
        el.classList.toggle('active');
        el.setAttribute('aria-checked', el.classList.contains('active'));
        const phase3 = getPhase(3).data;
        phase3.sequentialImages = el.classList.contains('active');
    }

    function cloneTogglePairedVeo() {
        const el = document.getElementById('clonePairedVeoFrames');
        if (!el || el.classList.contains('disabled')) return;
        if (!window._isPro && !window._isFarmOwner) return;
        el.classList.toggle('active');
        el.setAttribute('aria-checked', el.classList.contains('active'));
        const phase3 = getPhase(3).data;
        phase3.pairedVeoFrames = el.classList.contains('active');
    }

    function cloneToggleVeoStartFrame() {
        const el = document.getElementById('cloneVeoStartFrame');
        if (!el || el.classList.contains('disabled')) return;
        el.classList.toggle('active');
        el.setAttribute('aria-checked', el.classList.contains('active'));
        getPhase(3).data.veoStartFrame = el.classList.contains('active');
    }

    function toggleAutoAdvance() {
        const el = document.getElementById('cloneAutoAdvance');
        if (!el) return;
        el.classList.toggle('active');
        const isActive = el.classList.contains('active');
        el.setAttribute('aria-checked', String(isActive));
        wizardState.autoAdvance = isActive;
    }

    function syncPhase3ToDOM() {
        const d = getPhase(3).data;
        const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.value = val; };
        const setToggle = (id, active) => {
            const el = document.getElementById(id);
            if (!el) return;
            el.classList.toggle('active', active);
            el.setAttribute('aria-checked', String(active));
        };

        // Selects and inputs
        setVal('cloneImageGen', d.imageGen || 'banana_gem_pix_2');
        setVal('cloneVeoModelTier', d.veoModelTier || 'lite');
        const cloneTierGroupSync = document.getElementById('cloneVeoModelTierGroup');
        if (cloneTierGroupSync) cloneTierGroupSync.style.display = d.useVeo ? '' : 'none';
        setVal('cloneGenMode', d.genMode || 'normal');
        setVal('cloneVoice', d.voice || 'edge_tts');
        setVal('cloneVoiceName', d.voiceName || 'ru-RU-DmitryNeural');
        setVal('cloneVoicerTemplate', d.voicerTemplate || '');
        setVal('cloneYoyoTemplate', d.yoyoTemplate || '');
        setVal('cloneVoicerMat3uVoice', d.voicerMat3uVoice || '');
        setVal('cloneElevenWebVoice', d.elevenlabsWebVoiceId || '');
        setVal('cloneMusic', d.musicTrack || 'None');
        setVal('cloneMusicVol', d.musicVol ?? 0.10);
        setVal('cloneQuality', d.quality || 'standard');

        // Scene interval
        setVal('cloneSceneMode', d.sceneMode || 'default');
        const sceneBlock = document.getElementById('cloneSceneCustomBlock');
        if (sceneBlock) sceneBlock.style.display = (d.sceneMode === 'custom') ? '' : 'none';
        const sceneTypeInputs = document.querySelectorAll('input[name="cloneSceneType"]');
        sceneTypeInputs.forEach(inp => { inp.checked = (inp.value === (d.sceneCustomType || 'count')); });
        setVal('cloneSceneValue', d.sceneCustomValue || 5);
        const sceneValueInput = document.getElementById('cloneSceneValue');
        if (sceneValueInput) {
            sceneValueInput.placeholder = (d.sceneCustomType === 'interval') ? 'Секунд на кадр' : 'Кол-во изображений';
        }

        // Toggles
        setToggle('cloneTtsToggle', d.ttsEnabled !== false);
        const ttsBlock = document.getElementById('cloneTtsSettingsBlock');
        if (ttsBlock) ttsBlock.style.display = d.ttsEnabled !== false ? '' : 'none';
        setToggle('cloneVeoToggle', d.useVeo || false);
        setToggle('cloneSequentialImages', d.sequentialImages || false);
        setToggle('clonePairedVeoFrames', d.pairedVeoFrames || false);
        setToggle('cloneVeoStartFrame', d.veoStartFrame || false);
        const clonePairedGroup = document.getElementById('clonePairedVeoGroup');
        if (clonePairedGroup) {
            clonePairedGroup.style.display = d.useVeo ? '' : 'none';
        }
        const cloneSfGroup = document.getElementById('cloneVeoStartFrameGroup');
        if (cloneSfGroup) cloneSfGroup.style.display = d.useVeo ? '' : 'none';
        setToggle('cloneDualAudio', d.dualAudio || false);
        setToggle('cloneKenBurns', d.kenBurns !== false);
        setToggle('cloneFade', d.fadeTransitions || false);
        setToggle('cloneSubs', d.subtitlesEnabled || false);

        // Voicer/VoiceName/YoYo visibility
        const edgeLocaleGroup = document.getElementById('cloneEdgeLocaleGroup');
        const voiceNameGroup = document.getElementById('cloneVoiceNameGroup');
        const voicerGroup = document.getElementById('cloneVoicerGroup');
        const yoyoGroup = document.getElementById('cloneYoyoGroup');
        const isEdge = d.voice === 'edge_tts' || !d.voice;
        if (edgeLocaleGroup) edgeLocaleGroup.style.display = isEdge ? '' : 'none';
        if (voiceNameGroup) voiceNameGroup.style.display = isEdge ? '' : 'none';
        // Load Edge TTS voices for clone
        if (isEdge) _loadCloneEdgeVoices(d.edgeLocale || 'ru-RU');
        if (voicerGroup) voicerGroup.style.display = d.voice === 'voicer_api' ? '' : 'none';
        if (yoyoGroup) yoyoGroup.style.display = d.voice === 'yoyo_api' ? '' : 'none';
        const mat3uGroup2 = document.getElementById('voicerMat3uGroup');
        if (mat3uGroup2) mat3uGroup2.style.display = d.voice === 'voicer_mat3u' ? '' : 'none';
        const elevenWebGroup2 = document.getElementById('cloneElevenWebGroup');
        if (elevenWebGroup2) elevenWebGroup2.style.display = d.voice === 'elevenlabs_web' ? '' : 'none';
        if (d.voice === 'yoyo_api' && GW.config.yoyo_api_key) loadYoyoTemplatesClone();
        if (d.voice === 'voicer_mat3u') loadVoicerMat3uVoicesClone();
        if (d.voice === 'elevenlabs_web') loadElevenWebVoicesClone();

        // Subtitle settings panel visibility
        const subPanel = document.getElementById('cloneSubSettings');
        if (subPanel) subPanel.classList.toggle('hidden', !d.subtitlesEnabled);

        // Auto-advance toggle
        setToggle('cloneAutoAdvance', wizardState.autoAdvance || false);

        // Whisk 3-category references visibility
        const whiskGroup = document.getElementById('cloneWhiskRefGroup');
        if (whiskGroup) {
            if (d.imageGen === 'whisk') {
                whiskGroup.style.display = '';
                if (!d.whiskReferences) d.whiskReferences = { subject: [], scene: [], style: [] };
                if (typeof renderWhiskReferences === 'function') {
                    renderWhiskReferences('cloneWhiskRefContainer', function() { return getPhase(3).data; });
                }
            } else {
                whiskGroup.style.display = 'none';
            }
        }

        updateSettingsSummary();
        updateCloneSceneCalc();
    }

    function toggleAccordion(id) {
        const el = document.getElementById(id);
        if (el) el.classList.toggle('active');
    }

    function toggleSetting(toggleId, dataKey) {
        const el = document.getElementById(toggleId);
        if (!el) return;
        const isActive = el.classList.toggle('active');
        el.setAttribute('aria-checked', String(isActive));
        getPhase(3).data[dataKey] = isActive;
    }

    function toggleSubtitles() {
        const el = document.getElementById('cloneSubs');
        if (!el) return;
        const isActive = el.classList.toggle('active');
        el.setAttribute('aria-checked', String(isActive));
        getPhase(3).data.subtitlesEnabled = isActive;
        const subSettings = document.getElementById('cloneSubSettings');
        if (subSettings) subSettings.classList.toggle('hidden', !isActive);
    }


    async function loadCloneMusicFiles() {
        const select = document.getElementById('cloneMusic');
        if (!select) return;
        try {
            const raw = await pyApi('get_music_files');
            if (!raw) return;
            const files = JSON.parse(raw);
            const current = getPhase(3).data.musicTrack;
            select.innerHTML = files.map(f => {
                let label = f;
                if (f === 'None') label = 'Нет';
                return `<option value="${f}" ${f === current ? 'selected' : ''}>${label}</option>`;
            }).join('');
        } catch (e) {
            console.warn('loadCloneMusicFiles error:', e);
        }
    }

    async function selectMusicFolder() {
        const raw = await pyApi('select_music_folder');
        if (raw) {
            try {
                const r = typeof raw === 'string' ? JSON.parse(raw) : raw;
                if (r.ok) {
                    showToast('Папка музыки обновлена', 'success');
                    loadCloneMusicFiles();
                }
            } catch (e) { console.warn(e); }
        }
    }

    let _cloneVoicerCache = [];

    async function loadVoicerTemplates() {
        try {
            const raw = await pyApi('voicer_get_templates');
            if (!raw) return;
            const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
            if (!data.ok) { showToast(data.error || 'Ошибка загрузки', 'error'); return; }
            _cloneVoicerCache = data.templates || [];
            const select = document.getElementById('cloneVoicerTemplate');
            if (!select) return;
            const current = getPhase(3).data.voicerTemplate;
            select.innerHTML = _cloneVoicerCache.map(t => {
                const uuid = t.uuid || t.id;
                return `<option value="${uuid}" ${uuid === current ? 'selected' : ''}>${t.name || uuid}</option>`;
            }).join('');
            showToast(`Загружено ${_cloneVoicerCache.length} шаблонов`, 'success');
        } catch (e) {
            showToast('Ошибка: ' + e, 'error');
        }
    }

    let _cloneYoyoCache = [];

    async function loadYoyoTemplates() {
        try {
            const raw = await pyApi('yoyo_get_templates');
            if (!raw) return;
            const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
            if (!data.ok) { showToast(data.error || 'Ошибка загрузки YO-YO', 'error'); return; }
            _cloneYoyoCache = data.templates || [];
            const select = document.getElementById('cloneYoyoTemplate');
            if (!select) return;
            const current = getPhase(3).data.yoyoTemplate;
            select.innerHTML = _cloneYoyoCache.map(t => {
                const id = t.id || '';
                return `<option value="${id}" ${id === current ? 'selected' : ''}>${t.template_name || t.name || id}</option>`;
            }).join('');
            showToast(`Загружено ${_cloneYoyoCache.length} шаблонов YO-YO`, 'success');
        } catch (e) {
            showToast('Ошибка: ' + e, 'error');
        }
    }

    async function loadYoyoTemplatesClone() {
        if (_cloneYoyoCache.length === 0 && GW.config.yoyo_api_key) {
            await loadYoyoTemplates();
        } else {
            const select = document.getElementById('cloneYoyoTemplate');
            if (select && _cloneYoyoCache.length > 0) {
                const current = getPhase(3).data.yoyoTemplate;
                select.innerHTML = _cloneYoyoCache.map(t => {
                    const id = t.id || '';
                    return `<option value="${id}" ${id === current ? 'selected' : ''}>${t.template_name || t.name || id}</option>`;
                }).join('');
            }
        }
    }

    async function loadVoicerMat3uVoicesClone() {
        const sel = document.getElementById('cloneVoicerMat3uVoice');
        if (!sel) return;
        try {
            const raw = await pyApi('voicer_mat3u_get_voices');
            const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
            if (!data.ok) return;
            const voices = data.voices || [];
            const ruVoices = voices.filter(v => v.lang === 'ru');
            const enVoices = voices.filter(v => v.lang === 'en');
            const saved = getPhase(3).data.voicerMat3uVoice || sel.value || '';
            let html = '';
            if (ruVoices.length) {
                html += '<optgroup label="🇷🇺 Русские голоса">';
                ruVoices.forEach(v => {
                    html += `<option value="${v.id}"${v.id === saved ? ' selected' : ''}>${v.label}</option>`;
                });
                html += '</optgroup>';
            }
            if (enVoices.length) {
                html += '<optgroup label="🇬🇧 Английские голоса">';
                enVoices.forEach(v => {
                    html += `<option value="${v.id}"${v.id === saved ? ' selected' : ''}>${v.label}</option>`;
                });
                html += '</optgroup>';
            }
            sel.innerHTML = html;
        } catch (e) { console.warn('loadVoicerMat3uVoicesClone failed:', e); }
    }

    /** Загрузить голоса ElevenLabs Web (D-04) для Clone wizard. */
    async function loadElevenWebVoicesClone() {
        const sel = document.getElementById('cloneElevenWebVoice');
        if (!sel) return;
        try {
            const raw = await pyApi('elevenlabs_web_get_my_voices', false);
            const r = typeof raw === 'string' ? JSON.parse(raw) : raw;
            const voices = (r && r.ok && r.voices) || [];
            const saved = getPhase(3).data.elevenlabsWebVoiceId
                          || (window.GW && window.GW.config && window.GW.config.elevenlabs_web_active_voice_id)
                          || sel.value || '';
            if (voices.length === 0) {
                sel.innerHTML = '<option value="">— нет добавленных голосов —</option>';
            } else {
                const opts = ['<option value="">— выберите голос —</option>'];
                voices.forEach(v => {
                    const name = (v.name || v.voice_id).replace(/</g, '&lt;');
                    const sel_attr = (v.voice_id === saved) ? ' selected' : '';
                    opts.push(`<option value="${v.voice_id}"${sel_attr}>${name}</option>`);
                });
                sel.innerHTML = opts.join('');
            }
        } catch (e) {
            console.warn('loadElevenWebVoicesClone failed:', e);
        }
    }

    // ========== PHASE 4: STYLE ANALYSIS ==========

    async function analyzeStyle() {
        const loadingEl = document.getElementById('styleLoading');
        const resultEl = document.getElementById('styleResult');
        const errorEl = document.getElementById('phase4Error');

        loadingEl.classList.remove('hidden');
        resultEl.classList.add('hidden');
        errorEl.classList.add('hidden');
        logToConsole('Анализ визуального стиля...');

        const raw = await pyApi('clone_analyze_style');
        if (!raw) {
            loadingEl.classList.add('hidden');
            showPhaseError('phase4Error', 'Ошибка соединения');
            return;
        }

        let result;
        try {
            result = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch {
            loadingEl.classList.add('hidden');
            showPhaseError('phase4Error', 'Некорректный ответ');
            return;
        }

        if (result.error) {
            loadingEl.classList.add('hidden');
            showPhaseError('phase4Error', result.error);
            return;
        }

        loadingEl.classList.add('hidden');
        resultEl.classList.remove('hidden');

        const textarea = document.getElementById('styleTextarea');
        textarea.value = result.style_description || '';
        getPhase(4).data.styleDescription = result.style_description || '';

        const frames = getPhase(2).data.frames;
        for (let i = 0; i < 3; i++) {
            const img = document.getElementById(`framePreview${i + 1}`);
            if (img && frames[i]) {
                img.src = frames[i].startsWith('data:') ? frames[i] : (frames[i].startsWith('file://') ? frames[i] : `file://${frames[i]}`);
            }
        }

        document.getElementById('btn-next').disabled = false;
        logToConsole('Анализ стиля завершён');
        await autoSaveSession();

        // Auto-advance to next phase if enabled
        tryAutoAdvance();
    }

    function retryPhase4() { analyzeStyle(); }

    function onStyleEdit() {
        const textarea = document.getElementById('styleTextarea');
        getPhase(4).data.styleDescription = textarea.value;
        updateFooter();
    }

    // ========== PHASE 5: SCRIPT GENERATION ==========

    async function generateScript() {
        const loadingEl = document.getElementById('scriptLoading');
        const sceneListEl = document.getElementById('sceneList');
        const summaryBar = document.getElementById('sceneSummaryBar');
        const errorEl = document.getElementById('phase5Error');
        const progressText = document.getElementById('scriptProgress');

        loadingEl.classList.remove('hidden');
        sceneListEl.classList.add('hidden');
        summaryBar.classList.add('hidden');
        errorEl.classList.add('hidden');
        progressText.textContent = 'Генерация...';
        logToConsole('Генерация сценария...');

        const phase3 = getPhase(3).data;
        // Подгружаем subtitleSettings из Subtitle Studio активного проекта
        // чтобы использовать их и при автоматической сборке в конце пайплайна,
        // а не только при ручной переcборке в Phase 7.
        let cloneSubtitleSettings = null;
        if (phase3.subtitlesEnabled && typeof projects !== 'undefined' && typeof activeProjectIndex !== 'undefined') {
            const mainSubs = (projects[activeProjectIndex] || {}).subtitleSettings || {};
            cloneSubtitleSettings = {
                font_name: mainSubs.font || 'Arial',
                font_size: mainSubs.fontSize || 18,
                primary_color: mainSubs.color || '#FFFFFF',
                accent_color: mainSubs.accentColor || '#FFD700',
                outline_color: mainSubs.outlineColor || '#000000',
                outline_size: mainSubs.outline ?? 1,
                shadow_size: mainSubs.shadow || 0,
                margin_v: mainSubs.marginV || 25,
                alignment: mainSubs.position || 2,
                bold: mainSubs.bold || false,
                italic: mainSubs.italic || false,
                uppercase: mainSubs.uppercase || false,
                pop_words: mainSubs.popWords || false,
            };
        }
        const settings = {
            duration: phase3.duration,
            language: phase3.language || 'ru',
            imageGen: phase3.imageGen,
            useVeo: phase3.useVeo,
            veoModelTier: phase3.veoModelTier || 'lite',
            veoStartFrame: phase3.veoStartFrame || false,
            ttsEnabled: phase3.ttsEnabled !== false,
            voice: phase3.ttsEnabled !== false ? phase3.voice : 'none',
            voiceName: phase3.voiceName,
            voicerTemplate: phase3.voicerTemplate,
            yoyoTemplate: phase3.yoyoTemplate,
            voicerMat3uVoice: phase3.voicerMat3uVoice || '',
            elevenlabsWebVoiceId: phase3.elevenlabsWebVoiceId || '',
            genMode: phase3.genMode,
            sequentialImages: phase3.sequentialImages || false,
            pairedVeoFrames: phase3.pairedVeoFrames || false,
            whiskReferences: phase3.imageGen === 'whisk' ? (phase3.whiskReferences || null) : null,
            sceneMode: phase3.sceneMode || 'default',
            sceneCustomType: phase3.sceneCustomType || 'count',
            sceneCustomValue: phase3.sceneCustomValue || 5,
            subtitlesEnabled: !!phase3.subtitlesEnabled,
            subtitleSettings: cloneSubtitleSettings,
            // snake_case to match backend Python expectations (deliberate)
            video_percentage: parseInt(document.querySelector('#cloneVideoPercentage')?.value, 10) || phase3.videoPercentage || 100,
            video_distribution: document.querySelector('input[name="cloneVideoDistribution"]:checked')?.value || phase3.videoDistribution || 'gradient',
        };
        const raw = await pyApi('clone_generate_script', JSON.stringify(settings));

        if (!raw) {
            loadingEl.classList.add('hidden');
            showPhaseError('phase5Error', 'Ошибка соединения');
            return;
        }

        let result;
        try {
            result = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch {
            loadingEl.classList.add('hidden');
            showPhaseError('phase5Error', 'Некорректный ответ');
            return;
        }

        if (result.error) {
            loadingEl.classList.add('hidden');
            showPhaseError('phase5Error', result.error);
            return;
        }

        const scenes = result.scenes || [];
        if (scenes.length === 0) {
            loadingEl.classList.add('hidden');
            showPhaseError('phase5Error', 'Сцены не сгенерированы');
            return;
        }

        getPhase(5).data.scenes = scenes;
        getPhase(5).data.totalScenes = result.total_scenes || scenes.length;
        getPhase(5).data.estimatedDuration = result.estimated_duration || 0;

        loadingEl.classList.add('hidden');
        sceneListEl.classList.remove('hidden');
        summaryBar.classList.remove('hidden');

        renderSceneCards(scenes);

        document.getElementById('totalScenes').textContent = scenes.length;
        const estSec = result.estimated_duration || 0;
        const estMin = Math.floor(estSec / 60);
        const estRemSec = estSec % 60;
        document.getElementById('estDuration').textContent =
            `~${estMin}мин ${String(estRemSec).padStart(2, '0')}сек`;

        document.getElementById('btn-next').disabled = false;
        logToConsole(`Сгенерировано ${scenes.length} сцен (~${estSec} сек)`);
        await autoSaveSession();

        // Auto-advance to next phase if enabled
        tryAutoAdvance();
    }

    function retryPhase5() { generateScript(); }

    function renderSceneCards(scenes) {
        const container = document.getElementById('sceneList');
        container.innerHTML = '';

        scenes.forEach((scene, idx) => {
            const card = document.createElement('div');
            card.className = 'scene-card card';
            card.setAttribute('role', 'listitem');
            card.dataset.sceneId = scene.scene_id || (idx + 1);
            // CSS nth-child delays cover 1-10; set inline for 11+
            if (idx >= 10) card.style.animationDelay = `${idx * 100}ms`;

            card.innerHTML = `
                <div class="scene-card-header">
                    <span class="scene-number">Сцена #${idx + 1}</span>
                    <button class="btn-icon scene-collapse-btn" aria-label="Свернуть/развернуть сцену" onclick="CloneWizard.toggleSceneCollapse(this)">
                        <span class="material-icons-round">expand_less</span>
                    </button>
                </div>
                <div class="scene-card-body">
                    <div class="scene-field">
                        <label class="form-label">Нарратив</label>
                        <textarea class="form-textarea scene-narration" data-scene-idx="${idx}"
                            oninput="CloneWizard.onSceneEdit(${idx}, 'narration', this.value)">${escapeHtml(scene.narration || '')}</textarea>
                    </div>
                    <details class="scene-prompt-details">
                        <summary class="scene-prompt-summary">
                            <span class="material-icons-round">image</span>
                            Визуальный промпт
                        </summary>
                        <textarea class="form-textarea scene-visual-prompt" data-scene-idx="${idx}"
                            oninput="CloneWizard.onSceneEdit(${idx}, 'visual_prompt', this.value)">${escapeHtml(scene.visual_prompt || '')}</textarea>
                    </details>
                    <details class="scene-prompt-details">
                        <summary class="scene-prompt-summary">
                            <span class="material-icons-round">videocam</span>
                            Видео-промпт
                        </summary>
                        <textarea class="form-textarea scene-video-prompt" data-scene-idx="${idx}"
                            oninput="CloneWizard.onSceneEdit(${idx}, 'video_prompt', this.value)">${escapeHtml(scene.video_prompt || '')}</textarea>
                    </details>
                </div>
            `;
            container.appendChild(card);
        });
    }

    function toggleSceneCollapse(btn) {
        const card = btn.closest('.scene-card');
        const body = card.querySelector('.scene-card-body');
        const icon = btn.querySelector('.material-icons-round');
        if (body.style.display === 'none') {
            body.style.display = '';
            icon.textContent = 'expand_less';
        } else {
            body.style.display = 'none';
            icon.textContent = 'expand_more';
        }
    }

    function onSceneEdit(idx, field, value) {
        const scenes = getPhase(5).data.scenes;
        if (scenes[idx]) scenes[idx][field] = value;
    }

    // ========== PHASE 6: CONTENT GENERATION ==========

    function generateProjectDir() {
        const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
        const videoId = getPhase(1).data.videoId || 'unknown';
        return `clone_${videoId}_${timestamp}`;
    }

    async function startGeneration() {
        const errorEl = document.getElementById('phase6Error');
        errorEl.classList.add('hidden');
        // Hide resume wrapper if visible from previous run
        const resumeW = document.getElementById('genResumeWrapper');
        if (resumeW) resumeW.classList.add('hidden');

        const projectDir = getPhase(7).data.projectDir || generateProjectDir();
        getPhase(7).data.projectDir = projectDir;

        logToConsole(`Запуск генерации в: ${projectDir}`);

        const raw = await pyApi('clone_start_generation', projectDir);
        if (!raw) {
            showPhaseError('phase6Error', 'Ошибка соединения');
            return;
        }

        let result;
        try {
            result = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch {
            showPhaseError('phase6Error', 'Некорректный ответ');
            return;
        }

        if (!result.started) {
            showPhaseError('phase6Error', result.error || 'Не удалось запустить генерацию');
            return;
        }

        wizardState.generating = true;
        updateFooter();
        document.getElementById('genStopWrapper').classList.remove('hidden');

        // Auto-save at phase 6 start so resume works correctly
        await autoSaveSession();

        wizardState.generationInterval = setInterval(pollProgress, 2000);
        pollProgress();
        logToConsole('Генерация запущена');
    }

    function retryPhase6() { startGeneration(); }

    async function resumeGeneration() {
        // Resume: regenerate only failed/missing items (VeoNonStop pattern)
        const errorEl = document.getElementById('phase6Error');
        errorEl.classList.add('hidden');
        // Hide the resume wrapper
        const resumeWrapper = document.getElementById('genResumeWrapper');
        if (resumeWrapper) resumeWrapper.classList.add('hidden');

        const projectDir = getPhase(7).data.projectDir;
        if (!projectDir) {
            showPhaseError('phase6Error', 'Нет директории проекта для продолжения');
            return;
        }

        logToConsole(`Продолжение генерации (resume): ${projectDir}`);

        const raw = await pyApi('clone_resume_generation', projectDir);
        if (!raw) {
            showPhaseError('phase6Error', 'Ошибка соединения');
            return;
        }

        let result;
        try {
            result = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch {
            showPhaseError('phase6Error', 'Некорректный ответ');
            return;
        }

        if (!result.started) {
            showPhaseError('phase6Error', result.error || 'Не удалось продолжить генерацию');
            return;
        }

        wizardState.generating = true;
        updateFooter();
        document.getElementById('genStopWrapper').classList.remove('hidden');

        wizardState.generationInterval = setInterval(pollProgress, 2000);
        pollProgress();
        logToConsole('Генерация возобновлена (только пропущенные элементы)');
    }

    function skipToAssembly() {
        // Skip to assembly despite failed items
        const resumeWrapper = document.getElementById('genResumeWrapper');
        if (resumeWrapper) resumeWrapper.classList.add('hidden');

        logToConsole('Переход к сборке (с пропущенными элементами)');
        getPhase(6).status = 'completed';
        goToPhase(7, 'forward');
        setTimeout(() => triggerPhaseEntry(7), PHASE_TRANSITION_MS + 50);
    }

    async function pollProgress() {
        const raw = await pyApi('clone_get_generation_progress');
        if (!raw) return;

        let progress;
        try {
            progress = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch { return; }

        const overallPct = progress.overall_percent || 0;
        document.getElementById('overallPct').textContent = `${overallPct}%`;
        document.getElementById('overallProgressFill').style.width = `${overallPct}%`;

        updateGenSection('Images', progress.images);
        updateGenSection('Video', progress.video);
        updateGenSection('Audio', progress.audio);
        updateAssemblySection(progress.assembly, progress.stage);

        // Update image thumbnails
        if (progress.image_files && progress.image_files.length > 0) {
            updateGenThumbnails(progress.image_files);
        }

        // === КРИТИЧНО: Проверка ошибки от pipeline ===
        // Pipeline может молча упасть с Exception — _run_generation ловит,
        // пишет в _generation_progress["error"]. Если не показать юзеру —
        // он увидит "застывший" UI и подумает что сборка не запускается.
        if (progress.error && !progress.generating) {
            // Останавливаем polling
            clearInterval(wizardState.generationInterval);
            wizardState.generationInterval = null;
            wizardState.generating = false;

            document.getElementById('genStopWrapper').classList.add('hidden');
            document.querySelectorAll('.progress-fill--shimmer').forEach(el => {
                el.classList.remove('progress-fill--shimmer');
            });

            const errMsg = String(progress.error).slice(0, 300);
            logToConsole(`❌ Ошибка генерации: ${errMsg}`);
            showToast(`Ошибка генерации: ${errMsg.slice(0, 120)}`, 'error');
            showPhaseError('phase6Error',
                `Pipeline упал: ${errMsg}\n\n` +
                `Подробности в логах ~/GoldWorkStudio/goldwork.log\n\n` +
                `Можно нажать "Продолжить" чтобы попробовать снова.`);

            // Показать кнопку resume чтобы юзер мог попробовать снова
            const resumeWrapper = document.getElementById('genResumeWrapper');
            if (resumeWrapper) {
                resumeWrapper.classList.remove('hidden');
                const resumeCount = document.getElementById('genResumeFailedCount');
                if (resumeCount) resumeCount.textContent = '?';
            }
            return;
        }

        // === КРИТИЧНО: Pipeline умер до начала прогресса (CGS init fail, script crash) ===
        // overallPct=0 + !generating = pipeline стартанул и сразу упал.
        // Без этой проверки pollProgress зависнет навсегда.
        if (!progress.generating && overallPct === 0) {
            clearInterval(wizardState.generationInterval);
            wizardState.generationInterval = null;
            wizardState.generating = false;

            document.getElementById('genStopWrapper').classList.add('hidden');
            document.querySelectorAll('.progress-fill--shimmer').forEach(el => {
                el.classList.remove('progress-fill--shimmer');
            });

            logToConsole('❌ Pipeline остановлен без прогресса (вероятно сбой инициализации)');
            showToast('Pipeline не запустил генерацию. Проверьте логи.', 'error');
            showPhaseError('phase6Error',
                'Генерация прервана до старта.\n' +
                'Возможные причины: CGS инициализация не удалась, нет аккаунтов Google, ' +
                'нет лицензии Pro для Veo, проблема с интернетом.\n\n' +
                'Подробности в логах ~/GoldWorkStudio/goldwork.log');
            return;
        }

        if (!progress.generating && overallPct > 0) {
            clearInterval(wizardState.generationInterval);
            wizardState.generationInterval = null;
            wizardState.generating = false;

            document.getElementById('genStopWrapper').classList.add('hidden');
            document.querySelectorAll('.progress-fill--shimmer').forEach(el => {
                el.classList.remove('progress-fill--shimmer');
            });

            // Check if there were any failed items
            const totalFailed = (progress.images && progress.images.failed || 0)
                + (progress.audio && progress.audio.failed || 0)
                + (progress.video && progress.video.failed || 0);

            // Check if all items were actually processed (done + failed >= total)
            // Prevents auto-assembly when some items are silently missing
            const vDone = progress.video && progress.video.done || 0;
            const vTotal = progress.video && progress.video.total || 0;
            const vFailed = progress.video && progress.video.failed || 0;
            const videoMissing = vTotal > 0 ? vTotal - vDone - vFailed : 0;

            const effectiveFailed = totalFailed + videoMissing;

            // Auto-save after generation completes (preserve phase 6 state)
            autoSaveSession();

            if (effectiveFailed > 0) {
                // Has failures or missing items -- show resume button instead of auto-advancing
                logToConsole(`Генерация завершена с ${effectiveFailed} ошибками`);
                showToast(`Генерация завершена с ${effectiveFailed} ошибками`, 'warning');

                const resumeWrapper = document.getElementById('genResumeWrapper');
                if (resumeWrapper) {
                    resumeWrapper.classList.remove('hidden');
                    const resumeCount = document.getElementById('genResumeFailedCount');
                    if (resumeCount) resumeCount.textContent = effectiveFailed;
                }
            } else {
                logToConsole('Генерация завершена!');
                showToast('Генерация контента завершена!', 'success');

                getPhase(6).status = 'completed';
                goToPhase(7, 'forward');
                setTimeout(() => triggerPhaseEntry(7), PHASE_TRANSITION_MS + 50);
            }
        }
    }

    function updateGenSection(type, data) {
        if (!data) return;
        const counterEl = document.getElementById(`gen${type}Counter`);
        const fillEl = document.getElementById(`gen${type}Fill`);
        const statusEl = document.getElementById(`gen${type}Status`);

        const done = data.done || 0;
        const total = data.total || 0;
        const failed = data.failed || 0;
        const processed = done + failed;

        // Показываем "успех / всего" и ошибки если есть
        if (failed > 0) {
            counterEl.textContent = `${done} / ${total} (${failed} ош.)`;
        } else {
            counterEl.textContent = `${done} / ${total}`;
        }

        if (total > 0) {
            const pct = Math.round((processed / total) * 100);
            fillEl.style.width = `${pct}%`;
            if (processed >= total) {
                if (failed > 0) {
                    // Есть ошибки — предупреждение
                    statusEl.textContent = 'warning';
                    statusEl.style.color = 'var(--warning, #f0a030)';
                } else {
                    // Всё успешно
                    statusEl.textContent = 'check_circle';
                    statusEl.style.color = 'var(--success)';
                }
            } else {
                statusEl.textContent = '';
                statusEl.style.color = '';
            }
        } else if (type.toLowerCase() === 'video') {
            const proNotice = document.getElementById('genProNotice');
            if (proNotice) {
                // Показываем замок только если у юзера НЕТ Pro
                if (!window._isPro && !window._isFarmOwner) {
                    proNotice.classList.remove('hidden');
                } else {
                    proNotice.classList.add('hidden');
                }
            }
        }
    }

    function updateAssemblySection(asm, stage) {
        const section = document.getElementById('genAssembly');
        if (!section) return;
        const percent = (asm && typeof asm.percent === 'number') ? asm.percent : 0;
        const text = (asm && asm.text) ? asm.text : '';
        const active = percent > 0 || stage === 'assembly' || stage === 'preparing_assembly' || stage === 'done';

        if (!active) {
            section.classList.add('hidden');
            return;
        }
        section.classList.remove('hidden');

        const counterEl = document.getElementById('genAssemblyCounter');
        const fillEl = document.getElementById('genAssemblyFill');
        const statusEl = document.getElementById('genAssemblyStatus');
        const detailEl = document.getElementById('genAssemblyDetail');

        if (counterEl) counterEl.textContent = `${percent}%`;
        if (fillEl) fillEl.style.width = `${percent}%`;
        if (detailEl) detailEl.textContent = text;

        if (statusEl) {
            if (percent >= 100) {
                statusEl.textContent = 'check_circle';
                statusEl.style.color = 'var(--success)';
            } else {
                statusEl.textContent = '';
                statusEl.style.color = '';
            }
        }
    }

    let _lastThumbnailCount = 0;
    function updateGenThumbnails(imageFiles) {
        if (!imageFiles || imageFiles.length === _lastThumbnailCount) return;
        _lastThumbnailCount = imageFiles.length;

        const grid = document.getElementById('genThumbnailsGrid');
        if (!grid) return;

        grid.innerHTML = '';
        imageFiles.forEach((filePath, idx) => {
            const card = document.createElement('div');
            card.className = 'gen-thumb-card';
            const img = document.createElement('img');
            // pywebview serves local files via file:// protocol
            img.src = 'file://' + filePath + '?t=' + Date.now();
            img.alt = `Сцена ${idx + 1}`;
            img.loading = 'lazy';
            img.onerror = function() { this.style.display = 'none'; };
            const label = document.createElement('span');
            label.className = 'gen-thumb-label';
            label.textContent = `#${idx + 1}`;
            card.appendChild(img);
            card.appendChild(label);
            grid.appendChild(card);
        });

        const container = document.getElementById('genThumbnails');
        if (container) container.classList.remove('hidden');
    }

    async function stopGeneration() {
        if (!wizardState.generating) return;
        const confirmed = confirm('Остановить генерацию? Прогресс текущей сцены будет потерян.');
        if (!confirmed) return;

        logToConsole('Остановка генерации...');
        await pyApi('clone_stop_generation');

        if (wizardState.generationInterval) {
            clearInterval(wizardState.generationInterval);
            wizardState.generationInterval = null;
        }

        wizardState.generating = false;
        document.getElementById('genStopWrapper').classList.add('hidden');
        updateFooter();

        // Show resume button after stop — user can continue later
        const resumeWrapper = document.getElementById('genResumeWrapper');
        if (resumeWrapper) {
            resumeWrapper.classList.remove('hidden');
            const resumeCount = document.getElementById('genResumeFailedCount');
            if (resumeCount) resumeCount.textContent = '?';
        }

        // Auto-save so session restores to phase 6 (not phase 5)
        await autoSaveSession();

        showToast('Генерация остановлена', 'warning');
        logToConsole('Генерация остановлена пользователем');
    }

    async function openProjectFolder() {
        const projectDir = getPhase(7).data.projectDir;
        if (!projectDir) {
            showToast('Папка проекта ещё не создана', 'warning');
            return;
        }
        await pyApi('clone_open_folder', projectDir);
    }

    // ========== PHASE 7: ASSEMBLY ==========

    function updateAssemblyProgress(percent, text) {
        const fill = document.getElementById('assemblyFill');
        const pct = document.getElementById('assemblyPct');
        const txt = document.getElementById('assemblyText');
        if (fill) fill.style.width = percent + '%';
        if (pct) pct.textContent = percent + '%';
        if (txt && text) txt.textContent = text;
    }

    async function assembleVideo() {
        const progressEl = document.getElementById('assemblyProgress');
        const playerWrapper = document.getElementById('videoPlayerWrapper');
        const resultActions = document.getElementById('resultActions');
        const errorEl = document.getElementById('phase7Error');

        progressEl.classList.remove('hidden');
        playerWrapper.classList.add('hidden');
        resultActions.classList.add('hidden');
        errorEl.classList.add('hidden');

        updateAssemblyProgress(0, 'Сборка видео...');
        logToConsole('Сборка финального видео...');

        const projectDir = getPhase(7).data.projectDir;

        // === ОПТИМИЗАЦИЯ: pipeline Step 4 уже мог собрать Final.mp4 ===
        // Если файл существует — используем его, не пересобираем.
        // Без этого Phase 7 ВТОРОЙ раз вызывает assemble_video, который
        // через _scan_project_files может потерять videos/ subdir и
        // пересобрать без VEO видео.
        try {
            const checkRaw = await pyApi('clone_check_final_video', projectDir);
            if (checkRaw) {
                const check = typeof checkRaw === 'string' ? JSON.parse(checkRaw) : checkRaw;
                if (check.exists && check.output_path) {
                    logToConsole(`✅ Final.mp4 уже создан pipeline Step 4: ${check.output_path}`);
                    updateAssemblyProgress(100, 'Готово (создано pipeline)');
                    progressEl.classList.add('hidden');
                    getPhase(7).data.outputPath = check.output_path;

                    const normalized = check.output_path.replace(/\\/g, '/');
                    const fileName = normalized.substring(normalized.lastIndexOf('/') + 1);
                    const dirName = normalized.substring(normalized.lastIndexOf('/', normalized.lastIndexOf('/') - 1) + 1, normalized.lastIndexOf('/'));
                    document.getElementById('videoFilePath').textContent = dirName + '/' + fileName;
                    if (check.file_size) {
                        const sizeMB = (check.file_size / (1024 * 1024)).toFixed(1);
                        document.getElementById('videoFileSize').textContent = sizeMB + ' МБ';
                    }
                    document.getElementById('assemblyFill').style.width = '100%';
                    document.getElementById('assemblyPct').textContent = '100%';
                    playerWrapper.classList.remove('hidden');
                    resultActions.classList.remove('hidden');
                    triggerCelebration();
                    getPhase(7).status = 'completed';
                    updateStepper();
                    showToast('Видео уже собрано pipeline!', 'success');
                    return;
                }
            }
        } catch (e) {
            logToConsole(`⚠️ check_final_video failed: ${e}, продолжаем сборку`);
        }

        const phase3 = getPhase(3).data;
        const assemblySettings = {
            musicTrack: phase3.musicTrack,
            musicVol: phase3.musicVol,
            dualAudio: phase3.dualAudio,
            quality: phase3.quality,
            kenBurns: phase3.kenBurns,
            fadeTransitions: phase3.fadeTransitions,
            subtitlesEnabled: phase3.subtitlesEnabled,
            subtitleSettings: null,
        };
        // Read subtitle settings from main project's Subtitle Studio
        if (phase3.subtitlesEnabled && typeof projects !== 'undefined' && typeof activeProjectIndex !== 'undefined') {
            const mainSubs = (projects[activeProjectIndex] || {}).subtitleSettings || {};
            assemblySettings.subtitleSettings = {
                font_name: mainSubs.font || 'Arial',
                font_size: mainSubs.fontSize || 18,
                primary_color: mainSubs.color || '#FFFFFF',
                accent_color: mainSubs.accentColor || '#FFD700',
                outline_color: mainSubs.outlineColor || '#000000',
                outline_size: mainSubs.outline ?? 1,
                shadow_size: mainSubs.shadow || 0,
                margin_v: mainSubs.marginV || 25,
                alignment: mainSubs.position || 2,
                bold: mainSubs.bold || false,
                italic: mainSubs.italic || false,
                uppercase: mainSubs.uppercase || false,
                pop_words: mainSubs.popWords || false,
            };
        }
        const raw = await pyApi('clone_assemble_video', projectDir, JSON.stringify(assemblySettings));

        if (!raw) {
            progressEl.classList.add('hidden');
            showPhaseError('phase7Error', 'Ошибка соединения');
            return;
        }

        let result;
        try {
            result = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch {
            progressEl.classList.add('hidden');
            showPhaseError('phase7Error', 'Некорректный ответ');
            return;
        }

        if (result.error) {
            progressEl.classList.add('hidden');
            showPhaseError('phase7Error', result.error);
            return;
        }

        const outputPath = result.output_path || '';
        if (!outputPath) {
            progressEl.classList.add('hidden');
            showPhaseError('phase7Error', 'Нет выходного файла');
            return;
        }

        getPhase(7).data.outputPath = outputPath;
        progressEl.classList.add('hidden');

        document.getElementById('assemblyFill').style.width = '100%';
        document.getElementById('assemblyPct').textContent = '100%';

        // Показываем карточку успеха с информацией о файле
        const normalized = outputPath.replace(/\\/g, '/');
        const fileName = normalized.substring(normalized.lastIndexOf('/') + 1);
        const dirName = normalized.substring(normalized.lastIndexOf('/', normalized.lastIndexOf('/') - 1) + 1, normalized.lastIndexOf('/'));
        document.getElementById('videoFilePath').textContent = dirName + '/' + fileName;
        const fileSize = result.file_size;
        if (fileSize) {
            const sizeMB = (fileSize / (1024 * 1024)).toFixed(1);
            document.getElementById('videoFileSize').textContent = sizeMB + ' МБ';
        }
        playerWrapper.classList.remove('hidden');
        resultActions.classList.remove('hidden');

        triggerCelebration();
        getPhase(7).status = 'completed';
        updateStepper();

        logToConsole(`Видео собрано: ${outputPath}`);
        showToast('Видео успешно собрано!', 'success');
    }

    function retryPhase7() { assembleVideo(); }

    function triggerCelebration() {
        const effect = document.getElementById('celebrationEffect');
        if (!effect) return;
        effect.classList.add('celebrating');
        setTimeout(() => { effect.classList.remove('celebrating'); }, 3000);
    }

    function playVideo() {
        const outputPath = getPhase(7).data.outputPath;
        if (!outputPath) return;
        pyApi('open_file', outputPath);
    }

    function openFolder() {
        const outputPath = getPhase(7).data.outputPath;
        if (!outputPath) return;
        // Normalize to forward slashes first, then extract directory
        const normalized = outputPath.replace(/\\/g, '/');
        const lastSlash = normalized.lastIndexOf('/');
        const dirPath = lastSlash > 0 ? outputPath.substring(0, lastSlash) : outputPath;
        pyApi('clone_open_folder', dirPath);
    }

    function newClone() {
        wizardState.phases.forEach((phase, idx) => {
            phase.status = idx === 0 ? 'active' : 'pending';
            switch (phase.id) {
                case 1: phase.data = { url: '', videoId: '', language: '', valid: false, mode: 'url', filePath: '', aspectRatio: '16:9' }; break;
                case 2: phase.data = { frames: [] }; break;
                case 3: phase.data = {
                    duration: 5, language: 'ru', uniquify: true,
                    imageGen: 'banana_gem_pix_2', useVeo: false, veoModelTier: 'lite', veoStartFrame: false, genMode: 'normal',
                    sequentialImages: false, pairedVeoFrames: false,
                    whiskReferences: { subject: [], scene: [], style: [] },
                    voice: 'edge_tts', voiceName: 'Dmitry', voicerTemplate: '', yoyoTemplate: '', voicerMat3uVoice: '', elevenlabsWebVoiceId: '',
                    musicTrack: 'None', musicVol: 0.10, dualAudio: false,
                    quality: 'standard', kenBurns: true, fadeTransitions: false,
                    subtitlesEnabled: false
                }; break;
                case 4: phase.data = { styleDescription: '' }; break;
                case 5: phase.data = { scenes: [], totalScenes: 0, estimatedDuration: 0 }; break;
                case 6: phase.data = { progress: {} }; break;
                case 7: phase.data = { outputPath: '', projectDir: '' }; break;
            }
        });
        wizardState.generating = false;
        wizardState.autoAdvance = false;
        if (wizardState.generationInterval) {
            clearInterval(wizardState.generationInterval);
            wizardState.generationInterval = null;
        }

        document.getElementById('urlInput').value = '';
        document.getElementById('urlStatus').className = 'url-input-status';
        document.getElementById('urlError').textContent = '';
        document.getElementById('shortsWarning').classList.add('hidden');
        document.getElementById('languageBadge').classList.add('hidden');

        // Reset file mode UI
        setInputMode('url');
        var fileSelectedInfo = document.getElementById('fileSelectedInfo');
        if (fileSelectedInfo) fileSelectedInfo.classList.add('hidden');
        var fileProcessing = document.getElementById('fileProcessing');
        if (fileProcessing) fileProcessing.classList.add('hidden');
        var fileError = document.getElementById('fileError');
        if (fileError) { fileError.classList.add('hidden'); fileError.textContent = ''; }
        var fileLangBadge = document.getElementById('fileLangBadge');
        if (fileLangBadge) fileLangBadge.classList.add('hidden');
        var fileFormatBadge = document.getElementById('fileFormatBadge');
        if (fileFormatBadge) fileFormatBadge.classList.add('hidden');
        var cloneFormatBadge = document.getElementById('cloneFormatBadge');
        if (cloneFormatBadge) cloneFormatBadge.classList.add('hidden');

        resetThumbnailCards();

        selectDuration(5);
        const langSelect = document.getElementById('langSelect');
        if (langSelect) langSelect.value = 'ru';
        // Uniquification toggle removed
        const toggle = document.getElementById('uniqueToggle');
        if (toggle) {
            toggle.classList.remove('active');
            toggle.setAttribute('aria-checked', 'false');
        }
        syncPhase3ToDOM();

        document.getElementById('overallPct').textContent = '0%';
        document.getElementById('overallProgressFill').style.width = '0%';
        ['Images', 'Video', 'Audio'].forEach(type => {
            document.getElementById(`gen${type}Counter`).textContent = '0 / 0';
            document.getElementById(`gen${type}Fill`).style.width = '0%';
            const statusEl = document.getElementById(`gen${type}Status`);
            statusEl.textContent = '';
            statusEl.style.color = '';
        });
        const asmSection = document.getElementById('genAssembly');
        if (asmSection) asmSection.classList.add('hidden');
        const asmDetail = document.getElementById('genAssemblyDetail');
        if (asmDetail) asmDetail.textContent = '';
        const asmFill = document.getElementById('genAssemblyFill');
        if (asmFill) asmFill.style.width = '0%';
        const asmCounter = document.getElementById('genAssemblyCounter');
        if (asmCounter) asmCounter.textContent = '0%';
        // Reset thumbnails
        _lastThumbnailCount = 0;
        const thumbGrid = document.getElementById('genThumbnailsGrid');
        if (thumbGrid) thumbGrid.innerHTML = '';

        document.getElementById('videoPlayerWrapper').classList.add('hidden');
        document.getElementById('resultActions').classList.add('hidden');

        goToPhase(1);
        logToConsole('Визард сброшен. Готов к новому клону.');
    }

    // ========== INITIALIZATION ==========

    async function init() {
        logToConsole('Инициализация Clone Wizard...');

        // Set up URL input event listeners
        const urlInput = document.getElementById('urlInput');
        if (urlInput) {
            urlInput.addEventListener('input', onUrlInput);
            urlInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    clearTimeout(_urlValidateTimeout);
                    validateUrl();
                }
            });
            urlInput.addEventListener('paste', () => {
                clearTimeout(_urlValidateTimeout);
                setTimeout(() => validateUrl(), 100);
            });
        }

        // Duration preset buttons
        document.querySelectorAll('.duration-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const duration = btn.dataset.duration;
                if (duration) selectDuration(parseInt(duration));
            });
        });

        // Custom duration input
        const customDuration = document.getElementById('customDuration');
        if (customDuration) customDuration.addEventListener('input', onCustomDuration);

        // Language selector
        const langSelect = document.getElementById('langSelect');
        if (langSelect) langSelect.addEventListener('change', onLanguageChange);

        // Style textarea
        const styleTextarea = document.getElementById('styleTextarea');
        if (styleTextarea) styleTextarea.addEventListener('input', onStyleEdit);

        // Restore Phase 3 UI from persisted state
        syncPhase3ToDOM();
        loadCloneMusicFiles();

        // If wizard was on a later phase, restore that phase; otherwise start at phase 1
        if (wizardState.currentPhase > 1) {
            goToPhase(wizardState.currentPhase);

            // Resume progress polling if generation is still running
            if (wizardState.generating && !wizardState.generationInterval) {
                logToConsole('Возобновление отслеживания прогресса генерации...');
                const stopWrapper = document.getElementById('genStopWrapper');
                if (stopWrapper) stopWrapper.classList.remove('hidden');
                wizardState.generationInterval = setInterval(pollProgress, 2000);
                pollProgress();  // Immediate update to restore counters
            } else if (!wizardState.generating && getPhase(6).status === 'completed') {
                // Generation finished while we were away or before tab switch —
                // do a single poll to restore the final counters in the DOM
                pollProgress();
            }
        } else {
            // Check for resume state
            try {
                const stateRaw = await pyApi('clone_get_wizard_state');
                if (stateRaw) {
                    const state = typeof stateRaw === 'string' ? JSON.parse(stateRaw) : stateRaw;
                    if (state.last_phase > 0) {
                        logToConsole(`Доступно возобновление: фаза ${state.last_phase}`);
                    }
                }
            } catch {
                // Resume check is optional
            }
            goToPhase(1);
        }
        logToConsole('Clone Wizard готов');

        // Load saved projects
        loadSavedProjects();
    }

    /**
     * Lightweight pause — stops timers but preserves wizard state.
     * Called from app.js navigateTo() when the user leaves the clone tab.
     */
    function pause() {
        clearTimeout(_urlValidateTimeout);
        if (wizardState.generationInterval) {
            clearInterval(wizardState.generationInterval);
            wizardState.generationInterval = null;
        }
    }

    /**
     * Full cleanup when leaving clone page.
     * IMPORTANT: This must be called from app.js navigateTo() when the user
     * navigates away from the clone wizard page, e.g.:
     *   if (window.CloneWizard) CloneWizard.destroy();
     * Otherwise generation intervals and pending timeouts will keep running.
     */
    function destroy() {
        pause();
        wizardState.generating = false;
    }

    // ========== SESSION PERSISTENCE ==========

    async function loadSavedProjects() {
        try {
            const raw = await pyApi('clone_load_sessions');
            const sessions = JSON.parse(raw);
            const bar = document.getElementById('cloneProjectsBar');
            const countEl = document.getElementById('cloneProjectsCount');
            if (sessions.length > 0 && bar) {
                bar.style.display = '';
                if (countEl) countEl.textContent = sessions.length;
            } else if (bar) {
                bar.style.display = 'none';
            }
            return sessions;
        } catch (e) {
            console.error('loadSavedProjects error:', e);
            return [];
        }
    }

    async function showSavedProjects() {
        const listEl = document.getElementById('cloneProjectsList');
        if (!listEl) return;

        if (listEl.style.display !== 'none') {
            listEl.style.display = 'none';
            return;
        }

        const sessions = await loadSavedProjects();
        if (sessions.length === 0) {
            listEl.innerHTML = '<div style="text-align:center;padding:16px;color:var(--text-muted);font-size:13px;">Нет сохранённых проектов</div>';
            listEl.style.display = '';
            return;
        }

        const phaseNames = {1:'URL',2:'Референсы',3:'Настройки',4:'Стиль',5:'Скрипт',6:'Генерация',7:'Сборка'};
        listEl.innerHTML = sessions.map(s => {
            const date = s.timestampHuman || new Date(s.timestamp * 1000).toLocaleString();
            const phaseName = phaseNames[s.currentPhase] || ('Фаза ' + s.currentPhase);
            const title = s.title || s.url || 'Без названия';
            return '<div class="clone-project-card">' +
                '<div class="project-info">' +
                    '<div class="project-title" title="' + title.replace(/"/g, '&quot;') + '">' + title + '</div>' +
                    '<div class="project-meta">' + phaseName + ' &bull; ' + date + '</div>' +
                '</div>' +
                '<div class="project-actions">' +
                    '<button class="btn btn-sm btn-primary" onclick="CloneWizard.restoreProject(\'' + s.id + '\')">Продолжить</button>' +
                    '<button class="btn btn-sm btn-ghost" onclick="CloneWizard.deleteProject(\'' + s.id + '\')">' +
                        '<span class="material-icons-round" style="font-size:16px;">delete</span>' +
                    '</button>' +
                '</div>' +
            '</div>';
        }).join('');
        listEl.style.display = '';
    }

    async function restoreProject(sessionId) {
        try {
            const raw = await pyApi('clone_restore_session', sessionId);
            const session = JSON.parse(raw);
            if (session.error) {
                showToast(session.error, 'error');
                return;
            }

            const data = session.wizardData || {};
            // Миграция: старые сессии (8 фаз с уникализацией) → новые (7 фаз)
            let targetPhase = session.currentPhase || 1;
            const isOld8Phase = targetPhase > 7
                || session.totalPhases === 8
                || (targetPhase >= 6 && data.uniqueness_score !== undefined);
            if (isOld8Phase && targetPhase >= 6) {
                // old 6 (уникализация) → 5 (скрипт)
                // old 7 (генерация) → 6
                // old 8 (сборка) → 7
                targetPhase = targetPhase === 6 ? 5 : targetPhase - 1;
            }

            // Phase 1
            if (data.url) getPhase(1).data.url = data.url;
            if (data.video_id) getPhase(1).data.videoId = data.video_id;
            if (data.language) getPhase(1).data.language = data.language;
            getPhase(1).data.valid = true;

            // File mode restoration
            if (data.source_mode === 'file') {
                getPhase(1).data.mode = 'file';
                getPhase(1).data.filePath = data.source_file || '';
                // aspect_ratio may be in generation_settings or directly in data
                var gs_ = data.generation_settings || {};
                getPhase(1).data.aspectRatio = gs_.aspect_ratio || data.aspect_ratio || '16:9';
                setInputMode('file');
                // Show file name in UI
                if (data.source_file) {
                    var fileName = data.source_file.split(/[\\/]/).pop();
                    var fileNameEl = document.getElementById('fileSelectedName');
                    var fileInfoEl = document.getElementById('fileSelectedInfo');
                    if (fileNameEl) fileNameEl.textContent = fileName;
                    if (fileInfoEl) fileInfoEl.classList.remove('hidden');
                }
            } else {
                getPhase(1).data.mode = 'url';
                // Restore aspect_ratio even for URL mode (detected during extract_reference_frames)
                var gs__ = data.generation_settings || {};
                getPhase(1).data.aspectRatio = gs__.aspect_ratio || '16:9';
            }

            // Phase 2 — prefer base64 data URLs (file:// doesn't work reliably in pywebview)
            if (data.frames_b64 && data.frames_b64.length > 0) {
                getPhase(2).data.frames = data.frames_b64;
            } else if (data.frames_paths) {
                getPhase(2).data.frames = data.frames_paths;
            }

            // Phase 3
            const gs = data.generation_settings || {};
            const p3 = getPhase(3).data;
            if (gs.imageGen) p3.imageGen = gs.imageGen;
            if (gs.useVeo !== undefined) p3.useVeo = gs.useVeo;
            if (gs.veoModelTier) p3.veoModelTier = gs.veoModelTier;
            if (gs.voice) p3.voice = gs.voice;
            if (gs.voiceName) p3.voiceName = gs.voiceName;
            if (gs.voicerTemplate) p3.voicerTemplate = gs.voicerTemplate;
            if (gs.yoyoTemplate) p3.yoyoTemplate = gs.yoyoTemplate;
            if (gs.voicerMat3uVoice) p3.voicerMat3uVoice = gs.voicerMat3uVoice;
            if (gs.elevenlabsWebVoiceId) p3.elevenlabsWebVoiceId = gs.elevenlabsWebVoiceId;
            if (gs.genMode) p3.genMode = gs.genMode;
            if (gs.sequentialImages !== undefined) p3.sequentialImages = gs.sequentialImages;
            if (gs.pairedVeoFrames !== undefined) p3.pairedVeoFrames = gs.pairedVeoFrames;
            if (gs.veoStartFrame !== undefined) p3.veoStartFrame = gs.veoStartFrame;
            if (gs.whiskReferences) p3.whiskReferences = gs.whiskReferences;
            if (data.language) p3.language = data.language;
            if (gs.sceneMode) p3.sceneMode = gs.sceneMode;
            if (gs.sceneCustomType) p3.sceneCustomType = gs.sceneCustomType;
            if (gs.sceneCustomValue) p3.sceneCustomValue = gs.sceneCustomValue;

            // Phase 4
            if (data.style_desc) getPhase(4).data.styleDescription = data.style_desc;

            // Phase 5
            if (data.scenes) {
                getPhase(5).data.scenes = data.scenes;
                getPhase(5).data.totalScenes = data.scenes.length;
            }

            // Phase 6
            if (data.generated_files) getPhase(6).data.generatedFiles = data.generated_files;

            // Phase 7
            if (data.project_dir) getPhase(7).data.projectDir = data.project_dir;

            // Auto-advance
            wizardState.autoAdvance = session.autoAdvance || false;

            // Mark completed phases
            for (var i = 1; i < targetPhase; i++) {
                getPhase(i).status = 'completed';
            }
            getPhase(targetPhase).status = 'active';

            // Restore URL input value
            var urlInput = document.getElementById('urlInput');
            if (urlInput && data.url) urlInput.value = data.url;

            // Sync Phase 3 UI to restored data
            syncPhase3ToDOM();
            loadCloneMusicFiles();

            // Hide projects list
            var listEl = document.getElementById('cloneProjectsList');
            if (listEl) listEl.style.display = 'none';

            // Set restored flag so triggerPhaseEntry skips re-running completed actions
            wizardState.restored = true;

            // Navigate to target phase and render its data from state
            goToPhase(targetPhase);

            // Restore format badge if available (D-11)
            if (targetPhase >= 3) {
                var aspectRatio = getPhase(1).data.aspectRatio || '16:9';
                var formatBadgeEl = document.getElementById('cloneFormatBadge');
                if (formatBadgeEl) {
                    formatBadgeEl.textContent = aspectRatio === '9:16' ? 'Вертикальное (9:16)' : 'Горизонтальное (16:9)';
                    formatBadgeEl.classList.remove('hidden');
                }
            }

            // Render DOM for the target phase from restored data
            tryRestorePhaseFromState(targetPhase);

            // Also render DOM for visible completed phases (so Back navigation works)
            for (var p = 2; p < targetPhase; p++) {
                tryRestorePhaseFromState(p);
            }

            showToast('Проект восстановлен: фаза ' + targetPhase, 'success');
            logToConsole(`Сессия восстановлена на фазе ${targetPhase}`);

            // If restored to phase 6, show resume button so user can
            // regenerate failed items without re-running from scratch
            if (targetPhase === 6 && data.project_dir) {
                var resumeW = document.getElementById('genResumeWrapper');
                if (resumeW) {
                    resumeW.classList.remove('hidden');
                    var cnt = document.getElementById('genResumeFailedCount');
                    if (cnt) cnt.textContent = '?';
                }
            }

            // If restored to phase 7 (assembly), auto-start assembly
            if (targetPhase === 7 && data.project_dir) {
                // Check if Final.mp4 already exists — show result directly
                setTimeout(async () => {
                    assembleVideo();
                }, PHASE_TRANSITION_MS + 100);
            }

        } catch (e) {
            console.error('restoreProject error:', e);
            showToast('Ошибка восстановления проекта', 'error');
        }
    }

    async function deleteProject(sessionId) {
        try {
            await pyApi('clone_delete_session', sessionId);
            showToast('Проект удалён', 'info');
            await showSavedProjects();
        } catch (e) {
            console.error('deleteProject error:', e);
        }
    }

    async function autoSaveSession() {
        try {
            await pyApi('clone_save_session', wizardState.currentPhase, wizardState.autoAdvance);
        } catch (e) {
            console.warn('autoSaveSession error:', e);
        }
    }

    // ========== SCENARIO VIEWER ==========

    async function openScenarioModal() {
        const raw = await pyApi('clone_get_scenario_text');
        let result;
        try {
            result = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch { return; }

        if (result.error) {
            logToConsole('Ошибка: ' + result.error, 'error');
            return;
        }

        document.getElementById('scenarioTextarea').value = result.text;
        document.getElementById('scenarioStatus').textContent = '';
        document.getElementById('scenarioModal').classList.remove('hidden');

        // Close on Escape key or backdrop click
        document.addEventListener('keydown', _scenarioEscHandler);
        document.getElementById('scenarioModal').addEventListener('click', _scenarioBackdropHandler);
    }

    function _scenarioEscHandler(e) {
        if (e.key === 'Escape') closeScenarioModal();
    }

    function _scenarioBackdropHandler(e) {
        if (e.target === document.getElementById('scenarioModal')) closeScenarioModal();
    }

    function closeScenarioModal() {
        document.getElementById('scenarioModal').classList.add('hidden');
        document.removeEventListener('keydown', _scenarioEscHandler);
    }

    async function saveScenarioChanges() {
        const text = document.getElementById('scenarioTextarea').value;
        const statusEl = document.getElementById('scenarioStatus');
        statusEl.textContent = 'Сохранение...';

        const raw = await pyApi('clone_update_narrations', text);
        let result;
        try {
            result = typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch {
            statusEl.textContent = 'Ошибка сохранения';
            return;
        }

        if (result.success) {
            statusEl.textContent = `Обновлено ${result.updated} из ${result.total} нарраций`;
            // Update wizardState scenes with new narrations
            const scenes = getPhase(5).data.scenes;
            const lines = text.split('\n');
            const pattern = /^(\d+)\.\s*(.+)$/;
            for (const line of lines) {
                const m = line.match(pattern);
                if (m) {
                    const idx = parseInt(m[1]) - 1;
                    if (idx >= 0 && idx < scenes.length) {
                        scenes[idx].narration = m[2].trim();
                    }
                }
            }
            renderSceneCards(scenes);
            await autoSaveSession();
        } else {
            statusEl.textContent = result.error || 'Ошибка';
        }
    }

    // ========== PUBLIC API ==========

    return {
        init,
        destroy,
        goNext,
        goBack,
        goToPhase,
        setInputMode,
        selectVideoFile,
        logToConsole,
        updateAssemblyProgress,
        retryPhase2,
        retryPhase4,
        retryPhase5,
        retryPhase6,
        retryPhase7,
        toggleUnique,
        selectDuration,
        onCustomDuration,
        onCloneSceneModeChange,
        onCloneSceneTypeChange,
        onCloneSceneValueChange,
        onSettingChange,
        onTtsToggle,
        onVoiceChange,
        onEdgeLocaleChange,
        toggleVeo: cloneToggleVeo,
        onVeoModelTierChange: cloneOnVeoModelTierChange,
        toggleSequentialImages: cloneToggleSequentialImages,
        togglePairedVeo: cloneTogglePairedVeo,
        toggleVeoStartFrame: cloneToggleVeoStartFrame,
        toggleAccordion,
        toggleSetting,
        toggleSubtitles,
        toggleAutoAdvance,
        loadVoicerTemplates,
        loadYoyoTemplates,
        loadVoicerMat3uVoicesClone,
        loadElevenWebVoicesClone,
        selectMusicFolder,
        loadCloneMusicFiles,
        stopGeneration,
        resumeGeneration,
        skipToAssembly,
        playVideo,
        openFolder,
        newClone,
        pause,
        toggleSceneCollapse,
        onSceneEdit,
        openProjectFolder,
        // Whisk references accessor (for app.js renderWhiskReferences)
        _phase3Data: function() { return getPhase(3).data; },
        // Session persistence
        loadSavedProjects,
        showSavedProjects,
        restoreProject,
        deleteProject,
        autoSaveSession,
        // Scenario viewer
        openScenarioModal,
        closeScenarioModal,
        saveScenarioChanges
    };

})();
