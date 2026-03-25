/**
 * 前端聊天与会话逻辑：会话列表、消息发送、SSE 流式接收、思考过程展示、上传/拍照/录音
 */

if (typeof marked !== 'undefined') {
    marked.setOptions({ gfm: true, breaks: true });
}

/** 当前页同源根 URL，用于补全下载链接（避免相对路径在部分环境下无法点击）。 */
function getPageOrigin() {
    if (typeof window === 'undefined' || !window.location) {
        return '';
    }
    if (window.location.protocol === 'file:') {
        return '';
    }
    return window.location.origin || '';
}

/**
 * mermaid.ink 要求 /img/、/svg/ 后为 URL-safe Base64；模型常输出含 + / 的标准 Base64，会 404。
 * 与 feishu/reply_assets._normalize_mermaid_ink_url 行为一致。
 */
function normalizeMermaidInkUrlString(raw) {
    if (raw == null || typeof raw !== 'string') return raw || '';
    var s = raw.trim();
    try {
        var u = new URL(s);
        if (u.hostname.toLowerCase() !== 'mermaid.ink') return s;
        var path = (u.pathname || '').replace(/\\/g, '/');
        try {
            path = decodeURIComponent(path);
        } catch (e1) {
            path = (u.pathname || '').replace(/\\/g, '/');
        }
        var prefs = ['/img/', '/svg/'];
        for (var pi = 0; pi < prefs.length; pi++) {
            var pref = prefs[pi];
            if (path.indexOf(pref) !== 0) continue;
            var rest = path.slice(pref.length).replace(/^\//, '');
            var parts = rest.split('/').filter(function (p) {
                return p.length > 0;
            });
            if (!parts.length) return s;
            var segment = parts.join('/');
            if (segment.toLowerCase().indexOf('pako:') === 0) return s;
            var fixed = segment.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
            u.pathname = pref + fixed;
            return u.toString();
        }
        return s;
    } catch (e) {
        return s;
    }
}

/**
 * 长 mermaid.ink 常被排版成多行；原先按「非空白截断」只能拿到半截 URL。此处把 /img/、/svg/ 后的 payload 跨行拼成一条。
 */
function joinWrappedMermaidInkUrls(text) {
    if (text == null || typeof text !== 'string' || text.length === 0) {
        return text || '';
    }
    var marker = 'https://mermaid.ink/';
    var out = [];
    var pos = 0;
    while (pos < text.length) {
        var idx = text.indexOf(marker, pos);
        if (idx < 0) {
            out.push(text.slice(pos));
            break;
        }
        out.push(text.slice(pos, idx));
        var rest = text.slice(idx);
        var head = /^https:\/\/mermaid\.ink\/(img|svg)\//i.exec(rest);
        if (!head) {
            out.push(text.slice(idx, idx + marker.length));
            pos = idx + marker.length;
            continue;
        }
        var cur = head[0].length;
        while (cur < rest.length) {
            var ch = rest.charAt(cur);
            if (/[A-Za-z0-9+/=\-_.%?:&]/.test(ch)) {
                cur++;
                continue;
            }
            if (/\s/.test(ch)) {
                var k = cur;
                while (k < rest.length && /\s/.test(rest.charAt(k))) {
                    k++;
                }
                if (k < rest.length && /[A-Za-z0-9+/=\-_.%?:&]/.test(rest.charAt(k))) {
                    cur = k;
                    continue;
                }
            }
            break;
        }
        out.push(rest.slice(0, cur).replace(/\s+/g, ''));
        pos = idx + cur;
    }
    return out.join('');
}

/** 正文里出现的 mermaid.ink 链接一律规范化后再交给 Markdown 解析（含 ![](...) 与裸链）。 */
function normalizeMermaidInkUrlsInText(text) {
    if (text == null || typeof text !== 'string') return text || '';
    return text.replace(/https:\/\/mermaid\.ink\/(?:img|svg)\/[^\s\)\]'"<>]+/gi, function (m) {
        return normalizeMermaidInkUrlString(m);
    });
}

/** 助手约定 <file>路径或URL</file>：仅影响展示用 Markdown，会话里仍保存带标签原文便于下游解析。 */
function preprocessFileTagsForMarkdown(text) {
    if (text == null || typeof text !== 'string') {
        return text || '';
    }
    text = joinWrappedMermaidInkUrls(text);
    text = normalizeMermaidInkUrlsInText(text);
    var origin = getPageOrigin();
    return text.replace(/<file>\s*([\s\S]*?)\s*<\/file>/gi, function (_, inner) {
        var path = (inner || '').trim();
        if (!path) {
            return '';
        }
        if (/^https?:\/\//i.test(path)) {
            var name = path.split('/').pop().split('?')[0] || '链接';
            return '[' + name + '](' + path + ')';
        }
        if (path.indexOf('/api/download') === 0) {
            var disp = '下载';
            try {
                var qi = path.indexOf('?');
                if (qi >= 0) {
                    var fp = new URLSearchParams(path.slice(qi + 1)).get('file_path') || '';
                    if (fp) {
                        disp = fp.split('/').pop() || fp;
                    }
                }
            } catch (e) { /* ignore */ }
            var hrefRel = path;
            var href = origin ? (origin + hrefRel) : hrefRel;
            return '[' + disp + '](' + href + ')';
        }
        var disp = path.split('/').pop() || path;
        var hrefRel = '/api/download?file_path=' + encodeURIComponent(path);
        var href = origin ? (origin + hrefRel) : hrefRel;
        return '[' + disp + '](' + href + ')';
    });
}

/** 助手回复中的文件链接统一走 /api/download。模型若输出 [script.py](script.py) 会变成同源 /script.py，此处改为 /api/download?file_path= 由 server 在 web/ 下解析。 */
function postProcessFileLinks(html) {
    var origin = getPageOrigin();
    var extList =
        'txt|csv|docx|doc|md|json|py|pdf|png|jpg|jpeg|gif|webp|svg|bmp|ico|mp4|webm|ogg|mov|m4v|ogv|xls|xlsx|ppt|pptx|zip|rar|7z';
    // 裸文件名链接：href="script.py" 或 href='xxx.docx'（无 /） -> 改为下载接口
    html = html.replace(
        new RegExp('<a\\s+([^>]*?)href=["\']([^/"\']+\\.(' + extList + '))["\']([^>]*)>', 'gi'),
        function (_, before, filename, ext) {
            var rel = '/api/download?file_path=' + encodeURIComponent(filename);
            var href = origin ? (origin + rel) : rel;
            return '<a ' + before + 'href="' + href + '" target="_blank" download' + '>';
        }
    );
    // 已是 /api/download 的链接（相对或绝对 URL）：统一编码 path，并加上 target="_blank" download
    html = html.replace(
        /<a\s+([^>]*?)href=["'](https?:\/\/[^"']*?\/api\/download\?file_path=|\/api\/download\?file_path=)([^"']+)["']([^>]*)>([^<]*)<\/a>/gi,
        function (_, before, _prefix, rawPath, after, linkText) {
            try { var decoded = decodeURIComponent(rawPath.replace(/\+/g, ' ')); } catch (e) { decoded = rawPath; }
            var display = (linkText && linkText.trim()) ? linkText.trim() : decoded.split('/').pop();
            if (/%[0-9A-Fa-f]{2}/.test(display)) { try { display = decodeURIComponent(display); } catch (e) {} }
            var encodedPath = encodeURIComponent(decoded);
            var rel = '/api/download?file_path=' + encodedPath;
            var href = origin ? (origin + rel) : rel;
            return '<a ' + before + 'href="' + href + '" target="_blank" download' + after + '><i class="fas fa-file-download"></i> ' + escapeHtml(display) + '</a>';
        }
    );
    return html;
}

/** 图片：内联预览 */
var RICH_PREVIEW_IMAGE_EXT = { jpg: 1, jpeg: 1, png: 1, gif: 1, webp: 1, svg: 1, bmp: 1, ico: 1 };
/** 视频 */
var RICH_PREVIEW_VIDEO_EXT = { mp4: 1, webm: 1, ogg: 1, mov: 1, m4v: 1, ogv: 1 };
/**
 * Office：正式环境用微软在线嵌入预览（文件 URL 须 HTTPS 且对公网可访问）。
 * 本地 http / localhost 下改为「卡片 + 下载」，避免空白 iframe。
 * 调试隧道等场景可在控制台设 window.__FORCE_OFFICE_PREVIEW__ = true 强制走嵌入。
 */
var RICH_PREVIEW_OFFICE_EXT = { doc: 1, docx: 1, xls: 1, xlsx: 1, ppt: 1, pptx: 1 };
/** 不作为「外链文件」处理的扩展（避免把普通网页链成卡片） */
var RICH_PREVIEW_SKIP_EXT = { html: 1, htm: 1, js: 1, mjs: 1, css: 1, php: 1, asp: 1, aspx: 1 };
/** mermaid.ink 等对 GET URL 长度敏感，超长易 400；避免 <img> 反复失败拖慢页面 */
var MERMAID_INK_MAX_SRC_LEN = 7500;

