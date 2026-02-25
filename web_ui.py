import streamlit as st
import os
import io
import time
from Run import run_master_agent, write_to_knowledge_base
from skills.campus_info.scripty_jiaodian import run_sztu_news_spider_incremental
from Config.config import JIAODIAN_START_PAGE
from openai import OpenAI
from streamlit_mic_recorder import mic_recorder

audio_client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY_2"),
)


def transcribe_audio(audio_bytes: bytes) -> str:
    """
    使用 OpenAI Whisper 模型将音频字节流转录为文本。
    """
    try:
        # OpenAI API 需要一个类似文件的对象，并且要有文件名（用于推断格式）
        # 我们创建一个 BytesIO 对象，并给它一个 .wav 或 .webm 后缀
        audio_file = io.BytesIO(audio_bytes)
        audio_file.name = "voice_input.wav" 
        
        transcription = audio_client.audio.transcriptions.create(
            model="gpt-4o-transcribe", 
            file=audio_file
        )
        return transcription.text
    except Exception as e:
        return f"语音转录失败: {e}"

# --- 页面配置 ---
st.set_page_config(
    page_title="SZTU 智能助手 (Demo)",
    page_icon="🎓",
    layout="wide"
)

# --- CSS 样式优化 ---
st.markdown("""
<style>
    /* 聊天输入框容器 */
    .stChatInputContainer {
        padding-bottom: 20px;
    }
</style>
""", unsafe_allow_html=True)

# --- 自动运行增量爬虫 ---
@st.cache_resource
def auto_run_crawler_once():
    """
    使用 cache_resource 确保仅启动时运行一次爬虫
    """
    # 清理临时图片
    try:
        temp_dir = "temp_images"
        if os.path.exists(temp_dir):
            import shutil
            shutil.rmtree(temp_dir)
            os.makedirs(temp_dir, exist_ok=True)
    except Exception:
        pass

    try:
        run_sztu_news_spider_incremental(start_page=JIAODIAN_START_PAGE)
        return "新闻库自动更新完成"
    except Exception as e:
        return f"自动更新失败: {e}"

# 启动爬虫
crawler_status = auto_run_crawler_once()

# --- Session State ---
if "messages" not in st.session_state:
    st.session_state.messages = []

if "agent_history" not in st.session_state:
    st.session_state.agent_history = []

if "last_voice_id" not in st.session_state:
    st.session_state.last_voice_id = None

# 拍照存储
if "captured_photo" not in st.session_state:
    st.session_state.captured_photo = None

# --- 拍照 Dialog ---
@st.dialog("📸 拍照")
def open_camera_dialog():
    # 增加 key 参数防止 ID 冲突
    photo = st.camera_input("请点击下方按钮拍照", key="camera_widget")
    
    if photo:
        st.session_state.captured_photo = photo
        st.session_state.is_camera_open = False
        st.rerun()

# Dialog 状态初始化
if "is_camera_open" not in st.session_state:
    st.session_state.is_camera_open = False

