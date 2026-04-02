# 第1轮测试

本轮结论：**不通过，需要调优**。

## 已执行测试
1. 结构与入口抽查
   - 命令：`python -c "import os; p='desktop_automation'; print('exists', os.path.isdir(p)); print('files', os.listdir(p) if os.path.isdir(p) else [])"`
   - 结果关键片段：`exists True`、`files ['artifacts', 'config.jsonl', 'requirements.txt', 'script', 'tool.py', 'use_manual.py', '__pycache__']`
   - 说明：Skill 目录与 `script/` 目录存在，基本结构符合规范。

2. 导入与注册入口检查
   - 命令：`python -c "import desktop_automation.tool as t; print('skill_id', t.SKILL_ID); print('tool_count', len(t.TOOLS)); print('has_register', 'desktop_register_skill' in t.FUNCTION_REGISTRY)"`
   - 结果关键片段：`skill_id desktop_automation`、`tool_count 17`、`has_register True`
   - 说明：工具已暴露注册入口。

3. 编译检查
   - 命令：`python -c "import glob, py_compile; files=glob.glob('desktop_automation/script/*.py')+['desktop_automation/tool.py','desktop_automation/use_manual.py']; [py_compile.compile(f, doraise=True) for f in files]; print('compiled', len(files))"`
   - 结果关键片段：`compiled 13`
   - 说明：源码可编译。

4. 注册元数据检查
   - 命令：`python -c "from desktop_automation.script.presets import register_skill; print(register_skill())"`
   - 结果关键片段：`'registered_skill_id': 'desktop_automation'`
   - 说明：已能返回 `registered_skill_id`。

5. 预置动作功能检查
   - 命令：`python -c "from desktop_automation.script.presets import open_browser, open_folder, open_wechat; print('browser', open_browser()); print('folder', open_folder()); print('wechat', open_wechat())"`
   - 结果关键片段：
     - `browser {'ok': False, 'message': "Command 'program' is not allowed by the desktop automation policy."}`
     - `folder {'ok': True, 'message': 'Application launched.' ... 'preset': 'folder'}`
     - `wechat {'ok': False, 'message': "Command 'program' is not allowed by the desktop automation policy."}`

## 发现的问题

### 问题1：`open_browser()` 默认预置动作不可用
- 现象：调用 `open_browser()` 返回 `Command 'program' is not allowed by the desktop automation policy.`
- 影响：需求明确要求内置/预置动作至少包含“打开浏览器”；当前默认调用失败，不能视为已交付。
- 根因线索：从源码抽查可见 `config.jsonl` 允许的是 `chrome.exe` / `msedge.exe` / `firefox.exe` / `iexplore.exe` 等，而实际返回报错中的命令是 **`program`**，说明浏览器路径解析/命令归一化逻辑存在问题，导致传入了错误命令名。
- 期望行为：在未显式传参时，`open_browser()` 应优先解析到允许名单中的真实可执行名（如 `chrome.exe`、`msedge.exe`），若本机未安装也应返回清晰的“未找到浏览器”类错误，而不是把 `program` 当成命令。

### 问题2：`open_wechat()` 预置动作不可用
- 现象：调用 `open_wechat()` 同样返回 `Command 'program' is not allowed by the desktop automation policy.`
- 影响：需求明确要求至少包含“打开微信”；当前预置动作未成功。
- 根因线索：`presets.py` 中候选路径会从环境变量和常见路径回退到 `WeChat.exe`，但实际执行结果依然落到 `program`，说明命令白名单检查或命令解析逻辑对带空格路径/路径归一化处理存在缺陷。
- 期望行为：`open_wechat()` 应正确传递 `WeChat.exe` / `Weixin.exe` 或完整存在路径；若本机无安装，应返回“未找到微信安装路径”之类的结构化失败，不应出现错误命令名 `program`。

## 给开发者的修改建议
1. 重点检查 `script/safety.py` 中 `ensure_allowed_command()` 或其相关命令归一化逻辑：
   - 是否错误地把类似 `C:\Program Files\...` 截成了 `program`；
   - 是否对带空格路径做了不正确的分词；
   - 是否大小写归一化与 basename 提取逻辑有误。
2. 修复 `script/presets.py` 中 `open_browser()` / `open_wechat()` 的候选命令选择与传参：
   - 传给 `launch_app()` 的 `command` 应为完整路径或允许清单中的 exe 名；
   - 若候选均不存在，返回明确“未安装/未找到路径”的错误信息。
3. 修复后至少补充以下自测：
   - `open_browser()` 在默认参数下返回的 `command` 不应是 `program`；
   - `open_wechat()` 在未安装和已安装两种场景下都应返回合理结果；
   - 对含空格路径（如 `C:\Program Files\...\chrome.exe`）做单测或最小脚本验证。

请开发修复后再提测。