function resolveHrefToAbsolute(href) {
    if (!href) return '';
    if (/^https?:\/\//i.test(href)) return href;
    var o = getPageOrigin();
    if (href.indexOf('/') === 0) return (o || '') + href;
    return (o || '') + '/' + href.replace(/^\.\//, '');
}

function parseDownloadFilePathFromHref(href) {
    if (!href || href.indexOf('/api/download') === -1) return '';
    var m = /[?&]file_path=([^&'#]+)/i.exec(href);
    if (!m) return '';
    try {
        return decodeURIComponent(m[1].replace(/\+/g, ' '));
    } catch (e) {
        return m[1];
    }
}

function fileExtFromName(name) {
    if (!name || name.indexOf('.') < 0) return '';
    var p = name.split('.').pop();
    return (p || '').toLowerCase();
}

/**
 * 解析可增强预览的链接：同源 /api/download 或带明确扩展名的 http(s) 直链。
 * @returns {{ absUrl: string, displayName: string, ext: string, filePath: string } | null}
 */
function parseRichFileLink(href) {
    if (!href || /^(mailto:|javascript:)/i.test(href)) return null;
    var absUrl = resolveHrefToAbsolute(href);
    var filePath = parseDownloadFilePathFromHref(href);
    var displayName = '';
    var ext = '';
    if (filePath) {
        displayName = filePath.split('/').pop() || filePath;
        ext = fileExtFromName(displayName);
    } else if (/^https?:\/\//i.test(href)) {
        try {
            var u = new URL(href);
            var mh = (u.hostname || '').toLowerCase();
            var mp = u.pathname || '';
            if (mh === 'mermaid.ink' && (mp.indexOf('/img/') === 0 || mp.indexOf('/svg/') === 0)) {
                var norm = normalizeMermaidInkUrlString(href);
                if (norm.length > MERMAID_INK_MAX_SRC_LEN) {
                    return null;
                }
                ext = mp.indexOf('/svg/') === 0 ? 'svg' : 'png';
                return {
                    absUrl: norm,
                    displayName: ext === 'svg' ? 'mermaid.svg' : 'mermaid.png',
                    ext: ext,
                    filePath: '',
                };
            }
            displayName = u.pathname.split('/').pop() || '';
            if (!displayName || displayName.indexOf('.') < 0) return null;
            ext = fileExtFromName(displayName);
            if (RICH_PREVIEW_SKIP_EXT[ext]) return null;
        } catch (e) {
            return null;
        }
    } else {
        return null;
    }
    if (!ext) return null;
    return { absUrl: absUrl, displayName: displayName, ext: ext, filePath: filePath };
}

function officeEmbedViewerSrc(fileUrl) {
    return 'https://view.officeapps.live.com/op/embed.aspx?src=' + encodeURIComponent(fileUrl);
}

/**
 * 是否使用 Office Online 嵌入：仅 HTTPS 且非本机 hostname；否则用下载卡片。
 */
function shouldUseOfficeOnlinePreview(fileAbsUrl) {
    if (typeof window !== 'undefined' && window.__FORCE_OFFICE_PREVIEW__ === true) {
        return true;
    }
    try {
        var u = new URL(fileAbsUrl, typeof window !== 'undefined' && window.location ? window.location.href : 'https://example.com/');
        if (u.protocol !== 'https:') {
            return false;
        }
        var h = (u.hostname || '').toLowerCase();
        if (h === 'localhost' || h === '127.0.0.1' || h === '[::1]' || h === '0.0.0.0') {
            return false;
        }
        if (h.endsWith('.local')) {
            return false;
        }
        return true;
    } catch (e) {
        return false;
    }
}

function faIconForExt(ext) {
    if (RICH_PREVIEW_OFFICE_EXT[ext]) {
        if (ext === 'xls' || ext === 'xlsx') return { cls: 'fa-file-excel', tone: 'excel' };
        if (ext === 'ppt' || ext === 'pptx') return { cls: 'fa-file-powerpoint', tone: 'ppt' };
        return { cls: 'fa-file-word', tone: 'word' };
    }
    if (ext === 'pdf') return { cls: 'fa-file-pdf', tone: 'pdf' };
    if (RICH_PREVIEW_VIDEO_EXT[ext]) return { cls: 'fa-file-video', tone: 'video' };
    if (RICH_PREVIEW_IMAGE_EXT[ext]) return { cls: 'fa-file-image', tone: 'image' };
    if (ext === 'zip' || ext === 'rar' || ext === '7z' || ext === 'tar' || ext === 'gz') return { cls: 'fa-file-zipper', tone: 'archive' };
    if (ext === 'py' || ext === 'json' || ext === 'xml' || ext === 'yaml' || ext === 'yml') return { cls: 'fa-file-code', tone: 'code' };
    return { cls: 'fa-file', tone: 'generic' };
}

/**
 * Markdown 里的 ![](mermaid.ink/...) 会变成 <img>；超长 URL 不请求图片，改为提示块。
 */
function demoteOversizedMermaidInkImages(root) {
    if (!root || !root.querySelectorAll) return;
    var list = root.querySelectorAll('img[src*="mermaid.ink"]');
    for (var i = 0; i < list.length; i++) {
        var img = list[i];
        if (img.closest('pre, code')) continue;
        var src = img.getAttribute('src') || '';
        var norm = normalizeMermaidInkUrlString(src);
        if (norm.length <= MERMAID_INK_MAX_SRC_LEN) {
            if (norm !== src) img.setAttribute('src', norm);
            continue;
        }
        var wrap = document.createElement('div');
        wrap.className = 'file-preview-rich file-preview-rich--mermaid-too-long';
        wrap.innerHTML =
            '<p class="file-preview-hint">' +
            'Mermaid 预览链接过长，在线服务通常会拒绝（400）。请使用正文中的 <code>```mermaid</code> 源码到 ' +
            '<a href="https://mermaid.live" target="_blank" rel="noopener noreferrer">mermaid.live</a> 渲染，或' +
            '<a href="' +
            escapeHtml(norm) +
            '" target="_blank" rel="noopener noreferrer">尝试打开原链接</a>。</p>';
        img.parentNode.replaceChild(wrap, img);
    }
}

/**
 * 将消息区域内的文件类 <a> 转为图片 / PDF iframe / video / Office 嵌入 / 通用卡片。
 * @param {ParentNode} root - .msg-content、.final-answer 或整条 .message
 */
function enhanceRichFilePreviewsInContainer(root) {
    if (!root || !root.querySelectorAll) return;
    var anchors = Array.prototype.slice.call(root.querySelectorAll('a[href]'));
    anchors.forEach(function (a) {
        if (a.closest('pre, code, .file-preview-rich')) return;
        var href = a.getAttribute('href');
        if (!href) return;
        var info = parseRichFileLink(href);
        if (!info) return;
        var ext = info.ext;
        var abs = info.absUrl;
        var name = info.displayName;
        var safeName = escapeHtml(name);
        var dlClass = 'file-preview-download';

        if (RICH_PREVIEW_IMAGE_EXT[ext]) {
            if (/mermaid\.ink/i.test(abs)) {
                abs = normalizeMermaidInkUrlString(abs);
            }
            if (/mermaid\.ink/i.test(abs) && abs.length > MERMAID_INK_MAX_SRC_LEN) {
                var longBox = document.createElement('div');
                longBox.className = 'file-preview-rich file-preview-rich--mermaid-too-long';
                longBox.innerHTML =
                    '<p class="file-preview-hint">' +
                    'Mermaid 预览链接过长，在线服务通常会拒绝（400）。请用正文里的 Mermaid 源码到 ' +
                    '<a href="https://mermaid.live" target="_blank" rel="noopener noreferrer">mermaid.live</a>，或' +
                    '<a href="' +
                    escapeHtml(abs) +
                    '" target="_blank" rel="noopener noreferrer">尝试打开原链接</a>。</p>';
                a.replaceWith(longBox);
                return;
            }
            var fig = document.createElement('div');
            fig.className = 'file-preview-rich file-preview-rich--image';
            fig.innerHTML =
                '<figure class="file-preview-image-frame file-preview-skeleton" aria-label="' + safeName + '">' +
                '<img src="' + escapeHtml(abs) + '" alt="' + safeName + '" loading="lazy" decoding="async"/>' +
                '</figure>' +
                '<div class="file-preview-actions">' +
                '<a class="' + dlClass + '" href="' + escapeHtml(abs) + '" target="_blank" rel="noopener noreferrer" download><i class="fas fa-download"></i> 下载 / 新窗口打开</a>' +
                '</div>';
            var imgEl = fig.querySelector('img');
            var frame = fig.querySelector('.file-preview-image-frame');
            if (imgEl && frame) {
                imgEl.addEventListener('load', function () {
                    frame.classList.remove('file-preview-skeleton');
                });
                imgEl.addEventListener('error', function () {
                    frame.classList.remove('file-preview-skeleton');
                    frame.classList.add('file-preview-broken');
                    var sp = document.createElement('span');
                    sp.className = 'file-preview-broken-text';
                    sp.textContent = '图片无法加载，请尝试下载查看';
                    imgEl.replaceWith(sp);
                });
            }
            a.replaceWith(fig);
            return;
        }

        if (ext === 'pdf') {
            var pdfWrap = document.createElement('div');
            pdfWrap.className = 'file-preview-rich file-preview-rich--pdf';
            pdfWrap.innerHTML =
                '<iframe class="file-preview-iframe file-preview-iframe--pdf" title="' + safeName + '" src="' + escapeHtml(abs) + '#toolbar=1" loading="lazy" sandbox="allow-scripts allow-same-origin allow-downloads allow-popups allow-forms"></iframe>' +
                '<div class="file-preview-actions">' +
                '<a class="' + dlClass + '" href="' + escapeHtml(abs) + '" target="_blank" rel="noopener noreferrer" download><i class="fas fa-download"></i> 下载 PDF</a>' +
                '</div>';
            a.replaceWith(pdfWrap);
            return;
        }

        if (RICH_PREVIEW_VIDEO_EXT[ext]) {
            var vid = document.createElement('div');
            vid.className = 'file-preview-rich file-preview-rich--video';
            vid.innerHTML =
                '<video class="file-preview-video" controls preload="metadata" playsinline src="' + escapeHtml(abs) + '">' +
                '您的浏览器不支持视频标签。</video>' +
                '<div class="file-preview-actions">' +
                '<a class="' + dlClass + '" href="' + escapeHtml(abs) + '" target="_blank" rel="noopener noreferrer" download><i class="fas fa-download"></i> 下载视频</a>' +
                '</div>';
            a.replaceWith(vid);
            return;
        }

        if (RICH_PREVIEW_OFFICE_EXT[ext]) {
            var icOff = faIconForExt(ext);
            var off = document.createElement('div');
            off.className = 'file-preview-rich file-preview-rich--office';
            if (shouldUseOfficeOnlinePreview(abs)) {
                var viewer = officeEmbedViewerSrc(abs);
                off.innerHTML =
                    '<iframe class="file-preview-iframe file-preview-iframe--office" title="' + safeName + '" src="' + escapeHtml(viewer) + '" loading="lazy" sandbox="allow-scripts allow-same-origin allow-popups allow-forms allow-downloads"></iframe>' +
                    '<p class="file-preview-hint">由微软 Office Online 嵌入预览（部署为 <strong>HTTPS</strong> 且下载链接对公网可访问时生效）。</p>' +
                    '<div class="file-preview-actions">' +
                    '<a class="' + dlClass + '" href="' + escapeHtml(viewer) + '" target="_blank" rel="noopener noreferrer"><i class="fas fa-up-right-from-square"></i> 新窗口预览</a>' +
                    '<a class="' + dlClass + '" href="' + escapeHtml(abs) + '" target="_blank" rel="noopener noreferrer" download><i class="fas fa-download"></i> 下载原文件</a>' +
                    '</div>';
            } else {
                off.classList.add('file-preview-rich--office-fallback');
                off.innerHTML =
                    '<div class="file-preview-card file-preview-card--' + icOff.tone + '">' +
                    '<div class="file-preview-card-icon"><i class="fas ' + icOff.cls + '"></i></div>' +
                    '<div class="file-preview-card-body">' +
                    '<div class="file-preview-card-name">' + safeName + '</div>' +
                    '<div class="file-preview-card-meta"><span class="file-preview-card-ext">' + escapeHtml(ext.toUpperCase()) + '</span> · 点击下载后用 Office / WPS 打开</div>' +
                    '</div>' +
                    '<a class="file-preview-card-hit" href="' + escapeHtml(abs) + '" target="_blank" rel="noopener noreferrer" download aria-label="下载 ' + safeName + '"></a>' +
                    '</div>' +
                    '<p class="file-preview-hint file-preview-hint--muted"><i class="fas fa-circle-info"></i> 本地或未使用 HTTPS 时不使用在线嵌入；正式部署到公网 HTTPS 后将自动显示 Office 内嵌预览。隧道调试可在控制台执行 <code>window.__FORCE_OFFICE_PREVIEW__ = true</code> 后刷新。</p>' +
                    '<div class="file-preview-actions">' +
                    '<a class="' + dlClass + '" href="' + escapeHtml(abs) + '" target="_blank" rel="noopener noreferrer" download><i class="fas fa-download"></i> 下载</a>' +
                    '</div>';
            }
            a.replaceWith(off);
            return;
        }

        var ic = faIconForExt(ext);
        var card = document.createElement('div');
        card.className = 'file-preview-rich file-preview-rich--card';
        card.innerHTML =
            '<div class="file-preview-card file-preview-card--' + ic.tone + '">' +
            '<div class="file-preview-card-icon"><i class="fas ' + ic.cls + '"></i></div>' +
            '<div class="file-preview-card-body">' +
            '<div class="file-preview-card-name">' + safeName + '</div>' +
            '<div class="file-preview-card-meta"><span class="file-preview-card-ext">' + escapeHtml(ext.toUpperCase()) + '</span> · 点击卡片下载</div>' +
            '</div>' +
            '<a class="file-preview-card-hit" href="' + escapeHtml(abs) + '" target="_blank" rel="noopener noreferrer" download aria-label="下载 ' + safeName + '"></a>' +
            '</div>';
        a.replaceWith(card);
    });
    demoteOversizedMermaidInkImages(root);
}

let currentHistory = [];
let sessionId = Date.now().toString();
let uploadedFilePath = null;
let uploadedFileUrl = null;
let uploadedFileType = null;
let uploadedFileName = null;
let cameraStream = null;
/** 当前个人信息（含头像 URL），用于侧栏与聊天消息展示 */
let profileData = {};

const chatInput = document.getElementById('chatInput');
const sendBtn = document.getElementById('sendBtn');
const chatContainer = document.getElementById('chatContainer');
const welcomeScreen = document.getElementById('welcomeScreen');
const profileModal = document.getElementById('profileModal');
const settingsModal = document.getElementById('settingsModal');
const stopBar = document.getElementById('stopBar');
const stopBtn = document.getElementById('stopBtn');

/** 是否正在流式响应；为 true 时禁止发送新消息，仅允许点击停止 */
let isStreaming = false;
/** 用于中止当前 /api/chat 请求 */
let streamAbortController = null;
/** 是否已完成 API 配置；未配置时禁止发送消息 */
let apiConfigOk = false;

/** 与后端 master_prompt 一致的对话上下文字数上限 */
const HISTORY_CONTEXT_MAX_CHARS = 8000;

/**
 * 计算与后端 format_history 一致后的字符串长度（用户: ...\n助手: ...）
 * 用于进度条展示，与后端截断逻辑一致。
 */
function getHistoryContextLength(history) {
    if (!history || history.length === 0) return 0;
    var lines = [];
    for (var i = 0; i < history.length; i++) {
        var roleName = history[i].role === 'user' ? '用户' : '助手';
        lines.push(roleName + ': ' + (history[i].content || ''));
    }
    return lines.join('\n').length;
}

/** 更新右上角对话上下文进度条与提示 */
function updateContextLengthUI() {
    var wrap = document.getElementById('contextLengthWrap');
    var fill = document.getElementById('contextLengthFill');
    var text = document.getElementById('contextLengthText');
    var warn = document.getElementById('contextLengthWarn');
    if (!wrap || !fill || !text || !warn) return;
    var len = getHistoryContextLength(currentHistory);
    var pct = Math.min(100, (len / HISTORY_CONTEXT_MAX_CHARS) * 100);
    fill.style.width = pct + '%';
    text.textContent = len + ' / ' + HISTORY_CONTEXT_MAX_CHARS;
    if (len >= HISTORY_CONTEXT_MAX_CHARS) {
        warn.style.display = 'block';
        warn.textContent = '本次对话框上下文过长，建议新建对话框';
    } else if (len >= HISTORY_CONTEXT_MAX_CHARS * 0.85) {
        warn.style.display = 'block';
        warn.textContent = '建议新建对话框';
    } else {
        warn.style.display = 'none';
    }
}

document.addEventListener('DOMContentLoaded', () => {
    loadProfile();
    loadSessions(); // Load history
    setupEventListeners();
    checkApiKeyConfig();
    updateContextLengthUI();
});

function _sessionSource(s) {
    if (s.source === 'feishu') return 'feishu';
    if (s.id && String(s.id).startsWith('feishu_')) return 'feishu';
    return 'web';
}

function _appendHistoryItems(container, sessionRows, activeId) {
    if (!container) return;
    container.innerHTML = '';
    if (!sessionRows.length) {
        var empty = document.createElement('div');
        empty.className = 'history-empty-hint';
        empty.textContent = '暂无';
        container.appendChild(empty);
        return;
    }
    sessionRows.forEach(function (s) {
        var item = document.createElement('div');
        item.className = 'history-item ' + (s.id === activeId ? 'active' : '');
        var date = new Date(s.updated_at * 1000);
        var timeStr = date.toLocaleDateString() + ' ' + date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        item.innerHTML =
            '<div class="history-title">' +
            (s.title || '对话') +
            '</div>' +
            '<div class="history-time">' +
            timeStr +
            '</div>' +
            '<button class="delete-chat-btn" title="删除对话">' +
            '<i class="fas fa-times"></i>' +
            '</button>';
        item.addEventListener('click', function (e) {
            if (e.target.closest('.delete-chat-btn')) return;
            loadSession(s.id);
        });
        var delBtn = item.querySelector('.delete-chat-btn');
        delBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            deleteSession(s.id);
        });
        container.appendChild(item);
    });
}

async function loadSessions() {
    try {
        const res = await fetch('/api/sessions');
        const sessions = await res.json();
        const webList = document.getElementById('historyListWeb');
        const feishuList = document.getElementById('historyListFeishu');
        const webRows = sessions.filter(function (s) {
            return _sessionSource(s) === 'web';
        });
        const feishuRows = sessions.filter(function (s) {
            return _sessionSource(s) === 'feishu';
        });
        webRows.sort(function (a, b) {
            return (b.updated_at || 0) - (a.updated_at || 0);
        });
        feishuRows.sort(function (a, b) {
            return (b.updated_at || 0) - (a.updated_at || 0);
        });
        _appendHistoryItems(webList, webRows, sessionId);
        _appendHistoryItems(feishuList, feishuRows, sessionId);
    } catch (e) {
        console.error('Load sessions failed', e);
    }
}

/** 切换当前会话：拉取该会话历史并重绘消息列表；仅最新一轮展示思考过程与猜你想问 */
async function loadSession(sid) {
    if (sid === sessionId) return;
    
    try {
        const res = await fetch(`/api/sessions/${sid}`);
        if (!res.ok) throw new Error("Session not found");
        const data = await res.json();
        
        sessionId = sid;
        currentHistory = [];
        chatContainer.innerHTML = '';
        welcomeScreen.style.display = 'none';
        const messages = data.messages || [];
        for (let i = 0; i < messages.length; i++) {
            const msg = messages[i];
            const isLatestRound = (i === messages.length - 1) && msg.role === 'assistant';
            const opts = isLatestRound ? {
                thinking: msg.thinking || [],
                recommended_questions: msg.recommended_questions || [],
                isLatest: true
            } : {};
            addMessage(msg.role, msg.content, null, opts);
            currentHistory.push({role: msg.role, content: msg.content});
        }
        updateContextLengthUI();
        loadSessions();
    } catch(e) {
        alert('无法加载对话: ' + e.message);
    }
}

/** 删除指定会话，若为当前会话则执行新对话 */
async function deleteSession(sid) {
    if(!confirm('确定删除此对话？')) return;
    try {
        await fetch(`/api/sessions/${sid}`, { method: 'DELETE' });
        if (sid === sessionId) {
            newChat();
        } else {
            loadSessions();
        }
    } catch(e) {
        alert('删除失败');
    }
}

/** 绑定输入框、发送、个人资料、上传、拍照、录音、新对话等事件 */
function setupEventListeners() {
    chatInput.addEventListener('input', function () {
        this.style.height = 'auto';
        this.style.height = (this.scrollHeight) + 'px';
        if (this.value === '') this.style.height = 'auto';
    });
    chatInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });

    sendBtn.addEventListener('click', sendMessage);
    if (stopBtn && stopBar) {
        stopBtn.addEventListener('click', () => {
            if (streamAbortController) streamAbortController.abort();
        });
    }
    document.getElementById('profileBtn').addEventListener('click', () => {
        profileModal.style.display = 'flex';
        loadProfile(); // Refresh
    });
    document.getElementById('closeProfileBtn').addEventListener('click', () => {
        profileModal.style.display = 'none';
    });
    window.onclick = function (event) {
        if (event.target == profileModal) {
            profileModal.style.display = "none";
        }
        if (event.target == settingsModal) {
            settingsModal.style.display = "none";
        }
    };

    document.getElementById('settingsTriggerBtn').addEventListener('click', () => {
        settingsModal.style.display = 'flex';
        switchSettingsTab('api');
        requestAnimationFrame(() => requestAnimationFrame(() => updateSettingsTabSlider()));
        showSettingsLoading(true);
        Promise.all([loadConfig(), loadApiKeyConfig(), loadSkillsPanel()]).finally(() => showSettingsLoading(false));
    });
    
    // Tab Switching
    document.querySelectorAll('.settings-tab-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            switchSettingsTab(btn.dataset.tab);
        });
    });

    document.getElementById('closeSettingsBtn').addEventListener('click', () => {
        settingsModal.style.display = 'none';
    });
    document.getElementById('settingsForm').addEventListener('submit', saveConfig);
    document.getElementById('saveApiConfigBtn').addEventListener('click', saveApiConfig);
    const saveFeishuBtn = document.getElementById('saveFeishuConfigBtn');
    if (saveFeishuBtn) saveFeishuBtn.addEventListener('click', saveFeishuConfig);

    // 飞书滑动开关：点击切换，并同步视觉
    const feishuToggleWrap = document.getElementById('feishuToggleWrap');
    if (feishuToggleWrap) {
        feishuToggleWrap.addEventListener('click', function () {
            const cb = document.getElementById('feishuEnabled');
            if (cb) {
                cb.checked = !cb.checked;
                syncFeishuToggleDisplay();
            }
        });
        feishuToggleWrap.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                feishuToggleWrap.click();
            }
        });
    }
    document.getElementById('openApiConfigBtn').addEventListener('click', () => {
        document.getElementById('apiConfigRequiredOverlay').style.display = 'none';
        settingsModal.style.display = 'flex';
        switchSettingsTab('api');
        requestAnimationFrame(() => requestAnimationFrame(() => updateSettingsTabSlider()));
        showSettingsLoading(true);
        Promise.all([loadConfig(), loadApiKeyConfig(), loadSkillsPanel()]).finally(() => showSettingsLoading(false));
    });
    document.getElementById('profileForm').addEventListener('submit', saveProfile);

    // 头像上传
    document.getElementById('userAvatarUploadBtn').addEventListener('click', () => document.getElementById('userAvatarInput').click());
    document.getElementById('assistantAvatarUploadBtn').addEventListener('click', () => document.getElementById('assistantAvatarInput').click());
    // Also trigger on preview click
    document.getElementById('userAvatarPreview').parentElement.addEventListener('click', (e) => {
        if(e.target !== document.getElementById('userAvatarInput')) document.getElementById('userAvatarInput').click();
    });
    document.getElementById('assistantAvatarPreview').parentElement.addEventListener('click', (e) => {
        if(e.target !== document.getElementById('assistantAvatarInput')) document.getElementById('assistantAvatarInput').click();
    });

    document.getElementById('userAvatarInput').addEventListener('change', (e) => handleAvatarUpload(e, 'user'));
    document.getElementById('assistantAvatarInput').addEventListener('change', (e) => handleAvatarUpload(e, 'assistant'));

    // Upload: image and document separated
    document.getElementById('uploadImageBtn').addEventListener('click', () => {
        document.getElementById('imageFileInput').click();
    });
    document.getElementById('uploadDocBtn').addEventListener('click', () => {
        document.getElementById('docFileInput').click();
    });
    document.getElementById('imageFileInput').addEventListener('change', handleUpload);
    document.getElementById('docFileInput').addEventListener('change', handleUpload);
    document.getElementById('newChatBtn').addEventListener('click', newChat);
    document.getElementById('clearChatBtn').addEventListener('click', clearChat);
    document.getElementById('cameraBtn').addEventListener('click', openCamera);
    const voiceBtn = document.getElementById('voiceBtn');
    
    // Support mouse and touch
    voiceBtn.addEventListener('mousedown', startRecording);
    voiceBtn.addEventListener('mouseup', stopRecording);
    voiceBtn.addEventListener('mouseleave', stopRecording);
    voiceBtn.addEventListener('touchstart', (e) => { e.preventDefault(); startRecording(); });
    voiceBtn.addEventListener('touchend', (e) => { e.preventDefault(); stopRecording(); });
    document.getElementById('captureBtn').addEventListener('click', capturePhoto);
    document.getElementById('closeCameraBtn').addEventListener('click', closeCamera);

    // Initialize Mode Switch
    initModeSwitch();

    // Plan 补充面板：发送续传请求，不当作新用户消息
    var planAskSubmit = document.getElementById('planAskSubmit');
    var planAskInput = document.getElementById('planAskInput');
    if (planAskSubmit && planAskInput) {
        planAskSubmit.addEventListener('click', function () {
            var reply = (planAskInput.value && planAskInput.value.trim()) ? planAskInput.value.trim() : '';
            if (!reply) return;
            var panel = document.getElementById('planAskPanel');
            var questionEl = document.getElementById('planAskQuestion');
            if (!panel || !questionEl) return;
            
            // 立即隐藏面板，提供流畅的消失动画
            planAskInput.disabled = true;
            planAskSubmit.disabled = true;
            planAskSubmit.textContent = '提交中…';
            panel.classList.add('panel-hidden');
            setTimeout(function() { 
                if (panel.classList.contains('panel-hidden')) {
                    panel.style.display = 'none'; 
                    panel.classList.remove('panel-hidden');
                    panel.style.opacity = '1';
                }
            }, 220);

            var lastAssistant = chatContainer.querySelectorAll('.message.assistant');
            lastAssistant = lastAssistant.length ? lastAssistant[lastAssistant.length - 1] : null;
            var finalAnswerEl = lastAssistant ? lastAssistant.querySelector('.final-answer') : null;
            var thinkingBox = lastAssistant ? lastAssistant.querySelector('.thinking-box') : null;
            var thinkingHeader = lastAssistant ? lastAssistant.querySelector('.thinking-header') : null;
            
            // 助手思考框显示 Planning 状态
            if (thinkingBox) {
                thinkingBox.classList.remove('collapsed');
                thinkingBox.classList.add('expanded');
            }
            if (thinkingHeader) {
                thinkingHeader.innerHTML = '<span><i class="fas fa-circle-notch fa-spin"></i> 正在规划中...</span> <i class="fas fa-chevron-down"></i>';
            }

            var mode = (document.getElementById('planModeSelect') && document.getElementById('planModeSelect').value) || 'plan';
            fetch('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    message: reply,
                    plan_user_reply: reply,
                    history: currentHistory.slice(0),
                    session_id: sessionId,
                    use_plan_mode: true,
                    mode: mode
                })
            }).then(function (res) { return res.body.getReader(); }).then(function (reader) {
                var buffer = '';
                var decoder = new TextDecoder();
                var thinkingLogs = lastAssistant ? lastAssistant.querySelector('.thinking-logs') : null;
                // thinkingBox and thinkingHeader are available from closure
                var contPlanStepIndex = -1;
                var contDetailSubIndex = 0;
                function getContStepDetailEl() {
                    if (!thinkingLogs || contPlanStepIndex < 0) return null;
                    var wrap = thinkingLogs.querySelector('.plan-step-wrap[data-step-index="' + contPlanStepIndex + '"]');
                    return wrap ? wrap.querySelector('.plan-step-detail') : null;
                }
                function isContNearBottom() {
                    if (!thinkingLogs || thinkingLogs.scrollHeight <= thinkingLogs.clientHeight) return true;
                    return thinkingLogs.scrollTop + thinkingLogs.clientHeight >= thinkingLogs.scrollHeight - 80;
                }
                function setQuestionFormatted(el, q) {
                    if (!el) return;
                    var safe = (typeof escapeHtml !== 'undefined' ? escapeHtml(q) : q.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
                    el.innerHTML = safe.replace(/\n/g, '<br>');
                }
                function applyPlanEvent(d) {
                    if (!thinkingLogs) return;
                    if (d.type === 'plan_created') {
                        if (thinkingBox) { thinkingBox.classList.add('expanded'); thinkingBox.classList.remove('collapsed'); }
                        var goal = (d.args && d.args[0] != null) ? String(d.args[0]) : '';
                        var stepsPayload = Array.isArray(d.args && d.args[1]) ? d.args[1] : [];
                        var planHtml = '<div class="plan-view"><div class="plan-goal"><strong>目标</strong>: ' + (typeof escapeHtml !== 'undefined' ? escapeHtml(goal) : goal) + '</div><ol class="plan-steps-list">';
                        for (var si = 0; si < stepsPayload.length; si++) {
                            var s = stepsPayload[si] || {};
                            var sid = (s.id != null ? String(s.id) : '').replace(/"/g, '&quot;');
                            var sdesc = (typeof escapeHtml !== 'undefined' ? escapeHtml(s.description != null ? String(s.description) : '') : String(s.description || ''));
                            planHtml += '<li class="plan-step-wrap" data-step-index="' + si + '" data-step-id="' + sid + '">' +
                                '<div class="plan-step-row"><span class="plan-step-icon plan-step-status-pending" title="待执行"><i class="fas fa-circle"></i></span>' +
                                '<span class="plan-step-num">' + (si + 1) + '</span><span class="plan-step-desc">' + sdesc + '</span></div>' +
                                '<div class="plan-step-detail"></div></li>';
                        }
                        planHtml += '</ol></div>';
                        thinkingLogs.innerHTML = planHtml;
                        thinkingLogs.scrollTop = 0;
                    } else if (d.type === 'plan_step_start') {
                        var stepIdx = d.args && d.args[1] != null ? Number(d.args[1]) : 0;
                        contPlanStepIndex = stepIdx;
                        contDetailSubIndex = 0;
                        var wrap = thinkingLogs.querySelector('.plan-step-wrap[data-step-index="' + stepIdx + '"]');
                        if (wrap) {
                            var iconEl = wrap.querySelector('.plan-step-icon');
                            if (iconEl) {
                                iconEl.className = 'plan-step-icon plan-step-status-in-progress';
                                iconEl.title = '执行中';
                                iconEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
                            }
                            if (isContNearBottom()) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
                        }
                    } else if (d.type === 'plan_step_done') {
                        var status = d.args && d.args[1] != null ? String(d.args[1]) : 'done';
                        var preview = d.args && d.args[2] != null ? String(d.args[2]) : '';
                        var fullResult = d.args && d.args[3] != null ? String(d.args[3]) : preview;
                        var wrap = thinkingLogs.querySelector('.plan-step-wrap[data-step-index="' + contPlanStepIndex + '"]');
                        if (wrap) {
                            var iconEl = wrap.querySelector('.plan-step-icon');
                            if (iconEl) {
                                iconEl.className = 'plan-step-icon plan-step-status-' + (status === 'failed' ? 'failed' : 'done');
                                iconEl.title = status === 'failed' ? '失败' : '已完成';
                                iconEl.innerHTML = status === 'failed' ? '<i class="fas fa-times"></i>' : '<i class="fas fa-check"></i>';
                            }
                            var detailEl = wrap.querySelector('.plan-step-detail');
                            if (detailEl) {
                                var resultExpandId = 'step-result-' + contPlanStepIndex + '-' + Date.now();
                                var fullEscaped = (typeof escapeHtml !== 'undefined' ? escapeHtml(fullResult) : fullResult);
                                var previewEscaped = (typeof escapeHtml !== 'undefined' ? escapeHtml(preview) : preview);
                                detailEl.insertAdjacentHTML('beforeend', '<div class="plan-step-result-block"><div class="thinking-step-title">步骤结果</div><div class="expandable-content" id="' + resultExpandId + '"><div class="expandable-preview">' + previewEscaped + '</div>' + (fullResult.length > 100 ? ('<button type="button" class="expandable-btn" onclick="toggleExpandable(\'' + resultExpandId + '\')">展开</button><div class="expandable-full" style="display:none;">' + fullEscaped + '</div>') : '') + '</div></div>');
                            }
                            if (isContNearBottom()) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
                        }
                        contPlanStepIndex = -1;
                    } else if (d.type === 'plan_replan') {
                        var failedIdx = d.args && d.args[0] != null ? Number(d.args[0]) : 0;
                        var newSteps = Array.isArray(d.args && d.args[1]) ? d.args[1] : [];
                        var listEl = thinkingLogs.querySelector('.plan-steps-list');
                        if (listEl) {
                            var lastKeptWrap = null;
                            listEl.querySelectorAll('.plan-step-wrap').forEach(function (w) {
                                if (Number(w.getAttribute('data-step-index')) < failedIdx) lastKeptWrap = w;
                            });
                            if (lastKeptWrap) {
                                var li = lastKeptWrap.closest('li');
                                while (li && li.nextElementSibling) li.nextElementSibling.remove();
                            } else listEl.innerHTML = '';
                            listEl.insertAdjacentHTML('beforeend', '<li class="plan-replan-label"><span class="plan-replan-text"><i class="fas fa-redo"></i> 反思并更新计划（从第 ' + (failedIdx + 1) + ' 步重试）</span></li>');
                            for (var k = 0; k < newSteps.length; k++) {
                                var ns = newSteps[k] || {};
                                var nid = (ns.id != null ? String(ns.id) : '').replace(/"/g, '&quot;');
                                var ndesc = (typeof escapeHtml !== 'undefined' ? escapeHtml(ns.description != null ? String(ns.description) : '') : String(ns.description || ''));
                                var stepNum = failedIdx + k + 1;
                                listEl.insertAdjacentHTML('beforeend', '<li class="plan-step-wrap" data-step-index="' + (failedIdx + k) + '" data-step-id="' + nid + '"><div class="plan-step-row"><span class="plan-step-icon plan-step-status-pending" title="待执行"><i class="fas fa-circle"></i></span><span class="plan-step-num">' + stepNum + '</span><span class="plan-step-desc">' + ndesc + '</span></div><div class="plan-step-detail"></div></li>');
                            }
                        }
                    }
                }
                function readMore() {
                    reader.read().then(function (_ref) {
                        var done = _ref.done, value = _ref.value;
                        if (done) {
                            isStreaming = false;
                            if (stopBar) stopBar.style.display = 'none';
                            setInputsDisabled(false);
                            planAskInput.disabled = false;
                            planAskSubmit.disabled = false;
                            planAskSubmit.textContent = '发送';
                            return;
                        }
                        buffer += decoder.decode(value, { stream: true });
                        var lines = buffer.split('\n\n');
                        buffer = lines.pop() || '';
                        for (var i = 0; i < lines.length; i++) {
                            var line = lines[i];
                            if (line.startsWith('data: ')) {
                                try {
                                    var d = JSON.parse(line.slice(6));
                                    if (d.type === 'plan_created' || d.type === 'plan_step_start' || d.type === 'plan_step_done' || d.type === 'plan_replan') {
                                        applyPlanEvent(d);
                                    } else if (d.type === 'final_response') {
                                        if (finalAnswerEl && d.content != null) {
                                            finalAnswerEl.innerHTML = postProcessFileLinks(typeof marked !== 'undefined' ? marked.parse(preprocessFileTagsForMarkdown(d.content)) : preprocessFileTagsForMarkdown(d.content).replace(/\n/g, '<br>'));
                                            enhanceRichFilePreviewsInContainer(finalAnswerEl);
                                            finalAnswerEl.classList.remove('typing-cursor');
                                            currentHistory.push({ role: 'assistant', content: d.content });
                                            updateContextLengthUI();
                                        }
                                        if (thinkingBox) { thinkingBox.classList.remove('expanded'); thinkingBox.classList.add('collapsed'); }
                                        if (thinkingHeader) thinkingHeader.innerHTML = '<span><i class="fas fa-check"></i> 思考完成</span> <i class="fas fa-chevron-right"></i>';
                                        panel.classList.add('panel-hidden');
                                        setTimeout(function () { panel.style.display = 'none'; panel.classList.remove('panel-hidden'); panel.style.opacity = '1'; }, 220);
                                    } else if (d.type === 'plan_ask_user' && d.args && d.args[0]) {
                                        setQuestionFormatted(questionEl, String(d.args[0]));
                                        planAskInput.value = '';
                                        planAskInput.disabled = false;
                                        planAskSubmit.disabled = false;
                                        planAskSubmit.textContent = '发送';
                                        planAskInput.focus();
                                    } else if (d.type === 'skill_tool_result' || d.type === 'tool_result') {
                                        var searchRoot = getContStepDetailEl();
                                        if (searchRoot && typeof renderLog === 'function') {
                                            var resArgs = d.args || [];
                                            var toolNameForMatch = resArgs[0] != null ? String(resArgs[0]) : '';
                                            var resultStr = resArgs[1] != null ? String(resArgs[1]) : '';
                                            var resultEscaped = (typeof escapeHtml !== 'undefined' ? escapeHtml(resultStr) : resultStr);
                                            var steps = searchRoot.querySelectorAll('.thinking-step-tool');
                                            var targetStep = null;
                                            if (d.type === 'skill_tool_result') {
                                                for (var si = steps.length - 1; si >= 0; si--) {
                                                    if (!steps[si].querySelector('.tool-call-result')) { targetStep = steps[si]; break; }
                                                }
                                            } else {
                                                for (var sj = 0; sj < steps.length; sj++) {
                                                    if ((steps[sj].getAttribute('data-tool-name') || '') === toolNameForMatch && !steps[sj].querySelector('.tool-call-result')) {
                                                        targetStep = steps[sj]; break;
                                                    }
                                                }
                                            }
                                            if (targetStep) {
                                                var iconEl = targetStep.querySelector('.thinking-step-icon');
                                                if (iconEl) { iconEl.className = 'thinking-step-icon thinking-step-status-done'; iconEl.innerHTML = '<i class="fas fa-check"></i>'; }
                                                var detailEl = targetStep.querySelector('.tool-call-detail');
                                                if (detailEl) detailEl.insertAdjacentHTML('beforeend', '<div class="tool-call-detail-label" style="margin-top:10px;">调用结果</div><div class="tool-call-result">' + resultEscaped + '</div>');
                                            }
                                        }
                                    } else if (d.type === 'plan_finished') {
                                        if (thinkingLogs) {
                                            var listEl = thinkingLogs.querySelector('.plan-steps-list');
                                            if (listEl) {
                                                var finishPreview = (d.args && d.args[0] != null) ? String(d.args[0]).substring(0, 120) : '';
                                                if (finishPreview.length >= 120) finishPreview += '…';
                                                var finishLi = '<li class="plan-step-wrap plan-step-finish">' +
                                                    '<div class="plan-step-row">' +
                                                    '<span class="plan-step-icon plan-step-status-done" title="已完成"><i class="fas fa-check"></i></span>' +
                                                    '<span class="plan-step-num">→ finish</span>' +
                                                    '<span class="plan-step-desc">计划完成</span></div>' +
                                                    (finishPreview ? ('<div class="plan-step-detail"><div class="plan-step-result-block"><div class="thinking-step-title">摘要</div><div class="expandable-preview">' + (typeof escapeHtml !== 'undefined' ? escapeHtml(finishPreview) : finishPreview) + '</div></div></div>') : '<div class="plan-step-detail"></div>') + '</li>';
                                                listEl.insertAdjacentHTML('beforeend', finishLi);
                                            }
                                        }
                                    } else {
                                        var contStepDetailEl = getContStepDetailEl();
                                        if (contStepDetailEl && typeof renderLog === 'function') {
                                            contDetailSubIndex++;
                                            var logObj = { type: d.type, args: d.args || [] };
                                            if (d.type === 'skill_tool' || d.type === 'tool') logObj.result = null;
                                            var logHtml = renderLog(logObj, contDetailSubIndex);
                                            contStepDetailEl.insertAdjacentHTML('beforeend', logHtml);
                                        }
                                    }
                                } catch (e) { console.error(e); }
                            }
                        }
                        readMore();
                    });
                }
                readMore();
            }).catch(function (e) {
                planAskInput.disabled = false;
                planAskSubmit.disabled = false;
                planAskSubmit.textContent = '发送';
                console.error(e);
            });
        });
        planAskInput.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                planAskSubmit.click();
            }
        });
    }
}

