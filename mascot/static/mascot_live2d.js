/**
 * 聊天框上方 Live2D 看板娘（原地状态机 + 气泡）。
 * 静态资源均在 /static/mascot/；构建 bundle：仓库内 web/mascot/ 下 npm run build。
 */
(function () {
    'use strict';

    var EFFECTIVE_CONFIG_URL = '/api/mascot_effective_config';
    var STATIC_CONFIG_FALLBACK = '/static/mascot/config.json';
    var BUNDLE_URL = '/static/mascot/bundle/mascot_live2d.bundle.js';

    function loadMascotConfig() {
        return fetch(EFFECTIVE_CONFIG_URL)
            .then(function (r) {
                if (!r.ok) throw new Error('api');
                return r.json();
            })
            .catch(function () {
                return fetch(STATIC_CONFIG_FALLBACK).then(function (r2) {
                    if (!r2.ok) throw new Error('static');
                    return r2.json();
                });
            });
    }

    function randRange(a, b) {
        return a + Math.random() * (b - a);
    }

    function pick(arr) {
        return arr[Math.floor(Math.random() * arr.length)];
    }

    function MascotLive2D(railEl, cfg) {
        this.rail = railEl;
        this.cfg = cfg;
        this.behavior = cfg.behavior || {};
        this.modelUrl = String(cfg.modelUrl || '').trim();
        this.w = cfg.width != null ? cfg.width : 168;
        this.h = cfg.height != null ? cfg.height : 198;

        this.wrap = null;
        this._api = null;
        this.bubbleEl = null;

        this.state = 'walk';
        this.stateTime = 0;
        this.stateDuration = 0;
        this.x = 0.5;
        this.savedState = null;
        this.greetTimer = null;
        this.reducedMotion = false;
        this._onCanvasClick = null;

        this._lastTs = 0;
        this._raf = null;
    }

    MascotLive2D.prototype.initDom = function () {
        this.rail.innerHTML = '';

        this.wrap = document.createElement('div');
        this.wrap.className = 'chat-mascot-live2d-wrap';
        this.rail.appendChild(this.wrap);

        this.bubbleEl = document.createElement('div');
        this.bubbleEl.className = 'chat-mascot-bubble';
        this.bubbleEl.setAttribute('aria-hidden', 'true');
        this.rail.appendChild(this.bubbleEl);

        var self = this;
        if (typeof window.mountMascotLive2D !== 'function') {
            console.warn('Live2D: 未加载 ' + BUNDLE_URL + '（请在 web/mascot 执行 npm run build）');
            return;
        }

        window
            .mountMascotLive2D(this.wrap, this.modelUrl, { width: this.w, height: this.h })
            .then(function (api) {
                self._api = api;
                self._bindFeatureTipClick(api);
                var dly = self.behavior.openingGreetingDelayMs;
                if (dly == null) dly = 600;
                setTimeout(function () {
                    self._playOpeningGreeting();
                }, dly);
            })
            .catch(function (err) {
                console.error('Live2D 模型加载失败:', err);
            });

        this._scheduleGreet();
        if (!this.reducedMotion) {
            this._enterWalkPhase();
        }
    };

    /** 点击人物：立刻随机一条 featureTips（问候语 greetLines 仅走定时器） */
    MascotLive2D.prototype._bindFeatureTipClick = function (api) {
        var self = this;
        if (this._onCanvasClick) {
            try {
                if (this._clickCanvasEl) {
                    this._clickCanvasEl.removeEventListener('click', this._onCanvasClick);
                }
            } catch (e) {
                /* ignore */
            }
        }
        var canvas = api && api.canvas;
        if (!canvas) return;
        this._clickCanvasEl = canvas;
        this._onCanvasClick = function () {
            self._showRandomFeatureTipFromClick();
        };
        canvas.addEventListener('click', this._onCanvasClick);
        canvas.style.cursor = 'pointer';
    };

    MascotLive2D.prototype._showRandomFeatureTipFromClick = function () {
        var tips = this.behavior.featureTips;
        if (!tips || !tips.length) return;
        var durSec = this.behavior.featureTipDurationSec;
        if (durSec == null) durSec = 3.5;
        this._enterGreetFromLines([pick(tips)], durSec * 1000, 1, 12);
    };

    /** priority：2=NORMAL 与 idle 过渡更顺；3=FORCE 硬切（少用） */
    MascotLive2D.prototype._live2dMotion = function (index, priority) {
        if (!this._api || !this._api.model || !this._api.model.motion) {
            return;
        }
        try {
            var p = priority == null ? 2 : priority;
            this._api.model.motion('', index, p);
        } catch (e) {
            /* ignore */
        }
    };

    MascotLive2D.prototype._live2dRandomMotion = function (minIdx, maxIdx, priority) {
        var lo = Math.max(0, minIdx);
        var hi = Math.max(lo, maxIdx);
        var idx = lo + Math.floor(Math.random() * (hi - lo + 1));
        this._live2dMotion(idx, priority);
    };

    MascotLive2D.prototype._enterWalkPhase = function () {
        this.state = 'walk';
        this.stateTime = 0;
        this.stateDuration =
            randRange(this.behavior.walkPhaseSecMin || 8, this.behavior.walkPhaseSecMax || 16) * 1000;
    };

    MascotLive2D.prototype._enterTired = function () {
        this.state = 'tired';
        this.stateTime = 0;
        this.stateDuration = (this.behavior.tiredSec || 1.2) * 1000;
        this._live2dRandomMotion(2, 8, 2);
    };

    MascotLive2D.prototype._enterAngry = function () {
        this.state = 'angry';
        this.stateTime = 0;
        this.stateDuration =
            randRange((this.behavior.angrySecMin || 2) * 1000, (this.behavior.angrySecMax || 4) * 1000);
        this._live2dRandomMotion(9, 15, 3);
    };

    MascotLive2D.prototype._enterSit = function () {
        this.state = 'sit';
        this.stateTime = 0;
        this.stateDuration =
            randRange((this.behavior.sitSecMin || 6) * 1000, (this.behavior.sitSecMax || 12) * 1000);
        this._live2dRandomMotion(16, 22, 2);
    };

    MascotLive2D.prototype._enterStand = function () {
        this.state = 'stand';
        this.stateTime = 0;
        this.stateDuration = (this.behavior.standUpSec || 0.6) * 1000;
        this._live2dMotion(0, 3);
    };

    /**
     * 通用气泡问候：lines 为字符串数组或单条字符串；durationMs 展示时长；motion 索引范围可省略。
     * 已在 greet 中时可刷新文案并重置计时（用于连续触发开局问候）。
     */
    MascotLive2D.prototype._enterGreetFromLines = function (lines, durationMs, motionMin, motionMax) {
        if (!this.bubbleEl) return;
        var arr = Array.isArray(lines) ? lines : lines != null && lines !== '' ? [String(lines)] : [];
        if (!arr.length) return;
        durationMs = durationMs != null ? durationMs : 2600;
        motionMin = motionMin != null ? motionMin : 1;
        motionMax = motionMax != null ? motionMax : 14;

        if (this.state !== 'greet') {
            if (this.state === 'walk') {
                this.savedState = { kind: 'walk', remainingMs: this.stateDuration - this.stateTime };
            } else if (this.state === 'stand') {
                this.savedState = { kind: 'stand', remainingMs: this.stateDuration - this.stateTime };
            } else if (this.state === 'sit') {
                this.savedState = { kind: 'sit' };
            } else {
                this.savedState = { kind: 'fresh' };
            }
            this.state = 'greet';
            this.stateTime = 0;
        } else {
            this.stateTime = 0;
        }
        this.stateDuration = durationMs;
        this.bubbleEl.textContent = pick(arr);
        this.bubbleEl.classList.add('chat-mascot-bubble--show');
        if (!this.reducedMotion) {
            this._live2dRandomMotion(motionMin, motionMax, 2);
        }
    };

    MascotLive2D.prototype._playOpeningGreeting = function () {
        var msg = this.behavior.openingGreeting;
        if (msg == null || msg === '') return;
        var lines = typeof msg === 'string' ? [msg] : msg;
        if (!lines.length) return;
        var sec = this.behavior.openingGreetingDurationSec;
        if (sec == null) sec = 4.4;
        this._enterGreetFromLines(lines, sec * 1000, 1, 14);
    };

    MascotLive2D.prototype.triggerOpeningGreeting = function () {
        var og = this.behavior.openingGreeting;
        if (og == null || og === '' || (Array.isArray(og) && !og.length)) {
            return;
        }
        var self = this;
        var run = function () {
            self._playOpeningGreeting();
        };
        if (this._api && this._api.model) {
            run();
        } else {
            var n = 0;
            var id = setInterval(function () {
                n += 1;
                if (self._api && self._api.model) {
                    clearInterval(id);
                    run();
                } else if (n >= 100) {
                    clearInterval(id);
                }
            }, 120);
        }
    };

    MascotLive2D.prototype._enterGreet = function () {
        var lines = this.behavior.greetLines || ['嗨～'];
        this._enterGreetFromLines(lines, 2600, 1, 14);
    };

    MascotLive2D.prototype._scheduleGreet = function () {
        var self = this;
        if (this.greetTimer) clearTimeout(this.greetTimer);
        var lo = (this.behavior.greetIntervalSecMin || 12) * 1000;
        var hi = (this.behavior.greetIntervalSecMax || 26) * 1000;
        var delay = randRange(lo, hi);
        this.greetTimer = setTimeout(function () {
            self.greetTimer = null;
            var p = self.behavior.greetProbability == null ? 0.35 : self.behavior.greetProbability;
            var okGreet =
                self.state === 'walk' ||
                self.state === 'stand' ||
                (self.reducedMotion && self.state === 'sit');
            if (Math.random() < p && okGreet) {
                self._enterGreet();
            }
            self._scheduleGreet();
        }, delay);
    };

    MascotLive2D.prototype._draw = function () {};

    MascotLive2D.prototype._tick = function (ts) {
        var self = this;
        if (!this._lastTs) this._lastTs = ts;
        var dt = Math.min(64, ts - this._lastTs);
        this._lastTs = ts;

        this.stateTime += dt;

        if (this.state === 'greet' && this.stateTime >= this.stateDuration) {
            if (this.bubbleEl) this.bubbleEl.classList.remove('chat-mascot-bubble--show');
            var sv = this.savedState;
            if (this.reducedMotion) {
                this.state = 'sit';
                this.stateTime = 0;
            } else if (sv && sv.kind === 'walk') {
                this.state = 'walk';
                this.stateTime = 0;
                this.stateDuration = Math.max(1200, sv.remainingMs || 6000);
            } else if (sv && sv.kind === 'stand') {
                this.state = 'stand';
                this.stateTime = 0;
                this.stateDuration = Math.max(200, sv.remainingMs || 400);
            } else if (sv && sv.kind === 'sit') {
                this.state = 'sit';
                this.stateTime = 0;
            } else {
                this._enterWalkPhase();
            }
            this.savedState = null;
        } else if (!this.reducedMotion) {
            if (this.state === 'walk' && this.stateTime >= this.stateDuration) {
                this._enterTired();
            } else if (this.state === 'tired' && this.stateTime >= this.stateDuration) {
                this._enterAngry();
            } else if (this.state === 'angry' && this.stateTime >= this.stateDuration) {
                this._enterSit();
            } else if (this.state === 'sit' && this.stateTime >= this.stateDuration) {
                this._enterStand();
            } else if (this.state === 'stand' && this.stateTime >= this.stateDuration) {
                this._enterWalkPhase();
            }
        }

        this._draw();
        this._raf = requestAnimationFrame(function (t) {
            self._tick(t);
        });
    };

    MascotLive2D.prototype.start = function () {
        var self = this;
        if (!this.modelUrl) {
            console.warn('Live2D: config 缺少 modelUrl');
            return;
        }
        this.reducedMotion =
            typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (this.reducedMotion) {
            this.state = 'sit';
            this.x = 0.5;
        }
        this.initDom();
        this._raf = requestAnimationFrame(function (t) {
            self._tick(t);
        });
    };

    MascotLive2D.prototype.destroy = function () {
        if (this._raf) cancelAnimationFrame(this._raf);
        if (this.greetTimer) clearTimeout(this.greetTimer);
        if (this._clickCanvasEl && this._onCanvasClick) {
            try {
                this._clickCanvasEl.removeEventListener('click', this._onCanvasClick);
            } catch (e) {
                /* ignore */
            }
        }
        this._clickCanvasEl = null;
        this._onCanvasClick = null;
        this._raf = null;
        if (this._api && typeof this._api.destroy === 'function') {
            try {
                this._api.destroy();
            } catch (e) {
                /* ignore */
            }
            this._api = null;
        }
    };

    var DEFAULT_CFG = {
        modelUrl: '/static/mascot/models/haru_greeter/runtime/haru_greeter_t05.model3.json',
        width: 208,
        height: 244,
        behavior: {
            openingGreeting: '',
            openingGreetingDelayMs: 650,
            openingGreetingDurationSec: 4.5,
            featureTips: [
                '可以使用飞书哦，多端同步很方便～',
                '在设置里可以配置自己的 api_key',
                '支持语音输入，点麦克风试试',
                '上传图片或文档，我可以一起读',
            ],
            featureTipDurationSec: 3.5,
            greetLines: ['嗨～', '在呢！', '叫我？', '看看我呗 ✨', '今天也要加油呀'],
            greetIntervalSecMin: 12,
            greetIntervalSecMax: 26,
            greetProbability: 0.4,
        },
    };

    function bootMascotInstance(rail, cfg) {
        if (!cfg.modelUrl || !String(cfg.modelUrl).trim()) {
            throw new Error('no modelUrl');
        }
        var m = new MascotLive2D(rail, cfg);
        window.__sztuMascotInstance = m;
        m.start();
    }

    function boot() {
        var rail = document.getElementById('chatMascotRail');
        if (!rail) return;

        loadMascotConfig()
            .then(function (cfg) {
                bootMascotInstance(rail, cfg);
            })
            .catch(function () {
                var m = new MascotLive2D(rail, DEFAULT_CFG);
                window.__sztuMascotInstance = m;
                m.start();
            });

        window.sztuMascot = window.sztuMascot || {};
        window.sztuMascot.triggerOpeningGreeting = function () {
            var inst = window.__sztuMascotInstance;
            if (inst && typeof inst.triggerOpeningGreeting === 'function') {
                inst.triggerOpeningGreeting();
            }
        };
        /** 保存看板娘设置后调用：重新拉取服务端配置并重建 Live2D */
        window.sztuMascot.reload = function () {
            var rail2 = document.getElementById('chatMascotRail');
            if (!rail2) return;
            var inst = window.__sztuMascotInstance;
            if (inst && typeof inst.destroy === 'function') {
                inst.destroy();
            }
            window.__sztuMascotInstance = null;
            loadMascotConfig()
                .then(function (cfg) {
                    bootMascotInstance(rail2, cfg);
                })
                .catch(function () {
                    var m = new MascotLive2D(rail2, DEFAULT_CFG);
                    window.__sztuMascotInstance = m;
                    m.start();
                });
        };
    }

    document.addEventListener('sztu:mascot-opening', function () {
        if (window.sztuMascot && window.sztuMascot.triggerOpeningGreeting) {
            window.sztuMascot.triggerOpeningGreeting();
        }
    });

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