# --- 核心交互逻辑 ---
def handle_interaction(user_input_content, attached_file=None, is_voice=False):
    """
    处理用户输入，调用 Agent 并更新 UI
    """
    final_input_str = user_input_content
    temp_file_path = None
    
    # 处理附件
    if attached_file is not None:
        try:
            temp_dir = "temp_images"
            os.makedirs(temp_dir, exist_ok=True)
            
            timestamp = int(time.time())
            original_name = attached_file.name
            safe_name = "".join([c for c in original_name if c.isalnum() or c in "._-"])
            temp_file_path = os.path.join(temp_dir, f"{timestamp}_{safe_name}")
            
            with open(temp_file_path, "wb") as f:
                f.write(attached_file.getbuffer())
            
            abs_path = os.path.abspath(temp_file_path)
            
            final_input_str = f"{user_input_content}\n[附件文件路径: {abs_path}]"
            st.toast("附件已添加", icon="📎")
            
        except Exception as e:
            st.error(f"文件保存失败: {e}")

    # 显示用户消息
    with st.chat_message("user"):
        if attached_file:
            st.markdown(user_input_content)
            if attached_file.type.startswith('image'):
                st.image(attached_file, width=300)
            else:
                st.info(f"📎 附件: {attached_file.name}")
        else:
            st.markdown(user_input_content)
            if is_voice:
                st.caption("🎤 (语音输入)")
    
    # 更新历史
    st.session_state.messages.append({"role": "user", "content": final_input_str})
    st.session_state.agent_history.append({"role": "user", "content": final_input_str})
    
    # 调用 Agent
    with st.chat_message("assistant"):
        message_placeholder = st.empty()
        full_response = ""
        
        with st.spinner("思考中..."):
            try:
                response_text = run_master_agent(
                    user_input=final_input_str,
                    history=st.session_state.agent_history,
                    max_iterations=10
                )
                full_response = response_text
                message_placeholder.markdown(full_response)
                
            except Exception as e:
                st.error(f"Agent 出错: {e}")
                full_response = "抱歉，遇到错误，请稍后再试。"
    
    # 保存助手消息
    st.session_state.messages.append({"role": "assistant", "content": full_response})
    st.session_state.agent_history.append({"role": "assistant", "content": full_response})

    # --- 新增功能：写入知识库 ---
    if full_response and "抱歉，遇到错误" not in full_response:
        try:
            # 异步或同步调用写入知识库
            write_to_knowledge_base(final_input_str, full_response)
        except Exception as e:
            # 知识库写入失败不应影响主流程，仅在控制台或日志记录
            print(f"写入知识库失败: {e}")

    # 限制历史长度
    max_history = 5
    while len(st.session_state.agent_history) > max_history:
        st.session_state.agent_history.pop(0)
        st.session_state.agent_history.pop(0)


# --- 侧边栏 ---
with st.sidebar:
    st.title("⚙️ 功能菜单")
    
    st.markdown("### 🎤 语音交互")
    # 使用 streamlit-mic-recorder
    audio_value = mic_recorder(
        start_prompt="开始录音",
        stop_prompt="停止录音",
        just_once=False,
        use_container_width=True,
        format="wav",
        key="voice_recorder"
    )
    
    st.markdown("---")
    st.markdown("### 📎 附件")
    
    uploaded_file = st.file_uploader("📂 本地上传", type=['png', 'jpg', 'jpeg', 'webp', 'py'], key="uploader")
    
    st.markdown("### 📸 拍照")
    if st.button("启动摄像头", icon="📸", use_container_width=True):
        st.session_state.is_camera_open = True
        st.rerun()

    if st.session_state.captured_photo:
        st.success("已捕获照片")
        st.image(st.session_state.captured_photo, width=200)
        if st.button("🗑️ 删除照片", use_container_width=True):
            st.session_state.captured_photo = None
            st.rerun()

# --- 主界面 ---
st.title("🎓 SZTU 智能学生助手")
st.caption("我是浪子，你的校园生活 AI 伙伴。你可以问我关于学校新闻、教务通知、图书馆藏等问题。你也可以直接发送图片给我。")

# 拍照 Dialog
if st.session_state.is_camera_open:
    open_camera_dialog()

# 显示历史
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# 确定附件
final_attachment = st.session_state.captured_photo if st.session_state.captured_photo else uploaded_file

# --- 输入处理 ---

# 1. 语音
voice_text = None
if audio_value is not None and audio_value.get('bytes'):
    current_audio_id = audio_value.get('id') or hash(audio_value['bytes'])
    
    if st.session_state.last_voice_id != current_audio_id:
        st.session_state.last_voice_id = current_audio_id
        
        with st.spinner("语音识别中..."):
            transcript = transcribe_audio(audio_value['bytes'])
        
        if transcript and "语音转录失败" not in transcript:
            voice_text = transcript
            st.toast(f"识别成功: {voice_text}", icon="📝")
            # 关键修复：当检测到语音输入时，强制关闭摄像头 Dialog，防止意外弹出
            if st.session_state.is_camera_open:
                st.session_state.is_camera_open = False
                st.rerun() # 立即重运行以刷新 UI 状态
        else:
            st.error(transcript)

# 2. 文本
chat_input_text = st.chat_input("请输入你的问题或描述图片...")

# 3. 执行
if chat_input_text:
    handle_interaction(chat_input_text, final_attachment, is_voice=False)
elif voice_text:
    handle_interaction(voice_text, final_attachment, is_voice=True)