/** 更新设置侧栏滑动指示条位置（与当前选中项一致，丝滑切到对应版块） */
function updateSettingsTabSlider() {
    const sidebar = document.getElementById('settingsSidebar');
    const slider = document.getElementById('settingsTabSlider');
    const activeBtn = sidebar && sidebar.querySelector('.settings-tab-btn.active');
    if (!sidebar || !slider || !activeBtn) return;
    slider.style.top = activeBtn.offsetTop + 'px';
    slider.style.height = activeBtn.offsetHeight + 'px';
}

/** Switch Settings Tab */
function switchSettingsTab(tabId) {
    // 1. Update Sidebar Buttons
    document.querySelectorAll('.settings-tab-btn').forEach(btn => {
        if (btn.dataset.tab === tabId) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    // 2. 丝滑移动滑动阴影到当前选中项
    updateSettingsTabSlider();

    // 3. Update Content Panes
    document.querySelectorAll('.settings-tab-pane').forEach(pane => {
        pane.classList.remove('active');
        // Hide by removing active class, display handled by CSS
    });
    const targetPane = document.getElementById(`tab-${tabId}`);
    if (targetPane) {
        targetPane.classList.add('active');
    }

    // 4. Toggle Business Save Bar (Show only for rag/tools; api / skills / feishu have own save buttons)
    const saveBar = document.getElementById('businessSaveBar');
    if (saveBar) {
        saveBar.style.display = (tabId === 'rag' || tabId === 'tools') ? 'block' : 'none';
    }

    if (tabId === 'skills') {
        loadSkillsPanel();
    }
}

/** 初始化模式切换：点击哪个标签，滑块就滑向哪个 */
function initModeSwitch() {
    const container = document.getElementById('modeSwitchBtn');
    const select = document.getElementById('planModeSelect');
    if (!container || !select) return;

    const modes = ['fast', 'pro', 'plan'];

    function updateState(mode) {
        select.value = mode;
        document.body.classList.remove('mode-fast', 'mode-pro', 'mode-plan');
        document.body.classList.add('mode-' + mode);
        select.dispatchEvent(new Event('change'));
    }

    // 初始化同步
    let currentMode = select.value || 'pro';
    if (modes.indexOf(currentMode) === -1) currentMode = 'pro';
    updateState(currentMode);

    // 点击某个标签时，滑块滑向该位置（点哪滑哪）
    container.addEventListener('click', function (e) {
        const label = e.target.closest('.mode-label-text');
        if (label && label.dataset.for && modes.indexOf(label.dataset.for) !== -1) {
            updateState(label.dataset.for);
        }
    });
}


/** 更新侧栏与弹窗内的头像预览 */
function updateAvatarDisplays() {
    const data = profileData;
    const userAvatarEl = document.getElementById('userAvatar');
    if (userAvatarEl) {
        if (data.user_avatar) {
            userAvatarEl.innerHTML = `<img src="${data.user_avatar}" alt="用户头像" class="avatar-img">`;
        } else {
            const initial = data.name ? data.name[0].toUpperCase() : '👤';
            userAvatarEl.textContent = initial;
        }
    }
    const userPreview = document.getElementById('userAvatarPreview');
    const assistantPreview = document.getElementById('assistantAvatarPreview');
    if (userPreview) {
        userPreview.innerHTML = data.user_avatar
            ? `<img src="${data.user_avatar}" alt="用户头像">`
            : '<span class="avatar-placeholder">👤</span>';
    }
    if (assistantPreview) {
        assistantPreview.innerHTML = data.assistant_avatar
            ? `<img src="${data.assistant_avatar}" alt="助手头像">`
            : '<span class="avatar-placeholder">🤖</span>';
    }
    const brandLogo = document.getElementById('brandLogo');
    if (brandLogo) {
        if (data.assistant_avatar) {
            brandLogo.innerHTML = `<img src="${data.assistant_avatar}" alt="助手" class="brand-logo-img">`;
        } else {
            brandLogo.textContent = '🤖';
        }
    }
}

/** 拉取个人信息并填充侧栏与表单 */
async function loadProfile() {
    try {
        const res = await fetch('/api/profile');
        const data = await res.json();
        profileData = data;

        // Update Sidebar
        document.getElementById('userName').textContent = data.name || '未设置';
        updateAvatarDisplays();

        // Fill Form
        const form = document.getElementById('profileForm');
        form.name.value = data.name || '';
        form.grade.value = data.grade || '';
        form.major.value = data.major || '';
        form.student_id.value = data.student_id || '';
        form.password.value = data.password || '';
    } catch(e) {
        console.error("Load profile failed", e);
    }
}

/** 检查 API 配置，未配置时显示全屏提示并禁用发送 */
async function checkApiKeyConfig() {
    try {
        const res = await fetch('/api/api_key_config');
        const data = await res.json();
        apiConfigOk = !data.needs_config;
        const overlay = document.getElementById('apiConfigRequiredOverlay');
        if (data.needs_config && overlay) {
            overlay.style.display = 'flex';
            setInputsDisabled(true);
        } else if (overlay) {
            overlay.style.display = 'none';
            if (!isStreaming) setInputsDisabled(false);
        }
    } catch (e) {
        console.error('Check API config failed', e);
        apiConfigOk = false;
        const overlay = document.getElementById('apiConfigRequiredOverlay');
        if (overlay) overlay.style.display = 'flex';
        setInputsDisabled(true);
    }
}

/** 当前 API 配置（含 presets），供预设下拉与 applyPresetToBlock 使用 */
let currentApiKeyConfig = null;

/** 显示/隐藏设置弹窗内的加载状态，打开设置时并行拉取配置，减少空白等待感 */
function showSettingsLoading(show) {
    const el = document.getElementById('settingsLoadingOverlay');
    if (el) el.style.display = show ? 'flex' : 'none';
}

/** 将 API 配置数据应用到设置表单（main/fast/simple、飞书、预设下拉、预设列表），避免重复请求后延迟 */
function applyApiKeyConfigToForm(d) {
    if (!d) return;
    ['main', 'fast', 'simple'].forEach(block => {
        const b = d[block] || {};
        if (document.getElementById(block + 'Model')) document.getElementById(block + 'Model').value = b.model || '';
        if (document.getElementById(block + 'ApiKey')) {
            const el = document.getElementById(block + 'ApiKey');
            el.value = '';
            el.placeholder = b.api_key ? (b.api_key + ' (已配置，留空不修改)') : '必填';
        }
        if (document.getElementById(block + 'BaseUrl')) document.getElementById(block + 'BaseUrl').value = b.base_url || '';
    });
    const feishu = d.feishu || {};
    const feishuEnabledEl = document.getElementById('feishuEnabled');
    if (feishuEnabledEl) feishuEnabledEl.checked = !!feishu.enabled;
    syncFeishuToggleDisplay();
    if (document.getElementById('feishuAppId')) document.getElementById('feishuAppId').value = feishu.app_id || '';
    if (document.getElementById('feishuAppSecret')) {
        const el = document.getElementById('feishuAppSecret');
        el.value = '';
        el.placeholder = feishu.app_secret ? (feishu.app_secret + ' (已配置，留空不修改)') : '选填';
    }
    if (document.getElementById('feishuAgentChatUrl')) document.getElementById('feishuAgentChatUrl').value = feishu.agent_chat_url || '';
    const currentId = (d.current_preset_id || '').trim();
    const sel = document.getElementById('globalPresetSelect');
    const labelEl = document.getElementById('currentPresetLabel');
    if (sel) {
        sel.innerHTML = '<option value="">未选预设</option>' + (d.presets || []).map(p => `<option value="${p.id}">${p.name || p.id}</option>`).join('');
        sel.value = currentId;
    }
    if (labelEl) labelEl.textContent = currentId ? ((d.presets || []).find(p => String(p.id) === String(currentId)) || {}).name || currentId : '无';
    renderGlobalPresetOptions(d.presets || [], currentId);
    const listEl = document.getElementById('presetsList');
    if (listEl) {
        listEl.innerHTML = '';
        (d.presets || []).forEach(p => {
            const li = document.createElement('li');
            li.innerHTML = `<span>${p.name || p.id}</span> <button type="button" class="delete-preset-btn" data-id="${p.id}">删除</button>`;
            li.querySelector('.delete-preset-btn').addEventListener('click', () => deletePreset(p.id));
            listEl.appendChild(li);
        });
    }
}

/** 加载 API 配置到设置表单（main/fast/simple、单一预设下拉、当前预设显示） */
async function loadApiKeyConfig() {
    try {
        const res = await fetch('/api/api_key_config');
        currentApiKeyConfig = await res.json();
        applyApiKeyConfigToForm(currentApiKeyConfig);
    } catch (e) {
        console.error('Load API config failed', e);
    }
}

function renderGlobalPresetOptions(presets, selectedId) {
    const container = document.getElementById('globalPresetCustom');
    if (!container) return;
    const triggerText = container.querySelector('.selected-text');
    const optionsContainer = container.querySelector('.custom-options');
    optionsContainer.innerHTML = '';

    const noOpt = document.createElement('div');
    noOpt.className = 'custom-option' + (!selectedId ? ' selected' : '');
    noOpt.innerHTML = '<div class="option-main-text" style="margin:0">未选预设</div>';
    noOpt.addEventListener('click', (e) => {
        e.stopPropagation();
        selectGlobalPreset('', '未选预设');
        toggleGlobalPresetSelect(false);
    });
    optionsContainer.appendChild(noOpt);
    if (!selectedId) triggerText.textContent = '未选预设';

    presets.forEach(p => {
        const isSelected = String(p.id) === String(selectedId);
        if (isSelected) triggerText.textContent = p.name || p.id;
        const main = p.main || {};
        let baseUrlDisplay = (main.base_url && main.base_url.trim()) ? (() => { try { return new URL(main.base_url).hostname; } catch (e) { return 'Custom URL'; } })() : 'Default URL';
        const div = document.createElement('div');
        div.className = 'custom-option' + (isSelected ? ' selected' : '');
        div.innerHTML = `
            <div class="option-main-text">${p.name || p.id}</div>
            <div class="option-sub-text">
                <span title="${main.model || ''}"><i class="fas fa-microchip"></i> ${main.model || '—'}</span>
                <span style="margin-left:8px" title="${main.base_url || ''}"><i class="fas fa-link"></i> ${baseUrlDisplay}</span>
            </div>
        `;
        div.addEventListener('click', (e) => {
            e.stopPropagation();
            selectGlobalPreset(p.id, p.name || p.id);
            toggleGlobalPresetSelect(false);
        });
        optionsContainer.appendChild(div);
    });

    const trigger = container.querySelector('.custom-select-trigger');
    if (trigger && !trigger.dataset.bound) {
        trigger.addEventListener('click', (e) => { e.stopPropagation(); toggleGlobalPresetSelect(); });
        trigger.dataset.bound = 'true';
    }
}

function toggleGlobalPresetSelect(forceState) {
    const container = document.getElementById('globalPresetCustom');
    if (!container) return;
    if (forceState !== undefined) {
        if (forceState) container.classList.add('open'); else container.classList.remove('open');
    } else container.classList.toggle('open');
}

function selectGlobalPreset(value, text) {
    const select = document.getElementById('globalPresetSelect');
    if (select) select.value = value;
    const container = document.getElementById('globalPresetCustom');
    if (container) container.querySelector('.selected-text').textContent = text;
    const labelEl = document.getElementById('currentPresetLabel');
    if (labelEl) labelEl.textContent = value ? text : '无';
    document.querySelectorAll('#globalPresetCustom .custom-option').forEach(opt => opt.classList.remove('selected'));
    applyGlobalPreset(value);
}

/** 应用预设：用该预设的 main/fast/simple 填充三个区块 */
function applyGlobalPreset(presetId) {
    const id = (presetId || '').trim();
    if (!id || !currentApiKeyConfig || !Array.isArray(currentApiKeyConfig.presets)) return;
    const p = currentApiKeyConfig.presets.find(x => String(x.id) === String(id));
    if (!p) return;
    ['main', 'fast', 'simple'].forEach(block => {
        const b = (p[block] || {});
        const modelEl = document.getElementById(block + 'Model');
        const baseUrlEl = document.getElementById(block + 'BaseUrl');
        const apiKeyEl = document.getElementById(block + 'ApiKey');
        if (modelEl) modelEl.value = b.model || '';
        if (baseUrlEl) baseUrlEl.value = b.base_url || '';
        if (apiKeyEl) {
            apiKeyEl.value = '';
            apiKeyEl.placeholder = b.api_key ? (b.api_key + ' (已选预设，留空不修改)') : '已选预设（留空不修改）';
        }
    });
}

document.addEventListener('click', (e) => {
    if (!e.target.closest('.custom-select-container')) document.querySelectorAll('.custom-select-container').forEach(el => el.classList.remove('open'));
});

async function deletePreset(presetId) {
    if (!currentApiKeyConfig || !currentApiKeyConfig.presets) return;
    const presets = currentApiKeyConfig.presets.filter(p => p.id !== presetId).map(p => ({
        id: p.id, name: p.name, main: p.main || {}, fast: p.fast || {}, simple: p.simple || {}
    }));
    const payload = {
        main: currentApiKeyConfig.main,
        fast: currentApiKeyConfig.fast,
        simple: currentApiKeyConfig.simple,
        current_preset_id: (document.getElementById('globalPresetSelect') && document.getElementById('globalPresetSelect').value === String(presetId)) ? '' : (currentApiKeyConfig.current_preset_id || ''),
        presets
    };
    try {
        const res = await fetch('/api/api_key_config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        if (res.ok) await loadApiKeyConfig();
        else alert('删除预设失败');
    } catch (e) {
        alert('错误: ' + e.message);
    }
}

/** 从表单读取当前主模式配置（用于与预设对比，仅比较 model、base_url） */
function getCurrentMainFromForm() {
    return {
        model: (document.getElementById('mainModel') && document.getElementById('mainModel').value) ? document.getElementById('mainModel').value.trim() : '',
        base_url: (document.getElementById('mainBaseUrl') && document.getElementById('mainBaseUrl').value) ? document.getElementById('mainBaseUrl').value.trim() : ''
    };
}

/** 与已有预设对比：若当前主模式与某预设的 main 完全一致则返回该预设列表 */
function findPresetsWithSameContent(currentMain, presets) {
    if (!Array.isArray(presets) || !currentMain) return [];
    const m = (currentMain.model || '').trim();
    const b = (currentMain.base_url || '').trim();
    return presets.filter(p => {
        const main = p.main || {};
        return (main.model || '').trim() === m && (main.base_url || '').trim() === b;
    });
}

async function saveApiConfig() {
    const main = {
        model: document.getElementById('mainModel').value.trim(),
        api_key: document.getElementById('mainApiKey').value.trim(),
        base_url: document.getElementById('mainBaseUrl').value.trim()
    };
    const fast = {
        model: document.getElementById('fastModel').value.trim(),
        api_key: document.getElementById('fastApiKey').value.trim(),
        base_url: document.getElementById('fastBaseUrl').value.trim()
    };
    const simple = {
        model: document.getElementById('simpleModel').value.trim(),
        api_key: document.getElementById('simpleApiKey').value.trim(),
        base_url: document.getElementById('simpleBaseUrl').value.trim()
    };
    // 飞书已移至独立 tab，API 保存时沿用当前配置避免覆盖
    const feishu = (currentApiKeyConfig && currentApiKeyConfig.feishu) ? { ...currentApiKeyConfig.feishu } : { enabled: false, app_id: '', app_secret: '', agent_chat_url: '' };
    const currentPresetId = document.getElementById('globalPresetSelect') ? document.getElementById('globalPresetSelect').value.trim() : '';
    const presets = (currentApiKeyConfig && currentApiKeyConfig.presets) ? currentApiKeyConfig.presets.map(p => ({
        id: p.id, name: p.name, main: p.main || {}, fast: p.fast || {}, simple: p.simple || {}
    })) : [];
    const payload = { main, fast, simple, feishu, presets, current_preset_id: currentPresetId || null };

    const nameInput = document.getElementById('newPresetName');
    const presetName = (nameInput && nameInput.value) ? nameInput.value.trim() : '';
    let addPreset = false;
    if (presetName) {
        const currentMain = getCurrentMainFromForm();
        const sameContentPresets = findPresetsWithSameContent(currentMain, currentApiKeyConfig && currentApiKeyConfig.presets ? currentApiKeyConfig.presets : []);
        if (sameContentPresets.length > 0) {
            const names = sameContentPresets.map(p => p.name || p.id).join('、');
            alert('当前配置与已存在预设（' + names + '）完全一致，无需重复保存。已保存 API 配置，未新增预设。');
        } else {
            const nameExists = (currentApiKeyConfig && currentApiKeyConfig.presets || []).some(p => (p.name || '').trim() === presetName);
            if (nameExists) {
                alert('预设名称与已存在预设重复，请填写新的预设名称。');
            } else {
                addPreset = true;
                payload.add_preset_from_main = { name: presetName };
            }
        }
    }

    try {
        const res = await fetch('/api/api_key_config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (addPreset && nameInput) nameInput.value = '';
            apiConfigOk = true;
            const overlay = document.getElementById('apiConfigRequiredOverlay');
            if (overlay) overlay.style.display = 'none';
            if (!isStreaming) setInputsDisabled(false);
            if (data.main || data.fast || data.simple) {
                currentApiKeyConfig = data;
                applyApiKeyConfigToForm(data);
            } else {
                await loadApiKeyConfig();
            }
            alert(addPreset ? 'API 配置已保存，并已存为预设。' : 'API 配置已保存');
        } else {
            alert(data.error || '保存失败');
        }
    } catch (e) {
        alert('错误: ' + e.message);
    }
}

/** 同步飞书开关显示状态（根据 checkbox 更新滑动条 aria-checked 与样式） */
function syncFeishuToggleDisplay() {
    const wrap = document.getElementById('feishuToggleWrap');
    const cb = document.getElementById('feishuEnabled');
    if (wrap && cb) {
        wrap.setAttribute('aria-checked', cb.checked ? 'true' : 'false');
    }
}

function syncSkillCardToggle(card) {
    const wrap = card && card.querySelector('.skill-toggle-wrap');
    const cb = card && card.querySelector('.skill-toggle-input');
    if (wrap && cb) {
        wrap.setAttribute('aria-checked', cb.checked ? 'true' : 'false');
    }
}

function collectSkillUserConfigFromCard(card) {
    const out = {};
    if (!card) return out;
    card.querySelectorAll('.skill-config-field').forEach(function (inp) {
        const k = inp.getAttribute('data-config-key');
        if (k) {
            out[k] = inp.value;
        }
    });
    return out;
}

/** 保存单个 Skill：开关 + 参数（立即影响 Master 是否注册该入口） */
async function saveSkillFromCard(card, opts) {
    opts = opts || {};
    const id = card.getAttribute('data-skill-id');
    const cb = card.querySelector('.skill-toggle-input');
    const enabled = cb ? !!cb.checked : true;
    const user_config = collectSkillUserConfigFromCard(card);
    try {
        const res = await fetch('/api/skills', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ skill_id: id, enabled: enabled, user_config: user_config }),
        });
        const data = await res.json().catch(function () { return {}; });
        if (!res.ok) {
            alert(data.error || '保存失败');
            return false;
        }
        if (!opts.silent) {
            alert('已保存');
        }
        return true;
    } catch (e) {
        alert('错误: ' + e.message);
        return false;
    }
}

