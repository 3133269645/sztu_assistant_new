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

/**
 * 模型常输出 [download](http://.../api/download?file_path=...) 或 [下载](相对路径)；
 * 重写链接文案为真实文件名，便于 Markdown 渲染与后续富预览。
 */
function preprocessWeakMarkdownFileLinks(text) {
    if (text == null || typeof text !== 'string') return text || '';
    function rewriteBlock(_, label, urlRaw) {
        var urlPart = (urlRaw || '').trim();
        var fp = parseDownloadFilePathFromHref(urlPart);
        if (!fp) return _;
        var dispFromPath = fp.split('/').pop() || fp;
        var base = (label || '').trim();
        var weak = /^(download|下载|链接|点此|这里|文件|附件|document|doc|打开|点击)$/i;
        if (base && !weak.test(base) && !/^\d+$/.test(base) && base.length < 160) return _;
        return '[' + dispFromPath + '](' + urlPart + ')';
    }
    text = text.replace(/\[([^\]]*)\]\(\s*(https?:[^)\s]+?\/(?:api\/)?download\?[^)]*)\s*\)/gi, rewriteBlock);
    text = text.replace(/\[([^\]]*)\]\(\s*(\/(?:api\/)?download\?[^)\s]+)\s*\)/gi, rewriteBlock);
    return text;
}

/** 将 <file> / <picture> 内层路径或 URL 转为 Markdown 链接（逻辑一致；图片链后续走图片富预览）。 */
function fileOrPictureTagInnerToMarkdownLink(inner, origin) {
    var path = (inner || '').trim();
    if (!path) {
        return '';
    }
    if (/^https?:\/\//i.test(path)) {
        var disp = '链接';
        try {
            path = normalizeFileUrl(path);
            var u = new URL(path);
            var upath = u.pathname || '';
            if (upath === '/api/download' || upath.endsWith('/api/download') || upath === '/download') {
                var fpq = u.searchParams.get('file_path') || u.searchParams.get('filepath') || '';
                if (fpq) {
                    try { fpq = decodeURIComponent(fpq.replace(/\+/g, ' ')); } catch (e) {}
                    try {
                        if (/%[0-9A-Fa-f]{2}/.test(fpq)) fpq = decodeURIComponent(fpq.replace(/\+/g, ' '));
                    } catch (e2) { /* ignore */ }
                    disp = fpq.split('/').pop() || fpq;
                } else {
                    disp = '下载';
                }
            } else {
                disp = upath.split('/').pop() || '链接';
                if (disp.indexOf('.') < 0 && upath.indexOf('/static/') === 0) {
                    disp = upath.split('/').pop() || disp;
                }
            }
        } catch (e) {
            disp = path.split('/').pop().split('?')[0] || '链接';
        }
        return '[' + disp + '](' + path + ')';
    }
    if (path.indexOf('/static/') === 0) {
        var projRel = ('web' + path).replace(/\/{2,}/g, '/');
        var sdisp = path.split('/').pop() || path;
        var srel = '/api/download?file_path=' + encodeURIComponent(projRel);
        var shref = origin ? (origin + srel) : srel;
        return '[' + sdisp + '](' + shref + ')';
    }
    if (path.indexOf('/api/download') === 0 || /^\/download(\?|$)/.test(path)) {
        var dispAd = '下载';
        try {
            var qi = path.indexOf('?');
            if (qi >= 0) {
                var qps = new URLSearchParams(path.slice(qi + 1));
                var fp = qps.get('file_path') || qps.get('filepath') || '';
                if (fp) {
                    try { fp = decodeURIComponent(fp.replace(/\+/g, ' ')); } catch (e) {}
                    try {
                        if (/%[0-9A-Fa-f]{2}/.test(fp)) fp = decodeURIComponent(fp.replace(/\+/g, ' '));
                    } catch (e2) { /* ignore */ }
                    dispAd = fp.split('/').pop() || fp;
                }
            }
        } catch (e) { /* ignore */ }
        var hrefRel = path;
        if (/^\/download(\?|$)/.test(path)) {
            qi = path.indexOf('?');
            hrefRel = '/api/download' + (qi >= 0 ? path.slice(qi) : '');
        }
        var href = origin ? (origin + hrefRel) : hrefRel;
        return '[' + dispAd + '](' + href + ')';
    }
    var dispLast = path.split('/').pop() || path;
    var hrefRelLast = '/api/download?file_path=' + encodeURIComponent(path);
    var hrefLast = origin ? (origin + hrefRelLast) : hrefRelLast;
    return '[' + dispLast + '](' + hrefLast + ')';
}

/**
 * 助手约定：<file>…</file> 与 <picture>…</picture>（图片类资源，处理规则相同）。
 */
function preprocessFileTagsForMarkdown(text) {
    if (text == null || typeof text !== 'string') {
        return text || '';
    }
    text = joinWrappedMermaidInkUrls(text);
    text = normalizeMermaidInkUrlsInText(text);
    text = preprocessWeakMarkdownFileLinks(text);
    var origin = getPageOrigin();
    var rxFile = /<file>\s*([\s\S]*?)\s*<\/file>/gi;
    var rxPicture = /<picture>\s*([\s\S]*?)\s*<\/picture>/gi;
    text = text.replace(rxFile, function (_, inner) {
        return fileOrPictureTagInnerToMarkdownLink(inner, origin);
    });
    text = text.replace(rxPicture, function (_, inner) {
        return fileOrPictureTagInnerToMarkdownLink(inner, origin);
    });
    return text;
}

/** 对已存在的 /api/download 链接做编码规范化；不将裸文件名链接强行改写为下载路径（由模型给出正确 file_path）。 */
function postProcessFileLinks(html) {
    var origin = getPageOrigin();
    // 已是 /api/download 的链接（相对或绝对 URL）：统一编码 path，并加上 target="_blank" download
    html = html.replace(
        /<a\s+([^>]*?)href=["'](https?:\/\/[^"']*?\/(?:api\/)?download\?file_path=|\/(?:api\/)?download\?file_path=)([^"']+)["']([^>]*)>([^<]*)<\/a>/gi,
        function (_, before, _prefix, rawPath, after, linkText) {
            try { var decoded = decodeURIComponent(rawPath.replace(/\+/g, ' ')); } catch (e) { decoded = rawPath; }
            var display = (linkText && linkText.trim()) ? linkText.trim() : decoded.split('/').pop();
            if (/%[0-9A-Fa-f]{2}/.test(display)) { try { display = decodeURIComponent(display); } catch (e) {} }
            var encodedPath = encodeURIComponent(decoded);
            var rel = '/api/download?file_path=' + encodedPath;
            var href = origin ? (origin + rel) : rel;
            href = normalizeFileUrl(href);
            return '<a ' + before + 'href="' + href + '" target="_blank" download' + after + '><i class="fas fa-file-download"></i> ' + escapeHtml(display) + '</a>';
        }
    );
    return html;
}

/** 图片：内联预览（与飞书可上传图片后缀尽量对齐） */
var RICH_PREVIEW_IMAGE_EXT = {
    jpg: 1, jpeg: 1, jpe: 1, jfif: 1, png: 1, gif: 1, webp: 1, svg: 1, bmp: 1, ico: 1, avif: 1, apng: 1,
    tiff: 1, tif: 1, heic: 1,
};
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
/** mermaid.ink 等对 GET URL 长度敏感，超长易 400/414；略放宽以适配复杂导图（仍可能需 mermaid.live） */
var MERMAID_INK_MAX_SRC_LEN = 14000;

