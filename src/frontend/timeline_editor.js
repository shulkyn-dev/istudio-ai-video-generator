/* ═══════════════════════════════════════════════════════
   GoldWork Studio — Timeline Editor
   Phase 11 Plan 02 — Core JS module
   IIFE module: layout, video track, selection, DnD, zoom
   ═══════════════════════════════════════════════════════ */

const TimelineEditor = (function() {
    'use strict';

    // --- Private State ---
    let _projectPath = null;
    let _projectName = '';
    let _scenes = [];
    let _selectedScene = -1;
    let _sceneBlockWidth = 100; // px, adjustable by zoom
    let _musicData = null;
    let _srtPath = null;
    let _hasFinal = false;
    let _isOpen = false;
    let _container = null;
    let _dragSourceIdx = -1;
    let _zoomTimer = null;
    let _activeAudio = null; // for TTS playback tracking
    let _editingScene = -1;    // index of scene being edited in panel, -1 = closed
    let _keydownHandler = null;
    let _clickOutsideHandler = null;
    let _wheelHandler = null;
    let _currentAudio = null;    // Audio element currently playing
    let _currentAudioIdx = -1;   // Scene index of currently playing audio
    let _srtEntries = [];        // Parsed SRT entries [{index, startSec, endSec, text}, ...]
    let _musicTrim = { start: 0, end: 0 };  // seconds
    let _musicFileName = null;
    let _musicVol = 0.1;
    let _isTrimming = false;
    let _trimSide = null; // 'left' or 'right'
    let _totalDuration = 0;  // estimated total project duration in seconds
    let _musicSaveTimer = null; // debounce timer for music settings save
    let _rebuildPopoverOpen = false;
    let _videoPlayerUrl = null;  // Blob URL for cleanup
    let _rebuildPollTimer = null; // polling for Final.mp4 after rebuild
    let _previewMode = 'auto'; // 'final' | 'scene' | 'auto'
    let _regenPollTimer = null;  // polling for regen completion
    let _regenActive = false;    // whether regen is in progress
    let _aspectRatio = '16:9';   // из checkpoint, для пересборки
    // Performance: IntersectionObserver для ленивой подгрузки миниатюр и
    // освобождения памяти вне viewport'а (важно при 100+ сценах).
    let _thumbObserver = null;
    let _zoomRafPending = false; // throttle Ctrl+Wheel zoom rerender через rAF
    let _scrollbarUpdateFn = null; // ref to custom scrollbar update fn (for zoom sync)

    // ========== LAYOUT RENDERING ==========

    function _renderLayout() {
        const contentArea = document.getElementById('contentArea');
        if (!contentArea) return;

        // Clear content area
        contentArea.innerHTML = '';

        const container = document.createElement('div');
        container.className = 'tl-container tl-fade-in';
        container.innerHTML = `
            <!-- Preview panel (top) -->
            <div class="tl-preview">
                <div class="tl-preview-player">
                    <video id="tlPlayer" controls style="display:none;"></video>
                    <img id="tlPreviewImg" alt="">
                </div>
                <div class="tl-preview-info">
                    <h2>${_escHtml(_projectName)}</h2>
                    <span class="tl-scene-counter" id="tlSceneCounter">
                        ${_scenes.length > 0 ? 'Сцена 1 из ' + _scenes.length : 'Нет сцен'}
                    </span>
                    <div style="display:flex; gap:4px; margin-top:8px;">
                        <button class="btn btn-ghost btn-sm${_hasFinal ? '' : ' disabled'}" id="tlPreviewFinal" onclick="TimelineEditor._showFinal()" style="font-size:11px; padding:4px 8px;"${_hasFinal ? '' : ' disabled'}>Final.mp4</button>
                        <button class="btn btn-ghost btn-sm" id="tlPreviewScene" onclick="TimelineEditor._showCurrentScene()" style="font-size:11px; padding:4px 8px;">Сцена</button>
                    </div>
                    <div style="flex:1;"></div>
                    <div style="display:flex; flex-direction:column; gap:8px; position:relative;" id="tlRebuildBtnContainer">
                        <button class="btn btn-gold btn-sm" onclick="TimelineEditor.rebuild()">
                            <span class="material-icons-round" style="font-size:16px;">replay</span> Пересобрать Final.mp4
                        </button>
                        <div style="display:flex; gap:8px;">
                            <button class="btn btn-ghost btn-sm" onclick="TimelineEditor.openFolder()" style="flex:1;">
                                <span class="material-icons-round" style="font-size:16px;">folder_open</span> Открыть папку
                            </button>
                            <button class="btn btn-ghost btn-sm" onclick="TimelineEditor.close()" style="flex:1;">
                                <span class="material-icons-round" style="font-size:16px;">arrow_back</span> К проектам
                            </button>
                        </div>
                    </div>
                </div>
            </div>

            <!-- Timeline tracks (bottom) -->
            <div class="tl-tracks">
                <div class="tl-track-labels">
                    <div class="tl-label">Видео/Фото</div>
                    <div class="tl-label">Audio TTS</div>
                    <div class="tl-label">Музыка</div>
                    <div class="tl-label">Субтитры</div>
                </div>
                <div class="tl-track-content" id="tlTrackContent">
                    <div class="tl-track tl-track-video" id="tlTrackVideo"></div>
                    <div class="tl-track tl-track-audio" id="tlTrackAudio"></div>
                    <div class="tl-track tl-track-music" id="tlTrackMusic"></div>
                    <div class="tl-track tl-track-subs" id="tlTrackSubs"></div>
                    <div class="tl-zoom-indicator" id="tlZoomIndicator"></div>
                </div>
                <button class="tl-scroll-btn tl-scroll-left" id="tlScrollLeft" onclick="TimelineEditor._scrollLeft()">
                    <span class="material-icons-round">chevron_left</span>
                </button>
                <button class="tl-scroll-btn tl-scroll-right" id="tlScrollRight" onclick="TimelineEditor._scrollRight()">
                    <span class="material-icons-round">chevron_right</span>
                </button>
            </div>

            <!-- Custom horizontal scrollbar (replaces broken native webkit scrollbar in WebView2) -->
            <div class="tl-hscroll-row" id="tlHScrollRow">
                <div class="tl-hscroll-pad"></div>
                <div class="tl-hscroll" id="tlHScroll">
                    <div class="tl-hscroll-thumb" id="tlHScrollThumb"></div>
                </div>
            </div>

            <!-- Edit panel (sidebar, hidden by default, Plan 03) -->
            <div class="tl-edit-panel" id="tlEditPanel"></div>

            <!-- Context menu (hidden, positioned fixed) -->
            <div class="tl-ctx-menu" id="tlCtxMenu" style="display:none;" data-scene-idx="-1">
                <div class="tl-ctx-item" onclick="TimelineEditor.editScene()">
                    <span class="material-icons-round" style="font-size:16px;">edit</span> Редактировать
                </div>
                <div class="tl-ctx-item" onclick="TimelineEditor.regenPhoto()">
                    <span class="material-icons-round" style="font-size:16px;">image</span> Перeген фото
                </div>
                <div class="tl-ctx-item" onclick="TimelineEditor.regenVideo()">
                    <span class="material-icons-round" style="font-size:16px;">videocam</span> Перeген видео
                </div>
                <div class="tl-ctx-item" onclick="TimelineEditor.regenAll()">
                    <span class="material-icons-round" style="font-size:16px;">refresh</span> Перeген всё
                </div>
                <div class="tl-ctx-sep"></div>
                <div class="tl-ctx-item tl-ctx-danger" onclick="TimelineEditor.deleteScene()">
                    <span class="material-icons-round" style="font-size:16px;">delete</span> Удалить
                </div>
            </div>
        `;

        contentArea.appendChild(container);
        _container = container;
    }

    // ========== VIDEO TRACK (D-01, D-03) ==========

    function _renderVideoTrack() {
        const track = document.getElementById('tlTrackVideo');
        if (!track) return;

        // Уничтожить старый observer перед очисткой DOM (Iframe-узлы уходят)
        if (_thumbObserver) {
            try { _thumbObserver.disconnect(); } catch (_) {}
            _thumbObserver = null;
        }
        track.innerHTML = '';

        // Batch insertion через DocumentFragment — одно layout-обновление вместо N
        const frag = document.createDocumentFragment();
        _scenes.forEach(function(scene, i) {
            const block = document.createElement('div');
            block.className = 'tl-block tl-block-video';
            block.draggable = true;
            block.dataset.idx = i;
            block.style.width = _sceneBlockWidth + 'px';

            if (scene.thumbnail) {
                // data-src вместо src — реально ставим src только когда блок
                // попадает в viewport через IntersectionObserver. Для data: URI
                // loading="lazy" не работает, поэтому делаем руками.
                block.innerHTML =
                    '<img data-src="' + scene.thumbnail + '" class="tl-block-thumb" alt="">' +
                    '<span class="tl-block-idx">' + (i + 1) + '</span>';
            } else {
                block.innerHTML =
                    '<span class="material-icons-round" style="font-size:20px; color:var(--text-tertiary);">image</span>' +
                    '<span class="tl-block-idx">' + (i + 1) + '</span>';
            }

            // Listeners навешиваются через event delegation на track ниже,
            // чтобы не плодить ~900 listeners на 100 сцен.
            frag.appendChild(block);
        });
        track.appendChild(frag);

        _attachVideoTrackDelegation(track);
        _observeThumbnails(track);
    }

    // Event delegation: один набор listeners на track вместо 7×N на блоках.
    function _attachVideoTrackDelegation(track) {
        if (track._tlDelegated) return;
        track._tlDelegated = true;

        track.addEventListener('click', function(e) {
            var block = e.target.closest('.tl-block-video');
            if (!block || !track.contains(block)) return;
            var idx = parseInt(block.dataset.idx, 10);
            if (!isNaN(idx)) _selectScene(idx);
        });
        track.addEventListener('contextmenu', function(e) {
            var block = e.target.closest('.tl-block-video');
            if (!block || !track.contains(block)) return;
            var idx = parseInt(block.dataset.idx, 10);
            if (!isNaN(idx)) _showContextMenu(e, idx);
        });
        track.addEventListener('dragstart', function(e) {
            var block = e.target.closest('.tl-block-video');
            if (!block || !track.contains(block)) return;
            var idx = parseInt(block.dataset.idx, 10);
            if (!isNaN(idx)) _onDragStart(e, idx);
        });
        track.addEventListener('dragover', function(e) { _onDragOver(e); });
        track.addEventListener('dragleave', function(e) { _onDragLeave(e); });
        track.addEventListener('drop', function(e) {
            var block = e.target.closest('.tl-block-video');
            if (!block || !track.contains(block)) return;
            var idx = parseInt(block.dataset.idx, 10);
            if (!isNaN(idx)) _onDrop(e, idx);
        });
        track.addEventListener('dragend', function(e) { _onDragEnd(e); });
    }

    // IntersectionObserver — лениво проставляет img.src когда блок виден,
    // и снимает src когда блок уходит далеко за вьюпорт (экономия памяти).
    function _observeThumbnails(track) {
        var scroller = document.getElementById('tlTrackContent');
        if (!('IntersectionObserver' in window)) {
            // Fallback — просто проставим все src как было
            track.querySelectorAll('img[data-src]').forEach(function(img) {
                img.src = img.dataset.src;
            });
            return;
        }

        _thumbObserver = new IntersectionObserver(function(entries) {
            entries.forEach(function(entry) {
                var img = entry.target;
                if (entry.isIntersecting) {
                    if (!img.src && img.dataset.src) {
                        img.src = img.dataset.src;
                    }
                } else {
                    // Далеко за экраном — освобождаем декодированный bitmap
                    if (img.src) {
                        img.removeAttribute('src');
                    }
                }
            });
        }, {
            root: scroller || null,
            // Предзагрузка ±1 экрана, чтобы скролл оставался плавным
            rootMargin: '200px 400px 200px 400px',
            threshold: 0,
        });

        track.querySelectorAll('img[data-src]').forEach(function(img) {
            _thumbObserver.observe(img);
        });
    }

    // ========== AUDIO TTS TRACK (D-11) ==========

    function _renderAudioTrack() {
        var track = document.getElementById('tlTrackAudio');
        if (!track) return;
        track.innerHTML = '';

        var frag = document.createDocumentFragment();
        _scenes.forEach(function(scene, i) {
            var block = document.createElement('div');
            block.className = 'tl-block tl-block-audio';
            block.dataset.idx = i;
            block.style.width = _sceneBlockWidth + 'px';

            if (scene.has_audio && scene.audio_path) {
                block.innerHTML = '<span class="material-icons-round">volume_up</span>';
                block.style.cursor = 'pointer';
                block.dataset.playable = '1';
            } else {
                block.innerHTML = '<span class="material-icons-round" style="opacity:0.3;">volume_off</span>';
            }

            // Restore playing state if this scene is currently playing
            if (_currentAudioIdx === i && _currentAudio && !_currentAudio.paused) {
                block.classList.add('playing');
            }

            frag.appendChild(block);
        });
        track.appendChild(frag);

        // Event delegation: один click-listener на весь track вместо N
        if (!track._tlDelegated) {
            track._tlDelegated = true;
            track.addEventListener('click', function(e) {
                var block = e.target.closest('.tl-block-audio');
                if (!block || !track.contains(block)) return;
                if (block.dataset.playable !== '1') return;
                var idx = parseInt(block.dataset.idx, 10);
                if (isNaN(idx)) return;
                e.stopPropagation();
                _toggleAudioPlayback(idx);
            });
        }
    }

    async function _toggleAudioPlayback(idx) {
        // If same scene is playing -> pause it
        if (_currentAudioIdx === idx && _currentAudio && !_currentAudio.paused) {
            _currentAudio.pause();
            var playingBlock = document.querySelector('#tlTrackAudio .tl-block-audio[data-idx="' + idx + '"]');
            if (playingBlock) playingBlock.classList.remove('playing');
            _currentAudioIdx = -1;
            return;
        }

        // If different scene is playing -> stop it first
        if (_currentAudio && !_currentAudio.paused) {
            _currentAudio.pause();
            var prevBlock = document.querySelector('#tlTrackAudio .tl-block-audio[data-idx="' + _currentAudioIdx + '"]');
            if (prevBlock) prevBlock.classList.remove('playing');
        }

        // Load and play audio for scene idx
        var scene = _scenes[idx];
        if (!scene || !scene.audio_path) return;

        try {
            var base64Data = await pyApi('get_file_base64', scene.audio_path);
            if (!base64Data) {
                showToast('Аудио файл не найден', 'error');
                return;
            }

            var audio = new Audio(base64Data);
            _currentAudio = audio;
            _currentAudioIdx = idx;

            var block = document.querySelector('#tlTrackAudio .tl-block-audio[data-idx="' + idx + '"]');
            if (block) block.classList.add('playing');

            audio.addEventListener('ended', function() {
                if (block) block.classList.remove('playing');
                _currentAudioIdx = -1;
            });

            audio.addEventListener('error', function() {
                if (block) block.classList.remove('playing');
                _currentAudioIdx = -1;
                showToast('Ошибка воспроизведения аудио', 'error');
            });

            audio.play();
        } catch (e) {
            console.error('[TimelineEditor] Ошибка загрузки TTS аудио:', e);
            showToast('Ошибка загрузки аудио: ' + e, 'error');
            _currentAudioIdx = -1;
        }
    }

    // ========== MUSIC TRACK (D-09, D-10) ==========

    function _renderMusicTrack() {
        var track = document.getElementById('tlTrackMusic');
        if (!track) return;
        track.innerHTML = '';

        // Общая ширина видеотрека в пикселях — музыка магнитится к ней
        var videoTrackWidth = _scenes.length * (_sceneBlockWidth + 2);
        _totalDuration = _scenes.length * 5; // ~5s per scene (для trim в секундах)

        // Initialize music state from _musicData
        _musicFileName = (_musicData && _musicData.musicTrack && _musicData.musicTrack !== 'None') ? _musicData.musicTrack : null;
        _musicVol = (_musicData && typeof _musicData.musicVol === 'number') ? _musicData.musicVol : 0.1;
        if (_musicData && _musicData.music_trim) {
            _musicTrim = {
                start: _musicData.music_trim.start_sec || _musicData.music_trim.start || 0,
                end: _musicData.music_trim.end_sec || _musicData.music_trim.end || _totalDuration
            };
        } else {
            _musicTrim = { start: 0, end: _totalDuration };
        }

        if (!_musicFileName) {
            // No music: show "+" add button
            var addBtn = document.createElement('div');
            addBtn.className = 'tl-music-add';
            addBtn.setAttribute('aria-label', 'Добавить музыку');
            addBtn.title = 'Добавить музыку';
            addBtn.textContent = '+';
            addBtn.addEventListener('click', function() {
                _addMusic();
            });
            track.appendChild(addBtn);
        } else {
            // Music loaded: render music block with trim handles
            var wrapper = document.createElement('div');
            wrapper.style.cssText = 'position:relative; width:' + videoTrackWidth + 'px; height:100%;';

            var block = document.createElement('div');
            block.className = 'tl-block-music';
            block.id = 'tlMusicBlock';

            // Позиционирование привязано к ширине видеотрека (магнит)
            var leftPx = (_totalDuration > 0) ? (_musicTrim.start / _totalDuration * videoTrackWidth) : 0;
            var rightPx = (_totalDuration > 0) ? ((1 - _musicTrim.end / _totalDuration) * videoTrackWidth) : 0;
            block.style.left = leftPx + 'px';
            block.style.right = rightPx + 'px';
            block.style.position = 'absolute';
            block.style.top = '2px';
            block.style.bottom = '2px';

            // Left trim handle
            var handleLeft = document.createElement('div');
            handleLeft.className = 'tl-music-handle tl-music-handle-left';
            handleLeft.title = 'Обрезка начала';

            // Music label
            var icon = document.createElement('span');
            icon.className = 'material-icons-round';
            icon.style.fontSize = '16px';
            icon.textContent = 'music_note';

            var nameSpan = document.createElement('span');
            nameSpan.className = 'tl-music-name';
            nameSpan.style.cssText = 'overflow:hidden; text-overflow:ellipsis; white-space:nowrap; flex:1;';
            nameSpan.textContent = _musicFileName;

            // Right trim handle
            var handleRight = document.createElement('div');
            handleRight.className = 'tl-music-handle tl-music-handle-right';
            handleRight.title = 'Обрезка конца';

            block.appendChild(handleLeft);
            block.appendChild(icon);
            block.appendChild(nameSpan);
            block.appendChild(handleRight);

            wrapper.appendChild(block);

            // Volume control
            var volContainer = document.createElement('div');
            volContainer.className = 'tl-music-volume';
            volContainer.style.cssText = 'display:flex; align-items:center; gap:8px; padding:4px 8px; position:absolute; bottom:-28px; left:0; right:0;';

            var volLabel = document.createElement('span');
            volLabel.style.cssText = 'font-size:10px; color:var(--text-tertiary);';
            volLabel.textContent = 'Громкость';

            var volSlider = document.createElement('input');
            volSlider.type = 'range';
            volSlider.id = 'tlMusicVol';
            volSlider.min = '0';
            volSlider.max = '1';
            volSlider.step = '0.01';
            volSlider.value = String(_musicVol);
            volSlider.style.cssText = 'flex:1; accent-color:var(--success); height:4px;';

            var volValue = document.createElement('span');
            volValue.id = 'tlMusicVolLabel';
            volValue.style.cssText = 'font-size:10px; color:var(--text-tertiary); min-width:30px; text-align:right;';
            volValue.textContent = Math.round(_musicVol * 100) + '%';

            volContainer.appendChild(volLabel);
            volContainer.appendChild(volSlider);
            volContainer.appendChild(volValue);
            wrapper.appendChild(volContainer);

            track.appendChild(wrapper);

            // Setup event listeners
            _initMusicTrimHandles(block, handleLeft, handleRight);

            volSlider.addEventListener('input', function() {
                _musicVol = parseFloat(volSlider.value);
                volValue.textContent = Math.round(_musicVol * 100) + '%';
                _debouncedSaveMusicSettings();
            });
        }
    }

    async function _addMusic() {
        try {
            var raw = await pyApi('upload_music', _projectPath);
            if (!raw) return;

            var res = JSON.parse(raw);
            if (res.error) {
                showToast(res.error, 'error');
                return;
            }
            if (res.success && res.music_file) {
                _musicFileName = res.music_file;
                _musicTrim = { start: 0, end: _totalDuration };
                _musicVol = 0.1;

                // Update local music data
                _musicData = {
                    musicTrack: _musicFileName,
                    musicVol: _musicVol,
                    music_trim: { start_sec: _musicTrim.start, end_sec: _musicTrim.end }
                };

                await _saveMusicSettings();
                _renderMusicTrack();
                showToast('Музыка добавлена', 'success');
            }
        } catch (e) {
            console.error('[TimelineEditor] Ошибка загрузки музыки:', e);
            showToast('Ошибка загрузки музыки: ' + e, 'error');
        }
    }

    function _initMusicTrimHandles(block, handleLeft, handleRight) {
        var onTrimMove = null;
        var onTrimUp = null;

        // Ширина одной сцены для snap'а
        var sceneW = _sceneBlockWidth + 2;

        function startTrim(side, e) {
            e.preventDefault();
            e.stopPropagation();
            _isTrimming = true;
            _trimSide = side;

            // Берём wrapper (parent блока) для позиционирования
            var wrapperEl = block.parentElement;
            if (!wrapperEl) return;
            var wrapperRect = wrapperEl.getBoundingClientRect();
            var videoTrackWidth = _scenes.length * sceneW;

            onTrimMove = function(me) {
                if (!_isTrimming) return;
                var relX = me.clientX - wrapperRect.left;
                // Snap к границам сцен (каждая sceneW пикселей)
                var snappedPx = Math.round(relX / sceneW) * sceneW;
                snappedPx = Math.max(0, Math.min(snappedPx, videoTrackWidth));
                var timeSec = (snappedPx / videoTrackWidth) * _totalDuration;

                if (_trimSide === 'left') {
                    _musicTrim.start = Math.max(0, Math.min(timeSec, _musicTrim.end - 1));
                } else {
                    _musicTrim.end = Math.min(_totalDuration, Math.max(timeSec, _musicTrim.start + 1));
                }

                // Обновить позицию блока в пикселях
                var leftPx = (_totalDuration > 0) ? (_musicTrim.start / _totalDuration * videoTrackWidth) : 0;
                var rightPx = (_totalDuration > 0) ? ((1 - _musicTrim.end / _totalDuration) * videoTrackWidth) : 0;
                block.style.left = leftPx + 'px';
                block.style.right = rightPx + 'px';
            };

            onTrimUp = function() {
                _isTrimming = false;
                _trimSide = null;
                document.removeEventListener('mousemove', onTrimMove);
                document.removeEventListener('mouseup', onTrimUp);
                _saveMusicSettings();
            };

            document.addEventListener('mousemove', onTrimMove);
            document.addEventListener('mouseup', onTrimUp);
        }

        handleLeft.addEventListener('mousedown', function(e) { startTrim('left', e); });
        handleRight.addEventListener('mousedown', function(e) { startTrim('right', e); });
    }

    async function _saveMusicSettings() {
        if (!_projectPath || !_musicFileName) return;

        try {
            var settings = JSON.stringify({
                music_track: _musicFileName,
                music_vol: _musicVol,
                music_trim: { start_sec: _musicTrim.start, end_sec: _musicTrim.end }
            });
            var raw = await pyApi('save_music_settings', _projectPath, settings);
            if (raw) {
                var res = JSON.parse(raw);
                if (res.error) {
                    showToast('Ошибка сохранения настроек музыки', 'error');
                }
            }
        } catch (e) {
            console.error('[TimelineEditor] Ошибка сохранения музыки:', e);
            showToast('Ошибка сохранения настроек музыки', 'error');
        }
    }

    function _debouncedSaveMusicSettings() {
        if (_musicSaveTimer) clearTimeout(_musicSaveTimer);
        _musicSaveTimer = setTimeout(function() {
            _saveMusicSettings();
        }, 300);
    }

    // ========== SRT PARSER (D-13) ==========

    function _parseSrt(srtText) {
        var entries = [];
        var blocks = srtText.trim().split(/\n\n+/);
        for (var b = 0; b < blocks.length; b++) {
            var lines = blocks[b].split('\n');
            if (lines.length < 3) continue;
            var timeMatch = lines[1].match(/(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})/);
            if (!timeMatch) continue;
            var startSec = parseInt(timeMatch[1]) * 3600 + parseInt(timeMatch[2]) * 60 + parseInt(timeMatch[3]) + parseInt(timeMatch[4]) / 1000;
            var endSec = parseInt(timeMatch[5]) * 3600 + parseInt(timeMatch[6]) * 60 + parseInt(timeMatch[7]) + parseInt(timeMatch[8]) / 1000;
            entries.push({
                index: parseInt(lines[0]),
                startSec: startSec,
                endSec: endSec,
                text: lines.slice(2).join(' ').trim()
            });
        }
        return entries;
    }

    async function _loadSrt() {
        if (!_srtPath) {
            _srtEntries = [];
            return;
        }
        try {
            var base64Data = await pyApi('get_file_base64', _srtPath);
            if (!base64Data) {
                _srtEntries = [];
                return;
            }
            // base64Data is "data:...;base64,..." — extract raw base64
            var raw = base64Data;
            var commaIdx = raw.indexOf(',');
            if (commaIdx >= 0) {
                raw = raw.substring(commaIdx + 1);
            }
            // Decode base64 to text
            var text = decodeURIComponent(escape(atob(raw)));
            _srtEntries = _parseSrt(text);
        } catch (e) {
            console.error('[TimelineEditor] Ошибка загрузки SRT:', e);
            _srtEntries = [];
        }
    }

    // ========== SUBTITLE TRACK (D-12, D-13) ==========

    function _renderSubsTrack() {
        var track = document.getElementById('tlTrackSubs');
        if (!track) return;
        track.innerHTML = '';

        // Один блок на сцену — SRT используется только для Final.mp4 сборки,
        // а в таймлайне показываем наррацию каждой сцены (выровнено с видеотреком)
        var frag = document.createDocumentFragment();
        _scenes.forEach(function(scene, i) {
            var block = document.createElement('div');
            block.className = 'tl-block tl-block-sub';
            block.dataset.idx = i;
            block.style.width = _sceneBlockWidth + 'px';
            block.style.cursor = 'text';

            var text = scene.narration || '';
            block.textContent = text || '—';
            block.title = text; // Полный текст в tooltip

            frag.appendChild(block);
        });
        track.appendChild(frag);

        // Event delegation — один click-listener на весь track
        if (!track._tlDelegated) {
            track._tlDelegated = true;
            track.addEventListener('click', function(e) {
                var block = e.target.closest('.tl-block-sub');
                if (!block || !track.contains(block)) return;
                // Не перехватываем клик, если уже редактируется
                if (block.classList.contains('editing')) return;
                var idx = parseInt(block.dataset.idx, 10);
                if (isNaN(idx)) return;
                e.stopPropagation();
                _startSubtitleEdit(idx, block);
            });
        }
    }

    function _startSubtitleEdit(idx, blockEl) {
        if (idx < 0 || idx >= _scenes.length) return;

        // Cancel any other active edit
        document.querySelectorAll('.tl-block-sub.editing').forEach(function(el) {
            el.classList.remove('editing');
            el.contentEditable = 'false';
            el.textContent = _scenes[parseInt(el.dataset.idx)]?.narration || '—';
        });

        blockEl.classList.add('editing');
        blockEl.contentEditable = 'true';
        blockEl.textContent = _scenes[idx].narration || '';
        blockEl.focus();

        // Select all text
        try {
            var range = document.createRange();
            range.selectNodeContents(blockEl);
            var sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
        } catch (e) {
            // Selection might fail in edge cases
        }

        var originalText = _scenes[idx].narration || '';

        var blurHandler = function() {
            _saveSubtitle(idx, blockEl, originalText);
            blockEl.removeEventListener('blur', blurHandler);
        };

        var keydownHandler = function(e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                blockEl.blur(); // triggers save via blur handler
            } else if (e.key === 'Escape') {
                e.preventDefault();
                blockEl.removeEventListener('blur', blurHandler);
                blockEl.classList.remove('editing');
                blockEl.contentEditable = 'false';
                blockEl.textContent = originalText || '—';
                blockEl.removeEventListener('keydown', keydownHandler);
            }
        };

        blockEl.addEventListener('blur', blurHandler);
        blockEl.addEventListener('keydown', keydownHandler);
    }

    async function _saveSubtitle(idx, blockEl, originalText) {
        blockEl.classList.remove('editing');
        blockEl.contentEditable = 'false';

        var newText = (blockEl.textContent || '').trim();

        // If text unchanged, just restore display
        if (newText === (originalText || '').trim()) {
            blockEl.textContent = originalText || '—';
            return;
        }

        try {
            var raw = await pyApi('update_scene_prompt', _projectPath, String(idx), JSON.stringify({ narration: newText }));
            if (raw) {
                var res = JSON.parse(raw);
                if (res.success) {
                    _scenes[idx].narration = newText;
                    blockEl.textContent = newText || '—';
                    blockEl.title = newText;
                    showToast('Субтитры сохранены', 'success');
                    return;
                }
            }
            // Restore on failure
            blockEl.textContent = originalText || '—';
            showToast('Ошибка сохранения субтитров', 'error');
        } catch (e) {
            console.error('[TimelineEditor] Ошибка сохранения субтитров:', e);
            blockEl.textContent = originalText || '—';
            showToast('Ошибка сохранения субтитров: ' + e, 'error');
        }
    }

    // ========== RENDER ALL TRACKS ==========

    function _renderAllTracks() {
        _renderVideoTrack();
        _renderAudioTrack();
        _renderMusicTrack();
        _renderSubsTrack();

        // Restore selection
        if (_selectedScene >= 0 && _selectedScene < _scenes.length) {
            _highlightBlocks(_selectedScene);
        }
    }

    // ========== SCENE SELECTION (D-03, D-14) ==========

    function _selectScene(idx) {
        if (idx < 0 || idx >= _scenes.length) return;

        _selectedScene = idx;
        _highlightBlocks(idx);
        _updatePreview(idx);
        _updateSceneCounter(idx);
    }

    function _highlightBlocks(idx) {
        // Remove selected from all blocks
        document.querySelectorAll('.tl-block.selected').forEach(function(el) {
            el.classList.remove('selected');
        });

        // Add selected to blocks at this index in all tracks
        var allTracks = ['tlTrackVideo', 'tlTrackAudio', 'tlTrackSubs'];
        allTracks.forEach(function(trackId) {
            var track = document.getElementById(trackId);
            if (!track) return;
            var blocks = track.querySelectorAll('.tl-block');
            if (blocks[idx]) blocks[idx].classList.add('selected');
        });
    }

    function _updateSceneCounter(idx) {
        var counter = document.getElementById('tlSceneCounter');
        if (counter) {
            counter.textContent = 'Сцена ' + (idx + 1) + ' из ' + _scenes.length;
        }
    }

    async function _updatePreview(idx) {
        var scene = _scenes[idx];
        if (!scene) return;

        var video = document.getElementById('tlPlayer');
        var img = document.getElementById('tlPreviewImg');
        if (!video || !img) return;

        if (scene.video_path) {
            // Has video -> show video player (data URI напрямую как src)
            try {
                var dataUri = await pyApi('get_file_base64', scene.video_path);
                if (dataUri) {
                    _revokeVideoUrl();
                    video.src = dataUri;
                    video.style.display = 'block';
                    img.style.display = 'none';
                } else {
                    // Файл не доступен — покажем изображение
                    video.style.display = 'none';
                    video.pause();
                    img.style.display = 'block';
                    img.src = scene.thumbnail || '';
                }
            } catch (e) {
                console.error('[TimelineEditor] Ошибка загрузки видео:', e);
                video.style.display = 'none';
                img.style.display = 'block';
                img.src = scene.thumbnail || '';
            }
        } else if (scene.thumbnail) {
            // Has image -> show thumbnail immediately, then load high-res
            video.style.display = 'none';
            video.pause();
            video.removeAttribute('src');
            img.style.display = 'block';
            img.src = scene.thumbnail;

            // Load high-res from backend
            try {
                var detail = await pyApi('get_scene_detail', _projectPath, idx);
                if (detail) {
                    var detailData = JSON.parse(detail);
                    if (detailData.preview) {
                        img.src = detailData.preview;
                    }
                }
            } catch (e) {
                // Thumbnail stays as-is
            }
        } else {
            // No media -> placeholder
            video.style.display = 'none';
            video.pause();
            video.removeAttribute('src');
            img.style.display = 'block';
            img.src = '';
            img.alt = 'Нет изображения';
        }
    }

    async function _loadFinalPreview() {
        // Try to show Final.mp4 preview using shared _loadFinalVideo
        try {
            await _loadFinalVideo();
            return;
        } catch (e) {
            // No Final.mp4 -> fall through to first scene
        }

        // No final -> select first scene
        if (_scenes.length > 0) {
            _selectScene(0);
        }
    }

    // ========== CONTEXT MENU (D-06) ==========

    function _showContextMenu(e, sceneIdx) {
        e.preventDefault();
        e.stopPropagation();

        // Also select the scene
        _selectScene(sceneIdx);

        var menu = document.getElementById('tlCtxMenu');
        if (!menu) return;

        menu.dataset.sceneIdx = sceneIdx;

        // Position at cursor with viewport edge detection
        var menuWidth = 200; // approximate
        var menuHeight = 220; // approximate
        var x = e.pageX;
        var y = e.pageY;

        if (x + menuWidth > window.innerWidth) {
            x = window.innerWidth - menuWidth - 8;
        }
        if (y + menuHeight > window.innerHeight) {
            y = window.innerHeight - menuHeight - 8;
        }

        menu.style.left = x + 'px';
        menu.style.top = y + 'px';
        menu.style.display = 'block';
    }

    function _hideContextMenu() {
        var menu = document.getElementById('tlCtxMenu');
        if (menu) menu.style.display = 'none';
    }

    function _getContextSceneIdx() {
        var menu = document.getElementById('tlCtxMenu');
        if (!menu) return _selectedScene;
        var idx = parseInt(menu.dataset.sceneIdx, 10);
        return isNaN(idx) ? _selectedScene : idx;
    }

    // ========== EDIT PANEL (D-05, D-07, D-08) ==========

    async function _openEditPanel(sceneIdx) {
        var panel = document.getElementById('tlEditPanel');
        if (!panel) return;

        // Загружаем детали сцены с бэкенда
        var detail;
        try {
            var raw = await pyApi('get_scene_detail', _projectPath, String(sceneIdx));
            if (!raw) { showToast('Не удалось загрузить данные сцены', 'error'); return; }
            detail = JSON.parse(raw);
            if (detail.error) { showToast(detail.error, 'error'); return; }
        } catch (e) {
            showToast('Ошибка загрузки сцены: ' + e, 'error');
            return;
        }

        // Заполняем панель
        panel.innerHTML =
            '<div class="tl-edit-panel-header">' +
                '<span style="font-size:13px; font-weight:600; color:var(--text-primary);">Сцена ' + (sceneIdx + 1) + '</span>' +
                '<button class="btn btn-ghost" style="padding:4px;" onclick="TimelineEditor._closeEditPanel()" aria-label="Закрыть панель">' +
                    '<span class="material-icons-round" style="font-size:18px;">close</span>' +
                '</button>' +
            '</div>' +
            (detail.preview ? '<img class="tl-edit-preview" src="' + detail.preview + '" alt="Сцена ' + (sceneIdx + 1) + '">' : '') +
            '<div class="tl-edit-field">' +
                '<label>Промпт изображения</label>' +
                '<textarea id="tlEditVisualPrompt" rows="4">' + _escHtml(detail.visual_prompt || '') + '</textarea>' +
            '</div>' +
            '<div class="tl-edit-field">' +
                '<label>Промпт видео</label>' +
                '<textarea id="tlEditVideoPrompt" rows="4">' + _escHtml(detail.video_prompt || '') + '</textarea>' +
            '</div>' +
            '<div class="tl-edit-field">' +
                '<label>Наррация (текст для TTS)</label>' +
                '<textarea id="tlEditNarration" rows="3">' + _escHtml(detail.narration || '') + '</textarea>' +
            '</div>' +
            '<button class="btn btn-gold" style="width:100%; margin-top:12px;" onclick="TimelineEditor._savePrompts()">' +
                'Сохранить промпты' +
            '</button>' +
            '<div style="border-top:1px solid var(--border-subtle); margin-top:12px; padding-top:12px;">' +
                '<div style="font-size:10px; color:var(--text-tertiary); margin-bottom:8px;">Промпты сохраняются автоматически перед регенерацией</div>' +
                '<div class="tl-edit-actions">' +
                    '<button class="btn btn-ghost btn-sm" onclick="TimelineEditor._saveAndRegen(\'photo\')">' +
                        '<span class="material-icons-round" style="font-size:16px;">image</span> Переген фото' +
                    '</button>' +
                    '<button class="btn btn-ghost btn-sm" onclick="TimelineEditor._saveAndRegen(\'video\')">' +
                        '<span class="material-icons-round" style="font-size:16px;">videocam</span> Переген видео' +
                    '</button>' +
                    '<button class="btn btn-gold btn-sm" onclick="TimelineEditor._saveAndRegen(\'all\')">' +
                        '<span class="material-icons-round" style="font-size:16px;">refresh</span> Переген всё' +
                    '</button>' +
                '</div>' +
            '</div>';

        panel.classList.add('open');
        _editingScene = sceneIdx;
    }

    function _closeEditPanel() {
        var panel = document.getElementById('tlEditPanel');
        if (panel) panel.classList.remove('open');
        _editingScene = -1;
    }

    async function _savePrompts() {
        if (_editingScene < 0) return;

        var visualEl = document.getElementById('tlEditVisualPrompt');
        var videoEl = document.getElementById('tlEditVideoPrompt');
        var narrationEl = document.getElementById('tlEditNarration');
        if (!visualEl || !videoEl || !narrationEl) return;

        var visual_prompt = visualEl.value;
        var video_prompt = videoEl.value;
        var narration = narrationEl.value;

        try {
            var raw = await pyApi('update_scene_prompt', _projectPath, String(_editingScene), JSON.stringify({
                visual_prompt: visual_prompt,
                video_prompt: video_prompt,
                narration: narration
            }));
            var res = JSON.parse(raw);
            if (res.error) {
                showToast(res.error, 'error');
                return;
            }
            showToast('Промпт сохранён', 'success');
            // Обновляем локальное состояние наррации (отображается на дорожке субтитров)
            if (_scenes[_editingScene]) {
                _scenes[_editingScene].narration = narration;
            }
            // Перерисовываем субтитры
            _renderSubsTrack();
        } catch (e) {
            showToast('Не удалось сохранить промпты: ' + e, 'error');
        }
    }

    // ========== REGENERATION HELPERS ==========

    function _markSceneRegenerating(idx) {
        var blocks = document.querySelectorAll('.tl-block-video[data-idx="' + idx + '"]');
        blocks.forEach(function(el) { el.classList.add('tl-regen'); });
    }

    function _unmarkSceneRegenerating(idx) {
        var blocks = document.querySelectorAll('.tl-block-video[data-idx="' + idx + '"]');
        blocks.forEach(function(el) { el.classList.remove('tl-regen'); });
    }

    function _showRegenStatus(idx, type) {
        _regenActive = true;
        var typeLabel = type === 'photo' ? 'фото' : type === 'video' ? 'видео' : 'фото + видео';
        var statusHtml =
            '<div id="tlRegenStatus" style="display:flex; align-items:center; gap:8px; padding:8px 12px; ' +
            'background:rgba(235,203,139,0.1); border:1px solid var(--border-gold); border-radius:var(--radius-sm); ' +
            'font-size:11px; color:var(--text-gold); margin-top:8px;">' +
            '<div class="tl-regen-spinner" style="width:14px; height:14px; border:2px solid var(--border-gold); ' +
            'border-top-color:var(--gold); border-radius:50%; animation:tl-spin 0.8s linear infinite;"></div>' +
            '<span>Регенерация сцены ' + (idx + 1) + ' (' + typeLabel + ')...</span>' +
            '</div>';

        var container = document.getElementById('tlRebuildBtnContainer');
        if (container) {
            // Убрать предыдущий статус если есть
            var old = document.getElementById('tlRegenStatus');
            if (old) old.remove();
            container.insertAdjacentHTML('beforeend', statusHtml);
        }
    }

    function _hideRegenStatus() {
        _regenActive = false;
        var el = document.getElementById('tlRegenStatus');
        if (el) el.remove();
    }

    function _startRegenPolling(idx, type) {
        // Поллинг каждые 15 секунд (не чаще — get_timeline_data тяжёлый, ~90мс + 13 thumbnail'ов)
        // До 40 попыток = 10 минут максимум
        var polls = 0;
        var maxPolls = 40;
        if (_regenPollTimer) clearInterval(_regenPollTimer);
        _regenPollTimer = setInterval(async function() {
            polls++;
            if (polls >= maxPolls || !_isOpen) {
                clearInterval(_regenPollTimer);
                _regenPollTimer = null;
                _hideRegenStatus();
                _unmarkSceneRegenerating(idx);
                if (_isOpen) showToast('Таймаут ожидания регенерации', 'warning');
                return;
            }
            try {
                var raw = await pyApi('get_timeline_data', _projectPath);
                if (!raw) return;
                var data = JSON.parse(raw);
                if (!data || !data.scenes || !data.scenes[idx]) return;

                var scene = data.scenes[idx];
                var done = false;
                if (type === 'photo' && scene.has_image) done = true;
                if (type === 'video' && scene.has_video) done = true;
                if (type === 'all' && scene.has_image && scene.has_video) done = true;

                if (done) {
                    clearInterval(_regenPollTimer);
                    _regenPollTimer = null;
                    _scenes = data.scenes;
                    _hasFinal = data.has_final;
                    _renderAllTracks();
                    _hideRegenStatus();
                    _unmarkSceneRegenerating(idx);
                    if (_selectedScene === idx) {
                        _updatePreview(idx);
                    }
                    showToast('Сцена ' + (idx + 1) + ' — регенерация завершена', 'success');
                }
            } catch (e) {
                // Игнорируем ошибки поллинга
            }
        }, 15000);
    }

    // ========== DRAG & DROP (D-04) ==========

    function _onDragStart(e, idx) {
        _dragSourceIdx = idx;
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', String(idx));
        e.target.classList.add('tl-dragging');
    }

    function _onDragOver(e) {
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';

        // Show drop indicator line
        var block = e.target.closest('.tl-block-video');
        if (!block) return;

        // Remove existing drop lines
        _removeDropLines();

        var rect = block.getBoundingClientRect();
        var midX = rect.left + rect.width / 2;
        var trackContent = document.getElementById('tlTrackContent');
        if (!trackContent) return;

        var dropLine = document.createElement('div');
        dropLine.className = 'tl-drop-line';

        var track = document.getElementById('tlTrackVideo');
        if (!track) return;

        if (e.clientX < midX) {
            // Before this block
            dropLine.style.left = (block.offsetLeft - 1) + 'px';
        } else {
            // After this block
            dropLine.style.left = (block.offsetLeft + block.offsetWidth - 1) + 'px';
        }

        track.style.position = 'relative';
        track.appendChild(dropLine);
    }

    function _onDragLeave(e) {
        var block = e.target.closest('.tl-block-video');
        if (block) {
            // Only remove lines if leaving the track area
            var related = e.relatedTarget;
            if (!related || !related.closest('.tl-track-video')) {
                _removeDropLines();
            }
        }
    }

    async function _onDrop(e, targetIdx) {
        e.preventDefault();
        _removeDropLines();
        _removeDragClasses();

        if (_dragSourceIdx === targetIdx || _dragSourceIdx < 0) return;

        // Determine actual target position based on cursor position relative to block
        var block = e.target.closest('.tl-block-video');
        var actualTarget = targetIdx;
        if (block) {
            var rect = block.getBoundingClientRect();
            var midX = rect.left + rect.width / 2;
            if (e.clientX >= midX && targetIdx < _scenes.length - 1) {
                // Insert after this block
                if (_dragSourceIdx < targetIdx) {
                    actualTarget = targetIdx;
                } else {
                    actualTarget = targetIdx + 1;
                }
            } else if (e.clientX < midX) {
                if (_dragSourceIdx > targetIdx) {
                    actualTarget = targetIdx;
                } else {
                    actualTarget = targetIdx - 1;
                }
            }
        }

        // Build new order array
        var order = [];
        for (var k = 0; k < _scenes.length; k++) order.push(k);
        var moved = order.splice(_dragSourceIdx, 1)[0];
        if (actualTarget < 0) actualTarget = 0;
        if (actualTarget > order.length) actualTarget = order.length;
        order.splice(actualTarget, 0, moved);

        // Send to Python backend
        try {
            var raw = await pyApi('reorder_scenes', _projectPath, JSON.stringify(order));
            if (raw) {
                var res = JSON.parse(raw);
                if (res.success) {
                    await _api.refresh();
                    showToast('Сцены переупорядочены', 'success');
                } else {
                    showToast(res.error || 'Не удалось переместить сцену', 'error');
                }
            }
        } catch (e2) {
            showToast('Ошибка перемещения: ' + e2, 'error');
        }

        _dragSourceIdx = -1;
    }

    function _onDragEnd(e) {
        _removeDropLines();
        _removeDragClasses();
        _dragSourceIdx = -1;
    }

    function _removeDropLines() {
        document.querySelectorAll('.tl-drop-line').forEach(function(el) { el.remove(); });
    }

    function _removeDragClasses() {
        document.querySelectorAll('.tl-dragging').forEach(function(el) {
            el.classList.remove('tl-dragging');
        });
    }

    // ========== ZOOM (Ctrl+Scroll) ==========

    function _initZoom() {
        var trackContent = document.getElementById('tlTrackContent');
        if (!trackContent) return;

        _wheelHandler = function(e) {
            if (e.ctrlKey) {
                // Ctrl+колесо → зум
                e.preventDefault();

                if (e.deltaY < 0) {
                    _sceneBlockWidth = Math.min(300, _sceneBlockWidth + 10);
                } else {
                    _sceneBlockWidth = Math.max(60, _sceneBlockWidth - 10);
                }

                _showZoomIndicator();

                // Throttle: не пересоздаём DOM на каждый wheel-tick.
                if (!_zoomRafPending) {
                    _zoomRafPending = true;
                    requestAnimationFrame(function() {
                        _zoomRafPending = false;
                        _applyZoomWidth();
                    });
                }
                return;
            }

            // Обычное колесо → горизонтальный скролл контента
            // (вертикальный scroll wheel = горизонтальный сдвиг таймлайна,
            //  горизонтальный scroll wheel тоже работает)
            var delta = e.deltaX !== 0 ? e.deltaX : e.deltaY;
            if (delta === 0) return;
            e.preventDefault();
            var maxScroll = trackContent.scrollWidth - trackContent.clientWidth;
            trackContent.scrollLeft = Math.max(0, Math.min(maxScroll, trackContent.scrollLeft + delta));
        };

        // Attach wheel handler here (was accidentally placed in _applyZoomWidth)
        trackContent.addEventListener('wheel', _wheelHandler, { passive: false });
    }

    // Быстрое применение ширины без пересоздания DOM-нод.
    function _applyZoomWidth() {
        var w = _sceneBlockWidth + 'px';
        document.querySelectorAll(
            '#tlTrackVideo .tl-block-video, ' +
            '#tlTrackAudio .tl-block-audio, ' +
            '#tlTrackSubs .tl-block-sub'
        ).forEach(function(el) {
            el.style.width = w;
        });
        // Музыкальный трек привязан к общей ширине — обновим только wrapper.
        var musicWrapper = document.querySelector('#tlTrackMusic > div');
        if (musicWrapper) {
            var totalW = _scenes.length * (_sceneBlockWidth + 2);
            musicWrapper.style.width = totalW + 'px';
        }

        // Sync custom scrollbar thumb size after zoom changes content width
        if (typeof _scrollbarUpdateFn === 'function') {
            _scrollbarUpdateFn();
        }
    }

    function _showZoomIndicator() {
        var indicator = document.getElementById('tlZoomIndicator');
        if (!indicator) return;

        indicator.textContent = _sceneBlockWidth + 'px';
        indicator.classList.add('visible');

        clearTimeout(_zoomTimer);
        _zoomTimer = setTimeout(function() {
            indicator.classList.remove('visible');
        }, 1000);
    }

    // ========== CUSTOM SCROLLBAR ==========
    // Native webkit scrollbar doesn't respond to drag in PyWebView/WebView2 (overlay mode).
    // Replaced with a fully JS-driven custom scrollbar that works 100% reliably.

    function _initScrollbar() {
        var tc = document.getElementById('tlTrackContent');
        var hscroll = document.getElementById('tlHScroll');
        var thumb = document.getElementById('tlHScrollThumb');
        var row = document.getElementById('tlHScrollRow');
        if (!tc || !hscroll || !thumb || !row) return;

        function _updateThumb() {
            var scrollable = tc.scrollWidth - tc.clientWidth;
            if (scrollable <= 0) {
                // No overflow — hide the scrollbar row
                row.style.display = 'none';
                return;
            }
            row.style.display = '';
            var trackW = hscroll.clientWidth;
            var ratio = tc.clientWidth / tc.scrollWidth;
            var thumbW = Math.max(30, Math.floor(ratio * trackW));
            var maxLeft = trackW - thumbW;
            var progress = scrollable > 0 ? tc.scrollLeft / scrollable : 0;
            thumb.style.width = thumbW + 'px';
            thumb.style.left = Math.floor(progress * maxLeft) + 'px';
        }

        // Sync scrollbar when content scrolls (arrow buttons, keyboard, etc.)
        tc.addEventListener('scroll', _updateThumb);

        // Expose so zoom can trigger a re-sync after width changes
        _scrollbarUpdateFn = _updateThumb;

        // Initial render after layout settles
        requestAnimationFrame(_updateThumb);

        // ── Drag thumb ───────────────────────────────────────────────────────────
        // Используем Pointer Events на document (не на thumb) — надёжнее в WebView2.
        // pointerId-фильтр исключает посторонние указатели (стилус, touch).

        var _dragActive   = false;
        var _dragPtrId    = -1;
        var _dragStartX   = 0;
        var _dragStartSL  = 0;

        function _onDragMove(e) {
            if (!_dragActive || e.pointerId !== _dragPtrId) return;
            var trackW  = hscroll.clientWidth;
            var thumbW  = thumb.offsetWidth;
            var maxLeft = trackW - thumbW;
            if (maxLeft <= 0) return;
            var maxScroll = tc.scrollWidth - tc.clientWidth;
            var dx        = e.clientX - _dragStartX;
            tc.scrollLeft = Math.max(0, Math.min(maxScroll,
                _dragStartSL + (dx / maxLeft) * maxScroll));
        }

        function _onDragEnd(e) {
            if (e.pointerId !== _dragPtrId) return;
            _dragActive = false;
            _dragPtrId  = -1;
            thumb.classList.remove('dragging');
            document.removeEventListener('pointermove', _onDragMove);
            document.removeEventListener('pointerup',   _onDragEnd);
            document.removeEventListener('pointercancel', _onDragEnd);
        }

        thumb.addEventListener('pointerdown', function(e) {
            _dragActive  = true;
            _dragPtrId   = e.pointerId;
            _dragStartX  = e.clientX;
            _dragStartSL = tc.scrollLeft;
            thumb.classList.add('dragging');
            document.addEventListener('pointermove',   _onDragMove);
            document.addEventListener('pointerup',     _onDragEnd);
            document.addEventListener('pointercancel', _onDragEnd);
            e.preventDefault();
            e.stopPropagation();
        });

        // ── Click / pointerdown на треке → прыжок к позиции ─────────────────────
        hscroll.addEventListener('pointerdown', function(e) {
            if (e.target === thumb || e.target.closest
                && e.target.closest('.tl-hscroll-thumb')) return;
            var rect     = hscroll.getBoundingClientRect();
            var ratio    = (e.clientX - rect.left) / hscroll.clientWidth;
            var maxScroll = tc.scrollWidth - tc.clientWidth;
            tc.scrollLeft = Math.max(0, Math.min(maxScroll, ratio * maxScroll));
        });

        // ── Wheel на строке скроллбара → горизонтальный скролл ──────────────────
        row.addEventListener('wheel', function(e) {
            e.preventDefault();
            var maxScroll = tc.scrollWidth - tc.clientWidth;
            var delta = e.deltaX !== 0 ? e.deltaX : e.deltaY;
            tc.scrollLeft = Math.max(0, Math.min(maxScroll, tc.scrollLeft + delta));
        }, { passive: false });
    }

    // ========== KEYBOARD SHORTCUTS ==========

    function _initKeyboard() {
        _keydownHandler = function(e) {
            if (!_isOpen) return;

            // Don't handle if typing in input/textarea
            var tag = (e.target.tagName || '').toLowerCase();
            if (tag === 'input' || tag === 'textarea' || e.target.isContentEditable) return;

            switch (e.key) {
                case 'Escape':
                    // Cascade: context menu -> rebuild popover -> edit panel -> deselect -> close timeline
                    var menu = document.getElementById('tlCtxMenu');
                    if (menu && menu.style.display !== 'none') {
                        _hideContextMenu();
                        return;
                    }
                    if (_rebuildPopoverOpen) {
                        _closeRebuildPopover();
                        return;
                    }
                    if (_editingScene >= 0) {
                        _closeEditPanel();
                        return;
                    }
                    if (_selectedScene >= 0) {
                        _selectedScene = -1;
                        _highlightBlocks(-1);
                        _updateSceneCounter(-1);
                        var counter = document.getElementById('tlSceneCounter');
                        if (counter) counter.textContent = _scenes.length + ' сцен';
                        return;
                    }
                    _api.close();
                    break;

                case 'ArrowLeft':
                    e.preventDefault();
                    if (_selectedScene > 0) {
                        _selectScene(_selectedScene - 1);
                        _scrollToScene(_selectedScene);
                    }
                    break;

                case 'ArrowRight':
                    e.preventDefault();
                    if (_selectedScene < _scenes.length - 1) {
                        _selectScene(_selectedScene + 1);
                        _scrollToScene(_selectedScene);
                    }
                    break;

                case 'Delete':
                case 'Backspace':
                    // Удалить выбранную сцену (не при открытой панели редактирования)
                    if (_selectedScene >= 0 && _editingScene < 0) {
                        e.preventDefault();
                        _api.deleteScene();
                    }
                    break;
            }
        };

        document.addEventListener('keydown', _keydownHandler);
    }

    function _scrollToScene(idx) {
        var track = document.getElementById('tlTrackVideo');
        if (!track) return;
        var blocks = track.querySelectorAll('.tl-block-video');
        if (blocks[idx]) {
            blocks[idx].scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
        }
    }

    // ========== CLICK OUTSIDE HANDLER ==========

    function _initClickOutside() {
        _clickOutsideHandler = function(e) {
            if (!_isOpen) return;
            var menu = document.getElementById('tlCtxMenu');
            if (menu && menu.style.display !== 'none') {
                // Close context menu on click outside
                if (!menu.contains(e.target)) {
                    _hideContextMenu();
                }
            }
            // Close rebuild popover on click outside
            if (_rebuildPopoverOpen) {
                var popover = document.getElementById('tlRebuildPopover');
                if (popover && !popover.contains(e.target)) {
                    // Don't close if clicking the rebuild button itself (it toggles)
                    var rebuildBtn = e.target.closest('[onclick*="rebuild"]');
                    if (!rebuildBtn) {
                        _closeRebuildPopover();
                    }
                }
            }
        };

        document.addEventListener('click', _clickOutsideHandler);
    }

    // ========== CLEANUP ==========

    function _cleanupListeners() {
        if (_keydownHandler) {
            document.removeEventListener('keydown', _keydownHandler);
            _keydownHandler = null;
        }
        if (_clickOutsideHandler) {
            document.removeEventListener('click', _clickOutsideHandler);
            _clickOutsideHandler = null;
        }
        if (_wheelHandler) {
            var trackContent = document.getElementById('tlTrackContent');
            if (trackContent) {
                trackContent.removeEventListener('wheel', _wheelHandler);
            }
            _wheelHandler = null;
        }
        // Разорвать IntersectionObserver для миниатюр
        if (_thumbObserver) {
            try { _thumbObserver.disconnect(); } catch (_) {}
            _thumbObserver = null;
        }
        _zoomRafPending = false;
        if (_zoomTimer) {
            clearTimeout(_zoomTimer);
            _zoomTimer = null;
        }
        // Stop any audio playback
        if (_activeAudio) {
            _activeAudio.pause();
            _activeAudio = null;
        }
        // Stop TTS audio playback
        if (_currentAudio) {
            _currentAudio.pause();
            _currentAudio = null;
        }
        _currentAudioIdx = -1;
        _srtEntries = [];
        // Clear music save timer
        if (_musicSaveTimer) {
            clearTimeout(_musicSaveTimer);
            _musicSaveTimer = null;
        }
        // Cleanup video player Blob URL
        _revokeVideoUrl();
        // Stop rebuild polling
        if (_rebuildPollTimer) {
            clearInterval(_rebuildPollTimer);
            _rebuildPollTimer = null;
        }
        // Stop regen polling
        if (_regenPollTimer) {
            clearInterval(_regenPollTimer);
            _regenPollTimer = null;
        }
        _regenActive = false;
    }

    // ========== INTERNAL TEARDOWN (no navigation) ==========

    function _teardown() {
        _cleanupListeners();

        // Remove timeline DOM
        if (_container) {
            _container.remove();
            _container = null;
        }
        _hideContextMenu();

        _isOpen = false;
        _selectedScene = -1;
        _editingScene = -1;
        _scenes = [];
        _projectPath = null;
        _projectName = '';
        _musicData = null;
        _srtPath = null;
        _hasFinal = false;
        _dragSourceIdx = -1;
        _musicFileName = null;
        _musicTrim = { start: 0, end: 0 };
        _musicVol = 0.1;
        _isTrimming = false;
        _trimSide = null;
        _totalDuration = 0;
        _rebuildPopoverOpen = false;
        _previewMode = 'auto';

        // Clear cross-module reference
        if (typeof GW !== 'undefined') {
            delete GW._timelineProjectPath;
        }
    }

    // ========== EMPTY STATE ==========

    function _renderEmptyState() {
        var contentArea = document.getElementById('contentArea');
        if (!contentArea) return;

        contentArea.innerHTML = '';
        var container = document.createElement('div');
        container.className = 'tl-container tl-fade-in';
        container.innerHTML = `
            <div class="tl-preview" style="height:auto; max-height:none; justify-content:center;">
                <div class="tl-preview-info" style="flex:none; text-align:center;">
                    <div style="flex:1;"></div>
                    <button class="btn btn-ghost btn-sm" onclick="TimelineEditor.close()">
                        <span class="material-icons-round" style="font-size:16px;">arrow_back</span> К проектам
                    </button>
                </div>
            </div>
            <div class="tl-empty">
                <h3>Проект не содержит сцен</h3>
                <p>Запустите генерацию в панели проекта, чтобы создать сцены для редактирования</p>
            </div>
        `;
        contentArea.appendChild(container);
        _container = container;
    }

    // ========== REBUILD POPOVER (D-15) ==========

    function _openRebuildPopover() {
        _rebuildPopoverOpen = true;
        var container = document.getElementById('tlRebuildBtnContainer');
        if (!container) return;

        // Remove existing popover if any
        var existing = document.getElementById('tlRebuildPopover');
        if (existing) existing.remove();

        var popover = document.createElement('div');
        popover.className = 'tl-rebuild-popover';
        popover.id = 'tlRebuildPopover';
        popover.innerHTML =
            '<div style="font-size:13px; font-weight:600; color:var(--text-primary); margin-bottom:12px;">Настройки сборки</div>' +
            '<div style="display:grid; gap:8px; font-size:11px;">' +
                '<label><input type="checkbox" id="tlKenBurns" checked style="accent-color:var(--gold);"> Ken Burns эффект</label>' +
                '<label><input type="checkbox" id="tlFade" style="accent-color:var(--gold);"> Fade переходы</label>' +
                '<label><input type="checkbox" id="tlSubtitles" checked style="accent-color:var(--gold);"> Субтитры</label>' +
                '<label><input type="checkbox" id="tlPopWords" style="accent-color:var(--gold);"> Pop Words</label>' +
                '<label><input type="checkbox" id="tlWhisper" style="accent-color:var(--gold);"> Whisper субтитры</label>' +
                '<div style="display:flex; align-items:center; gap:8px;">' +
                    '<label>Качество:</label>' +
                    '<select id="tlQuality" class="form-select" style="height:28px; font-size:11px; flex:1;">' +
                        '<option value="fast">Быстрый</option>' +
                        '<option value="standard" selected>Стандарт</option>' +
                        '<option value="high">Высокое</option>' +
                        '<option value="ultra">Ультра</option>' +
                    '</select>' +
                '</div>' +
            '</div>' +
            '<button class="btn btn-gold" style="width:100%; margin-top:12px;" onclick="TimelineEditor._startRebuild()">' +
                '<span class="material-icons-round" style="font-size:16px;">movie_creation</span> Пересобрать' +
            '</button>';

        container.appendChild(popover);

        // Pre-populate from checkpoint settings if available
        _populateRebuildSettings();
    }

    function _populateRebuildSettings() {
        // Try to read settings from _musicData parent data or existing checkpoint
        if (!_musicData) return;
        var s = _musicData;
        if (s.kenBurns !== undefined) {
            var el = document.getElementById('tlKenBurns');
            if (el) el.checked = s.kenBurns;
        }
        if (s.fadeTransitions !== undefined) {
            var el = document.getElementById('tlFade');
            if (el) el.checked = s.fadeTransitions;
        }
        if (s.subtitles !== undefined) {
            var el = document.getElementById('tlSubtitles');
            if (el) el.checked = s.subtitles;
        }
        if (s.popWords !== undefined) {
            var el = document.getElementById('tlPopWords');
            if (el) el.checked = s.popWords;
        }
        if (s.whisper !== undefined) {
            var el = document.getElementById('tlWhisper');
            if (el) el.checked = s.whisper;
        }
        if (s.videoQuality) {
            var el = document.getElementById('tlQuality');
            if (el) el.value = s.videoQuality;
        }
    }

    function _closeRebuildPopover() {
        _rebuildPopoverOpen = false;
        var popover = document.getElementById('tlRebuildPopover');
        if (popover) popover.remove();
    }

    async function _startRebuild() {
        // Collect settings from popover form elements
        var musicTrack = (_musicData && _musicData.musicTrack) ? _musicData.musicTrack : 'None';
        var musicVol = (_musicData && _musicData.musicVol !== undefined) ? _musicData.musicVol : 0.1;

        var settings = {
            ken_burns: document.getElementById('tlKenBurns')?.checked ?? true,
            fade_transitions: document.getElementById('tlFade')?.checked ?? false,
            use_subs: document.getElementById('tlSubtitles')?.checked ?? true,
            use_subs_v2: document.getElementById('tlPopWords')?.checked ?? false,
            whisper: document.getElementById('tlWhisper')?.checked ?? false,
            music_track: musicTrack,
            music_vol: musicVol,
            videoQuality: document.getElementById('tlQuality')?.value || 'standard',
            aspect_ratio: _aspectRatio,
        };

        // Close popover
        _closeRebuildPopover();

        // Show toast
        showToast('Пересборка Final.mp4 запущена...', 'info');

        // Call Python backend
        try {
            await pyApi('reassemble_from_inspector', _projectPath, JSON.stringify(settings));
        } catch (e) {
            showToast('Ошибка пересборки: ' + e, 'error');
            return;
        }

        // Poll for Final.mp4 appearance (every 5 seconds for up to 2 minutes)
        var pollCount = 0;
        var maxPolls = 24; // 24 * 5s = 120s
        if (_rebuildPollTimer) clearInterval(_rebuildPollTimer);
        _rebuildPollTimer = setInterval(async function() {
            pollCount++;
            if (pollCount >= maxPolls) {
                clearInterval(_rebuildPollTimer);
                _rebuildPollTimer = null;
                return;
            }
            try {
                var raw = await pyApi('get_timeline_data', _projectPath);
                if (raw) {
                    var data = JSON.parse(raw);
                    if (data.has_final) {
                        clearInterval(_rebuildPollTimer);
                        _rebuildPollTimer = null;
                        _hasFinal = true;
                        // Enable Final.mp4 preview button
                        var finalBtn = document.getElementById('tlPreviewFinal');
                        if (finalBtn) {
                            finalBtn.disabled = false;
                            finalBtn.classList.remove('disabled');
                        }
                        // Load the new Final.mp4
                        _loadFinalVideo();
                        showToast('Final.mp4 готов', 'success');
                    }
                }
            } catch (e) {
                // Ignore polling errors
            }
        }, 5000);
    }

    // ========== VIDEO PLAYER (D-14) ==========

    function _revokeVideoUrl() {
        if (_videoPlayerUrl) {
            URL.revokeObjectURL(_videoPlayerUrl);
            _videoPlayerUrl = null;
        }
    }

    async function _loadFinalVideo() {
        var video = document.getElementById('tlPlayer');
        var img = document.getElementById('tlPreviewImg');
        if (!video || !img) return;

        var finalPath = _projectPath + '/Final.mp4';
        try {
            var dataUri = await pyApi('get_file_base64', finalPath);
            if (dataUri) {
                _revokeVideoUrl();
                video.src = dataUri;
                video.style.display = 'block';
                img.style.display = 'none';
                _previewMode = 'final';
                _updatePreviewBtnState();
            } else {
                showToast('Final.mp4 не найден или слишком большой', 'warning');
            }
        } catch (e) {
            console.error('[TimelineEditor] Ошибка загрузки Final.mp4:', e);
            showToast('Не удалось загрузить Final.mp4', 'error');
        }
    }

    function _showScenePreview(idx) {
        if (idx < 0 || idx >= _scenes.length) return;
        _previewMode = 'scene';
        _updatePreviewBtnState();
        _updatePreview(idx);
    }

    function _updatePreviewBtnState() {
        var finalBtn = document.getElementById('tlPreviewFinal');
        var sceneBtn = document.getElementById('tlPreviewScene');
        if (finalBtn) {
            finalBtn.style.borderColor = _previewMode === 'final' ? 'var(--gold)' : '';
            finalBtn.style.color = _previewMode === 'final' ? 'var(--gold)' : '';
        }
        if (sceneBtn) {
            sceneBtn.style.borderColor = _previewMode === 'scene' ? 'var(--gold)' : '';
            sceneBtn.style.color = _previewMode === 'scene' ? 'var(--gold)' : '';
        }
    }

    // ========== UTILITY ==========

    function _escHtml(text) {
        // Use global escHtml if available, fallback to simple replace
        if (typeof escHtml === 'function') return escHtml(text);
        var div = document.createElement('div');
        div.textContent = text || '';
        return div.innerHTML;
    }

    // ========== PUBLIC API ==========

    var _api = {
        open: async function(projectPath, projectData) {
            if (_isOpen) _teardown();

            _projectPath = projectPath;
            _projectName = projectData.name || '';
            _scenes = projectData.scenes || [];
            _hasFinal = projectData.has_final || false;
            _musicData = projectData.music || null;
            _srtPath = projectData.srt_path || null;
            _aspectRatio = projectData.aspect_ratio || '16:9';
            _selectedScene = -1;
            _sceneBlockWidth = 100;

            // Cross-module reference
            if (typeof GW !== 'undefined') {
                GW._timelineProjectPath = projectPath;
            }

            // Load SRT data before rendering tracks (D-13)
            await _loadSrt();

            if (_scenes.length === 0) {
                _isOpen = true;
                _renderEmptyState();
                _initKeyboard();
                _initClickOutside();
                return;
            }

            // Render layout and all tracks
            _renderLayout();
            _renderAllTracks();

            _isOpen = true;

            // Setup listeners
            _initKeyboard();
            _initClickOutside();
            _initZoom();
            _initScrollbar();

            // Show initial preview
            if (_hasFinal) {
                _loadFinalPreview();
            } else if (_scenes.length > 0) {
                _selectScene(0);
            }
        },

        close: function() {
            _teardown();
            // Navigate back to projects tab
            if (typeof navigateTo === 'function') {
                navigateTo('projects');
            }
        },

        // Internal close without navigation (called from navigateTo to avoid recursion)
        teardown: function() {
            _teardown();
        },

        refresh: async function() {
            if (!_projectPath) return;

            try {
                var raw = await pyApi('get_timeline_data', _projectPath);
                if (!raw) return;

                var data = JSON.parse(raw);
                if (data.error) {
                    showToast(data.error, 'error');
                    return;
                }

                _scenes = data.scenes || [];
                _projectName = data.name || _projectName;
                _hasFinal = data.has_final || false;
                _musicData = data.music || null;
                _srtPath = data.srt_path || null;

                _renderAllTracks();
            } catch (e) {
                showToast('Ошибка обновления таймлайна: ' + e, 'error');
            }
        },

        isOpen: function() {
            return _isOpen;
        },

        getSelectedScene: function() {
            return _selectedScene;
        },

        // --- Scene editing, regeneration, deletion (Plan 03) ---

        editScene: async function() {
            var idx = _getContextSceneIdx();
            if (idx < 0 || idx >= _scenes.length) return;
            _hideContextMenu();
            _selectScene(idx);
            await _openEditPanel(idx);
        },

        _closeEditPanel: function() {
            _closeEditPanel();
        },

        _savePrompts: async function() {
            await _savePrompts();
        },

        regenPhoto: async function() {
            var idx = _getContextSceneIdx();
            if (idx < 0 || idx >= _scenes.length) return;
            _hideContextMenu();
            if (_regenActive) {
                showToast('Дождитесь завершения текущей регенерации', 'warning');
                return;
            }
            _markSceneRegenerating(idx);
            _showRegenStatus(idx, 'photo');
            try {
                await pyApi('redo_selected', _projectPath, JSON.stringify([idx]), null, null);
                _startRegenPolling(idx, 'photo');
            } catch (e) {
                showToast('Ошибка регенерации сцены ' + (idx + 1) + ': ' + e, 'error');
                _unmarkSceneRegenerating(idx);
                _hideRegenStatus();
            }
        },

        regenVideo: async function() {
            var idx = _getContextSceneIdx();
            if (idx < 0 || idx >= _scenes.length) return;
            _hideContextMenu();
            if (!window._isPro && !window._isFarmOwner) {
                showToast('Генерация видео доступна только в Pro тарифе', 'warning');
                return;
            }
            if (_regenActive) {
                showToast('Дождитесь завершения текущей регенерации', 'warning');
                return;
            }
            _markSceneRegenerating(idx);
            _showRegenStatus(idx, 'video');
            try {
                await pyApi('redo_selected', _projectPath, null, JSON.stringify([idx]), null);
                _startRegenPolling(idx, 'video');
            } catch (e) {
                showToast('Ошибка регенерации видео сцены ' + (idx + 1) + ': ' + e, 'error');
                _unmarkSceneRegenerating(idx);
                _hideRegenStatus();
            }
        },

        regenAll: async function() {
            var idx = _getContextSceneIdx();
            if (idx < 0 || idx >= _scenes.length) return;
            _hideContextMenu();
            if (!window._isPro && !window._isFarmOwner) {
                showToast('Генерация видео доступна только в Pro тарифе', 'warning');
                return;
            }
            if (_regenActive) {
                showToast('Дождитесь завершения текущей регенерации', 'warning');
                return;
            }
            _markSceneRegenerating(idx);
            _showRegenStatus(idx, 'all');
            try {
                await pyApi('redo_selected', _projectPath, JSON.stringify([idx]), JSON.stringify([idx]), null);
                _startRegenPolling(idx, 'all');
            } catch (e) {
                showToast('Ошибка регенерации сцены ' + (idx + 1) + ': ' + e, 'error');
                _unmarkSceneRegenerating(idx);
                _hideRegenStatus();
            }
        },

        deleteScene: async function() {
            var idx = _getContextSceneIdx();
            if (idx < 0 || idx >= _scenes.length) return;
            _hideContextMenu();
            // Нативный confirm (по UI-SPEC: "confirm() dialog")
            var confirmed = confirm('Удалить сцену ' + (idx + 1) + '? Файлы изображения, видео и аудио будут удалены безвозвратно.');
            if (!confirmed) return;
            try {
                var raw = await pyApi('delete_scene', _projectPath, String(idx));
                var res = JSON.parse(raw);
                if (res.error) { showToast(res.error, 'error'); return; }
                showToast('Сцена ' + (idx + 1) + ' удалена', 'success');
                // Сбросить выделение если удалённая сцена была выбрана
                if (_selectedScene === idx) _selectedScene = -1;
                else if (_selectedScene > idx) _selectedScene--;
                // Закрыть edit panel если открыта для этой сцены
                if (_editingScene === idx) _closeEditPanel();
                else if (_editingScene > idx) _editingScene--;
                await TimelineEditor.refresh();
            } catch (e) {
                showToast('Не удалось удалить сцену: ' + e, 'error');
            }
        },

        rebuild: function() {
            _hideContextMenu();
            if (_rebuildPopoverOpen) {
                _closeRebuildPopover();
                return;
            }
            _openRebuildPopover();
        },

        // Exposed for onclick handlers
        _startRebuild: function() {
            _startRebuild();
        },

        _showFinal: function() {
            if (!_hasFinal) {
                showToast('Final.mp4 ещё не собран. Нажмите "Пересобрать Final.mp4"', 'info');
                return;
            }
            _loadFinalVideo();
        },

        _showCurrentScene: function() {
            if (_selectedScene >= 0) {
                _showScenePreview(_selectedScene);
            } else if (_scenes.length > 0) {
                _selectScene(0);
                _previewMode = 'scene';
                _updatePreviewBtnState();
            }
        },

        _closeRebuildPopover: function() {
            _closeRebuildPopover();
        },

        _saveAndRegen: async function(type) {
            // Авто-сохранение промптов перед регенерацией
            if (_editingScene >= 0) {
                await _savePrompts();
            }
            if (type === 'photo') {
                await _api.regenPhoto();
            } else if (type === 'video') {
                await _api.regenVideo();
            } else if (type === 'all') {
                await _api.regenAll();
            }
        },

        openFolder: async function() {
            if (!_projectPath) return;
            try {
                await pyApi('open_project_folder', _projectPath);
            } catch (e) {
                showToast('Не удалось открыть папку: ' + e, 'error');
            }
        },

        // Music track public methods (for onclick in rendered HTML)
        _addMusic: function() { _addMusic(); },

        // Scroll navigation for mouse users (no trackpad)
        _scrollLeft: function() {
            var tc = document.getElementById('tlTrackContent');
            if (tc) tc.scrollBy({ left: -(_sceneBlockWidth * 3), behavior: 'smooth' });
        },
        _scrollRight: function() {
            var tc = document.getElementById('tlTrackContent');
            if (tc) tc.scrollBy({ left: _sceneBlockWidth * 3, behavior: 'smooth' });
        },
    };

    return _api;
})();