function renderSkillSettingsList(skills) {
    const root = document.getElementById('skillSettingsList');
    if (!root) return;
    root.innerHTML = '';
    if (!Array.isArray(skills) || skills.length === 0) {
        root.innerHTML = '<p class="form-hint">未发现 Skill（请在项目 <code>skill/</code> 下为每个插件提供 <code>use_manual.py</code> 与 <code>tool.py</code>）。</p>';
        return;
    }
    skills.forEach(function (s) {
        const tmpl = (s.config_template && typeof s.config_template === 'object') ? s.config_template : {};
        const user = (s.user_config && typeof s.user_config === 'object') ? s.user_config : {};
        const keySet = {};
        Object.keys(tmpl).forEach(function (k) { keySet[k] = true; });
        Object.keys(user).forEach(function (k) { keySet[k] = true; });
        const keys = Object.keys(keySet).sort();

        const card = document.createElement('div');
        card.className = 'skill-settings-card';
        card.setAttribute('data-skill-id', s.id);

        const head = document.createElement('div');
        head.className = 'skill-settings-card-head';

        const info = document.createElement('div');
        info.className = 'skill-settings-card-info';
        const h4 = document.createElement('h4');
        h4.className = 'skill-settings-title';
        h4.textContent = s.folder || s.id;
        const fnHint = document.createElement('p');
        fnHint.className = 'skill-settings-fn form-hint';
        fnHint.innerHTML = '函数名：<code>' + escapeHtml(s.id) + '</code>';
        const descEl = document.createElement('p');
        descEl.className = 'skill-settings-desc';
        descEl.textContent = s.description || '';
        info.appendChild(h4);
        info.appendChild(fnHint);
        info.appendChild(descEl);

        const toggleWrap = document.createElement('div');
        toggleWrap.className = 'skill-toggle-wrap feishu-toggle-wrap';
        toggleWrap.setAttribute('role', 'switch');
        toggleWrap.setAttribute('tabindex', '0');
        toggleWrap.setAttribute('aria-checked', s.enabled ? 'true' : 'false');
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.className = 'skill-toggle-input feishu-toggle-input';
        checkbox.setAttribute('aria-hidden', 'true');
        checkbox.checked = !!s.enabled;
        const track = document.createElement('span');
        track.className = 'feishu-toggle-track';
        const knob = document.createElement('span');
        knob.className = 'feishu-toggle-knob';
        track.appendChild(knob);
        toggleWrap.appendChild(checkbox);
        toggleWrap.appendChild(track);

        head.appendChild(info);
        head.appendChild(toggleWrap);
        card.appendChild(head);

        const expandBtn = document.createElement('button');
        expandBtn.type = 'button';
        expandBtn.className = 'skill-expand-btn';
        expandBtn.innerHTML = '<i class="fas fa-sliders-h"></i> 参数配置 <i class="fas fa-chevron-down skill-chevron"></i>';
        card.appendChild(expandBtn);

        const drawer = document.createElement('div');
        drawer.className = 'skill-config-drawer';

        if (keys.length === 0) {
            const hint = document.createElement('p');
            hint.className = 'form-hint';
            hint.textContent = '该 Skill 目录下无 config.jsonl 或为空；仍可只保存开关。';
            drawer.appendChild(hint);
        } else {
            keys.forEach(function (k) {
                const row = document.createElement('div');
                row.className = 'form-group skill-config-row';
                const label = document.createElement('label');
                label.textContent = k;
                const inp = document.createElement('input');
                inp.type = 'text';
                inp.className = 'skill-config-field';
                inp.setAttribute('data-config-key', k);
                const u = user[k];
                const t = tmpl[k];
                const defVal = (u != null && String(u) !== '') ? u : t;
                inp.value = defVal != null ? String(defVal) : '';
                if (t != null) {
                    inp.placeholder = String(t);
                }
                row.appendChild(label);
                row.appendChild(inp);
                drawer.appendChild(row);
            });
        }

        const saveBtn = document.createElement('button');
        saveBtn.type = 'button';
        saveBtn.className = 'save-btn skill-save-btn';
        saveBtn.innerHTML = '<i class="fas fa-save"></i> 保存本 Skill';
        drawer.appendChild(saveBtn);

        card.appendChild(drawer);

        toggleWrap.addEventListener('click', function (e) {
            e.stopPropagation();
            checkbox.checked = !checkbox.checked;
            syncSkillCardToggle(card);
            saveSkillFromCard(card, { silent: true });
        });
        toggleWrap.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                toggleWrap.click();
            }
        });

        expandBtn.addEventListener('click', function () {
            const open = drawer.classList.toggle('open');
            expandBtn.classList.toggle('open', open);
        });

        saveBtn.addEventListener('click', function () {
            saveSkillFromCard(card, { silent: false });
        });

        root.appendChild(card);
        syncSkillCardToggle(card);
    });
}