function resolveHrefToAbsolute(href) {
    if (!href) return '';
    if (/^https?:\/\//i.test(href)) return href;
    var o = getPageOrigin();
    if (href.indexOf('/') === 0) return (o || '') + href;
    return (o || '') + '/' + href.replace(/^\.\//, '');
}

/**
 * 与 skill.function.file_url.PUBLIC_URL_PATH_RULES 同源：url 路径前缀 → 项目相对前缀（最长优先）。
 * 增删可访问目录时只改此表，勿再散落 if/正则。
 */
var FILE_URL_PUBLIC_RULES = [
    { urlPrefix: '/static/mascot/', relPrefix: 'mascot/static/' },
    { urlPrefix: '/static/', relPrefix: 'web/static/' },
    { urlPrefix: '/skill/', relPrefix: 'skill/' },
    { urlPrefix: '/captured_content/', relPrefix: 'captured_content/' }
];
FILE_URL_PUBLIC_RULES.sort(function (a, b) {
    return b.urlPrefix.length - a.urlPrefix.length;
});

/** path 段 → 项目相对路径；不匹配返回 ''（与 Python pathname_to_project_rel 一致） */
function pathnameToProjectRel(pathname) {
    var path = String(pathname || '').replace(/\\/g, '/').replace(/\/{2,}/g, '/');
    if (!path || path.charAt(0) !== '/') path = '/' + path.replace(/^\/+/, '');
    var i, rule, tail, base, rel;
    for (i = 0; i < FILE_URL_PUBLIC_RULES.length; i++) {
        rule = FILE_URL_PUBLIC_RULES[i];
        if (path.indexOf(rule.urlPrefix) !== 0) continue;
        tail = path.slice(rule.urlPrefix.length).replace(/^\/+/, '');
        if (tail.indexOf('..') >= 0) return '';
        base = rule.relPrefix.replace(/\/+$/, '');
        rel = tail ? (base + '/' + tail).replace(/\/{2,}/g, '/') : (base + '/');
        return rel;
    }
    if (path.indexOf('/web/static/') >= 0) {
        var ix = path.indexOf('/web/static/');
        tail = path.substring(ix + 1).replace(/^\/+/, '');
        if (tail && tail.indexOf('..') < 0) return tail.replace(/\/{2,}/g, '/');
    }
    return '';
}

/** 与 feishu/reply_assets._looks_like_project_relative_path 对齐，用于从查询串识别项目内路径 */
function looksLikeProjectRelativePath(s) {
    if (!s || String(s).length < 2) return false;
    var raw = String(s).trim().replace(/\\/g, '/');
    if (raw.split('/').indexOf('..') >= 0) return false;
    var low = raw.toLowerCase().replace(/^\/+/, '');
    var j, rp, pl;
    for (j = 0; j < FILE_URL_PUBLIC_RULES.length; j++) {
        rp = FILE_URL_PUBLIC_RULES[j].relPrefix.replace(/\/+$/, '').toLowerCase();
        if (!rp) continue;
        if (low === rp || low.indexOf(rp + '/') === 0) return true;
    }
    if (low.indexOf('web/') === 0 || low.indexOf('static/') === 0) return true;
    if (raw.indexOf('/static/') >= 0 || raw.indexOf('/web/static/') >= 0) return true;
    if (raw.indexOf('temp_images') >= 0 || raw.indexOf('temp_docs') >= 0 || raw.indexOf('/avatars/') >= 0) return true;
    return /\.(?:png|jpe?g|gif|webp|svg|bmp|ico|tiff?|heic|avif|apng|pdf|docx?|txt|md|json|csv|zip)$/i.test(raw);
}

function decodeUrlQueryParam(s) {
    var x = s;
    for (var i = 0; i < 3; i++) {
        try {
            x = decodeURIComponent(x.replace(/\+/g, ' '));
        } catch (e) {
            break;
        }
        if (!/%[0-9A-Fa-f]{2}/.test(x)) break;
    }
    return x;
}

/** 127.0.0.1 / localhost / ::1 视为与当前页同源（与 reply_assets._normalize_netloc_for_local_agent 一致） */
function isLoopbackHost(h) {
    return /^(127\.0\.0\.1|localhost|\[::1\]|::1)$/i.test(h || '');
}

function isSameOriginAsPage(absHref) {
    var o = getPageOrigin();
    if (!o) return true;
    try {
        var base = typeof window !== 'undefined' && window.location ? window.location.href : o + '/';
        var u = new URL(absHref, base);
        var page = new URL(o);
        if (u.origin === page.origin) return true;
        if (u.protocol === page.protocol && u.port === page.port && isLoopbackHost(u.hostname) && isLoopbackHost(page.hostname)) {
            return true;
        }
    } catch (e) { /* ignore */ }
    return false;
}

/** 与 reply_assets._is_download_route_path：仅 /download 或 …/api/download */
function isDownloadRoutePath(pathname) {
    var p = (pathname || '').replace(/\\/g, '/').replace(/\/+$/, '');
    if (!p) return false;
    var segs = p.split('/').filter(Boolean);
    if (segs.length >= 2 && segs[segs.length - 2] === 'api' && segs[segs.length - 1] === 'download') return true;
    return segs.length === 1 && segs[0] === 'download';
}

/**
 * 全站唯一入口：文档/图片/附件等可下载资源 URL 先经此归一化，再参与解析与展示。
 * 与 skill.function.file_url.normalize_file_url 同序（无 HTTP 探测）。
 */
function normalizeFileUrl(url) {
    if (url == null || typeof url !== 'string') return url || '';
    var s = url.trim().replace(/^<|>$/g, '');
    if (!/^https?:\/\//i.test(s)) return s;
    /** 命中 FILE_URL_PUBLIC_RULES 的 path → 统一 /api/download?file_path= */
    function mapPublicPathToDownloadApi(raw) {
        try {
            var u = new URL(raw);
            var pathOnly = (u.pathname || '').replace(/\\/g, '/').replace(/\/+$/, '');
            var segs = pathOnly.split('/').filter(Boolean);
            var isDl = (segs.length >= 2 && segs[segs.length - 2] === 'api' && segs[segs.length - 1] === 'download') ||
                (segs.length === 1 && segs[0] === 'download');
            if (isDl) return '';
            var rel = pathnameToProjectRel(pathOnly);
            if (!rel) return '';
            var canon = u.origin + '/api/download?file_path=' + encodeURIComponent(rel);
            return canon !== raw.trim() ? canon : '';
        } catch (eMap) {
            return '';
        }
    }
    function stripFragmentCollapseSlashes(raw) {
        try {
            var u = new URL(raw);
            var path = (u.pathname || '').replace(/\\/g, '/').replace(/\/+/g, '/');
            if (path.length > 1 && path.charAt(path.length - 1) === '/') path = path.slice(0, -1);
            var rebuilt = u.origin + path + (u.search || '');
            return rebuilt !== raw.trim() ? rebuilt : '';
        } catch (e2) {
            return '';
        }
    }
    function normalizeDownloadQueryOnly(raw) {
        try {
            var u = new URL(raw);
            var pathOnly = (u.pathname || '').replace(/\\/g, '/').replace(/\/+$/, '');
            if (!isDownloadRoutePath(pathOnly)) return '';
            var qs = new URLSearchParams((u.search || '').replace(/^\?/, ''));
            var fp = qs.get('file_path') || qs.get('filepath') || '';
            if (!fp) return '';
            var dec = decodeUrlQueryParam(fp);
            if (dec.indexOf('..') >= 0) return '';
            var canon = u.origin + '/api/download?file_path=' + encodeURIComponent(dec);
            return canon !== raw.trim() ? canon : '';
        } catch (e3) {
            return '';
        }
    }
    for (var outer = 0; outer < 3; outer++) {
        var prev = s;
        var c = mapPublicPathToDownloadApi(s);
        if (c) s = c;
        c = stripFragmentCollapseSlashes(s);
        if (c) s = c;
        c = normalizeDownloadQueryOnly(s);
        if (c) s = c;
        if (s === prev) break;
    }
    return s;
}

/**
 * 相对/绝对 href → 绝对 URL 后再 normalizeFileUrl（供 Markdown 链与富预览统一入口）。
 * mailto/javascript/data 等不改写。
 */
function resolveAndNormalizeFileUrl(href) {
    if (!href) return '';
    var t = href.trim();
    if (/^(mailto:|javascript:|data:|#)/i.test(t)) return t;
    var a = resolveHrefToAbsolute(t);
    return /^https?:\/\//i.test(a) ? normalizeFileUrl(a) : a;
}

/**
 * 从本站 URL 解析项目相对路径：优先查询串中任一「像路径」的参数，再 /static/、路径内嵌 web/static/，最后才是下载路由上的 file_path。
 * 与 skill.function.file_url 解析顺序一致（先经 normalizeFileUrl）。
 */
function parseDownloadFilePathFromHref(href) {
    if (!href) return '';
    var abs = resolveHrefToAbsolute(href);
    var wsp = webStaticPathFromHref(abs);
    if (wsp) return wsp;
    if (/^https?:\/\//i.test(abs)) {
        abs = normalizeFileUrl(abs);
    }
    var pathOnly = '';
    var search = '';
    var isSame = false;
    try {
        var u = new URL(abs, typeof window !== 'undefined' && window.location ? window.location.href : 'https://example.com/');
        pathOnly = (u.pathname || '').replace(/\\/g, '/');
        search = u.search || '';
        isSame = isSameOriginAsPage(abs);
    } catch (e) {
        return '';
    }
    var preferredKeys = 'file_path filepath path fp file src url local_path localpath filePath'.split(/\s+/);
    function normKey(k) {
        return (k || '').toLowerCase().replace(/-/g, '_');
    }
    function tryQueryParams(allowAllKeys) {
        var qs = new URLSearchParams(search.replace(/^\?/, ''));
        var pairs = [];
        qs.forEach(function (val, key) {
            pairs.push([key, val]);
        });
        var i;
        var j;
        var dec;
        var pk;
        if (allowAllKeys) {
            for (j = 0; j < preferredKeys.length; j++) {
                pk = normKey(preferredKeys[j]);
                for (i = 0; i < pairs.length; i++) {
                    if (normKey(pairs[i][0]) !== pk) continue;
                    dec = decodeUrlQueryParam(pairs[i][1]);
                    if (looksLikeProjectRelativePath(dec)) return dec;
                }
            }
            for (i = 0; i < pairs.length; i++) {
                dec = decodeUrlQueryParam(pairs[i][1]);
                if (looksLikeProjectRelativePath(dec)) return dec;
            }
        }
        return '';
    }
    if (isSame) {
        var fromQ = tryQueryParams(true);
        if (fromQ) return fromQ;
    }
    if (pathOnly.indexOf('/web/static/') >= 0) {
        var ix = pathOnly.indexOf('/web/static/');
        var tail = pathOnly.substring(ix + 1).replace(/^\/+/, '');
        if (tail && looksLikeProjectRelativePath(tail)) return tail;
    }
    if (isSame) {
        var mapped = pathnameToProjectRel(pathOnly);
        if (mapped) return mapped;
    }
    if (isDownloadRoutePath(pathOnly)) {
        var dq = tryQueryParams(isSame);
        if (dq) return dq;
        var m = /[?&](?:file_path|filepath)=([^&'#]+)/i.exec(abs);
        if (m) {
            var legacy = decodeUrlQueryParam(m[1]);
            if (legacy) return legacy;
        }
    }
    return '';
}

/** 站点 /static/...（挂载自 web/static）→ 项目相对路径 web/static/...；看板娘 /static/mascot 不当作用户附件卡片 */
function webStaticPathFromHref(href) {
    if (!href) return '';
    var pathOnly = href.trim();
    try {
        if (/^https?:\/\//i.test(pathOnly)) {
            var u = new URL(pathOnly, typeof window !== 'undefined' && window.location ? window.location.href : 'https://example.com/');
            pathOnly = u.pathname || '';
        }
    } catch (e) {
        return '';
    }
    if (pathOnly.indexOf('/static/') !== 0) return '';
    if (pathOnly.indexOf('/static/mascot/') === 0) return '';
    return ('web' + pathOnly).replace(/\/{2,}/g, '/');
}

function fileExtFromName(name) {
    if (!name || name.indexOf('.') < 0) return '';
    var p = name.split('.').pop();
    return (p || '').toLowerCase();
}

/**
 * 无路径后缀的常见「图片直链」站点（如 picsum / placeholder），用于 Markdown 里裸 href 也能走图片预览。
 * @param {URL} u
 * @returns {string} 用于 RICH_PREVIEW_IMAGE_EXT 的扩展名键（jpg/png 等），无法判断则 ''
 */
function guessImageExtFromKnownHosts(u) {
    var h = (u.hostname || '').toLowerCase();
    var p = (u.pathname || '').replace(/\/+$/, '');
    if (h.endsWith('picsum.photos')) {
        if (
            p.indexOf('/id/') === 0 ||
            /\/seed\//i.test(p) ||
            /\/\d{1,4}\/\d{1,4}$/.test(p) ||
            /^\/\d+$/.test(p) ||
            /^\/\d+\/\d+$/.test(p)
        ) {
            return 'jpg';
        }
    }
    if (h === 'placehold.co' || h.indexOf('via.placeholder.com') >= 0 || h.indexOf('dummyimage.com') >= 0) {
        return 'png';
    }
    if (
        h.indexOf('placekitten') >= 0 ||
        h.indexOf('loremflickr.com') >= 0 ||
        h.indexOf('fillmurray.com') >= 0 ||
        h.indexOf('placebear.com') >= 0
    ) {
        return 'jpg';
    }
    if (h === 'images.unsplash.com' || h === 'source.unsplash.com' || h.endsWith('.unsplash.com')) {
        return 'jpg';
    }
    if (h.indexOf('cloudinary.com') >= 0 && p.indexOf('/image/upload/') >= 0) {
        return 'jpg';
    }
    return '';
}

/**
 * 解析可增强预览的链接：同源 /api/download、/static/、带扩展名的 http(s) 直链，及常见无后缀图片 URL。
 * @returns {{ absUrl: string, displayName: string, ext: string, filePath: string } | null}
 */
function parseRichFileLink(href) {
    if (!href || /^(mailto:|javascript:)/i.test(href)) return null;
    var canonical = resolveAndNormalizeFileUrl(href);
    var filePath = parseDownloadFilePathFromHref(canonical);
    var absUrl = canonical;
    var displayName = '';
    var ext = '';
    if (filePath) {
        displayName = filePath.split('/').pop() || filePath;
        ext = fileExtFromName(displayName);
        if (!ext) {
            ext = 'file';
        }
    } else {
        var wsp = webStaticPathFromHref(canonical);
        if (wsp) {
            filePath = wsp;
            displayName = wsp.split('/').pop() || wsp;
            ext = fileExtFromName(displayName);
            if (!ext) {
                ext = 'file';
            }
        } else if (/^https?:\/\//i.test(canonical)) {
            try {
                var u = new URL(canonical);
                var mh = (u.hostname || '').toLowerCase();
                var mp = u.pathname || '';
                if (mh === 'mermaid.ink' && (mp.indexOf('/img/') === 0 || mp.indexOf('/svg/') === 0)) {
                    var norm = normalizeMermaidInkUrlString(canonical);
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
                var lastSeg = mp.split('/').filter(Boolean).pop() || '';
                displayName = lastSeg;
                ext = fileExtFromName(lastSeg);
                if (!ext) {
                    ext = guessImageExtFromKnownHosts(u);
                    if (ext) {
                        var seedM = mp.match(/\/seed\/([^/?#]+)/i);
                        displayName = seedM
                            ? seedM[1] + ' · 图'
                            : (mh.replace(/^www\./, '') || '图片') + ' · 预览';
                    }
                }
                if (!ext) return null;
                if (RICH_PREVIEW_SKIP_EXT[ext]) return null;
            } catch (e) {
                return null;
            }
        } else {
            return null;
        }
    }
    if (!ext) return null;
    return { absUrl: absUrl, displayName: displayName, ext: ext, filePath: filePath || '' };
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
    if (ext === 'file') return { cls: 'fa-file', tone: 'generic' };
    if (ext === 'md' || ext === 'txt') return { cls: 'fa-file-alt', tone: 'generic' };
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
 * Markdown 生成的内联 <img>（含 mermaid.ink、同源 /static/）：规范化 URL、referrer、超长降级；
 * mermaid /svg/ 在 <img> 加载失败时用 iframe 回退（部分环境下外链 SVG 作 img 会失败）。
 */
function processAssistantInlineImages(root) {
    if (!root || !root.querySelectorAll) return;
    var origin = getPageOrigin();
    var list = Array.prototype.slice.call(root.querySelectorAll('img[src]'));
    for (var i = 0; i < list.length; i++) {
        var img = list[i];
        if (img.closest('pre, code, .file-preview-rich')) continue;
        var src = (img.getAttribute('src') || '').trim();
        if (!src) continue;

        if (/mermaid\.ink/i.test(src)) {
            var norm = normalizeMermaidInkUrlString(src);
            if (norm.length > MERMAID_INK_MAX_SRC_LEN) {
                var wrapLong = document.createElement('div');
                wrapLong.className = 'file-preview-rich file-preview-rich--mermaid-too-long';
                wrapLong.innerHTML =
                    '<p class="file-preview-hint">' +
                    'Mermaid 预览链接过长，在线服务通常会拒绝（400/414）。请使用正文中的 <code>```mermaid</code> 源码到 ' +
                    '<a href="https://mermaid.live" target="_blank" rel="noopener noreferrer">mermaid.live</a> 渲染，或' +
                    '<a href="' +
                    escapeHtml(norm) +
                    '" target="_blank" rel="noopener noreferrer">尝试打开原链接</a>。</p>';
                img.parentNode.replaceChild(wrapLong, img);
                continue;
            }
            if (norm !== src) img.setAttribute('src', norm);
            img.setAttribute('referrerpolicy', 'no-referrer');
            img.setAttribute('loading', 'lazy');
            img.setAttribute('decoding', 'async');
            img.classList.add('msg-inline-mermaid-img');
            var isSvgPath = /mermaid\.ink\/svg\//i.test(norm);
            (function (imgEl, url, svgFallback) {
                imgEl.addEventListener(
                    'error',
                    function onMermaidImgErr() {
                        imgEl.removeEventListener('error', onMermaidImgErr);
                        if (!svgFallback || !imgEl.parentNode) return;
                        var holder = document.createElement('div');
                        holder.className = 'file-preview-rich file-preview-rich--mermaid-iframe-fallback';
                        var ifr = document.createElement('iframe');
                        ifr.className = 'file-preview-mermaid-svg-iframe';
                        ifr.setAttribute('title', 'Mermaid 图');
                        ifr.setAttribute('loading', 'lazy');
                        ifr.referrerPolicy = 'no-referrer';
                        ifr.src = url;
                        holder.appendChild(ifr);
                        var openRow = document.createElement('div');
                        openRow.className = 'file-preview-actions';
                        openRow.innerHTML =
                            '<a class="file-preview-download" href="' +
                            escapeHtml(url) +
                            '" target="_blank" rel="noopener noreferrer"><i class="fas fa-up-right-from-square"></i> 新窗口打开 SVG</a>';
                        holder.appendChild(openRow);
                        imgEl.parentNode.replaceChild(holder, imgEl);
                    },
                    { once: true }
                );
            })(img, norm, isSvgPath);
            continue;
        }

        if (/^https?:\/\//i.test(src) && !/mermaid\.ink/i.test(src)) {
            var nInline = normalizeFileUrl(src);
            if (nInline !== src) {
                img.setAttribute('src', nInline);
                src = nInline;
            }
            try {
                var uImg = new URL(src);
                if (guessImageExtFromKnownHosts(uImg)) {
                    img.setAttribute('referrerpolicy', 'no-referrer');
                    img.classList.add('msg-inline-external-img');
                }
            } catch (e) { /* ignore */ }
        }

        if (src.indexOf('/') === 0 && origin) {
            img.setAttribute('src', origin + src);
            img.setAttribute('referrerpolicy', 'no-referrer');
        }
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
        var href = resolveAndNormalizeFileUrl(a.getAttribute('href') || '');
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
                '<img src="' + escapeHtml(abs) + '" alt="' + safeName + '" loading="lazy" decoding="async" referrerpolicy="no-referrer"/>' +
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
    processAssistantInlineImages(root);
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

/** 显示/隐藏停止按钮，并同步 .chat-input-area--with-stop（把停止栏收进输入区 padding，避免负 top 压到消息区） */
function setStopBarVisible(visible) {
    if (!stopBar) return;
    stopBar.style.display = visible ? 'flex' : 'none';
    var area = stopBar.closest('.chat-input-area');
    if (area) area.classList.toggle('chat-input-area--with-stop', !!visible);
}

/** 是否正在流式响应；为 true 时禁止发送新消息，仅允许点击停止 */
let isStreaming = false;
/** 用于中止当前 /api/chat 请求 */
let streamAbortController = null;
/** 是否已完成 API 配置；未配置时禁止发送消息 */
let apiConfigOk = false;

/** 对话窗口上下文展示用字数上限（与进度条、提示文案一致） */
const HISTORY_CONTEXT_MAX_CHARS = 20000;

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

/** 按占用比例 0–100 返回进度条填充色（绿→黄→橙→红，随字数连续变化） */
function contextLengthFillColor(pct) {
    var t = Math.min(100, Math.max(0, pct)) / 100;
    var h = 142 * (1 - t);
    var s = 72 + 22 * t;
    var l = 46 - 10 * t;
    return 'hsl(' + h.toFixed(1) + ', ' + s.toFixed(0) + '%, ' + l.toFixed(0) + '%)';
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
    fill.style.background = contextLengthFillColor(pct);
    fill.style.boxShadow = pct >= 70 ? '0 0 10px ' + contextLengthFillColor(pct) : 'none';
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

/**
 * 拉取并渲染顶栏 Tokens 用量列表（摘要）；发送消息结束后会再次刷新。
 */
async function refreshTokenRunsLog() {
    const list = document.getElementById('tokensLogList');
    if (!list) return;
    try {
        const q = new URLSearchParams({ limit: '50' });
        if (sessionId) q.set('session_id', sessionId);
        const res = await fetch('/api/token_runs?' + q.toString());
        if (!res.ok) throw new Error('bad');
        const data = await res.json();
        const runs = data.runs || [];
        if (!runs.length) {
            list.innerHTML =
                '<div class="tokens-log-empty">暂无记录。在当前对话中发送消息后，会显示本会话的 Token 用量（按会话保存，删除对话即清除）。</div>';
            return;
        }
        list.innerHTML = '';
        runs.forEach(function (r) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'tokens-log-item';
            const rid = r.run_id;
            const t = r.started_at ? new Date(r.started_at) : null;
            const timeStr = t && !isNaN(t.getTime()) ? t.toLocaleString() : (r.started_at || '—');
            const tot = r.totals && r.totals.total_tokens != null ? r.totals.total_tokens : 0;
            const cnt = r.steps_count != null ? r.steps_count : 0;
            const prev = (r.user_preview || '').trim() || '（无预览）';
            const mode = (r.mode || '').toUpperCase();
            btn.innerHTML =
                '<div class="tokens-log-item-time">' +
                escapeHtml(timeStr) +
                '</div>' +
                '<div class="tokens-log-item-main">' +
                '<span class="tokens-log-item-tokens">' +
                tot.toLocaleString() +
                ' tokens</span>' +
                '<span style="font-size:0.72rem;color:var(--text-muted)">' +
                cnt +
                ' 次调用</span>' +
                '</div>' +
                '<div class="tokens-log-item-preview">' +
                escapeHtml(prev) +
                '</div>' +
                (mode
                    ? '<div class="tokens-log-item-meta">模式 ' + escapeHtml(mode) + '</div>'
                    : '');
            btn.addEventListener('click', function (e) {
                e.stopPropagation();
                openTokensDetailModal(rid);
            });
            list.appendChild(btn);
        });
    } catch (e) {
        console.error('token runs', e);
        list.innerHTML = '<div class="tokens-log-empty">加载失败</div>';
    }
}

async function openTokensDetailModal(runId) {
    const modal = document.getElementById('tokensLogDetailModal');
    const body = document.getElementById('tokensLogDetailBody');
    if (!modal || !body || !runId) return;
    body.innerHTML = '<div class="tokens-log-empty">加载中…</div>';
    modal.style.display = 'flex';
    try {
        const res = await fetch('/api/token_runs/' + encodeURIComponent(runId));
        if (!res.ok) throw new Error('not found');
        const d = await res.json();
        const totals = d.totals || {};
        const steps = d.steps || [];
        let html = '<div class="tokens-detail-summary">';
        html +=
            '<div class="tokens-detail-summary-row"><span class="tokens-detail-summary-label">开始时间</span>' +
            escapeHtml(d.started_at || '—') +
            '</div>';
        html +=
            '<div class="tokens-detail-summary-row"><span class="tokens-detail-summary-label">模式</span>' +
            escapeHtml((d.mode || '').toUpperCase() || '—') +
            '</div>';
        html +=
            '<div class="tokens-detail-summary-row"><span class="tokens-detail-summary-label">用户输入</span>' +
            escapeHtml((d.user_preview || '').trim() || '—') +
            '</div>';
        html +=
            '<div class="tokens-detail-summary-row"><span class="tokens-detail-summary-label">合计</span> prompt ' +
            (totals.prompt_tokens || 0).toLocaleString() +
            ' · completion ' +
            (totals.completion_tokens || 0).toLocaleString() +
            ' · total <strong>' +
            (totals.total_tokens || 0).toLocaleString() +
            '</strong></div>';
        html += '</div>';
        html += '<div class="tokens-detail-steps-title">调用顺序（每步：模块 / 模型）</div>';
        if (!steps.length) {
            html += '<div class="tokens-log-empty">本轮无模型用量记录（或未返回 usage）。</div>';
        } else {
            steps.forEach(function (s) {
                html += '<div class="tokens-detail-step">';
                html += '<div class="tokens-detail-step-head">';
                html += '<span class="tokens-detail-step-idx">#' + s.index + '</span>';
                html +=
                    '<span class="tokens-detail-step-agent">' + escapeHtml(s.agent_label || '') + '</span>';
                html +=
                    '<span class="tokens-detail-step-model">' + escapeHtml(s.model || '') + '</span>';
                html += '</div>';
                html +=
                    '<div class="tokens-detail-step-caller">' + escapeHtml(s.caller || '') + '</div>';
                html += '<div class="tokens-detail-step-meta">';
                html += '<span>类型 <strong>' + escapeHtml(s.call_type || '') + '</strong></span>';
                html += '<span>时间 ' + escapeHtml(s.time || '') + '</span>';
                html +=
                    '<span>prompt <strong>' + (s.prompt_tokens || 0).toLocaleString() + '</strong></span>';
                html +=
                    '<span>completion <strong>' +
                    (s.completion_tokens || 0).toLocaleString() +
                    '</strong></span>';
                html +=
                    '<span>total <strong>' + (s.total_tokens || 0).toLocaleString() + '</strong></span>';
                html += '</div></div>';
            });
        }
        body.innerHTML = html;
    } catch (e) {
        body.innerHTML = '<div class="tokens-log-empty">加载失败</div>';
    }
}

function setupTokenRunsLog() {
    const btn = document.getElementById('tokensLogBtn');
    const pop = document.getElementById('tokensLogPopover');
    const closeBtn = document.getElementById('tokensLogPopoverClose');
    const closeDetail = document.getElementById('closeTokensLogDetailBtn');
    const detailModal = document.getElementById('tokensLogDetailModal');
    if (!btn || !pop) return;
    btn.addEventListener('click', function (e) {
        e.stopPropagation();
        if (pop.hasAttribute('hidden')) {
            pop.removeAttribute('hidden');
            btn.setAttribute('aria-expanded', 'true');
            refreshTokenRunsLog();
        } else {
            pop.setAttribute('hidden', '');
            btn.setAttribute('aria-expanded', 'false');
        }
    });
    if (closeBtn) {
        closeBtn.addEventListener('click', function () {
            pop.setAttribute('hidden', '');
            btn.setAttribute('aria-expanded', 'false');
        });
    }
    if (closeDetail && detailModal) {
        closeDetail.addEventListener('click', function () {
            detailModal.style.display = 'none';
        });
    }
    if (detailModal) {
        detailModal.addEventListener('click', function (e) {
            if (e.target === detailModal) detailModal.style.display = 'none';
        });
    }
    document.addEventListener('click', function (e) {
        if (!pop || pop.hasAttribute('hidden')) return;
        if (e.target.closest && e.target.closest('.tokens-log-wrap')) return;
        pop.setAttribute('hidden', '');
        btn.setAttribute('aria-expanded', 'false');
    });
}

document.addEventListener('DOMContentLoaded', () => {
    loadProfile();
    loadSessions(); // Load history
    setupEventListeners();
    setupTokenRunsLog();
    checkApiKeyConfig();
    updateContextLengthUI();
});

function _sessionSource(s) {
    if (s.source === 'feishu') return 'feishu';
    if (s.id && String(s.id).startsWith('feishu_')) return 'feishu';
    return 'web';
}

/** 侧栏 Token 数字简短展示 */
function formatTokenShort(n) {
    var x = Number(n) || 0;
    if (x >= 1000000) return (x / 1000000).toFixed(1) + 'M';
    if (x >= 1000) return (x / 1000).toFixed(1) + 'k';
    return String(x);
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
        var tokLine = '';
        var tr = typeof s.token_run_count === 'number' ? s.token_run_count : 0;
        var tt = typeof s.token_total === 'number' ? s.token_total : 0;
        if (tr > 0 || tt > 0) {
            tokLine =
                '<div class="history-tokens" title="本会话累计 Token（网页与飞书共用存储）">' +
                '<i class="fas fa-coins" aria-hidden="true"></i> ' +
                formatTokenShort(tt) +
                ' tokens · ' +
                tr +
                ' 轮</div>';
        }
        item.innerHTML =
            '<div class="history-title">' +
            (s.title || '对话') +
            '</div>' +
            '<div class="history-time">' +
            timeStr +
            '</div>' +
            tokLine +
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
        refreshTokenRunsLog();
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
    chatInput.addEventListener('paste', function (e) {
        const files = getClipboardFiles(e);
        if (!files.length) return;
        e.preventDefault();
        uploadFileFromFile(files[0]);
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
            mascotDrawerSelectCloseAll();
        }
    };

    document.getElementById('settingsTriggerBtn').addEventListener('click', () => {
        settingsModal.style.display = 'flex';
        switchSettingsTab('api');
        requestAnimationFrame(() => requestAnimationFrame(() => updateSettingsTabSlider()));
        showSettingsLoading(true);
        Promise.all([loadConfig(), loadApiKeyConfig(), loadSkillsPanel(), loadMascotSettings()]).finally(() => showSettingsLoading(false));
    });

    const appContainer = document.getElementById('appContainer');
    const sidebarToggleBtn = document.getElementById('sidebarToggleBtn');
    if (appContainer && sidebarToggleBtn) {
        const sidebarToggleIcon = sidebarToggleBtn.querySelector('i');
        function syncSidebarToggleUi() {
            var collapsed = appContainer.classList.contains('sidebar-collapsed');
            sidebarToggleBtn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
            sidebarToggleBtn.title = collapsed ? '展开侧栏' : '收起侧栏';
            if (sidebarToggleIcon) {
                sidebarToggleIcon.className = 'fas ' + (collapsed ? 'fa-chevron-right' : 'fa-chevron-left');
            }
        }
        sidebarToggleBtn.addEventListener('click', function () {
            appContainer.classList.toggle('sidebar-collapsed');
            syncSidebarToggleUi();
        });
        syncSidebarToggleUi();
    }
    
    // Tab Switching
    document.querySelectorAll('.settings-tab-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            switchSettingsTab(btn.dataset.tab);
        });
    });

    document.getElementById('closeSettingsBtn').addEventListener('click', () => {
        settingsModal.style.display = 'none';
        mascotDrawerSelectCloseAll();
    });
    document.getElementById('settingsForm').addEventListener('submit', saveConfig);
    document.getElementById('saveApiConfigBtn').addEventListener('click', saveApiConfig);
    const saveFeishuBtn = document.getElementById('saveFeishuConfigBtn');
    if (saveFeishuBtn) saveFeishuBtn.addEventListener('click', saveFeishuConfig);
    bindMascotSettingsUi();
    bindMascotNameModal();
    bindMascotAddCharModal();
    bindMascotModelZipUpload();
    bindMascotModelFolderUpload();
    mascotDrawerSelectInit();
    initToolsCmdDirTreeUi();
    bindSkillPendingUi();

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
        Promise.all([loadConfig(), loadApiKeyConfig(), loadSkillsPanel(), loadMascotSettings()]).finally(() => showSettingsLoading(false));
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
                            setStopBarVisible(false);
                            setInputsDisabled(false);
                            planAskInput.disabled = false;
                            planAskSubmit.disabled = false;
                            planAskSubmit.textContent = '发送';
                            loadSessions();
                            refreshTokenRunsLog();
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
                                    } else if (d.type === 'skill_tool_result' || d.type === 'tool_result' || d.type === 'sc_tool_result') {
                                        var searchRoot = getContStepDetailEl();
                                        if (searchRoot && typeof renderLog === 'function') {
                                            var resArgs = d.args || [];
                                            var toolNameForMatch = resArgs[0] != null ? String(resArgs[0]) : '';
                                            var resultStr = resArgs[1] != null ? String(resArgs[1]) : '';
                                            if (d.type === 'sc_tool_result') {
                                                toolNameForMatch = resArgs[1] != null ? String(resArgs[1]) : '';
                                                resultStr = resArgs[2] != null ? String(resArgs[2]) : '';
                                            }
                                            var resultHtml = (typeof formatToolResultRichHtml === 'function')
                                                ? formatToolResultRichHtml(resultStr)
                                                : (typeof escapeHtml !== 'undefined' ? escapeHtml(resultStr) : resultStr);
                                            var targetStep = null;
                                            if (d.type === 'sc_tool_result') {
                                                var rkMatch = resArgs[0] != null ? String(resArgs[0]) : '';
                                                var scSteps = searchRoot.querySelectorAll('.thinking-step-sc-tool');
                                                for (var si = scSteps.length - 1; si >= 0; si--) {
                                                    if ((scSteps[si].getAttribute('data-sc-role') || '') === rkMatch &&
                                                        (scSteps[si].getAttribute('data-tool-name') || '') === toolNameForMatch &&
                                                        !scSteps[si].querySelector('.sc-tool-result')) {
                                                        targetStep = scSteps[si];
                                                        break;
                                                    }
                                                }
                                            } else {
                                                var steps = searchRoot.querySelectorAll('.thinking-step-tool');
                                                if (d.type === 'skill_tool_result') {
                                                    for (var si2 = steps.length - 1; si2 >= 0; si2--) {
                                                        if (!steps[si2].querySelector('.tool-call-result')) { targetStep = steps[si2]; break; }
                                                    }
                                                } else {
                                                    for (var sj = 0; sj < steps.length; sj++) {
                                                        if ((steps[sj].getAttribute('data-tool-name') || '') === toolNameForMatch && !steps[sj].querySelector('.tool-call-result')) {
                                                            targetStep = steps[sj]; break;
                                                        }
                                                    }
                                                }
                                            }
                                            if (targetStep) {
                                                var iconEl = targetStep.querySelector('.thinking-step-icon');
                                                if (iconEl) { iconEl.className = 'thinking-step-icon thinking-step-status-done'; iconEl.innerHTML = '<i class="fas fa-check"></i>'; }
                                                var detailEl = d.type === 'sc_tool_result'
                                                    ? targetStep.querySelector('.sc-tool-call-detail')
                                                    : targetStep.querySelector('.tool-call-detail');
                                                if (detailEl) {
                                                    if (detailEl.classList && !detailEl.classList.contains('tool-io-rich')) {
                                                        detailEl.classList.add('tool-io-rich');
                                                    }
                                                    var lbl = d.type === 'sc_tool_result' ? '输出（返回）' : '调用结果';
                                                    detailEl.insertAdjacentHTML('beforeend', '<div class="tool-call-detail-label" style="margin-top:10px;">' + lbl + '</div><div class="tool-call-result' + (d.type === 'sc_tool_result' ? ' sc-tool-result' : '') + '">' + resultHtml + '</div>');
                                                }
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
                                            if (d.type === 'skill_tool' || d.type === 'tool' || d.type === 'sc_tool') logObj.result = null;
                                            var logHtml = renderLog(logObj, contDetailSubIndex);
                                            contStepDetailEl.insertAdjacentHTML('beforeend', logHtml);
                                            if (typeof normalizeScLlmRoundIcons === 'function') normalizeScLlmRoundIcons(contStepDetailEl);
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

    if (tabId !== 'mascot') {
        mascotDrawerSelectCloseAll();
    }

    /* 每次进入「工具」标签都重新请求目录树，保证与磁盘一致（勾选允许目录前即是最新快照） */
    if (tabId === 'tools') {
        ensureProjectFolderTreeLoaded(true);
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
    if (document.getElementById('feishuHistoryMessageCount')) {
        const n = parseInt(feishu.history_message_count, 10);
        document.getElementById('feishuHistoryMessageCount').value = Number.isFinite(n) && n >= 1 ? String(Math.min(50, n)) : '3';
    }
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

/**
 * 从表单读取当前三组配置，用于与预设逐字段对比。
 * api_key 为空串时表示用户未重新输入（placeholder "留空不修改"），
 * 对比时需要特殊处理：若当前值为空则视为"未改动"，跳过比较。
 */
function getCurrentConfigFromForm() {
    return {
        main: {
            model: (document.getElementById('mainModel').value || '').trim(),
            api_key: (document.getElementById('mainApiKey').value || '').trim(),
            base_url: (document.getElementById('mainBaseUrl').value || '').trim()
        },
        fast: {
            model: (document.getElementById('fastModel').value || '').trim(),
            api_key: (document.getElementById('fastApiKey').value || '').trim(),
            base_url: (document.getElementById('fastBaseUrl').value || '').trim()
        },
        simple: {
            model: (document.getElementById('simpleModel').value || '').trim(),
            api_key: (document.getElementById('simpleApiKey').value || '').trim(),
            base_url: (document.getElementById('simpleBaseUrl').value || '').trim()
        }
    };
}

/**
 * 将当前表单配置与所有已有预设逐一对比。
 * 对比字段：main/fast/simple 的 model、api_key、base_url 共 9 个字段。
 * api_key 输入框为空时视为"未修改"，跳过该字段比较。
 * 返回 null 表示当前配置与所有预设都不同（可以保存新预设），
 * 否则返回冲突的预设对象。
 */
function findConflictingPreset(current, presets) {
    if (!Array.isArray(presets) || presets.length === 0) return null;
    var blocks = ['main', 'fast', 'simple'];
    var fields = ['model', 'api_key', 'base_url'];
    for (var i = 0; i < presets.length; i++) {
        var p = presets[i];
        var hasDiff = false;
        for (var bi = 0; bi < blocks.length && !hasDiff; bi++) {
            var blk = blocks[bi];
            var cur = current[blk] || {};
            var pre = p[blk] || {};
            for (var fi = 0; fi < fields.length; fi++) {
                var f = fields[fi];
                var curVal = (cur[f] || '').trim();
                var preVal = (pre[f] || '').trim();
                if (f === 'api_key' && curVal === '') continue;
                if (curVal !== preVal) { hasDiff = true; break; }
            }
        }
        if (!hasDiff) return p;
    }
    return null;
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
    const feishu = (currentApiKeyConfig && currentApiKeyConfig.feishu) ? { ...currentApiKeyConfig.feishu } : { enabled: false, app_id: '', app_secret: '', agent_chat_url: '', history_message_count: 3 };
    const currentPresetId = document.getElementById('globalPresetSelect') ? document.getElementById('globalPresetSelect').value.trim() : '';
    const presets = (currentApiKeyConfig && currentApiKeyConfig.presets) ? currentApiKeyConfig.presets.map(p => ({
        id: p.id, name: p.name, main: p.main || {}, fast: p.fast || {}, simple: p.simple || {}
    })) : [];
    const payload = { main, fast, simple, feishu, presets, current_preset_id: currentPresetId || null };

    const nameInput = document.getElementById('newPresetName');
    const presetName = (nameInput && nameInput.value) ? nameInput.value.trim() : '';
    let addPreset = false;
    if (presetName) {
        const existingPresets = currentApiKeyConfig && currentApiKeyConfig.presets ? currentApiKeyConfig.presets : [];
        const currentCfg = getCurrentConfigFromForm();
        const conflict = findConflictingPreset(currentCfg, existingPresets);
        if (conflict) {
            alert('已有预设冲突：「' + (conflict.name || conflict.id) + '」与当前配置完全一致，无需重复保存。已保存 API 配置，未新增预设。');
        } else {
            const nameExists = existingPresets.some(function (p) { return (p.name || '').trim() === presetName; });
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
/** 根据当前填写的 base_url + api_key 获取可用模型列表，填充到对应 block 的 model 输入框（转为下拉） */
async function fetchModelsForBlock(block) {
    const baseUrlEl = document.getElementById(block + 'BaseUrl');
    const apiKeyEl = document.getElementById(block + 'ApiKey');
    const modelEl = document.getElementById(block + 'Model');
    const fetchBtn = document.querySelector('.fetch-models-btn[data-block="' + block + '"]');
    if (!baseUrlEl || !apiKeyEl || !modelEl) return;

    const base_url = (baseUrlEl.value || '').trim();
    const api_key = (apiKeyEl.value || '').trim();
    if (!base_url) {
        alert('请先填写「基础 URL」再获取模型列表');
        return;
    }

    const origText = fetchBtn ? fetchBtn.innerHTML : '';
    if (fetchBtn) {
        fetchBtn.disabled = true;
        fetchBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 获取中…';
    }

    try {
        const res = await fetch('/api/fetch_models', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ base_url: base_url, api_key: api_key, block: block })
        });
        const data = await res.json();
        if (!res.ok || !data.models || !data.models.length) {
            alert(data.error || '未获取到任何模型，请检查 URL 和密钥是否正确');
            return;
        }
        const models = data.models;
        const currentVal = (modelEl.value || '').trim();

        // 替换 input 为 select（或更新已有 select）
        let selectEl = document.getElementById(block + 'ModelSelect');
        if (!selectEl) {
            selectEl = document.createElement('select');
            selectEl.id = block + 'ModelSelect';
            selectEl.className = 'model-select-dropdown';
            // 与原 input 同步值
            selectEl.addEventListener('change', function () {
                modelEl.value = this.value;
            });
            modelEl.parentNode.insertBefore(selectEl, modelEl.nextSibling);
        }
        selectEl.innerHTML = '<option value="">-- 选择模型 --</option>';
        let matched = false;
        models.forEach(function (m) {
            const opt = document.createElement('option');
            opt.value = m;
            opt.textContent = m;
            if (m === currentVal) {
                opt.selected = true;
                matched = true;
            }
            selectEl.appendChild(opt);
        });
        // 如果当前值不在列表中，追加为自定义项
        if (currentVal && !matched) {
            const cust = document.createElement('option');
            cust.value = currentVal;
            cust.textContent = currentVal + ' (自定义)';
            cust.selected = true;
            selectEl.insertBefore(cust, selectEl.firstChild.nextSibling);
        }
        selectEl.style.display = 'block';
    } catch (e) {
        alert('获取模型列表失败: ' + (e.message || e));
    } finally {
        if (fetchBtn) {
            fetchBtn.disabled = false;
            fetchBtn.innerHTML = origText;
        }
    }
}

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

/** Web「Skill」页：上传需求与附件 → pending 目录，生成发给主助手的消息 */
async function submitSkillPending() {
    const descEl = document.getElementById('skillPendingDescription');
    const filesEl = document.getElementById('skillPendingFiles');
    const resultBox = document.getElementById('skillPendingResult');
    const msgEl = document.getElementById('skillPendingChatMessage');
    const btn = document.getElementById('skillPendingSubmitBtn');
    if (!descEl || !filesEl || !resultBox || !msgEl) return;
    const desc = (descEl.value || '').trim();
    const files = filesEl.files;
    if (!desc && (!files || files.length === 0)) {
        alert('请填写需求说明或选择至少一个附件');
        return;
    }
    const fd = new FormData();
    fd.append('description', desc);
    for (let i = 0; i < files.length; i++) {
        fd.append('files', files[i]);
    }
    if (btn) btn.disabled = true;
    try {
        const res = await fetch('/api/skill_constructor/pending', { method: 'POST', body: fd });
        const data = await res.json();
        if (!res.ok) {
            alert(data.error || '上传失败');
            return;
        }
        const meta = resultBox.querySelector('.skill-pending-meta');
        if (meta) {
            meta.textContent = '已保存到：' + (data.relative_dir || '') + '（request_id: ' + (data.request_id || '') + '）';
        }
        msgEl.value = data.chat_message || '';
        resultBox.style.display = 'block';
    } catch (e) {
        alert('网络错误: ' + (e && e.message ? e.message : String(e)));
    } finally {
        if (btn) btn.disabled = false;
    }
}

function updateSkillPendingFilesSummary() {
    const input = document.getElementById('skillPendingFiles');
    const summary = document.getElementById('skillPendingFilesSummary');
    const clearBtn = document.getElementById('skillPendingFilesClear');
    if (!input || !summary) return;
    const n = input.files ? input.files.length : 0;
    if (n === 0) {
        summary.textContent = '未选择文件';
        summary.classList.remove('skill-pending-files-summary--has');
        if (clearBtn) clearBtn.style.display = 'none';
        return;
    }
    const names = Array.from(input.files).map(function (f) { return f.name; });
    let text = '已选 ' + n + ' 个：' + names.join('、');
    if (text.length > 140) text = text.slice(0, 137) + '…';
    summary.textContent = text;
    summary.classList.add('skill-pending-files-summary--has');
    if (clearBtn) clearBtn.style.display = 'inline-flex';
}

function bindSkillPendingUi() {
    const filesInput = document.getElementById('skillPendingFiles');
    const filesBtn = document.getElementById('skillPendingFilesBtn');
    const filesClear = document.getElementById('skillPendingFilesClear');
    if (filesBtn && filesInput) {
        filesBtn.addEventListener('click', function () { filesInput.click(); });
    }
    if (filesInput) {
        filesInput.addEventListener('change', updateSkillPendingFilesSummary);
    }
    if (filesClear && filesInput) {
        filesClear.addEventListener('click', function () {
            filesInput.value = '';
            updateSkillPendingFilesSummary();
        });
    }
    const submitBtn = document.getElementById('skillPendingSubmitBtn');
    const copyBtn = document.getElementById('skillPendingCopyBtn');
    const fillBtn = document.getElementById('skillPendingFillChatBtn');
    if (submitBtn) submitBtn.addEventListener('click', submitSkillPending);
    if (copyBtn) copyBtn.addEventListener('click', function () {
        const ta = document.getElementById('skillPendingChatMessage');
        if (!ta || !ta.value) return;
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(ta.value).then(function () { alert('已复制到剪贴板'); }).catch(function () { alert('复制失败，请手动全选复制'); });
        } else {
            ta.select();
            try { document.execCommand('copy'); alert('已复制'); } catch (err) { alert('请手动复制'); }
        }
    });
    if (fillBtn) fillBtn.addEventListener('click', function () {
        const ta = document.getElementById('skillPendingChatMessage');
        const chatInput = document.getElementById('chatInput');
        const settingsModal = document.getElementById('settingsModal');
        if (ta && chatInput) {
            chatInput.value = ta.value;
            chatInput.style.height = 'auto';
            chatInput.style.height = Math.min(Math.max(chatInput.scrollHeight, 44), 220) + 'px';
            chatInput.focus();
        }
        if (settingsModal) settingsModal.style.display = 'none';
    });
}

/** 保存飞书配置（独立版块）：启用时服务端自动运行 bot */
async function saveFeishuConfig() {
    const enabled = !!(document.getElementById('feishuEnabled') && document.getElementById('feishuEnabled').checked);
    const app_id = (document.getElementById('feishuAppId') && document.getElementById('feishuAppId').value) ? document.getElementById('feishuAppId').value.trim() : '';
    const app_secret = (document.getElementById('feishuAppSecret') && document.getElementById('feishuAppSecret').value) ? document.getElementById('feishuAppSecret').value.trim() : '';
    const agent_chat_url = (document.getElementById('feishuAgentChatUrl') && document.getElementById('feishuAgentChatUrl').value) ? document.getElementById('feishuAgentChatUrl').value.trim() : '';
    let history_message_count = 3;
    const hmcEl = document.getElementById('feishuHistoryMessageCount');
    if (hmcEl && hmcEl.value !== '') {
        const p = parseInt(hmcEl.value, 10);
        if (Number.isFinite(p)) history_message_count = Math.max(1, Math.min(50, p));
    }
    if (enabled && (!app_id || !app_secret)) {
        alert('启用飞书机器人需填写 App ID 与 App Secret');
        return;
    }
    const payload = { enabled, app_id, app_secret, agent_chat_url, history_message_count };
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

/** 看板娘多角色草稿（与 /api/mascot_settings 同形） */
let mascotSettingsDraft = null;
/** 表单当前编辑的角色 id（与「角色管理」下拉一致）；切换前会先 commit 到该 id */
let mascotEditPrevId = null;
let mascotNameModalResolve = null;

/** 自建弹窗输入角色名称（替代 prompt）；resolve(string) 确定，resolve(null) 取消 */
function openMascotNameModal(opts) {
    opts = opts || {};
    return new Promise((resolve) => {
        const modal = document.getElementById('mascotNameModal');
        const input = document.getElementById('mascotNameModalInput');
        const title = document.getElementById('mascotNameModalTitle');
        const label = document.getElementById('mascotNameModalLabel');
        if (!modal || !input) {
            resolve(null);
            return;
        }
        mascotNameModalResolve = resolve;
        if (title) title.textContent = opts.title || '输入名称';
        if (label) label.textContent = opts.label || '角色名称';
        input.value = opts.defaultValue != null ? String(opts.defaultValue) : '';
        input.placeholder = opts.placeholder || '请输入名称';
        modal.style.display = 'flex';
        setTimeout(() => {
            input.focus();
            input.select();
        }, 10);
    });
}

function closeMascotNameModal(value) {
    const modal = document.getElementById('mascotNameModal');
    if (modal) modal.style.display = 'none';
    const fn = mascotNameModalResolve;
    mascotNameModalResolve = null;
    if (fn) fn(value);
}

function bindMascotNameModal() {
    const modal = document.getElementById('mascotNameModal');
    const input = document.getElementById('mascotNameModalInput');
    const ok = document.getElementById('mascotNameModalOk');
    const cancel = document.getElementById('mascotNameModalCancel');
    const close = document.getElementById('mascotNameModalClose');
    function onOk() {
        const v = input.value.trim();
        closeMascotNameModal(v);
    }
    function onCancel() {
        closeMascotNameModal(null);
    }
    if (ok) ok.addEventListener('click', onOk);
    if (cancel) cancel.addEventListener('click', onCancel);
    if (close) close.addEventListener('click', onCancel);
    if (modal) {
        modal.addEventListener('click', (e) => {
            if (e.target === modal) onCancel();
        });
    }
    if (input) {
        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                onOk();
            }
            if (e.key === 'Escape') {
                e.preventDefault();
                onCancel();
            }
        });
    }
}

/** 角色管理下拉的选项列表（含全部角色；新建入口强制输入名称后才写入列表） */
function _mascotManageList(draft) {
    return (draft && draft.characters) || [];
}

function _mascotParseLines(text) {
    return String(text || '')
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean);
}

function _mascotOpeningFromForm(raw) {
    const t = String(raw || '').trim();
    if (!t) return '';
    const lines = _mascotParseLines(t);
    if (lines.length <= 1) return lines[0] || '';
    return lines;
}

function _mascotOpeningToText(v) {
    if (v == null) return '';
    if (Array.isArray(v)) return v.join('\n');
    return String(v);
}

/** 下拉框展示用：仅取路径末段文件名 */
function _mascotShortModelPath(url) {
    if (!url) return '(无)';
    const u = String(url).replace(/\\/g, '/');
    const seg = u.split('/').filter(Boolean);
    return seg.length ? seg[seg.length - 1] : u;
}

var _mascotDrawerDocListenersBound = false;

function _mascotDrawerSelectWrap(sel) {
    return sel && sel.closest ? sel.closest('.mascot-drawer-select') : null;
}

/** 将抽屉面板对齐到触发按钮（fixed，避免被设置面板 overflow 裁切） */
function mascotDrawerSelectPosition(wrap) {
    if (!wrap) return;
    const trig = wrap.querySelector('.mascot-drawer-select__trigger');
    const panel = wrap.querySelector('.mascot-drawer-select__panel');
    if (!trig || !panel) return;
    const r = trig.getBoundingClientRect();
    panel.style.left = `${Math.round(r.left)}px`;
    panel.style.top = `${Math.round(r.bottom + 2)}px`;
    panel.style.width = `${Math.round(r.width)}px`;
}

function mascotDrawerSelectCloseAll() {
    document.querySelectorAll('#tab-mascot .mascot-drawer-select.open').forEach(function (w) {
        w.classList.remove('open');
        const t = w.querySelector('.mascot-drawer-select__trigger');
        if (t) t.setAttribute('aria-expanded', 'false');
    });
}

function mascotDrawerSelectSetOpen(wrap, open) {
    if (!wrap) return;
    if (open) {
        mascotDrawerSelectCloseAll();
        wrap.classList.add('open');
        const t = wrap.querySelector('.mascot-drawer-select__trigger');
        if (t) t.setAttribute('aria-expanded', 'true');
        mascotDrawerSelectPosition(wrap);
        requestAnimationFrame(function () {
            mascotDrawerSelectPosition(wrap);
        });
    } else {
        wrap.classList.remove('open');
        const tr = wrap.querySelector('.mascot-drawer-select__trigger');
        if (tr) tr.setAttribute('aria-expanded', 'false');
    }
}

/** 根据原生 select 的 options 刷新抽屉选项与触发条文案 */
function mascotDrawerSelectSync(selectOrId) {
    const sel = typeof selectOrId === 'string' ? document.getElementById(selectOrId) : selectOrId;
    if (!sel || !sel.options) return;
    const wrap = _mascotDrawerSelectWrap(sel);
    if (!wrap) return;
    const inner = wrap.querySelector('.mascot-drawer-select__inner');
    const valSpan = wrap.querySelector('.mascot-drawer-select__value');
    if (!inner || !valSpan) return;
    inner.innerHTML = '';
    const opts = sel.options;
    for (let i = 0; i < opts.length; i++) {
        const o = opts[i];
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'mascot-drawer-select__option';
        btn.setAttribute('role', 'option');
        btn.setAttribute('data-value', o.value);
        btn.textContent = o.textContent || o.value || '—';
        if (o.selected) btn.classList.add('is-selected');
        btn.setAttribute('aria-selected', o.selected ? 'true' : 'false');
        inner.appendChild(btn);
    }
    let lab = '—';
    if (sel.selectedIndex >= 0 && opts[sel.selectedIndex]) {
        lab = opts[sel.selectedIndex].textContent || opts[sel.selectedIndex].value || '—';
    }
    valSpan.textContent = lab;
}

/** 绑定抽屉交互（每个 .mascot-drawer-select 仅绑定一次） */
function mascotDrawerSelectInit() {
    document.querySelectorAll('#tab-mascot .mascot-drawer-select').forEach(function (wrap) {
        if (wrap.dataset.mascotDrawerBound) return;
        wrap.dataset.mascotDrawerBound = '1';
        const sel = wrap.querySelector('select.mascot-select-native');
        const trig = wrap.querySelector('.mascot-drawer-select__trigger');
        const inner = wrap.querySelector('.mascot-drawer-select__inner');
        if (!sel || !trig || !inner) return;
        trig.addEventListener('click', function (e) {
            e.stopPropagation();
            const nowOpen = wrap.classList.contains('open');
            mascotDrawerSelectSetOpen(wrap, !nowOpen);
        });
        inner.addEventListener('click', function (e) {
            const btn = e.target.closest('.mascot-drawer-select__option');
            if (!btn || !inner.contains(btn)) return;
            e.preventDefault();
            const v = btn.getAttribute('data-value');
            if (v === null) return;
            sel.value = v;
            sel.dispatchEvent(new Event('input', { bubbles: true }));
            sel.dispatchEvent(new Event('change', { bubbles: true }));
            mascotDrawerSelectSync(sel);
            mascotDrawerSelectSetOpen(wrap, false);
        });
    });
    if (!_mascotDrawerDocListenersBound) {
        _mascotDrawerDocListenersBound = true;
        document.addEventListener('mousedown', function (e) {
            const hit = e.target.closest && e.target.closest('#tab-mascot .mascot-drawer-select');
            if (!hit) mascotDrawerSelectCloseAll();
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') mascotDrawerSelectCloseAll();
        });
        window.addEventListener('resize', function () {
            document.querySelectorAll('#tab-mascot .mascot-drawer-select.open').forEach(mascotDrawerSelectPosition);
        });
        const scrollEl = document.querySelector('.settings-main-content');
        if (scrollEl) {
            scrollEl.addEventListener(
                'scroll',
                function () {
                    document.querySelectorAll('#tab-mascot .mascot-drawer-select.open').forEach(mascotDrawerSelectPosition);
                },
                true
            );
        }
    }
    mascotDrawerSelectSync('mascotManageSelect');
    mascotDrawerSelectSync('mascotModelSelect');
}

function populateMascotModelSelect(c) {
    const sel = document.getElementById('mascotModelSelect');
    if (!sel) return;
    let urls = [];
    if (Array.isArray(c.modelCandidates) && c.modelCandidates.length) {
        urls = c.modelCandidates.filter(Boolean);
    } else if (c.modelUrl) {
        urls = [c.modelUrl];
    }
    const applied = (c.modelUrl || '').trim();
    if (applied && !urls.some(function (u) {
        return u === applied;
    })) {
        urls = [applied].concat(urls);
    }
    if (!urls.length) {
        urls = [''];
    }
    sel.innerHTML = '';
    urls.forEach(function (url) {
        const opt = document.createElement('option');
        opt.value = url;
        opt.textContent = url ? _mascotShortModelPath(url) : '(无)';
        sel.appendChild(opt);
    });
    if (applied && urls.some(function (u) {
        return u === applied;
    })) {
        sel.value = applied;
    } else if (urls[0]) {
        sel.selectedIndex = 0;
    }
    mascotDrawerSelectSync(sel);
}

function commitMascotFormToDraft() {
    if (!mascotSettingsDraft || !mascotEditPrevId) return;
    const idx = mascotSettingsDraft.characters.findIndex((c) => c.id === mascotEditPrevId);
    if (idx < 0) return;
    const prev = mascotSettingsDraft.characters[idx];
    const b = {
        greetIntervalSecMin: parseFloat(document.getElementById('mascotGreetIntMin').value) || 12,
        greetIntervalSecMax: parseFloat(document.getElementById('mascotGreetIntMax').value) || 26,
        greetProbability: parseFloat(document.getElementById('mascotGreetProb').value) || 0.35,
        greetLines: _mascotParseLines(document.getElementById('mascotGreetLines').value),
        openingGreeting: _mascotOpeningFromForm(document.getElementById('mascotOpeningGreeting').value),
        openingGreetingDelayMs: parseInt(document.getElementById('mascotOpenDelayMs').value, 10) || 650,
        openingGreetingDurationSec: parseFloat(document.getElementById('mascotOpenDurSec').value) || 4.5,
        featureTips: _mascotParseLines(document.getElementById('mascotFeatureTips').value),
        featureTipDurationSec: parseFloat(document.getElementById('mascotFeatTipDurSec').value) || 3.5,
    };
    mascotSettingsDraft.characters[idx] = {
        id: mascotEditPrevId,
        name: (document.getElementById('mascotCharName').value || '').trim() || mascotEditPrevId,
        modelUrl: (prev.modelUrl || '').trim(),
        modelCandidates: Array.isArray(prev.modelCandidates) ? prev.modelCandidates.slice() : [],
        width: parseInt(document.getElementById('mascotWidth').value, 10) || 210,
        height: parseInt(document.getElementById('mascotHeight').value, 10) || 246,
        behavior: b,
    };
}

function fillMascotFormFromCharacter(c) {
    if (!c) return;
    const b = c.behavior || {};
    document.getElementById('mascotCharName').value = c.name || '';
    populateMascotModelSelect(c);
    document.getElementById('mascotWidth').value = c.width != null ? String(c.width) : '210';
    document.getElementById('mascotHeight').value = c.height != null ? String(c.height) : '246';
    document.getElementById('mascotOpeningGreeting').value = _mascotOpeningToText(b.openingGreeting);
    document.getElementById('mascotGreetLines').value = Array.isArray(b.greetLines) ? b.greetLines.join('\n') : '';
    document.getElementById('mascotFeatureTips').value = Array.isArray(b.featureTips) ? b.featureTips.join('\n') : '';
    document.getElementById('mascotOpenDelayMs').value = b.openingGreetingDelayMs != null ? String(b.openingGreetingDelayMs) : '650';
    document.getElementById('mascotOpenDurSec').value = b.openingGreetingDurationSec != null ? String(b.openingGreetingDurationSec) : '4.5';
    document.getElementById('mascotFeatTipDurSec').value = b.featureTipDurationSec != null ? String(b.featureTipDurationSec) : '3.5';
    document.getElementById('mascotGreetIntMin').value = b.greetIntervalSecMin != null ? String(b.greetIntervalSecMin) : '12';
    document.getElementById('mascotGreetIntMax').value = b.greetIntervalSecMax != null ? String(b.greetIntervalSecMax) : '26';
    document.getElementById('mascotGreetProb').value = b.greetProbability != null ? String(b.greetProbability) : '0.35';
}

function updateMascotCurrentUseBoard() {
    const d = mascotSettingsDraft;
    const nameEl = document.getElementById('mascotCurrentUseName');
    const idEl = document.getElementById('mascotCurrentUseId');
    if (!nameEl) return;
    if (!d || !d.characters || !d.characters.length) {
        nameEl.textContent = '—';
        if (idEl) idEl.textContent = '';
        return;
    }
    const a = d.characters.find((c) => c.id === d.activeId);
    if (!a) {
        nameEl.textContent = '—';
        if (idEl) idEl.textContent = '';
        return;
    }
    const nm = (a.name || '').trim();
    nameEl.textContent = nm || '未命名';
    if (idEl) idEl.textContent = a.id ? `ID: ${a.id}` : '';
}

function syncMascotManageSelect() {
    const draft = mascotSettingsDraft;
    if (!draft || !Array.isArray(draft.characters)) return;
    const sel = document.getElementById('mascotManageSelect');
    if (!sel) return;
    const list = _mascotManageList(draft);
    sel.innerHTML = '';
    list.forEach((c) => {
        const opt = document.createElement('option');
        opt.value = c.id;
        const nm = (c.name || '').trim();
        opt.textContent = nm ? `${nm} (${c.id})` : `未命名 (${c.id})`;
        sel.appendChild(opt);
    });
    let target = mascotEditPrevId;
    if (!list.some((x) => x.id === target)) {
        target = list[0] && list[0].id;
    }
    if (target) {
        sel.value = target;
        mascotEditPrevId = target;
    }
    mascotDrawerSelectSync(sel);
}

function syncMascotUi() {
    syncMascotManageSelect();
    updateMascotCurrentUseBoard();
}

async function loadMascotSettings() {
    try {
        const res = await fetch('/api/mascot_settings');
        if (!res.ok) throw new Error('bad');
        mascotSettingsDraft = await res.json();
        const draft = mascotSettingsDraft;
        const list = _mascotManageList(draft);
        const prefer = draft.activeId && list.some((x) => x.id === draft.activeId) ? draft.activeId : list[0] && list[0].id;
        mascotEditPrevId = prefer || (draft.characters[0] && draft.characters[0].id);
        syncMascotUi();
        const ch = draft.characters.find((c) => c.id === mascotEditPrevId);
        if (ch) fillMascotFormFromCharacter(ch);
    } catch (e) {
        console.error('loadMascotSettings', e);
    }
}

async function saveMascotSettings(opts) {
    opts = opts || {};
    const silent = opts.silent;
    /** 为 true 时不触发 Live2D 重载（例如上传 ZIP 前会先保存草稿，避免重复刷新） */
    const skipReload = opts.skipReload;
    commitMascotFormToDraft();
    const draft = mascotSettingsDraft;
    if (!draft || !draft.characters || !draft.characters.length) {
        alert('没有可保存的角色数据');
        return false;
    }
    const cur = draft.characters.find((c) => c.id === draft.activeId);
    if (!cur || !(cur.modelUrl || '').trim()) {
        alert('当前页面展示角色的模型 URL 不能为空。请在「选择角色」中选中该角色，填写 model3.json URL 后再保存或设为页面展示。');
        return false;
    }
    try {
        const res = await fetch('/api/mascot_settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(draft),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            alert(data.error || '保存失败');
            return false;
        }
        delete data.status;
        mascotSettingsDraft = data;
        syncMascotUi();
        const mid = document.getElementById('mascotManageSelect');
        if (mid && mid.value) {
            mascotEditPrevId = mid.value;
            const ch = mascotSettingsDraft.characters.find((c) => c.id === mascotEditPrevId);
            if (ch) fillMascotFormFromCharacter(ch);
        }
        if (!skipReload && window.sztuMascot && typeof window.sztuMascot.reload === 'function') {
            window.sztuMascot.reload();
        }
        if (!silent) alert('看板娘配置已保存');
        return true;
    } catch (e) {
        alert('错误: ' + e.message);
        return false;
    }
}

function bindMascotSettingsUi() {
    const sel = document.getElementById('mascotManageSelect');
    const addBtn = document.getElementById('mascotAddCharBtn');
    const dupBtn = document.getElementById('mascotDupCharBtn');
    const applyBtn = document.getElementById('mascotApplyActiveBtn');
    const delBtn = document.getElementById('mascotDelCharBtn');
    const saveBtn = document.getElementById('saveMascotSettingsBtn');
    if (!sel) return;

    sel.addEventListener('change', function () {
        commitMascotFormToDraft();
        mascotEditPrevId = this.value;
        const ch = mascotSettingsDraft && mascotSettingsDraft.characters.find((c) => c.id === mascotEditPrevId);
        if (ch) fillMascotFormFromCharacter(ch);
    });

    if (addBtn) {
        addBtn.addEventListener('click', function () {
            if (!mascotSettingsDraft) return;
            openMascotAddCharModal();
        });
    }
    if (dupBtn) {
        dupBtn.addEventListener('click', function () {
            if (!mascotSettingsDraft) return;
            commitMascotFormToDraft();
            const base = mascotSettingsDraft.characters.find((c) => c.id === mascotEditPrevId);
            if (!base) return;
            const defName = ((base.name || '').trim() || '角色') + ' 副本';
            openMascotNameModal({
                title: '复制角色',
                label: '新角色名称',
                placeholder: '请输入复制后的名称',
                defaultValue: defName,
            }).then(function (raw) {
                if (raw === null) return;
                const n = String(raw).trim();
                if (!n) {
                    alert('名称不能为空');
                    return;
                }
                const nid = 'char_' + Date.now();
                const copy = JSON.parse(JSON.stringify(base));
                copy.id = nid;
                copy.name = n;
                mascotSettingsDraft.characters.push(copy);
                mascotEditPrevId = nid;
                syncMascotUi();
                fillMascotFormFromCharacter(copy);
            });
        });
    }
    if (applyBtn) {
        applyBtn.addEventListener('click', function () {
            if (!mascotSettingsDraft) return;
            const mid = document.getElementById('mascotManageSelect');
            const id = mid && mid.value;
            if (!id) return;
            commitMascotFormToDraft();
            mascotSettingsDraft.activeId = id;
            updateMascotCurrentUseBoard();
            saveMascotSettings({ silent: true });
        });
    }
    if (delBtn) {
        delBtn.addEventListener('click', function () {
            if (!mascotSettingsDraft || mascotSettingsDraft.characters.length <= 1) {
                alert('至少保留一个角色');
                return;
            }
            const mid = document.getElementById('mascotManageSelect');
            const id = mid && mid.value;
            if (!id) return;
            commitMascotFormToDraft();
            mascotSettingsDraft.characters = mascotSettingsDraft.characters.filter((c) => c.id !== id);
            if (mascotSettingsDraft.activeId === id) {
                mascotSettingsDraft.activeId = mascotSettingsDraft.characters[0].id;
            }
            mascotEditPrevId = mascotSettingsDraft.characters[0].id;
            syncMascotUi();
            fillMascotFormFromCharacter(
                mascotSettingsDraft.characters.find((c) => c.id === mascotEditPrevId) || mascotSettingsDraft.characters[0]
            );
        });
    }
    if (saveBtn) saveBtn.addEventListener('click', function () { saveMascotSettings({ silent: false }); });

    const applyModelBtn = document.getElementById('mascotApplyModelBtn');
    if (applyModelBtn) {
        applyModelBtn.addEventListener('click', function () {
            applyMascotModelSelection();
        });
    }
}

function openMascotAddCharModal() {
    const modal = document.getElementById('mascotAddCharModal');
    const nameIn = document.getElementById('mascotAddCharName');
    const folderIn = document.getElementById('mascotAddCharFolderInput');
    if (!modal || !nameIn) return;
    nameIn.value = '';
    if (folderIn) folderIn.value = '';
    modal.style.display = 'flex';
    setTimeout(function () {
        nameIn.focus();
    }, 10);
}

function closeMascotAddCharModal() {
    const modal = document.getElementById('mascotAddCharModal');
    if (modal) modal.style.display = 'none';
}

function bindMascotAddCharModal() {
    const modal = document.getElementById('mascotAddCharModal');
    const nameIn = document.getElementById('mascotAddCharName');
    const folderIn = document.getElementById('mascotAddCharFolderInput');
    const pickBtn = document.getElementById('mascotAddCharPickFolderBtn');
    const ok = document.getElementById('mascotAddCharOk');
    const cancel = document.getElementById('mascotAddCharCancel');
    const close = document.getElementById('mascotAddCharClose');
    function hide() {
        closeMascotAddCharModal();
    }
    function onPickFolder() {
        if (folderIn) folderIn.click();
    }
    function onOk() {
        if (!mascotSettingsDraft || !nameIn) return;
        const n = (nameIn.value || '').trim();
        if (!n) {
            alert('请输入角色名称');
            return;
        }
        const hasFolder = folderIn && folderIn.files && folderIn.files.length > 0;
        if (hasFolder) {
            const fd = new FormData();
            fd.append('name', n);
            for (let i = 0; i < folderIn.files.length; i++) {
                const f = folderIn.files[i];
                fd.append('files', f, f.webkitRelativePath || f.name);
            }
            const orig = ok.textContent;
            ok.disabled = true;
            ok.textContent = '上传中…';
            fetch('/api/mascot/create_character_from_folder', { method: 'POST', body: fd })
                .then(function (r) {
                    return r.json().then(function (d) {
                        return { ok: r.ok, d: d };
                    });
                })
                .then(function (x) {
                    if (!x.ok) {
                        alert(x.d.error || '创建失败');
                        return;
                    }
                    const d = x.d;
                    const newId = d.character_id;
                    delete d.status;
                    delete d.character_id;
                    mascotSettingsDraft = d;
                    if (newId) mascotEditPrevId = newId;
                    syncMascotUi();
                    const mid = document.getElementById('mascotManageSelect');
                    if (mid && newId) mid.value = newId;
                    const ch = mascotSettingsDraft.characters.find(function (c) {
                        return c.id === mascotEditPrevId;
                    });
                    if (ch) fillMascotFormFromCharacter(ch);
                    if (window.sztuMascot && typeof window.sztuMascot.reload === 'function') {
                        window.sztuMascot.reload();
                    }
                    hide();
                    alert('已创建角色并导入模型');
                })
                .catch(function (e) {
                    alert('错误: ' + e.message);
                })
                .finally(function () {
                    ok.disabled = false;
                    ok.textContent = orig;
                    if (folderIn) folderIn.value = '';
                });
            return;
        }
        commitMascotFormToDraft();
        const base = mascotSettingsDraft.characters.find(function (c) {
            return c.id === mascotEditPrevId;
        }) || mascotSettingsDraft.characters[0];
        const nid = 'char_' + Date.now();
        const copy = JSON.parse(JSON.stringify(base || {}));
        copy.id = nid;
        copy.name = n;
        copy.modelUrl = copy.modelUrl || '';
        if (!Array.isArray(copy.modelCandidates)) {
            copy.modelCandidates = copy.modelUrl ? [copy.modelUrl] : [];
        }
        mascotSettingsDraft.characters.push(copy);
        mascotEditPrevId = nid;
        syncMascotUi();
        fillMascotFormFromCharacter(copy);
        hide();
    }
    function onCancel() {
        hide();
    }
    if (pickBtn) pickBtn.addEventListener('click', onPickFolder);
    if (ok) ok.addEventListener('click', onOk);
    if (cancel) cancel.addEventListener('click', onCancel);
    if (close) close.addEventListener('click', onCancel);
    if (modal) {
        modal.addEventListener('click', function (e) {
            if (e.target === modal) onCancel();
        });
    }
    if (nameIn) {
        nameIn.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                onOk();
            }
            if (e.key === 'Escape') {
                e.preventDefault();
                onCancel();
            }
        });
    }
}

function applyMascotModelSelection() {
    if (!mascotSettingsDraft || !mascotEditPrevId) return;
    const sel = document.getElementById('mascotModelSelect');
    if (!sel) return;
    const v = (sel.value || '').trim();
    if (!v) {
        alert('请先上传模型或选择候选中的 model3.json');
        return;
    }
    const idx = mascotSettingsDraft.characters.findIndex(function (c) {
        return c.id === mascotEditPrevId;
    });
    if (idx < 0) return;
    mascotSettingsDraft.characters[idx].modelUrl = v;
    saveMascotSettings({ silent: true });
}

function bindMascotModelZipUpload() {
    const btn = document.getElementById('mascotUploadModelBtn');
    const input = document.getElementById('mascotModelZipInput');
    if (!btn || !input) return;
    btn.addEventListener('click', function () {
        input.click();
    });
    input.addEventListener('change', function () {
        const self = this;
        const f = self.files && self.files[0];
        if (!f) return;
        if (!mascotSettingsDraft || !mascotEditPrevId) {
            alert('请先打开看板娘设置并选择角色');
            self.value = '';
            return;
        }
        const orig = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 保存中…';
        saveMascotSettings({ silent: true, skipReload: true }).then(function (saved) {
            if (!saved) {
                btn.disabled = false;
                btn.innerHTML = orig;
                self.value = '';
                return;
            }
            const fd = new FormData();
            fd.append('file', f);
            fd.append('character_id', mascotEditPrevId);
            btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 上传中…';
            return fetch('/api/mascot/upload_model', { method: 'POST', body: fd });
        })
            .then(function (r) {
                if (!r) return;
                return r.json().then(function (d) {
                    return { ok: r.ok, d: d };
                });
            })
            .then(function (x) {
                if (!x) return;
                if (!x.ok) {
                    alert(x.d.error || '上传失败');
                    return;
                }
                const d = x.d;
                delete d.status;
                delete d.modelUrl;
                delete d.character_id;
                mascotSettingsDraft = d;
                syncMascotUi();
                var mid = document.getElementById('mascotManageSelect');
                if (mid && mid.value) {
                    mascotEditPrevId = mid.value;
                    var ch = mascotSettingsDraft.characters.find(function (c) {
                        return c.id === mascotEditPrevId;
                    });
                    if (ch) fillMascotFormFromCharacter(ch);
                }
                if (window.sztuMascot && typeof window.sztuMascot.reload === 'function') {
                    window.sztuMascot.reload();
                }
                var ch2 = mascotSettingsDraft.characters.find(function (c) {
                    return c.id === mascotEditPrevId;
                });
                alert('模型已解压并写入当前角色：\n' + (ch2 && ch2.modelUrl ? ch2.modelUrl : ''));
            })
            .catch(function (e) {
                alert('上传失败: ' + e.message);
            })
            .finally(function () {
                btn.disabled = false;
                btn.innerHTML = orig;
                self.value = '';
            });
    });
}

function bindMascotModelFolderUpload() {
    const btn = document.getElementById('mascotUploadModelFolderBtn');
    const input = document.getElementById('mascotModelFolderInput');
    if (!btn || !input) return;
    btn.addEventListener('click', function () {
        input.click();
    });
    input.addEventListener('change', function () {
        const self = this;
        const files = self.files;
        if (!files || !files.length) return;
        if (!mascotSettingsDraft || !mascotEditPrevId) {
            alert('请先打开看板娘设置并选择角色');
            self.value = '';
            return;
        }
        const orig = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 保存中…';
        saveMascotSettings({ silent: true, skipReload: true }).then(function (saved) {
            if (!saved) {
                btn.disabled = false;
                btn.innerHTML = orig;
                self.value = '';
                return;
            }
            const fd = new FormData();
            fd.append('character_id', mascotEditPrevId);
            for (let i = 0; i < files.length; i++) {
                const f = files[i];
                fd.append('files', f, f.webkitRelativePath || f.name);
            }
            btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 上传中…';
            return fetch('/api/mascot/upload_model_folder', { method: 'POST', body: fd });
        })
            .then(function (r) {
                if (!r) return;
                return r.json().then(function (d) {
                    return { ok: r.ok, d: d };
                });
            })
            .then(function (x) {
                if (!x) return;
                if (!x.ok) {
                    alert(x.d.error || '上传失败');
                    return;
                }
                const d = x.d;
                delete d.status;
                delete d.modelUrl;
                delete d.character_id;
                mascotSettingsDraft = d;
                syncMascotUi();
                var mid = document.getElementById('mascotManageSelect');
                if (mid && mid.value) {
                    mascotEditPrevId = mid.value;
                    var ch = mascotSettingsDraft.characters.find(function (c) {
                        return c.id === mascotEditPrevId;
                    });
                    if (ch) fillMascotFormFromCharacter(ch);
                }
                if (window.sztuMascot && typeof window.sztuMascot.reload === 'function') {
                    window.sztuMascot.reload();
                }
                var ch2 = mascotSettingsDraft.characters.find(function (c) {
                    return c.id === mascotEditPrevId;
                });
                alert('文件夹已上传并写入当前角色：\n' + (ch2 && ch2.modelUrl ? ch2.modelUrl : ''));
            })
            .catch(function (e) {
                alert('上传失败: ' + e.message);
            })
            .finally(function () {
                btn.disabled = false;
                btn.innerHTML = orig;
                self.value = '';
            });
    });
}

/** ---------- 工具设置：CMD 允许目录（扫描项目文件夹树） ---------- */
var toolsCmdAllowedSet = new Set(['.']);
var projectFolderTreeLoaded = false;
var projectFolderTreeLoading = false;

function toolsNormalizeRelPath(rel) {
    if (rel == null || rel === '') return '.';
    var s = String(rel).trim().replace(/\\/g, '/');
    if (s === '.' || s === './') return '.';
    return s.replace(/^\/+/, '').replace(/\/+$/, '');
}

function toolsParseAllowedFromHidden() {
    var el = document.getElementById('allowedCmdDirsInput');
    if (!el) return;
    var raw = (el.value || '').trim();
    toolsCmdAllowedSet = new Set();
    if (!raw) {
        toolsCmdAllowedSet.add('.');
    } else {
        raw.split(',').forEach(function (part) {
            var n = toolsNormalizeRelPath(part);
            if (n) toolsCmdAllowedSet.add(n);
        });
    }
    if (toolsCmdAllowedSet.size === 0) toolsCmdAllowedSet.add('.');
}

function toolsSyncHiddenFromAllowedSet() {
    var el = document.getElementById('allowedCmdDirsInput');
    if (!el) return;
    var arr = Array.from(toolsCmdAllowedSet).sort(function (a, b) {
        if (a === '.') return -1;
        if (b === '.') return 1;
        return a.localeCompare(b);
    });
    el.value = arr.join(', ');
}

function toolsRowExplicitlyAllowed(rel) {
    return toolsCmdAllowedSet.has(toolsNormalizeRelPath(rel));
}

function toolsToggleAllowedRel(rel) {
    var key = toolsNormalizeRelPath(rel);
    if (toolsCmdAllowedSet.has(key)) {
        toolsCmdAllowedSet.delete(key);
    } else {
        toolsCmdAllowedSet.add(key);
    }
    if (toolsCmdAllowedSet.size === 0) toolsCmdAllowedSet.add('.');
    toolsSyncHiddenFromAllowedSet();
    toolsRefreshDirTreeAllowedClasses();
}

function toolsRefreshDirTreeAllowedClasses() {
    var mount = document.getElementById('projectFolderTreeMount');
    if (!mount) return;
    mount.querySelectorAll('.tools-dir-tree-row').forEach(function (row) {
        var rp = row.getAttribute('data-rel-path');
        if (toolsRowExplicitlyAllowed(rp == null ? '' : rp)) {
            row.classList.add('is-allowed');
        } else {
            row.classList.remove('is-allowed');
        }
    });
}

function toolsRenderFolderTreeNode(node, container, depth) {
    if (!node) return;
    var wrap = document.createElement('div');
    wrap.className = 'tools-dir-tree-node';
    var rel = node.rel_path != null ? String(node.rel_path) : '';
    var hasKids = node.children && node.children.length > 0;
    var row = document.createElement('div');
    row.className = 'tools-dir-tree-row';
    row.setAttribute('data-rel-path', rel);
    var exp = document.createElement('button');
    exp.type = 'button';
    exp.className = 'tools-dir-tree-expand' + (hasKids ? '' : ' is-leaf');
    exp.setAttribute('aria-label', hasKids ? '展开或收起子目录' : '');
    exp.textContent = hasKids ? '›' : '';
    var pick = document.createElement('button');
    pick.type = 'button';
    pick.className = 'tools-dir-tree-pick';
    pick.textContent = node.name || rel || '(根)';
    pick.title = rel ? '切换允许：' + rel : '切换允许：项目根';
    pick.addEventListener('click', function () {
        toolsToggleAllowedRel(rel);
    });
    var kidsWrap = document.createElement('div');
    kidsWrap.className = 'tools-dir-tree-children';
    if (hasKids) {
        kidsWrap.hidden = depth >= 1;
        exp.addEventListener('click', function (e) {
            e.stopPropagation();
            var open = kidsWrap.hidden;
            kidsWrap.hidden = !open;
            exp.classList.toggle('is-open', !kidsWrap.hidden);
            exp.setAttribute('aria-expanded', kidsWrap.hidden ? 'false' : 'true');
        });
        exp.classList.toggle('is-open', !kidsWrap.hidden);
        exp.setAttribute('aria-expanded', kidsWrap.hidden ? 'false' : 'true');
    }
    row.appendChild(exp);
    row.appendChild(pick);
    wrap.appendChild(row);
    if (hasKids) {
        node.children.forEach(function (ch) {
            toolsRenderFolderTreeNode(ch, kidsWrap, depth + 1);
        });
        wrap.appendChild(kidsWrap);
    }
    container.appendChild(wrap);
    if (toolsRowExplicitlyAllowed(rel)) row.classList.add('is-allowed');
}

function toolsRenderProjectFolderTree(data) {
    var mount = document.getElementById('projectFolderTreeMount');
    var errEl = document.getElementById('projectFolderTreeError');
    if (!mount) return;
    mount.innerHTML = '';
    if (errEl) errEl.style.display = 'none';
    if (!data || !data.success || !data.tree) {
        if (errEl) {
            errEl.textContent = '无法加载目录树';
            errEl.style.display = 'block';
        }
        return;
    }
    toolsParseAllowedFromHidden();
    toolsRenderFolderTreeNode(data.tree, mount, 0);
}

function ensureProjectFolderTreeLoaded(force) {
    var mount = document.getElementById('projectFolderTreeMount');
    if (!mount) return;
    if (projectFolderTreeLoading) return;
    if (!force && projectFolderTreeLoaded && mount.children.length > 0) return;
    projectFolderTreeLoading = true;
    mount.innerHTML = '<div class="tools-dir-tree-loading">扫描目录中…</div>';
    fetch('/api/project_folder_tree?max_depth=56')
        .then(function (r) {
            return r.json().then(function (d) {
                return { ok: r.ok, d: d };
            });
        })
        .then(function (x) {
            if (!x.ok || !x.d || !x.d.success) {
                var msg = (x.d && x.d.error) || '加载失败';
                var er = document.getElementById('projectFolderTreeError');
                if (er) {
                    er.textContent = msg;
                    er.style.display = 'block';
                }
                mount.innerHTML = '';
                return;
            }
            projectFolderTreeLoaded = true;
            toolsRenderProjectFolderTree(x.d);
        })
        .catch(function (e) {
            var er = document.getElementById('projectFolderTreeError');
            if (er) {
                er.textContent = String(e.message || e);
                er.style.display = 'block';
            }
            mount.innerHTML = '';
        })
        .finally(function () {
            projectFolderTreeLoading = false;
        });
}

function initToolsCmdDirTreeUi() {
    var btn = document.getElementById('projectFolderTreeRefreshBtn');
    if (btn) {
        btn.addEventListener('click', function () {
            projectFolderTreeLoaded = false;
            ensureProjectFolderTreeLoaded(true);
        });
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
        if (document.getElementById('allowedCmdDirsInput')) {
            toolsParseAllowedFromHidden();
            var tm = document.getElementById('projectFolderTreeMount');
            if (tm && tm.querySelector('.tools-dir-tree-row')) {
                toolsRefreshDirTreeAllowedClasses();
            }
        }
    } catch (e) {
        console.error('Load config failed', e);
    }
}

/** 保存系统设置 */
async function saveConfig(e) {
    e.preventDefault();
    toolsSyncHiddenFromAllowedSet();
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
        apiMsg += `\n[用户上传附件 - 相对项目根路径（用于 read_document / 下载 URL）: ${currentUploadPath}]`;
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
    setStopBarVisible(true);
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
                            finalizeThinkingPipelineSpinners(thinkingLogs);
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
                            finalizeThinkingPipelineSpinners(thinkingLogs);
                            finalAnswer.innerHTML = `<span style="color:red">Error: ${data.content}</span>`;
                            finalAnswer.classList.remove('typing-cursor');
                        } else if (data.type === 'skill_tool_result' || data.type === 'tool_result' || data.type === 'sc_tool_result') {
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                            var resArgs = data.args || [];
                            var toolNameForMatch = resArgs[0] != null ? String(resArgs[0]) : '';
                            var resultStr = resArgs[1] != null ? String(resArgs[1]) : '';
                            if (data.type === 'sc_tool_result') {
                                toolNameForMatch = resArgs[1] != null ? String(resArgs[1]) : '';
                                resultStr = resArgs[2] != null ? String(resArgs[2]) : '';
                            }
                            var resultHtml = (typeof formatToolResultRichHtml === 'function')
                                ? formatToolResultRichHtml(resultStr)
                                : escapeHtml(resultStr);
                            var searchRoot = planModeActive && currentStepDetailEl ? currentStepDetailEl : thinkingLogs;
                            var targetStep = null;
                            if (data.type === 'sc_tool_result') {
                                var rkMatch = resArgs[0] != null ? String(resArgs[0]) : '';
                                var scSteps = searchRoot.querySelectorAll('.thinking-step-sc-tool');
                                for (var si = scSteps.length - 1; si >= 0; si--) {
                                    if ((scSteps[si].getAttribute('data-sc-role') || '') === rkMatch &&
                                        (scSteps[si].getAttribute('data-tool-name') || '') === toolNameForMatch &&
                                        !scSteps[si].querySelector('.sc-tool-result')) {
                                        targetStep = scSteps[si];
                                        break;
                                    }
                                }
                            } else {
                                var steps = searchRoot.querySelectorAll('.thinking-step-tool');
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
                            }
                            if (targetStep) {
                                var iconEl = targetStep.querySelector('.thinking-step-icon');
                                if (iconEl) {
                                    iconEl.className = 'thinking-step-icon thinking-step-status-done';
                                    iconEl.innerHTML = '<i class="fas fa-check"></i>';
                                }
                                var detailEl = data.type === 'sc_tool_result'
                                    ? targetStep.querySelector('.sc-tool-call-detail')
                                    : targetStep.querySelector('.tool-call-detail');
                                if (detailEl) {
                                    if (detailEl.classList && !detailEl.classList.contains('tool-io-rich')) {
                                        detailEl.classList.add('tool-io-rich');
                                    }
                                    var lbl = data.type === 'sc_tool_result' ? '输出（返回）' : '调用结果';
                                    var resultBlock = '<div class="tool-call-detail-label" style="margin-top:10px;">' + lbl + '</div><div class="tool-call-result' + (data.type === 'sc_tool_result' ? ' sc-tool-result' : '') + '">' + resultHtml + '</div>';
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
                                normalizeScLlmRoundIcons(currentStepDetailEl);
                                var wrap = currentStepDetailEl.closest('.plan-step-wrap');
                                if (wrap && isThinkingLogsNearBottom()) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
                            } else {
                                thinkingLogs.insertAdjacentHTML('beforeend', logHtml);
                                normalizeScLlmRoundIcons(thinkingLogs);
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
        setStopBarVisible(false);
        setInputsDisabled(false);
        // Refresh session list to show new chat or update timestamp
        loadSessions();
        refreshTokenRunsLog();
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
                if (e.type === 'skill_tool_result' || e.type === 'tool_result' || e.type === 'sc_tool_result') return;
                var log = { type: e.type, args: e.args || [] };
                if (e.type === 'skill_tool' || e.type === 'tool' || e.type === 'sc_tool') log.result = null;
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
                } else if (e.type === 'sc_tool_result') {
                    var rk = e.args && e.args[0];
                    var tn = e.args && e.args[1];
                    var tres = e.args && e.args[2];
                    for (var k = merged.length - 1; k >= 0; k--) {
                        if (merged[k].type === 'sc_tool' && merged[k].result == null &&
                            merged[k].args && merged[k].args[0] === rk && merged[k].args[1] === tn) {
                            merged[k].result = tres;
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
            var tlRestore = div.querySelector('.thinking-logs');
            if (tlRestore) normalizeScLlmRoundIcons(tlRestore);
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

/** Markdown 渲染后的 HTML 做轻量净化（思考链路内无 DOMPurify 时） */
function toolIoSanitizeHtml(html) {
    if (html == null || html === '') return '';
    var s = String(html);
    s = s.replace(/<\/(?:script|style)\b[^>]*>[\s\S]*?<\/(?:script|style)>/gi, '');
    s = s.replace(/<(?:script|iframe|object|embed)\b[^>]*>[\s\S]*?<\/(?:script|iframe|object|embed)>/gi, '');
    s = s.replace(/<(?:script|iframe|object|embed)\b[^>]*\/?>/gi, '');
    s = s.replace(/\s*on\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, '');
    s = s.replace(/javascript:/gi, '');
    return s;
}

function toolIoLooksLikeMarkdown(text) {
    if (text == null || text === '' || String(text).length < 2) return false;
    var t = String(text);
    if (t.length > 800000) return false;
    if (/```[\s\S]*?```/.test(t)) return true;
    if (/^#{1,6}\s+\S/m.test(t)) return true;
    if (/^\s*[-*+]\s+\S/m.test(t)) return true;
    if (/^\s*\d+\.\s+\S/m.test(t)) return true;
    if (/^>(\s|$)/m.test(t)) return true;
    if (/\|[^\n]+\|/.test(t) && /\|[\s\-:]+\|/.test(t)) return true;
    if (/\[[^\]]+\]\([^)]+\)/.test(t)) return true;
    return false;
}

/** 判断更像代码（IDE 风格块） */
function toolIoLooksLikeCode(text) {
    if (text == null || text === '') return false;
    var t = String(text);
    if (t.length > 120000) return false;
    var lines = t.split(/\r?\n/);
    var nonEmpty = lines.filter(function (l) { return l.trim().length > 0; });
    if (nonEmpty.length >= 2) {
        if (/\b(def|class|import|from|function|return|async|await|const|let|var|interface|type|enum|namespace|public|private|protected|static|void|int|float|double|using|package|func|select|insert|update|delete|begin|commit)\b/m.test(t)) return true;
        if (/=>|::|->|\+=|-=|\*=|\/=|===|!==|&&|\|\||\?\?/.test(t)) return true;
        if (/[{}]\s*(\/\/|$)/m.test(t) || (/[;{}]\s*$/.test(nonEmpty[0]) && /[;{}]/.test(t))) return true;
        var indented = nonEmpty.filter(function (l) { return /^[\t ]{2,}/.test(l); }).length;
        if (indented / nonEmpty.length >= 0.35) return true;
    }
    if (nonEmpty.length === 1) {
        var one = nonEmpty[0];
        if (/^\s*#(!\/|include|define)\b/.test(one)) return true;
        if (/^\s*(import|export|def|class|function|const|let|var|public|private)\s+/.test(one)) return true;
    }
    return false;
}

function toolIoHumanizeKey(key) {
    if (key == null) return '';
    return String(key).replace(/_/g, ' ');
}

/** 根据参数名提示内容类型：md / code / auto */
function toolIoHintFromKey(key) {
    if (key == null) return 'auto';
    var k = String(key).toLowerCase();
    if (/markdown|_md$|readme|content_md|body_md/.test(k)) return 'md';
    if (/description|message|answer|summary|content|body|text|note|task$|prompt/.test(k)) return 'md_pref';
    if (/command|script|code|query|sql|python|css|bash|shell|json|html|hql|regex|regexp|pattern|snippet|source/.test(k)) return 'code';
    return 'auto';
}

function toolIoTextBlock(text) {
    return '<div class="tool-io-text">' + escapeHtml(String(text)) + '</div>';
}

function toolIoCodeBlock(text) {
    return '<pre class="tool-io-code"><code>' + escapeHtml(String(text)) + '</code></pre>';
}

function toolIoMarkdownBlock(text) {
    var raw = typeof preprocessFileTagsForMarkdown === 'function' ? preprocessFileTagsForMarkdown(String(text)) : String(text);
    var html = typeof marked !== 'undefined' ? marked.parse(raw) : escapeHtml(String(text)).replace(/\n/g, '<br>');
    return '<div class="tool-io-md">' + toolIoSanitizeHtml(html) + '</div>';
}

/**
 * 按类型展示字符串：Markdown / 代码 / 纯文本（均已转义或由 marked 生成后净化）
 * @param {'auto'|'md'|'code'|'text'|'md_pref'} hint
 */
function toolIoFormatString(text, hint, key) {
    var t = String(text);
    if (t.length > 500000) {
        return toolIoTextBlock(t.substring(0, 499000) + '\n… [已截断]');
    }
    var h = hint || 'auto';
    if (h === 'auto') h = toolIoHintFromKey(key);
    if (h === 'code') return toolIoCodeBlock(t);
    if (h === 'text') return toolIoTextBlock(t);
    if (h === 'md') return toolIoMarkdownBlock(t);
    if (h === 'md_pref') {
        return toolIoLooksLikeMarkdown(t) ? toolIoMarkdownBlock(t) : toolIoTextBlock(t);
    }
    if (toolIoLooksLikeMarkdown(t)) return toolIoMarkdownBlock(t);
    if (toolIoLooksLikeCode(t)) return toolIoCodeBlock(t);
    return toolIoTextBlock(t);
}

function toolIoFormatPrimitive(v) {
    if (v === null) return '<span class="tool-io-null">null</span>';
    if (typeof v === 'boolean') return '<span class="tool-io-bool">' + (v ? 'true' : 'false') + '</span>';
    if (typeof v === 'number') return '<span class="tool-io-num">' + escapeHtml(String(v)) + '</span>';
    return toolIoFormatString(String(v), 'auto', null);
}

function toolIoFormatArray(arr, depth, key) {
    if (depth > 8) return toolIoCodeBlock(JSON.stringify(arr));
    if (!arr.length) return '<span class="tool-io-empty">[]</span>';
    if (arr.length <= 12 && arr.every(function (x) { return x === null || typeof x !== 'object'; })) {
        var parts = ['<ul class="tool-io-list">'];
        for (var i = 0; i < arr.length; i++) {
            parts.push('<li>' + (typeof arr[i] === 'string' ? toolIoFormatString(arr[i], 'auto', key) : toolIoFormatPrimitive(arr[i])) + '</li>');
        }
        parts.push('</ul>');
        return parts.join('');
    }
    try {
        return toolIoCodeBlock(JSON.stringify(arr, null, 2));
    } catch (e) {
        return toolIoTextBlock(String(arr));
    }
}

function toolIoFormatValueForKey(key, value, depth) {
    if (depth > 10) return toolIoTextBlock(String(value));
    if (value === null || value === undefined) return '<span class="tool-io-null">—</span>';
    if (typeof value === 'string') return toolIoFormatString(value, 'auto', key);
    if (typeof value === 'number' || typeof value === 'boolean') return toolIoFormatPrimitive(value);
    if (Array.isArray(value)) return toolIoFormatArray(value, depth + 1, key);
    if (typeof value === 'object') {
        try {
            return toolIoCodeBlock(JSON.stringify(value, null, 2));
        } catch (e) {
            return toolIoTextBlock(String(value));
        }
    }
    return toolIoTextBlock(String(value));
}

/** 工具入参：键值分区 + 按字段类型渲染 */
function formatToolArgsRichHtml(obj) {
    if (obj == null) return '—';
    if (typeof obj !== 'object') {
        return toolIoFormatString(String(obj), 'auto', null);
    }
    if (Array.isArray(obj)) {
        return toolIoFormatArray(obj, 0, null);
    }
    var keys = Object.keys(obj);
    if (!keys.length) return '<span class="tool-io-empty">—</span>';
    var priority = ['command', 'query', 'task', 'work_dir', 'path', 'url', 'file_path', 'timeout_seconds', 'shell'];
    keys.sort(function (a, b) {
        var ia = priority.indexOf(a);
        var ib = priority.indexOf(b);
        if (ia >= 0 && ib >= 0) return ia - ib;
        if (ia >= 0) return -1;
        if (ib >= 0) return 1;
        return a.localeCompare(b);
    });
    var parts = [];
    for (var i = 0; i < keys.length; i++) {
        var k = keys[i];
        parts.push(
            '<div class="tool-io-row">' +
            '<div class="tool-io-row-label">' + escapeHtml(toolIoHumanizeKey(k)) + '</div>' +
            '<div class="tool-io-row-value">' + toolIoFormatValueForKey(k, obj[k], 0) + '</div>' +
            '</div>'
        );
    }
    return parts.join('');
}

/** 解析 run_cmd 形 payload（含 Master 的 { data } 包装） */
function toolIoParseRunCmdInner(o) {
    if (!o || typeof o !== 'object') return null;
    if (o.data && typeof o.data === 'object' &&
        ('stdout' in o.data || 'stderr' in o.data || 'returncode' in o.data || 'error' in o.data)) {
        return o.data;
    }
    if ('stdout' in o || 'stderr' in o || 'returncode' in o || 'error' in o) return o;
    return null;
}

function toolIoFormatRunCmdResultHtml(parsed) {
    var parts = [];
    parts.push('<div class="tool-io-result-meta">');
    if (parsed.returncode !== undefined && parsed.returncode !== null) {
        var rc = parsed.returncode;
        parts.push('<span class="tool-io-exit' + (Number(rc) === 0 ? ' tool-io-exit-ok' : ' tool-io-exit-err') + '">exit ' + escapeHtml(String(rc)) + '</span>');
    }
    if (parsed.success !== undefined) {
        parts.push('<span class="tool-io-flag-' + (parsed.success ? 'ok' : 'bad') + '">' + (parsed.success ? 'ok' : 'fail') + '</span>');
    }
    parts.push('</div>');
    if (parsed.error) {
        parts.push('<div class="tool-call-detail-label" style="margin-top:8px;">错误</div>');
        parts.push(toolIoTextBlock(String(parsed.error)));
    }
    var out = parsed.stdout != null ? String(parsed.stdout) : '';
    if (out !== '') {
        parts.push('<div class="tool-call-detail-label" style="margin-top:8px;">stdout</div>');
        parts.push(toolIoLooksLikeCode(out) ? toolIoCodeBlock(out) : toolIoTextBlock(out));
    }
    var errOut = parsed.stderr != null ? String(parsed.stderr) : '';
    if (errOut !== '') {
        parts.push('<div class="tool-call-detail-label" style="margin-top:8px;">stderr</div>');
        parts.push(toolIoLooksLikeCode(errOut) ? toolIoCodeBlock(errOut) : toolIoTextBlock(errOut));
    }
    return parts.join('');
}

function toolIoFormatGenericObjectResult(o, depth) {
    if (depth > 6) {
        try {
            return toolIoCodeBlock(JSON.stringify(o, null, 2));
        } catch (e) {
            return toolIoTextBlock(String(o));
        }
    }
    var keys = Object.keys(o);
    if (!keys.length) return '<span class="tool-io-empty">{}</span>';
    keys.sort();
    var parts = [];
    for (var i = 0; i < keys.length; i++) {
        var k = keys[i];
        parts.push(
            '<div class="tool-io-row tool-io-row-out">' +
            '<div class="tool-io-row-label">' + escapeHtml(toolIoHumanizeKey(k)) + '</div>' +
            '<div class="tool-io-row-value">' + toolIoFormatValueForKey(k, o[k], depth + 1) + '</div>' +
            '</div>'
        );
    }
    return parts.join('');
}

/**
 * 工具返回：JSON 结构化展示 / run_cmd 分区 / 纯文本智能分类
 * 供思考链路中所有工具的「调用结果」与历史回放使用。
 */
function formatToolResultRichHtml(resultStr) {
    var raw = resultStr == null ? '' : String(resultStr);
    var trimmed = raw.trim();
    if (!trimmed) return toolIoTextBlock('');
    var o;
    try {
        o = JSON.parse(trimmed);
    } catch (e) {
        return toolIoFormatString(raw, 'auto', null);
    }
    if (o === null) return toolIoTextBlock('null');
    if (typeof o !== 'object') return toolIoFormatPrimitive(o);
    if (Array.isArray(o)) return toolIoFormatArray(o, 0, null);

    var runInner = toolIoParseRunCmdInner(o);
    if (runInner) {
        return toolIoFormatRunCmdResultHtml(runInner);
    }

    var keys = Object.keys(o);
    var onlyWrap = keys.every(function (k) { return ['success', 'data', 'error'].indexOf(k) >= 0; });
    if (onlyWrap && o.success !== undefined) {
        var parts = [];
        parts.push('<div class="tool-io-result-meta">');
        parts.push('<span class="tool-io-flag-' + (o.success ? 'ok' : 'bad') + '">' + (o.success ? 'success' : 'failed') + '</span>');
        parts.push('</div>');
        if (o.error) {
            parts.push('<div class="tool-call-detail-label" style="margin-top:8px;">error</div>');
            parts.push(typeof o.error === 'string' ? toolIoFormatString(o.error, 'auto', 'error') : toolIoFormatValueForKey('error', o.error, 0));
        }
        if (o.data !== undefined && o.data !== null) {
            parts.push('<div class="tool-call-detail-label" style="margin-top:8px;">data</div>');
            if (typeof o.data === 'object' && !Array.isArray(o.data)) {
                var subRun = toolIoParseRunCmdInner({ data: o.data });
                if (subRun) parts.push(toolIoFormatRunCmdResultHtml(subRun));
                else parts.push(toolIoFormatGenericObjectResult(o.data, 0));
            } else {
                parts.push(toolIoFormatValueForKey('data', o.data, 0));
            }
        }
        return parts.join('');
    }

    return toolIoFormatGenericObjectResult(o, 0);
}

/** 点击展开/收起工具调用详情 */
function toggleToolCall(el) {
    var step = el && el.closest && el.closest('.thinking-step-tool');
    if (step) step.classList.toggle('expanded');
}

/** Skill 构建流水线：角色内工具调用的输入/输出 */
function toggleScToolCall(el) {
    var step = el && el.closest && el.closest('.thinking-step-sc-tool');
    if (step) step.classList.toggle('expanded');
}

/**
 * 流水线「模型第 N 轮」行应始终显示完成态绿勾（该事件在模型已产出 tool_calls 时推送，不应显示转圈）。
 */
function normalizeScLlmRoundIcons(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('.thinking-step-sc-llm > .thinking-step-icon').forEach(function (iconEl) {
        iconEl.className = 'thinking-step-icon thinking-step-status-done';
        iconEl.innerHTML = '<i class="fas fa-check"></i>';
    });
}

/**
 * 思考链路结束时，将仍为「转圈」的流水线步骤标为完成（避免 Skill 构建跑完后仍显示运行中）。
 */
function finalizeThinkingPipelineSpinners(root) {
    if (!root || !root.querySelectorAll) return;
    normalizeScLlmRoundIcons(root);
    root.querySelectorAll('.thinking-step-sc-tool').forEach(function (step) {
        if (step.querySelector('.sc-tool-result')) return;
        var iconEl = step.querySelector('.thinking-step-icon.thinking-step-status-in-progress');
        if (iconEl) {
            iconEl.className = 'thinking-step-icon thinking-step-status-done';
            iconEl.innerHTML = '<i class="fas fa-check"></i>';
        }
    });
    root.querySelectorAll('.thinking-step-tool').forEach(function (step) {
        if (step.querySelector('.tool-call-result')) return;
        var iconEl = step.querySelector('.thinking-step-icon.thinking-step-status-in-progress');
        if (iconEl) {
            iconEl.className = 'thinking-step-icon thinking-step-status-done';
            iconEl.innerHTML = '<i class="fas fa-check"></i>';
        }
    });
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
        if (status === 'info') return '<span class="thinking-step-icon thinking-step-status-info"><i class="fas fa-exchange-alt"></i></span>';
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
    /* Skill 构建流水线专用（与 Master 通用 tool / skill_tool 分离） */
    if (type === 'sc_role') {
        var scrk = args[0] != null ? String(args[0]) : '';
        var scpk = args[1] != null ? String(args[1]) : '';
        var scttl = args[2] != null ? escapeHtml(String(args[2])) : '—';
        var scsub = args[3] != null ? escapeHtml(String(args[3])) : '';
        if (scsub.length > 900) scsub = scsub.substring(0, 900) + '…';
        var scbadge = scrk === 'product' ? 'sc-role-product' : (scrk === 'developer' ? 'sc-role-developer' : (scrk === 'tester' ? 'sc-role-tester' : (scrk === 'code_auditor' ? 'sc-role-code-auditor' : '')));
        return '<div class="thinking-step thinking-step-sc-role sc-role-' + escapeHtml(scrk) + '">' +
            getStatusIcon('done') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title"><span class="sc-role-badge ' + scbadge + '">' + scttl + '</span> · ' + escapeHtml(scpk) + '</div>' +
            '<div class="thinking-step-desc">' + scsub + '</div>' +
            '</div></div>';
    }
    if (type === 'sc_handoff') {
        var scfk = args[0] != null ? String(args[0]) : '';
        var sctk = args[1] != null ? String(args[1]) : '';
        var scmsg = args[2] != null ? escapeHtml(String(args[2])) : '';
        if (scmsg.length > 900) scmsg = scmsg.substring(0, 900) + '…';
        var scnm = { task: '任务', product: '产品', developer: '开发', tester: '测试', code_auditor: '代码审计' };
        var scfl = scnm[scfk] || scfk;
        var sctl = scnm[sctk] || sctk;
        return '<div class="thinking-step thinking-step-sc-handoff">' +
            getStatusIcon('info') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title">角色交接</div>' +
            '<div class="thinking-step-desc sc-handoff-route"><span class="sc-handoff-from">' + escapeHtml(scfl) + '</span> <i class="fas fa-long-arrow-alt-right"></i> <span class="sc-handoff-to">' + escapeHtml(sctl) + '</span></div>' +
            '<div class="thinking-step-desc sc-handoff-msg">' + scmsg + '</div>' +
            '</div></div>';
    }
    if (type === 'sc_llm_round') {
        var sclk = args[0] != null ? String(args[0]) : '';
        var roundIdx = args[2] != null ? Number(args[2]) : 0;
        var sclbl = args[3] != null ? escapeHtml(String(args[3])) : '';
        if (sclbl.length > 600) sclbl = sclbl.substring(0, 600) + '…';
        return '<div class="thinking-step thinking-step-sc-llm sc-role-' + escapeHtml(sclk) + '">' +
            getStatusIcon('done') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title">流水线 · 模型第 ' + roundIdx + ' 轮</div>' +
            '<div class="thinking-step-desc">' + sclbl + '</div>' +
            '</div></div>';
    }
    if (type === 'sc_tool') {
        var sctRk = args[0] != null ? String(args[0]) : '';
        var sctRaw = args[1] != null ? String(args[1]) : '';
        var sctn = escapeHtml(sctRaw);
        var sctArgs = args[2];
        var scParamsHtml = typeof formatToolArgsRichHtml === 'function' ? formatToolArgsRichHtml(sctArgs) : escapeHtml(formatToolArgs(sctArgs));
        var scHasRes = (log.result != null && log.result !== '');
        var scRes = scHasRes && typeof formatToolResultRichHtml === 'function' ? formatToolResultRichHtml(String(log.result)) : (scHasRes ? escapeHtml(String(log.result)) : '');
        var scSt = scHasRes ? 'done' : 'in_progress';
        var sctBadge = sctRk === 'product' ? 'sc-role-product' : (sctRk === 'developer' ? 'sc-role-developer' : (sctRk === 'tester' ? 'sc-role-tester' : (sctRk === 'code_auditor' ? 'sc-role-code-auditor' : '')));
        var sctBadgeLabel = sctRk === 'product' ? '产品' : (sctRk === 'developer' ? '开发' : (sctRk === 'tester' ? '测试' : (sctRk === 'code_auditor' ? '代码审计' : sctRk)));
        var scDetHtml = '<div class="sc-tool-call-detail tool-io-rich">' +
            '<div class="tool-call-detail-label">输入（参数）</div>' +
            (scParamsHtml || '—');
        if (scRes) {
            scDetHtml += '<div class="tool-call-detail-label" style="margin-top:10px;">输出（返回）</div>' +
                '<div class="tool-call-result sc-tool-result">' + scRes + '</div>';
        }
        scDetHtml += '</div>';
        return '<div class="thinking-step thinking-step-sc-tool" data-sc-role="' + escapeHtml(sctRk) + '" data-tool-name="' + escapeHtml(sctRaw) + '">' +
            '<div class="thinking-step-row">' +
            getStatusIcon(scSt) +
            '<div class="sc-tool-call-header" onclick="toggleScToolCall(this)" title="展开/收起输入与输出">' +
            '<span class="sc-role-badge ' + sctBadge + '">' + escapeHtml(sctBadgeLabel) + '</span>' +
            '<span class="sc-tool-call-name"><i class="fas fa-microchip"></i> ' + sctn + '</span>' +
            '<i class="fas fa-chevron-right tool-call-chevron"></i>' +
            '</div></div>' +
            scDetHtml +
            '</div>';
    }
    if (type === 'pipeline_phase') {
        var ptitle = args[0] != null ? escapeHtml(String(args[0])) : '—';
        var pdetail = args[1] != null ? escapeHtml(String(args[1])) : '';
        if (pdetail.length > 600) pdetail = pdetail.substring(0, 600) + '…';
        return '<div class="thinking-step thinking-step-skill-route">' +
            getStatusIcon('done') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title">' + ptitle + '</div>' +
            '<div class="thinking-step-desc">' + pdetail + '</div>' +
            '</div></div>';
    }
    if (type === 'skill') {
        var agentName = args[0] != null ? escapeHtml(String(args[0])) : '—';
        var rawTask = args[1] != null ? String(args[1]) : '';
        var isSkillEntry = (rawTask === 'skill_entry') || (rawTask.indexOf('Skill 入口') >= 0);
        var title = isSkillEntry ? '进入 Skill 插件' : '调度子 Agent';
        var taskEsc = escapeHtml(rawTask);
        if (taskEsc.length > 220) taskEsc = taskEsc.substring(0, 220) + '…';
        var descBody = isSkillEntry
            ? ('<strong>' + agentName + '</strong> · ' + (taskEsc || '已加载专用工具'))
            : ('Agent <strong>' + agentName + '</strong>' + (taskEsc ? '：' + taskEsc : ''));
        return '<div class="thinking-step thinking-step-skill-route">' +
            getStatusIcon('done') +
            '<div class="thinking-step-body">' +
            '<div class="thinking-step-title">' + title + '</div>' +
            '<div class="thinking-step-desc">' + descBody + '</div>' +
            '</div></div>';
    }
    if (type === 'skill_tool' || type === 'tool') {
        var toolName = args[0] != null ? escapeHtml(String(args[0])) : '工具';
        var toolNameRaw = args[0] != null ? String(args[0]) : '';
        var toolArgs = args[1];
        var paramsHtml = typeof formatToolArgsRichHtml === 'function' ? formatToolArgsRichHtml(toolArgs) : (function () {
            var dc = formatToolArgs(toolArgs);
            return dc ? escapeHtml(dc) : '';
        })();
        var hasResult = (log.result != null && log.result !== '');
        var resultContent = hasResult && typeof formatToolResultRichHtml === 'function'
            ? formatToolResultRichHtml(String(log.result))
            : (hasResult ? escapeHtml(String(log.result)) : '');

        var status = hasResult ? 'done' : 'in_progress';

        var detailHtml = '<div class="tool-call-detail tool-io-rich">' +
            '<div class="tool-call-detail-label">调用参数</div>' +
            (paramsHtml || '—');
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
    refreshTokenRunsLog();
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

/** 从剪贴板事件中收集文件（截图、资源管理器复制的文件等），去重 */
function getClipboardFiles(e) {
    const dt = e.clipboardData;
    if (!dt) return [];
    const out = [];
    if (dt.files && dt.files.length) {
        for (let i = 0; i < dt.files.length; i++) out.push(dt.files[i]);
    }
    if (dt.items && dt.items.length) {
        for (let i = 0; i < dt.items.length; i++) {
            const item = dt.items[i];
            if (item.kind === 'file') {
                const f = item.getAsFile();
                if (f) out.push(f);
            }
        }
    }
    const seen = new Set();
    const uniq = [];
    for (let j = 0; j < out.length; j++) {
        const f = out[j];
        const key = f.name + '|' + f.size + '|' + f.lastModified;
        if (seen.has(key)) continue;
        seen.add(key);
        uniq.push(f);
    }
    return uniq;
}

/** 上传单个文件到 /api/upload，并更新预览与发送用的路径（选择与粘贴共用） */
async function uploadFileFromFile(file) {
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
            uploadedFilePath = data.download_file_path || data.abs_path;
            uploadedFileUrl = data.url;
            uploadedFileType = data.file_type || 'image';
            uploadedFileName = data.filename || file.name;
            renderPreview(data.url, uploadedFileType, uploadedFileName);
        }
    } catch (err) {
        alert('上传失败');
    }
}

/** 选择文件后上传到 /api/upload，并更新预览与发送用的路径 */
async function handleUpload(e) {
    const file = e.target.files[0];
    if (!file) return;
    await uploadFileFromFile(file);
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
                uploadedFilePath = data.download_file_path || data.abs_path;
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
