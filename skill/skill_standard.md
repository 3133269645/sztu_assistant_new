# Skill 编写规范（sztu_new）

本文档供 **run_skill_constructor** 流水线中「产品」角色维护：内容应长期稳定，仅在架构升级或规范改进时更新。

## 1. 目录结构

- 每个对外 Skill 占用 `skill/<Skill目录名>/`。
- **必填文件**
  - `use_manual.py`：元数据与进入 Skill 后的行为说明（`return_prompt`）。
  - `tool.py`：**仅**包含供 Master 调用的 **入口函数**（薄封装）与 **OpenAI 函数工具列表**、**FUNCTION_REGISTRY** 注册；**不**在此文件堆砌业务实现。
- **必填目录**
  - `script/`：本 Skill **全部实现代码**放在此目录下模块中，由 `tool.py` 通过 `import` 调用。新建 Skill **必须**包含 `script/`，勿用其它文件夹名代替（与下方「注册」约定一致）。
- **说明**：`config.jsonl`、`use_manual.py`、`tool.py` 等为**单文件**；规范结构中**只有** `script/` 以目录形式作为实现根。
- **可选**
  - `config.jsonl`：每行一个 JSON 对象，合并为默认配置（可与网页「Skill 设置」中的用户配置合并）。
  - `requirements.txt`（或 `pyproject.toml`）：第三方依赖清单。**run_skill_constructor** 流水线中「开发」角色须先通过 `python -c "import sys; print(sys.executable)"` 识别 **与当前 Web/Master 一致** 的解释器，再对该解释器执行 `python -m pip install -r …`，并把 **sys.executable 摘录** 与安装结果写入 `dev_completion.md`；产品可在 **skill_plan** 中明确依赖与文件名。

## 2. use_manual.py 约定

- `name`：str，对外暴露的函数名（仅字母数字 `_.-`，会被规范化为合法 tool 名）。**须使用英文**（如 `browser_automation`），勿用中文等非 ASCII，否则注册后会被清洗为下划线、难以辨识。
- `description`：str，在 Master 工具列表中的简短描述；**建议英文**，与 OpenAI 工具描述风格一致。
- `return_prompt`：可调用，无参，返回进入本 Skill 后注入模型的说明文本；若无此项，可使用字符串属性 **`prompt`** 代替。
- 若 `return_prompt` 已存在但为**非可调用**（如静态 str），注册时会当作固定说明文本使用。

## 3. tool.py 约定（与 `skill/registry.py` 对齐）

### 3.1 必须导出的符号（仅此两套名称）

| 名称 | 含义 |
|------|------|
| `TOOLS` | 与 OpenAI Chat Completions `tools` 格式一致的 **list**（每项含 `type` / `function`）。 |
| `FUNCTION_REGISTRY` | `dict[str, Callable]`，键与 `TOOLS` 中各 `function.name` 一致；值为薄入口（可调用 `script/` 下实现）。 |

**不要**再使用 `tool_description`、`function_registry` 等别名；注册器只读取 **`TOOLS`** 与 **`FUNCTION_REGISTRY`**。

可选：`SKILL_ID`（与 `use_manual.name` 一致，便于网页配置）。

### 3.2 导入规则（与 `script/` 分工）

- **实现**一律放在 `script/` 下的模块中。
- **`tool.py` 顶部只写**：`from script.<模块> import ...`  
  **不要**在 `tool.py` 里写 `sys.path`、`Path(__file__)` 等引导代码——`discover()` 会在加载每个 `tool.py` 时，临时把**当前 Skill 目录**置于 `sys.path` 最前，并清理 `sys.modules` 里残留的 `script` / `script.*`，避免多个 Skill 同名 `script` 包冲突。
- **不要**在 `tool.py` 里使用相对导入指向 `script`（如 `from .script`）；统一使用 **`from script....`**。
- `script/` **内部**模块之间互引用请使用 **`from .模块 import ...`**（相对导入），**不要**写 `from <Skill目录名>.script....`，以便在仅将本 Skill 目录加入 `sys.path` 时也能正确加载。
- 若某 Skill **没有** `script/`（不符合本规范），不应作为标准 Skill 交付；流水线产物应始终带 `script/`。

### 3.3 与 `script/` 的分工

`tool.py` 只负责「工具名 → 可执行入口」；业务逻辑、子流程均在 `script/` 内。

## 4. 加载与注册（实现细节摘要）

- `skill/registry.py` 的 `discover()` 扫描 `skill/` 下**一级子目录**；跳过 `function`（公共库，无 `use_manual`+`tool`）、`__pycache__`、以下划线开头的目录名。
- 仅当同时存在 **`use_manual.py`** 与 **`tool.py`** 且能成功加载、并满足 §3.1 时，才注册为 Skill。
- `skill/run_skill_constructor` 本身也是一个 Skill（含 `use_manual.py` + `tool.py`），作为 Master 的「构建流水线」入口。
- 流水线结束后，`skill/built_skill_register.py` 从 run 目录下 Markdown 中解析 `skill/<子目录>`，与 `discover()` 结果中的 `folder_path` 匹配后，写入 **`web/data/skill_settings.json`**（`enabled=True`）。产物中应使用 **`skill/<目录名>`** 路径写法，便于解析。

## 5. 参考示例

- 参考仓库内 `skill/browser_automation/`：`use_manual.py`、`tool.py`、`config.jsonl`、`script/`（推荐范例）。

## 6. 安全与权限

- 运行期命令与文件操作受 Web「工具设置」中 **ALLOWED_CMD_DIRS** 约束（越界时工具会报错）；`run_cmd` 的 `work_dir` 须落在允许目录内。
- Skill 内工具实现应避免阻塞与未授权外网访问（按业务需求自行约束）。

## 7. 构建流水线与角色行为准则

- `run_skill_constructor` 启动各角色 Agent 时，会将**本文档全文**与该角色子目录下的 **行为准则.md** 一并**预载**进系统提示词（与 `read_skill_standard` 工具读到的一致；若需核对磁盘是否变更仍可调用工具）。
- 行为准则文件位置：`skill/run_skill_constructor/产品者/行为准则.md`，以及 `skill/run_skill_constructor/技术团队/developer|tester|code_auditor/行为准则.md`。