async function loadSkillsPanel() {
    const root = document.getElementById('skillSettingsList');
    if (!root) return;
    root.innerHTML = '<p class="form-hint skill-loading-hint"><i class="fas fa-spinner fa-spin"></i> 加载中…</p>';
    try {
        const res = await fetch('/api/skills');
        const data = await res.json();
        renderSkillSettingsList(data.skills || []);
    } catch (e) {
        console.error('Load skills failed', e);
        root.innerHTML = '<p class="form-hint">加载 Skill 列表失败。</p>';
    }
}

/** 保存飞书配置（独立版块）：启用时服务端自动运行 bot */
async function saveFeishuConfig() {
    const enabled = !!(document.getElementById('feishuEnabled') && document.getElementById('feishuEnabled').checked);
    const app_id = (document.getElementById('feishuAppId') && document.getElementById('feishuAppId').value) ? document.getElementById('feishuAppId').value.trim() : '';
    const app_secret = (document.getElementById('feishuAppSecret') && document.getElementById('feishuAppSecret').value) ? document.getElementById('feishuAppSecret').value.trim() : '';
    const agent_chat_url = (document.getElementById('feishuAgentChatUrl') && document.getElementById('feishuAgentChatUrl').value) ? document.getElementById('feishuAgentChatUrl').value.trim() : '';
    if (enabled && (!app_id || !app_secret)) {
        alert('启用飞书机器人需填写 App ID 与 App Secret');
        return;
    }
    const payload = { enabled, app_id, app_secret, agent_chat_url };
    try {
        const res = await fetch('/api/feishu_config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (currentApiKeyConfig) currentApiKeyConfig.feishu = data.feishu || { enabled, app_id, app_secret, agent_chat_url };
            applyApiKeyConfigToForm(currentApiKeyConfig || { feishu: payload });
            const msg = data.bot_started ? '飞书配置已保存，机器人已启动。' : data.bot_stopped ? '飞书配置已保存，机器人已停止。' : '飞书配置已保存。';
            alert(msg);
        } else {
            alert(data.error || '保存失败');
        }
    } catch (e) {
        alert('错误: ' + e.message);
    }
}

