/**
 * 前端聊天与会话逻辑：会话列表、消息发送、SSE 流式接收、思考过程展示、上传/拍照/录音
 */

if (typeof marked !== 'undefined') {
    marked.setOptions({ gfm: true, breaks: true });
}

/** 将助手回复 HTML 中出现的文件路径替换为可点击的下载按钮 */
function postProcessFileLinks(html) {
    return html.replace(
        /((?:[A-Za-z]:\\|\/)[^\s<>"']+?\.(txt|csv|docx|md|json))/gi,
        function (match) {
            var encodedPath = encodeURIComponent(match);
            var fileName = match.replace(/\\/g, '/').split('/').pop();
            return '<a class="file-download-btn" href="/api/download?file_path=' + encodedPath + '" target="_blank" download>'
                + '<i class="fas fa-file-download"></i> ' + fileName + '</a>';
        }
    );
}

let currentHistory = [];
let sessionId = Date.now().toString();
let uploadedFilePath = null;
let uploadedFileUrl = null;
let uploadedFileType = null;
let uploadedFileName = null;
let mediaRecorder = null;
let audioChunks = [];
let cameraStream = null;
/** 当前个人信息（含头像 URL），用于侧栏与聊天消息展示 */
let profileData = {};

const chatInput = document.getElementById('chatInput');
const sendBtn = document.getElementById('sendBtn');
const chatContainer = document.getElementById('chatContainer');
const welcomeScreen = document.getElementById('welcomeScreen');
const profileModal = document.getElementById('profileModal');

document.addEventListener('DOMContentLoaded', () => {
    loadProfile();
    loadSessions(); // Load history
    setupEventListeners();
});

async function loadSessions() {
    try {
        const res = await fetch('/api/sessions');
        const sessions = await res.json();
        const list = document.getElementById('historyList');
        list.innerHTML = '';
        
        sessions.forEach(s => {
            const item = document.createElement('div');
            item.className = `history-item ${s.id === sessionId ? 'active' : ''}`;
            
            // Format time
            const date = new Date(s.updated_at * 1000);
            const timeStr = date.toLocaleDateString() + ' ' + date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            item.innerHTML = `
                <div class="history-title">${s.title}</div>
                <div class="history-time">${timeStr}</div>
                <button class="delete-chat-btn" title="删除对话">
                    <i class="fas fa-times"></i>
                </button>
            `;
            item.addEventListener('click', (e) => {
                if (e.target.closest('.delete-chat-btn')) return;
                loadSession(s.id);
            });
            
            // Delete button
            const delBtn = item.querySelector('.delete-chat-btn');
            delBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                deleteSession(s.id);
            });

            list.appendChild(item);
        });
    } catch (e) {
        console.error("Load sessions failed", e);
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
    }
    
    document.getElementById('profileForm').addEventListener('submit', saveProfile);

    // 头像上传
    document.getElementById('userAvatarUploadBtn').addEventListener('click', () => document.getElementById('userAvatarInput').click());
    document.getElementById('assistantAvatarUploadBtn').addEventListener('click', () => document.getElementById('assistantAvatarInput').click());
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

async function sendMessage() {
    const text = chatInput.value.trim();
    if (!text && !uploadedFilePath) return;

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

    try {
        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                message: apiMsg,
                history: currentHistory.slice(0, -1),
                session_id: sessionId
            })
        });

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let fullResponseText = '';
        let pendingRecommendedQuestions = [];
        /** 本轮思考过程日志，用于持久化；刷新/切换对话后仅最新一轮展示 */
        let thinkingLogsArray = [];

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
                        } else if (data.type === 'final_response') {
                            thinkingBox.classList.remove('expanded');
                            thinkingBox.classList.add('collapsed');
                            thinkingHeader.innerHTML = `<span><i class="fas fa-check"></i> 思考完成</span> <i class="fas fa-chevron-right"></i>`;
                            
                            fullResponseText = data.content || '';
                            var renderedHtml = (typeof marked !== 'undefined' ? marked.parse(fullResponseText) : fullResponseText.replace(/\n/g, '<br>'));
                            finalAnswer.innerHTML = postProcessFileLinks(renderedHtml);
                            finalAnswer.classList.remove('typing-cursor');
                            currentHistory.push({role: 'assistant', content: fullResponseText});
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
                        } else {
                            thinkingLogsArray.push({ type: data.type, args: data.args || [] });
                            const logHtml = renderLog(data);
                            thinkingLogs.insertAdjacentHTML('beforeend', logHtml);
                            thinkingLogs.scrollTop = thinkingLogs.scrollHeight;
                        }
                    } catch(e) {
                        console.error('Parse error', e, line);
                    }
                }
            }
        }
    } catch (e) {
        finalAnswer.innerHTML = `<span style="color:red">Network Error: ${e.message}</span>`;
        msgDiv.querySelector('.typing-cursor')?.classList.remove('typing-cursor');
    } finally {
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
    let contentHtml = typeof marked !== 'undefined' ? marked.parse(content || '') : (content || '').replace(/\n/g, '<br>');
    if (role === 'assistant') {
        contentHtml = postProcessFileLinks(contentHtml);
    }

    if (isAssistantWithExtras) {
        let thinkingHtml = '';
        if (options.thinking && options.thinking.length) {
            options.thinking.forEach(log => {
                thinkingHtml += renderLog(log);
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
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

/** 将 SSE 事件转为一条思考过程日志的 HTML 片段 */
function renderLog(log) {
    let icon = '🔧';
    if(log.type === 'intent') icon = '🧠';
    if(log.type === 'knowledge') icon = '📚';
    if(log.type === 'skill') icon = '🏫';
    if(log.type === 'iteration') icon = '🔄';
    if(log.type === 'skill_tool') icon = '🛠️';
    
    let argsStr = (log.args || []).join(', ');
    if(argsStr.length > 80) argsStr = argsStr.substring(0, 80) + '...';
    
    return `<div class="log-entry"><span class="log-icon">${icon}</span> <strong>${log.type}</strong>: ${argsStr}</div>`;
}

function sendQuickPrompt(text) {
    chatInput.value = text;
    sendMessage();
}

function newChat() {
    sessionId = Date.now().toString();
    currentHistory = [];
    chatContainer.innerHTML = '';
    chatContainer.appendChild(welcomeScreen);
    welcomeScreen.style.display = 'block';
    loadSessions();
}

/** 确认后清空当前对话（实际执行新对话） */
function clearChat() {
    if (confirm('确定清空当前对话？')) {
        newChat();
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

/** 打开摄像头弹窗并显示实时画面 */
async function openCamera() {
    const modal = document.getElementById('cameraModal');
    const video = document.getElementById('cameraVideo');
    modal.style.display = 'flex';
    
    try {
        cameraStream = await navigator.mediaDevices.getUserMedia({ video: true });
        video.srcObject = cameraStream;
    } catch(e) {
        alert('无法访问摄像头: ' + e.message);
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

let recordingStream = null;

/** 请求麦克风并开始录音，松手后自动上传转写并发送 */
async function startRecording() {
    try {
        recordingStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        let mimeType = 'audio/webm';
        if (MediaRecorder.isTypeSupported('audio/mp4')) mimeType = 'audio/mp4';
        
        mediaRecorder = new MediaRecorder(recordingStream, { mimeType });
        audioChunks = [];

        mediaRecorder.ondataavailable = (e) => {
            if (e.data.size > 0) audioChunks.push(e.data);
        };

        mediaRecorder.onstop = async () => {
            document.getElementById('voiceBtn').classList.remove('recording');
            const blob = new Blob(audioChunks, { type: mimeType });
            const ext = mimeType.includes('mp4') ? '.m4a' : '.webm';
            const formData = new FormData();
            formData.append('file', blob, `voice${ext}`);

            try {
                // 显示处理状态
                chatInput.placeholder = "正在识别并发送...";
                
                const res = await fetch('/api/transcribe', {
                    method: 'POST',
                    body: formData
                });
                const data = await res.json();

                if (data.text && !data.text.includes('失败')) {
                    chatInput.value = data.text;
                    sendMessage(); 
                } else {
                    alert(data.text || '识别失败');
                }
            } catch(e) {
                console.error(e);
                alert('发送失败');
            } finally {
                chatInput.placeholder = "输入消息...";
            }
            recordingStream.getTracks().forEach(track => track.stop());
        };

        mediaRecorder.start(200);
        document.getElementById('voiceBtn').classList.add('recording');
        
    } catch(e) {
        alert('无法访问麦克风: ' + e.message);
    }
}

/** 停止录音并触发 onstop 上传转写 */
function stopRecording() {
    if (mediaRecorder && mediaRecorder.state !== 'inactive') {
        mediaRecorder.stop();
    }
}