/** 加载系统配置到设置表单 */
async function loadConfig() {
    try {
        const res = await fetch('/api/config');
        const data = await res.json();
        const form = document.getElementById('settingsForm');
        if (!form) return;
        const keys = ['MAX_WORKERS', 'JIAODIAN_START_PAGE', 'CHROMA_PERSIST_DIR', 'RECALL_TOP_K', 'KNOWLEDGE_TOP_K', 'ALLOWED_CMD_DIRS'];
        keys.forEach(function (k) {
            const el = form.elements[k];
            if (el && el.type !== 'checkbox') {
                el.value = data[k] != null ? String(data[k]) : '';
            }
        });
    } catch (e) {
        console.error('Load config failed', e);
    }
}

/** 保存系统设置 */
async function saveConfig(e) {
    e.preventDefault();
    const form = document.getElementById('settingsForm');
    if (!form) return;
    const payload = {};
    const keys = ['MAX_WORKERS', 'JIAODIAN_START_PAGE', 'CHROMA_PERSIST_DIR', 'RECALL_TOP_K', 'KNOWLEDGE_TOP_K', 'ALLOWED_CMD_DIRS'];
    const intKeys = ['MAX_WORKERS', 'JIAODIAN_START_PAGE', 'RECALL_TOP_K', 'KNOWLEDGE_TOP_K'];
    keys.forEach(function (k) {
        const el = form.elements[k];
        if (el && el.type !== 'checkbox') {
            const v = el.value.trim();
            if (v !== '') {
                payload[k] = intKeys.indexOf(k) >= 0 ? parseInt(v, 10) : v;
            }
        }
    });
    try {
        const res = await fetch('/api/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        if (res.ok) {
            alert('设置已保存');
            settingsModal.style.display = 'none';
        } else {
            alert('保存失败');
        }
    } catch (err) {
        alert('错误: ' + err.message);
    }
}

/** 上传用户或助手头像并更新预览 */
async function handleAvatarUpload(e, avatarType) {
    const file = e.target.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append('file', file);
    formData.append('avatar_type', avatarType);
    const btn = document.getElementById(avatarType === 'user' ? 'userAvatarUploadBtn' : 'assistantAvatarUploadBtn');
    const origText = btn.textContent;
    btn.textContent = '上传中...';
    btn.disabled = true;
    try {
        const res = await fetch('/api/avatar/upload', { method: 'POST', body: formData });
        const data = await res.json();
        if (data.url) {
            profileData[avatarType === 'user' ? 'user_avatar' : 'assistant_avatar'] = data.url;
            updateAvatarDisplays();
        } else {
            alert(data.error || '上传失败');
        }
    } catch (err) {
        alert('上传失败: ' + err.message);
    } finally {
        btn.textContent = origText;
        btn.disabled = false;
        e.target.value = '';
    }
}

/** 提交个人资料表单并保存到服务端 */
async function saveProfile(e) {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());
    
    try {
        const res = await fetch('/api/profile', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(data)
        });
        if(res.ok) {
            alert('保存成功');
            profileModal.style.display = 'none';
            loadProfile();
        } else {
            alert('保存失败');
        }
    } catch(e) {
        alert('错误: ' + e.message);
    }
}

/** 只保留最新一轮的思考与猜你想问：去掉上一轮助手消息的思考框和推荐问题区域，仅保留回复正文 */
function stripPreviousLatestAssistantMessage() {
    const assistantMessages = chatContainer.querySelectorAll('.message.assistant');
    assistantMessages.forEach(msgEl => {
        const thinkingBox = msgEl.querySelector('.thinking-box');
        const recWrap = msgEl.querySelector('.recommended-questions');
        if (thinkingBox) thinkingBox.remove();
        if (recWrap) recWrap.remove();
    });
}

/** 流式响应期间禁用/恢复输入区：输入框、发送、上传/拍照/录音按钮 */
function setInputsDisabled(disabled) {
    const el = (id) => document.getElementById(id);
    [chatInput, sendBtn, el('uploadImageBtn'), el('uploadDocBtn'), el('cameraBtn'), el('voiceBtn')].forEach(node => {
        if (node) {
            node.disabled = !!disabled;
            if (node === chatInput) node.placeholder = disabled ? '正在回复中…' : '输入你的问题...';
        }
    });
}

async function sendMessage() {
    const text = chatInput.value.trim();
    if (!text && !uploadedFilePath) return;
    if (isStreaming) return;
    if (!apiConfigOk) {
        alert('请先完成 API 配置后再发送消息。');
        return;
    }

    // 仅最新一轮展示思考与猜你想问：先去掉上一轮助手消息的思考框和推荐问题
    stripPreviousLatestAssistantMessage();

    // Clear input
    chatInput.value = '';
    chatInput.style.height = 'auto';
    welcomeScreen.style.display = 'none';
    let displayMsg = text;
    let apiMsg = text;
    const currentUploadPath = uploadedFilePath;
    const currentUploadUrl = uploadedFileUrl;
    const currentUploadType = uploadedFileType;
    const currentUploadName = uploadedFileName;

    // Clear preview immediately
    clearPreview();

    if (currentUploadPath) {
        if (currentUploadType === 'document') {
            displayMsg += `<br><span class="doc-preview-item" style="display:inline-flex;margin-top:5px;"><i class="fas fa-file-alt"></i> ${currentUploadName || 'document'}</span>`;
        } else {
            displayMsg += `<br><img src="${currentUploadUrl}" style="max-width:200px;border-radius:8px;margin-top:5px;">`;
        }
        apiMsg += `\n[附件文件路径: ${currentUploadPath}]`;
    }
    addMessage('user', displayMsg);
    currentHistory.push({ role: 'user', content: apiMsg });
    updateContextLengthUI();
    const assistantMsgId = 'msg-' + Date.now();
    const assistantAvatarHtml = profileData.assistant_avatar
        ? `<div class="msg-avatar"><img src="${profileData.assistant_avatar}" alt="" class="msg-avatar-img"></div>`
        : '<div class="msg-avatar">🤖</div>';
    const msgDiv = document.createElement('div');
    msgDiv.className = 'message assistant';
    msgDiv.id = assistantMsgId;
    msgDiv.innerHTML = `
        ${assistantAvatarHtml}
        <div class="msg-content">
            <div class="thinking-box expanded">
                <div class="thinking-header" onclick="toggleThinking(this)">
                    <span><i class="fas fa-cog fa-spin"></i> 思考中...</span>
                    <i class="fas fa-chevron-down"></i>
                </div>
                <div class="thinking-logs"></div>
            </div>
            <div class="final-answer typing-cursor"></div>
        </div>
    `;
    chatContainer.appendChild(msgDiv);
    chatContainer.scrollTop = chatContainer.scrollHeight;

    const thinkingLogs = msgDiv.querySelector('.thinking-logs');
    const finalAnswer = msgDiv.querySelector('.final-answer');
    const thinkingHeader = msgDiv.querySelector('.thinking-header');
    const thinkingBox = msgDiv.querySelector('.thinking-box');

    isStreaming = true;
    if (stopBar) stopBar.style.display = 'flex';
    setInputsDisabled(true);
    streamAbortController = new AbortController();

    try {
        const planModeSelect = document.getElementById('planModeSelect');
        const mode = (planModeSelect && planModeSelect.value) ? planModeSelect.value : 'pro';
        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                message: apiMsg,
                history: currentHistory.slice(0, -1),
                session_id: sessionId,
                use_plan_mode: mode === 'plan',
                mode: mode
            }),
            signal: streamAbortController.signal
        });

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let fullResponseText = '';
        let pendingRecommendedQuestions = [];
        /** 本轮思考过程日志，用于持久化；刷新/切换对话后仅最新一轮展示 */
        let thinkingLogsArray = [];
        /** Plan 模式：是否处于计划视图，当前步骤详情容器、步骤索引、子步骤序号 */
        let planModeActive = false;
        let currentStepDetailEl = null;
        let currentPlanStepIndex = -1;
        let planStepDetailSubIndex = 0;
        /** 仅当用户接近思考链路底部时才自动滚动，避免用户往上查看时被强制拉到底部 */
        function isThinkingLogsNearBottom() {
            var el = msgDiv.querySelector('.thinking-logs');
            if (!el || el.scrollHeight <= el.clientHeight) return true;
            return el.scrollTop + el.clientHeight >= el.scrollHeight - 80;
        }

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n\n');
            buffer = lines.pop(); // Keep incomplete chunk

            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    try {
                        const data = JSON.parse(line.slice(6));
                        
                        if (data.type === 'recommended_questions') {
                            pendingRecommendedQuestions = Array.isArray(data.args && data.args[0]) ? data.args[0] : [];
                        } else if (data.type === 'plan_created') {
                            planModeActive = true;
                            planStepDetailSubIndex = 0;
                            var goal = (data.args && data.args[0] != null) ? String(data.args[0]) : '';
                            var stepsPayload = Array.isArray(data.args && data.args[1]) ? data.args[1] : [];
                            var planHtml = '<div class="plan-view"><div class="plan-goal"><strong>目标</strong>: ' + escapeHtml(goal) + '</div><ol class="plan-steps-list">';
                            for (var i = 0; i < stepsPayload.length; i++) {
                                var s = stepsPayload[i] || {};
                                var sid = (s.id != null ? String(s.id) : '').replace(/"/g, '&quot;');
                                var sdesc = escapeHtml(s.description != null ? String(s.description) : '');
                                planHtml += '<li class="plan-step-wrap" data-step-index="' + i + '" data-step-id="' + sid + '">' +
                                    '<div class="plan-step-row">' +
                                    '<span class="plan-step-icon plan-step-status-pending" title="待执行"><i class="fas fa-circle"></i></span>' +
                                    '<span class="plan-step-num">' + (i + 1) + '</span>' +
                                    '<span class="plan-step-desc">' + sdesc + '</span>' +
                                    '</div>' +
                                    '<div class="plan-step-detail"></div>' +
                                    '</li>';
                            }
                            planHtml += '</ol></div>';
                            thinkingLogs.innerHTML = planHtml;
                            thinkingLogs.scrollTop = 0;
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                        } else if (data.type === 'plan_step_start') {
                            var stepId = data.args && data.args[0] != null ? String(data.args[0]) : '';
                            var stepIdx = data.args && data.args[1] != null ? Number(data.args[1]) : 0;
                            currentPlanStepIndex = stepIdx;
                            planStepDetailSubIndex = 0;
                            var wrap = thinkingLogs.querySelector('.plan-step-wrap[data-step-index="' + stepIdx + '"]');
                            if (wrap) {
                                var iconEl = wrap.querySelector('.plan-step-icon');
                                if (iconEl) {
                                    iconEl.className = 'plan-step-icon plan-step-status-in-progress';
                                    iconEl.title = '执行中';
                                    iconEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
                                }
                                currentStepDetailEl = wrap.querySelector('.plan-step-detail');
                            } else {
                                currentStepDetailEl = null;
                            }
                            if (wrap && isThinkingLogsNearBottom()) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                        } else if (data.type === 'plan_step_done') {
                            var doneStepId = data.args && data.args[0] != null ? String(data.args[0]) : '';
                            var status = data.args && data.args[1] != null ? String(data.args[1]) : 'done';
                            var preview = data.args && data.args[2] != null ? String(data.args[2]) : '';
                            var fullResult = data.args && data.args[3] != null ? String(data.args[3]) : preview;
                            var wrap = thinkingLogs.querySelector('.plan-step-wrap[data-step-index="' + currentPlanStepIndex + '"]');
                            if (wrap) {
                                var iconEl = wrap.querySelector('.plan-step-icon');
                                if (iconEl) {
                                    iconEl.className = 'plan-step-icon plan-step-status-' + (status === 'failed' ? 'failed' : 'done');
                                    iconEl.title = status === 'failed' ? '失败' : '已完成';
                                    iconEl.innerHTML = status === 'failed' ? '<i class="fas fa-times"></i>' : '<i class="fas fa-check"></i>';
                                }
                                var detailEl = wrap.querySelector('.plan-step-detail');
                                if (detailEl) {
                                    var resultExpandId = 'step-result-' + currentPlanStepIndex + '-' + Date.now();
                                    var fullEscaped = escapeHtml(fullResult);
                                    var previewEscaped = escapeHtml(preview);
                                    var resultBlock = '<div class="plan-step-result-block"><div class="thinking-step-title">步骤结果</div>' +
                                        '<div class="expandable-content" id="' + resultExpandId + '">' +
                                        '<div class="expandable-preview">' + previewEscaped + '</div>' +
                                        (fullResult.length > 100 ? ('<button type="button" class="expandable-btn" onclick="toggleExpandable(\'' + resultExpandId + '\')">展开</button><div class="expandable-full" style="display:none;">' + fullEscaped + '</div>') : '') +
                                        '</div></div>';
                                    detailEl.insertAdjacentHTML('beforeend', resultBlock);
                                }
                            }
                            if (wrap && isThinkingLogsNearBottom()) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
                            currentStepDetailEl = null;
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                        } else if (data.type === 'plan_ask_user') {
                            var question = (data.args && data.args[0] != null) ? String(data.args[0]) : '请补充必要信息';
                            var panel = document.getElementById('planAskPanel');
                            var questionEl = document.getElementById('planAskQuestion');
                            var inputEl = document.getElementById('planAskInput');
                            if (panel && questionEl && inputEl) {
                                questionEl.innerHTML = (typeof escapeHtml !== 'undefined' ? escapeHtml(question) : question.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')).replace(/\n/g, '<br>');
                                inputEl.value = '';
                                inputEl.disabled = false;
                                var submitBtn = document.getElementById('planAskSubmit');
                                if (submitBtn) submitBtn.disabled = false;
                                panel.classList.remove('panel-hidden');
                                panel.style.display = 'flex';
                                panel.style.opacity = '0';
                                requestAnimationFrame(function () { panel.style.opacity = '1'; inputEl.focus(); });
                            }
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                        } else if (data.type === 'plan_replan') {
                            var failedIdx = data.args && data.args[0] != null ? Number(data.args[0]) : 0;
                            var newSteps = Array.isArray(data.args && data.args[1]) ? data.args[1] : [];
                            var listEl = thinkingLogs.querySelector('.plan-steps-list');
                            if (listEl) {
                                // 从失败步截断：保留 1..(failedIdx-1)，删除 failedIdx 及之后所有步骤和中间的「反思并更新计划」
                                var lastKeptWrap = null;
                                listEl.querySelectorAll('.plan-step-wrap').forEach(function(wrap) {
                                    if (Number(wrap.getAttribute('data-step-index')) < failedIdx) lastKeptWrap = wrap;
                                });
                                if (lastKeptWrap) {
                                    var li = lastKeptWrap.closest('li');
                                    while (li && li.nextElementSibling) li.nextElementSibling.remove();
                                } else {
                                    listEl.innerHTML = '';
                                }
                                // 插入一条「反思并更新计划」，再追加新步骤，编号从 failedIdx 延续（显示为 failedIdx+1, failedIdx+2, ...）
                                var replanLabel = '<li class="plan-replan-label"><span class="plan-replan-text"><i class="fas fa-redo"></i> 反思并更新计划（从第 ' + (failedIdx + 1) + ' 步重试）</span></li>';
                                listEl.insertAdjacentHTML('beforeend', replanLabel);
                                for (var k = 0; k < newSteps.length; k++) {
                                    var ns = newSteps[k] || {};
                                    var nid = (ns.id != null ? String(ns.id) : '').replace(/"/g, '&quot;');
                                    var ndesc = escapeHtml(ns.description != null ? String(ns.description) : '');
                                    var stepNum = failedIdx + k + 1;
                                    var liHtml = '<li class="plan-step-wrap" data-step-index="' + (failedIdx + k) + '" data-step-id="' + nid + '">' +
                                        '<div class="plan-step-row">' +
                                        '<span class="plan-step-icon plan-step-status-pending" title="待执行"><i class="fas fa-circle"></i></span>' +
                                        '<span class="plan-step-num">' + stepNum + '</span>' +
                                        '<span class="plan-step-desc">' + ndesc + '</span>' +
                                        '</div>' +
                                        '<div class="plan-step-detail"></div>' +
                                        '</li>';
                                    listEl.insertAdjacentHTML('beforeend', liHtml);
                                }
                            }
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                        } else if (data.type === 'final_response') {
                            thinkingBox.classList.remove('expanded');
                            thinkingBox.classList.add('collapsed');
                            thinkingHeader.innerHTML = `<span><i class="fas fa-check"></i> 思考完成</span> <i class="fas fa-chevron-right"></i>`;
                            
                            fullResponseText = data.content || '';
                            var renderedHtml = (typeof marked !== 'undefined' ? marked.parse(preprocessFileTagsForMarkdown(fullResponseText)) : preprocessFileTagsForMarkdown(fullResponseText).replace(/\n/g, '<br>'));
                            finalAnswer.innerHTML = postProcessFileLinks(renderedHtml);
                            enhanceRichFilePreviewsInContainer(finalAnswer);
                            finalAnswer.classList.remove('typing-cursor');
                            currentHistory.push({role: 'assistant', content: fullResponseText});
                            updateContextLengthUI();
                            if (pendingRecommendedQuestions.length) {
                                const msgContent = msgDiv.querySelector('.msg-content');
                                const recWrap = document.createElement('div');
                                recWrap.className = 'recommended-questions';
                                recWrap.innerHTML = '<div class="recommended-questions-title">猜你想问</div>';
                                const btnWrap = document.createElement('div');
                                btnWrap.className = 'recommended-questions-btns';
                                pendingRecommendedQuestions.forEach(function (q) {
                                    const btn = document.createElement('button');
                                    btn.type = 'button';
                                    btn.className = 'recommended-q-btn';
                                    btn.textContent = q;
                                    btn.addEventListener('click', function () { sendQuickPrompt(q); });
                                    btnWrap.appendChild(btn);
                                });
                                recWrap.appendChild(btnWrap);
                                msgContent.appendChild(recWrap);
                            }
                            // 持久化：仅最新一轮的思考过程与猜你想问，便于刷新/切换对话后保留
                            if (sessionId) {
                                fetch(`/api/sessions/${sessionId}/last-message-extras`, {
                                    method: 'POST',
                                    headers: { 'Content-Type': 'application/json' },
                                    body: JSON.stringify({
                                        thinking: thinkingLogsArray,
                                        recommended_questions: pendingRecommendedQuestions
                                    })
                                }).catch(() => {});
                            }
                        } else if (data.type === 'error') {
                            finalAnswer.innerHTML = `<span style="color:red">Error: ${data.content}</span>`;
                            finalAnswer.classList.remove('typing-cursor');
                        } else if (data.type === 'skill_tool_result' || data.type === 'tool_result') {
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                            var resArgs = data.args || [];
                            var toolNameForMatch = resArgs[0] != null ? String(resArgs[0]) : '';
                            var resultStr = resArgs[1] != null ? String(resArgs[1]) : '';
                            var resultEscaped = escapeHtml(resultStr);
                            var searchRoot = planModeActive && currentStepDetailEl ? currentStepDetailEl : thinkingLogs;
                            var steps = searchRoot.querySelectorAll('.thinking-step-tool');
                            var targetStep = null;
                            if (data.type === 'skill_tool_result') {
                                for (var i = steps.length - 1; i >= 0; i--) {
                                    if (!steps[i].querySelector('.tool-call-result')) {
                                        targetStep = steps[i];
                                        break;
                                    }
                                }
                            } else {
                                for (var j = 0; j < steps.length; j++) {
                                    if ((steps[j].getAttribute('data-tool-name') || '') === toolNameForMatch && !steps[j].querySelector('.tool-call-result')) {
                                        targetStep = steps[j];
                                        break;
                                    }
                                }
                            }
                            if (targetStep) {
                                var iconEl = targetStep.querySelector('.thinking-step-icon');
                                if (iconEl) {
                                    iconEl.className = 'thinking-step-icon thinking-step-status-done';
                                    iconEl.innerHTML = '<i class="fas fa-check"></i>';
                                }
                                var detailEl = targetStep.querySelector('.tool-call-detail');
                                if (detailEl) {
                                    var resultBlock = '<div class="tool-call-detail-label" style="margin-top:10px;">调用结果</div><div class="tool-call-result">' + resultEscaped + '</div>';
                                    detailEl.insertAdjacentHTML('beforeend', resultBlock);
                                }
                            }
                            if (planModeActive && currentStepDetailEl) {
                                var wrap = currentStepDetailEl.closest('.plan-step-wrap');
                                if (wrap && isThinkingLogsNearBottom()) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
                            } else if (isThinkingLogsNearBottom()) {
                                thinkingLogs.scrollTop = thinkingLogs.scrollHeight;
                            }
                        } else if (data.type === 'plan_finished') {
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                            var listEl = thinkingLogs.querySelector('.plan-steps-list');
                            if (listEl && planModeActive) {
                                var finishPreview = (data.args && data.args[0] != null) ? String(data.args[0]).substring(0, 120) : '';
                                if (finishPreview.length >= 120) finishPreview += '…';
                                var finishLi = '<li class="plan-step-wrap plan-step-finish">' +
                                    '<div class="plan-step-row">' +
                                    '<span class="plan-step-icon plan-step-status-done" title="已完成"><i class="fas fa-check"></i></span>' +
                                    '<span class="plan-step-num">→ finish</span>' +
                                    '<span class="plan-step-desc">计划完成</span>' +
                                    '</div>' +
                                    (finishPreview ? ('<div class="plan-step-detail"><div class="plan-step-result-block"><div class="thinking-step-title">摘要</div><div class="expandable-preview">' + escapeHtml(finishPreview) + '</div></div></div>') : '<div class="plan-step-detail"></div>') +
                                    '</li>';
                                listEl.insertAdjacentHTML('beforeend', finishLi);
                                if (isThinkingLogsNearBottom()) listEl.lastElementChild.scrollIntoView({ behavior: 'smooth', block: 'start' });
                            }
                        } else {
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                            var stepIndex = planModeActive && currentStepDetailEl ? (++planStepDetailSubIndex) : thinkingLogsArray.length;
                            var logHtml = renderLog(data, stepIndex);
                            if (planModeActive && currentStepDetailEl) {
                                currentStepDetailEl.insertAdjacentHTML('beforeend', logHtml);
                                var wrap = currentStepDetailEl.closest('.plan-step-wrap');
                                if (wrap && isThinkingLogsNearBottom()) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
                            } else {
                                thinkingLogs.insertAdjacentHTML('beforeend', logHtml);
                                if (isThinkingLogsNearBottom()) thinkingLogs.scrollTop = thinkingLogs.scrollHeight;
                            }
                        }
                    } catch(e) {
                        console.error('Parse error', e, line);
                    }
                }
            }
        }
    } catch (e) {
        if (e.name === 'AbortError') {
            finalAnswer.innerHTML = '<span style="color:var(--text-muted)">已停止</span>';
            finalAnswer.classList.remove('typing-cursor');
            thinkingBox.classList.remove('expanded');
            thinkingBox.classList.add('collapsed');
            if (thinkingHeader) thinkingHeader.innerHTML = '<span><i class="fas fa-stop"></i> 已停止</span> <i class="fas fa-chevron-right"></i>';
        } else {
            finalAnswer.innerHTML = `<span style="color:red">Network Error: ${e.message}</span>`;
            msgDiv.querySelector('.typing-cursor')?.classList.remove('typing-cursor');
        }
    } finally {
        isStreaming = false;
        streamAbortController = null;
        if (stopBar) stopBar.style.display = 'none';
        setInputsDisabled(false);
        // Refresh session list to show new chat or update timestamp
        loadSessions();
    }
}

/**
 * @param {string} role - 'user' | 'assistant'
 * @param {string} content - 消息正文
 * @param {string|null} id - 可选 DOM id
 * @param {{ thinking?: Array<{type,args}>, recommended_questions?: string[], isLatest?: boolean }} options - 仅最新一轮助手消息可带 thinking / recommended_questions
 */
function addMessage(role, content, id = null, options = {}) {
    const div = document.createElement('div');
    div.className = `message ${role}`;
    if (id) div.id = id;

    const avatarUrl = role === 'user' ? (profileData.user_avatar || '') : (profileData.assistant_avatar || '');
    const avatarHtml = avatarUrl
        ? `<div class="msg-avatar"><img src="${avatarUrl}" alt="" class="msg-avatar-img"></div>`
        : `<div class="msg-avatar">${role === 'user' ? '👤' : '🤖'}</div>`;

    const isAssistantWithExtras = role === 'assistant' && options.isLatest && (options.thinking?.length || options.recommended_questions?.length);
    let contentHtml = typeof marked !== 'undefined' ? marked.parse(preprocessFileTagsForMarkdown(content || '')) : preprocessFileTagsForMarkdown(content || '').replace(/\n/g, '<br>');
    if (role === 'assistant') {
        contentHtml = postProcessFileLinks(contentHtml);
    }

    if (isAssistantWithExtras) {
        let thinkingHtml = '';
        if (options.thinking && options.thinking.length) {
            var merged = [];
            options.thinking.forEach(function(e) {
                if (e.type === 'skill_tool_result' || e.type === 'tool_result') return;
                var log = { type: e.type, args: e.args || [] };
                if (e.type === 'skill_tool' || e.type === 'tool') log.result = null;
                merged.push(log);
            });
            options.thinking.forEach(function(e) {
                if (e.type === 'skill_tool_result') {
                    for (var i = merged.length - 1; i >= 0; i--) {
                        if (merged[i].type === 'skill_tool' && merged[i].result == null) {
                            merged[i].result = e.args && e.args[1];
                            break;
                        }
                    }
                } else if (e.type === 'tool_result') {
                    var name = e.args && e.args[0];
                    for (var j = 0; j < merged.length; j++) {
                        if (merged[j].type === 'tool' && merged[j].args && merged[j].args[0] === name && merged[j].result == null) {
                            merged[j].result = e.args && e.args[1];
                            break;
                        }
                    }
                }
            });
            merged.forEach(function(log, i) {
                thinkingHtml += renderLog(log, i + 1);
            });
            div.innerHTML = `
                ${avatarHtml}
                <div class="msg-content">
                    <div class="thinking-box collapsed">
                        <div class="thinking-header" onclick="toggleThinking(this)">
                            <span><i class="fas fa-check"></i> 思考完成</span> <i class="fas fa-chevron-right"></i>
                        </div>
                        <div class="thinking-logs">${thinkingHtml}</div>
                    </div>
                    <div class="final-answer">${contentHtml}</div>
                </div>
            `;
        } else {
            div.innerHTML = `
                ${avatarHtml}
                <div class="msg-content">
                    <div class="final-answer">${contentHtml}</div>
                </div>
            `;
        }
        if (options.recommended_questions && options.recommended_questions.length) {
            const msgContent = div.querySelector('.msg-content');
            const recWrap = document.createElement('div');
            recWrap.className = 'recommended-questions';
            recWrap.innerHTML = '<div class="recommended-questions-title">猜你想问</div>';
            const btnWrap = document.createElement('div');
            btnWrap.className = 'recommended-questions-btns';
            options.recommended_questions.forEach(function (q) {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'recommended-q-btn';
                btn.textContent = q;
                btn.addEventListener('click', function () { sendQuickPrompt(q); });
                btnWrap.appendChild(btn);
            });
            recWrap.appendChild(btnWrap);
            msgContent.appendChild(recWrap);
        }
    } else {
        div.innerHTML = `
            ${role === 'assistant' ? avatarHtml : ''}
            <div class="msg-content">${contentHtml}</div>
            ${role === 'user' ? avatarHtml : ''}
        `;
    }

    chatContainer.appendChild(div);
    enhanceRichFilePreviewsInContainer(div);
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

/** 转义 HTML，避免 XSS */
function escapeHtml(str) {
    if (str == null) return '';
    var s = String(str);
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** 将对象格式化为可读的键值/JSON 字符串 */
function formatToolArgs(args) {
    if (args == null) return '';
    if (typeof args !== 'object') return escapeHtml(String(args));
    try {
        return JSON.stringify(args, null, 2);
    } catch (e) {
        return String(args);
    }
}

/** 点击展开/收起工具调用详情 */
function toggleToolCall(el) {
    var step = el && el.closest && el.closest('.thinking-step-tool');
    if (step) step.classList.toggle('expanded');
}

/** 知识库检索块折叠/展开 */
function toggleKnowledgeCall(el) {
    var step = el && el.closest && el.closest('.thinking-step-knowledge');
    if (step) step.classList.toggle('expanded');
}

/** 点击展开/收起长文本（步骤结果、Agent 出参） */
function toggleExpandable(containerId) {
    var container = document.getElementById(containerId);
    if (!container) return;
    var fullEl = container.querySelector('.expandable-full');
    var btn = container.querySelector('.expandable-btn');
    if (fullEl && btn) {
        var isHidden = fullEl.style.display === 'none' || !fullEl.style.display;
        fullEl.style.display = isHidden ? 'block' : 'none';
        fullEl.classList.toggle('expanded', isHidden);
        btn.textContent = isHidden ? '收起' : '展开';
    }
}

/**
 * 将 SSE 事件转为「思考链路」一步的 HTML（流程化展示）。
 * 工具调用（skill_tool / tool）为折叠块，默认只显示「正在调用 XXX 工具」，点击展开看参数。
 * @param {{ type: string, args: Array }} log - 事件
 * @param {number} stepIndex - 步骤序号（从 1 开始）
 */
function renderLog(log, stepIndex) {
    var type = log.type || '';
    var args = log.args || [];
    // var step = stepIndex || 1; // Unused if we don't show numbers

    // Helper for status icon
    function getStatusIcon(status) {
        if (status === 'in_progress') return '<span class="thinking-step-icon thinking-step-status-in-progress"><i class="fas fa-spinner fa-spin"></i></span>';
        if (status === 'failed') return '<span class="thinking-step-icon thinking-step-status-failed"><i class="fas fa-times"></i></span>';
        // done
        return '<span class="thinking-step-icon thinking-step-status-done"><i class="fas fa-check"></i></span>';
    }

    if (type === 'intent') {
        var text = (args[0] != null ? escapeHtml(String(args[0])) : '').trim() || '—';
        return '<div class="thinking-step">' +
            getStatusIcon('done') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title">理解意图</div>' +
            '<div class="thinking-step-desc">' + text + '</div>' +
            '</div></div>';
    }
    if (type === 'knowledge') {
        var firstArg = args[0];
        var items = Array.isArray(firstArg) ? firstArg : [];
        var count = items.length;
        if (count === 0 && firstArg != null && typeof firstArg === 'number') count = Number(firstArg);
        if (items.length === 0) {
            return '<div class="thinking-step">' +
                getStatusIcon('done') +
                '<div class="thinking-step-body">' +
                '<div class="thinking-step-title">知识检索</div>' +
                '<div class="thinking-step-desc">命中 ' + count + ' 条相关知识</div>' +
                '</div></div>';
        }
        var detailParts = [];
        items.forEach(function(item, idx) {
            var content = (item && item.content != null) ? String(item.content) : '';
            var score = (item && item.score != null) ? Number(item.score) : '';
            var scoreStr = score !== '' ? (' <span class="knowledge-chunk-score">相关度 ' + score + '</span>') : '';
            var contentEscaped = escapeHtml(content);
            if (contentEscaped.length > 400) contentEscaped = contentEscaped.substring(0, 400) + '…';
            detailParts.push('<div class="knowledge-chunk-item">' +
                '<div class="knowledge-chunk-header">片段 ' + (idx + 1) + scoreStr + '</div>' +
                '<div class="knowledge-chunk-content">' + contentEscaped + '</div>' +
                '</div>');
        });
        var detailHtml = '<div class="knowledge-call-detail">' + detailParts.join('') + '</div>';
        return '<div class="thinking-step thinking-step-knowledge">' +
            '<div class="thinking-step-row">' +
            getStatusIcon('done') +
            '<div class="knowledge-call-header" onclick="toggleKnowledgeCall(this)" title="点击展开/收起">' +
            '<span class="knowledge-call-name"><i class="fas fa-book"></i> 知识库检索 · 命中 ' + count + ' 条</span>' +
            '<i class="fas fa-chevron-right knowledge-call-chevron"></i>' +
            '</div></div>' +
            detailHtml +
            '</div>';
    }
    if (type === 'iteration') {
        var iter = args[0] != null ? Number(args[0]) : 1;
        return '<div class="thinking-step">' +
            getStatusIcon('done') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title">第 ' + iter + ' 轮推理</div>' +
            '<div class="thinking-step-desc">模型推理与决策</div>' +
            '</div></div>';
    }
    if (type === 'skill') {
        var agentName = args[0] != null ? escapeHtml(String(args[0])) : '—';
        var task = args[1] != null ? escapeHtml(String(args[1])) : '';
        if (task.length > 120) task = task.substring(0, 120) + '…';
        return '<div class="thinking-step">' +
            getStatusIcon('done') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title">调度 Agent</div>' +
            '<div class="thinking-step-desc">Agent <strong>' + agentName + '</strong>' + (task ? '：' + task : '') + '</div>' +
            '</div></div>';
    }
    if (type === 'skill_tool' || type === 'tool') {
        var toolName = args[0] != null ? escapeHtml(String(args[0])) : '工具';
        var toolNameRaw = args[0] != null ? String(args[0]) : '';
        var toolArgs = args[1];
        var detailContent = formatToolArgs(toolArgs);
        var hasResult = (log.result != null && log.result !== '');
        var resultContent = hasResult ? escapeHtml(String(log.result)) : '';
        
        var status = hasResult ? 'done' : 'in_progress';

        var detailHtml = '<div class="tool-call-detail">' +
            '<div class="tool-call-detail-label">调用参数</div>' +
            (detailContent ? escapeHtml(detailContent) : '—');
        if (resultContent) {
            detailHtml += '<div class="tool-call-detail-label" style="margin-top:10px;">调用结果</div>' +
                '<div class="tool-call-result">' + resultContent + '</div>';
        }
        detailHtml += '</div>';
        return '<div class="thinking-step thinking-step-tool" data-tool-name="' + escapeHtml(toolNameRaw) + '">' +
            '<div class="thinking-step-row">' +
            getStatusIcon(status) +
            '<div class="tool-call-header" onclick="toggleToolCall(this)" title="点击展开/收起">' +
            '<span class="tool-call-name"><i class="fas fa-wrench"></i> 正在调用 ' + toolName + ' 工具</span>' +
            '<i class="fas fa-chevron-right tool-call-chevron"></i>' +
            '</div></div>' +
            detailHtml +
            '</div>';
    }
    if (type === 'skill_result') {
        var agentName = args[0] != null ? escapeHtml(String(args[0])) : '—';
        var fullText = args[1] != null ? String(args[1]) : '';
        var preview = fullText.length > 100 ? fullText.substring(0, 100) + '…' : fullText;
        var fullEscaped = escapeHtml(fullText);
        var previewEscaped = escapeHtml(preview);
        var expandId = 'expand-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
        return '<div class="thinking-step thinking-step-skill-result">' +
            getStatusIcon('done') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title">Agent 出参</div>' +
            '<div class="thinking-step-desc">' + agentName + '</div>' +
            '<div class="expandable-content" id="' + expandId + '">' +
            '<div class="expandable-preview">' + previewEscaped + '</div>' +
            (fullText.length > 100 ? ('<button type="button" class="expandable-btn" onclick="toggleExpandable(\'' + expandId + '\')">展开</button>' +
            '<div class="expandable-full" style="display:none;">' + fullEscaped + '</div>') : '') +
            '</div></div></div>';
    }

    /* 未知类型：回退为简单一行 */
    var argsStr = args.map(function(a) { return typeof a === 'object' ? JSON.stringify(a) : String(a); }).join(', ');
    if (argsStr.length > 80) argsStr = argsStr.substring(0, 80) + '…';
    return '<div class="thinking-step">' +
        getStatusIcon('done') +
        '<div class="thinking-step-body">' +
        '<div class="thinking-step-title">' + escapeHtml(type) + '</div>' +
        '<div class="thinking-step-desc">' + escapeHtml(argsStr) + '</div>' +
        '</div></div>';
}

function sendQuickPrompt(text) {
    chatInput.value = text;
    sendMessage();
}

function newChat() {
    sessionId = Date.now().toString();
    currentHistory = [];
    updateContextLengthUI();
    chatContainer.innerHTML = '';
    chatContainer.appendChild(welcomeScreen);
    welcomeScreen.style.display = 'block';
    var planAskPanel = document.getElementById('planAskPanel');
    if (planAskPanel) planAskPanel.style.display = 'none';
    loadSessions();
    if (window.sztuMascot && typeof window.sztuMascot.triggerOpeningGreeting === 'function') {
        window.sztuMascot.triggerOpeningGreeting();
    }
}

/** 一键清空全部历史对话 */
async function clearChat() {
    if (!confirm('确定清空全部历史对话？此操作不可恢复。')) return;
    try {
        const res = await fetch('/api/sessions', { method: 'DELETE' });
        if (res.ok) {
            newChat(); /* 会调用 loadSessions() 刷新侧栏列表 */
        } else {
            alert('清空失败');
        }
    } catch (e) {
        alert('清空失败: ' + e.message);
    }
}

/** 根据文件类型渲染预览：图片显示缩略图，文档显示文件名+图标 */
function renderPreview(url, fileType, fileName) {
    const container = document.getElementById('imagePreviewContainer');
    if (!container) return;

    container.innerHTML = '';

    if (url) {
        const item = document.createElement('div');
        if (fileType === 'document') {
            item.className = 'preview-item doc-preview-item';
            var iconClass = 'fa-file-alt';
            var ext = (fileName || '').split('.').pop().toLowerCase();
            if (ext === 'csv') iconClass = 'fa-file-csv';
            else if (ext === 'docx' || ext === 'doc') iconClass = 'fa-file-word';
            else if (ext === 'json') iconClass = 'fa-file-code';
            else if (ext === 'md') iconClass = 'fa-file-alt';
            item.innerHTML = `
                <i class="fas ${iconClass}"></i>
                <span>${fileName || 'document'}</span>
                <button class="remove-img-btn" onclick="clearPreview()">
                    <i class="fas fa-times"></i>
                </button>
            `;
        } else {
            item.className = 'preview-item';
            item.innerHTML = `
                <img src="${url}" class="preview-thumb">
                <button class="remove-img-btn" onclick="clearPreview()">
                    <i class="fas fa-times"></i>
                </button>
            `;
        }
        container.appendChild(item);
        container.classList.add('active');
    } else {
        container.classList.remove('active');
    }
}

/** 清除已选文件与预览 */
function clearPreview() {
    uploadedFilePath = null;
    uploadedFileUrl = null;
    uploadedFileType = null;
    uploadedFileName = null;
    renderPreview(null);
    document.getElementById('imageFileInput').value = '';
    document.getElementById('docFileInput').value = '';
}

/** 选择文件后上传到 /api/upload，并更新预览与发送用的路径 */
async function handleUpload(e) {
    const file = e.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    try {
        const res = await fetch('/api/upload', {
            method: 'POST',
            body: formData
        });
        const data = await res.json();
        if (data.url) {
            uploadedFilePath = data.abs_path;
            uploadedFileUrl = data.url;
            uploadedFileType = data.file_type || 'image';
            uploadedFileName = data.filename || file.name;
            renderPreview(data.url, uploadedFileType, uploadedFileName);
        }
    } catch (e) {
        alert('上传失败');
    }
}

function toggleThinking(header) {
    const box = header.parentElement;
    const icon = header.querySelector('.fa-chevron-down, .fa-chevron-right');
    
    if(box.classList.contains('collapsed')) {
        box.classList.remove('collapsed');
        box.classList.add('expanded');
        if(icon) {
            icon.classList.remove('fa-chevron-right');
            icon.classList.add('fa-chevron-down');
        }
    } else {
        box.classList.remove('expanded');
        box.classList.add('collapsed');
        if(icon) {
            icon.classList.remove('fa-chevron-down');
            icon.classList.add('fa-chevron-right');
        }
    }
}

function toggleProfilePassword() {
    const input = document.getElementById('profilePassword');
    const btn = document.querySelector('.toggle-password-btn i');
    if (input.type === 'password') {
        input.type = 'text';
        btn.classList.remove('fa-eye');
        btn.classList.add('fa-eye-slash');
    } else {
        input.type = 'password';
        btn.classList.remove('fa-eye-slash');
        btn.classList.add('fa-eye');
    }
}

function toggleProfilePassword() {
    const input = document.getElementById('profilePassword');
    const btn = document.querySelector('.toggle-password-btn i');
    if (input.type === 'password') {
        input.type = 'text';
        btn.classList.remove('fa-eye');
        btn.classList.add('fa-eye-slash');
    } else {
        input.type = 'password';
        btn.classList.remove('fa-eye-slash');
        btn.classList.add('fa-eye');
    }
}

/** 打开摄像头弹窗并显示实时画面 */
/** 获取 MediaDevices（麦克风/摄像头需在 HTTPS 或 localhost 下可用） */
function getMediaDevices() {
    if (navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function') {
        return navigator.mediaDevices;
    }
    var msg = '麦克风与摄像头需要在「安全上下文」下使用。请使用 https:// 访问本页面，或在本机通过 http://localhost 访问。';
    if (!navigator.mediaDevices) {
        throw new Error(msg);
    }
    throw new Error(msg);
}

async function openCamera() {
    const modal = document.getElementById('cameraModal');
    const video = document.getElementById('cameraVideo');
    modal.style.display = 'flex';
    
    try {
        var devices = getMediaDevices();
        cameraStream = await devices.getUserMedia({ video: true });
        video.srcObject = cameraStream;
    } catch(e) {
        alert('无法访问摄像头: ' + (e && e.message ? e.message : String(e)));
        modal.style.display = 'none';
    }
}

function closeCamera() {
    const modal = document.getElementById('cameraModal');
    modal.style.display = 'none';
    if(cameraStream) {
        cameraStream.getTracks().forEach(track => track.stop());
        cameraStream = null;
    }
}

/** 从视频流截帧为图片并上传，成功后关闭摄像头并显示预览 */
async function capturePhoto() {
    const video = document.getElementById('cameraVideo');
    const canvas = document.getElementById('cameraCanvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);
    
    canvas.toBlob(async (blob) => {
        const file = new File([blob], "camera_capture.jpg", { type: "image/jpeg" });
        const formData = new FormData();
        formData.append('file', file);
        
        try {
            const res = await fetch('/api/upload', {
                method: 'POST',
                body: formData
            });
            const data = await res.json();
            if(data.url) {
                uploadedFilePath = data.abs_path;
                uploadedFileUrl = data.url;
                uploadedFileType = 'image';
                uploadedFileName = 'camera_capture.jpg';
                renderPreview(data.url, 'image', 'camera_capture.jpg');
                closeCamera();
            }
        } catch (e) {
            alert('上传失败');
        }
    }, 'image/jpeg');
}

/** 语音输入：使用浏览器 Web Speech API，无需服务端转写与 ffmpeg */
var voiceRecognition = null;
var voiceTranscriptBuffer = '';

function startRecording() {
    var SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
        alert('当前浏览器不支持语音识别，请使用 Chrome 或 Edge。');
        return;
    }
    if (voiceRecognition) return;
    voiceRecognition = new SpeechRecognition();
    voiceRecognition.continuous = true;
    voiceRecognition.interimResults = true;
    voiceRecognition.lang = 'zh-CN';
    voiceTranscriptBuffer = '';
    voiceRecognition.onresult = function (e) {
        for (var i = e.resultIndex; i < e.results.length; i++) {
            if (e.results[i].isFinal) {
                voiceTranscriptBuffer += e.results[i][0].transcript;
            }
        }
    };
    voiceRecognition.onend = function () {
        document.getElementById('voiceBtn').classList.remove('recording');
        var text = voiceTranscriptBuffer.trim();
        voiceRecognition = null;
        if (text) {
            chatInput.value = text;
            sendMessage();
        } else {
            chatInput.placeholder = '输入你的问题...';
        }
    };
    voiceRecognition.onerror = function (e) {
        document.getElementById('voiceBtn').classList.remove('recording');
        voiceRecognition = null;
        if (e.error === 'not-allowed') alert('请允许使用麦克风');
        else if (e.error !== 'aborted') alert('语音识别出错: ' + e.error);
    };
    try {
        voiceRecognition.start();
        document.getElementById('voiceBtn').classList.add('recording');
    } catch (e) {
        alert('无法启动语音识别: ' + (e.message || e));
        voiceRecognition = null;
    }
}

function stopRecording() {
    if (voiceRecognition && voiceRecognition.state !== 'inactive') {
        voiceRecognition.stop();
    }
}
