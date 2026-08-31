# Peter Zhou

![Peter Zhou 和小黑一起修复知识世界](docs/assets/peter-zhou-hero.png)

**Peter Zhou 是一位原创超级老师。** 他融合周伯通“老顽童式的通透、幽默与不拘一格”和 Peter Pan“永远保持好奇、敢于冒险的少年感”。借的是精神，不得复制或模仿任何现有影视、小说、动漫角色或真人形象。

把试卷放进文件夹，然后告诉 Agent：**“开始使用 Peter Zhou。”**

它会看懂手写答案和老师批改，把错题收好，找出为什么错，换一种更容易懂的方式讲明白，再陪学生练到真正掌握。

不是 OCR，不需要常驻服务。Agent 负责理解与教学，Python 脚本负责数据、状态、裁图、PDF、计分和校验。

第一次使用请看：[Peter Zhou 小白使用说明（一页版）](docs/QUICKSTART_ZH.md)。

> 看见错因，讲透原理，练到会为止。每解决一道错题，就修好一块知识世界。

## 核心能力

| 能力 | Peter Zhou 做什么 |
| --- | --- |
| 试卷识别 | 接收 `.pdf`、`.png`、`.jpg`、`.jpeg`；用 Agent 原生视觉理解手写、批改、跨页题目与乱序页码，不以 OCR 为主路径 |
| 错题入库 | 按学科维护原题、学生答案、正确答案、错因、解题思路、知识点、公式、上下文、截图和安全配图 |
| 错题详解 | 生成可归档 HTML，展示学生为什么会错、题目真正考什么、正确思路、第一性原理和举一反三练习 |
| 订正闭环 | 生成可打印 PDF 或电子 HTML；支持 Agent 对话答题、HTML 提交 JSON、打印后扫描三种回传方式 |
| 掌握评价 | 原题答对 `+1`，关联举一反三答对 `+1`；最新原题再次答错会重新进入订正队列 |
| 系统学习 | 从错题证据与审核知识图谱生成动态 HTML 课程，把较大的知识主题拆成连贯机制和分层练习 |
| 学习总览 | 在 Agent 对话中展示错题、进度、薄弱点、待入库试卷和常用操作；可选 Minecraft 知识世界视图 |

默认学科：数学、物理、化学、英语、语文、历史、道德与法治、生物、地理。

## 一张图看懂闭环

```mermaid
flowchart LR
    A[试卷 PDF / 图片] --> B[Agent 原生视觉]
    B --> C[脚本校验与错题入库]
    C --> D[错题详解 HTML]
    C --> E[订正卷 PDF / HTML]
    C --> F[知识点系统课程]
    D --> G[学生作答]
    E --> G
    F --> G
    G --> H[统一提交与批改]
    H --> I[掌握度与再次订正]
    I --> J[Agent Dashboard]
    J --> D
    J --> E
    J --> F
```

## 安装

### 环境

- macOS 或 Linux
- Python 3.9+
- 能读取图片的 Agent 运行环境
- PDF 转图建议安装 Poppler：macOS 使用 `brew install poppler`
- 打印功能使用系统 CUPS，仅在需要直接打印时启用

### 1. 获取代码

```bash
git clone https://github.com/szsip239/peter-zhou.git
cd peter-zhou
```

依赖安装始终是显式行为；只有传入 `--install-dependencies` 时安装脚本才会调用 pip，Skill 和诊断脚本本身不会修改 Python 环境。

### 推荐：一键安装

准备一个本地试卷目录，然后运行：

```bash
mkdir -p "$HOME/PeterZhouPapers"
python3 install.py \
  --source-dir "$HOME/PeterZhouPapers" \
  --agent codex \
  --install-dependencies
```

Claude Code 使用 `--agent claude`；同时安装到两个 Agent 时重复参数：`--agent codex --agent claude`。脚本会幂等创建 Skill 链接、私有运行配置，并执行 Doctor 与 Smoke。它不会保存凭据，也不会覆盖指向其他目录的已有 Skill。

Peter Zhou 没有常驻服务或单独启动器。安装完成后打开对应 Agent，直接说：

```text
开始使用 Peter Zhou
```

下面是同一流程的手工安装方式。

### 2. 安装 Skill

先安装 Python 依赖：

```bash
python3 -m pip install -r requirements.txt
```

Codex 用户把同一目录链接到 `$CODEX_HOME/skills`（默认 `~/.codex/skills`）：

```bash
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills"
ln -s "$(pwd)/skills/peter-zhou" "${CODEX_HOME:-$HOME/.codex}/skills/peter-zhou"
```

Claude Code 用户可另外链接：

```bash
mkdir -p ~/.claude/skills
ln -s "$(pwd)/skills/peter-zhou" ~/.claude/skills/peter-zhou
```

使用通用 Agent Skills 目录的客户端可改为链接到 `~/.agents/skills/peter-zhou`。

### 3. 初始化本地目录

首次使用时指定试卷来源目录。该目录只扫描顶层的 `.pdf`、`.png`、`.jpg`、`.jpeg`，不会递归处理子目录。

```bash
mkdir -p "$HOME/PeterZhouPapers"
python3 skills/peter-zhou/scripts/runtime_config.py init \
  --source-dir "$HOME/PeterZhouPapers" \
  --json
```

私有配置写入 `~/.peter-zhou/config.json`，学生数据默认写入 `~/.peter-zhou/data`；两者都不进入 Git。已有数据目录可在初始化时通过 `--data-dir <dir>` 指定。更换目录时显式加 `--force`，避免误覆盖配置。

高级场景可将远程 Windows 文件夹作为来源，但仍使用同一套代码和统一刷新入口：

```bash
python3 skills/peter-zhou/scripts/runtime_config.py init-ssh \
  --ssh-target <user@host> \
  --remote-dir '<windows-paper-directory>' \
  --cache-dir "$HOME/.peter-zhou/source-cache" \
  --identity-file "$HOME/.ssh/id_ed25519" \
  --json
```

`--identity-file` 可省略；省略时使用标准 SSH 配置或运行时 `SSHPASS`。配置只保存连接目标、目录和可选私钥路径，不保存密码、私钥内容或 API Key。普通单机用户不需要此模式。

### 4. 验证安装

```bash
python3 skills/peter-zhou/scripts/doctor.py --json
python3 skills/peter-zhou/scripts/smoke_test.py --json
```

`doctor.py` 只检查能力，不做安装；`smoke_test.py` 使用临时数据，不读取真实学生错题。

## Agent 兼容性

| Agent 环境 | 状态 | 说明 |
| --- | --- | --- |
| OpenAI Codex | 已验证 | 使用 `agents/openai.yaml` 和标准 `SKILL.md` 路由，可调用本地 Python 与原生视觉 |
| Claude Code | 已验证 | 将同一 Skill 目录链接到 `~/.claude/skills/peter-zhou` |
| 其他 Agent Skills 客户端 | 协议兼容 | 需要能读取分层 `SKILL.md`、调用本地命令、查看图片/PDF 渲染结果并返回结构化 JSON；尚未逐一验收 |
| 纯网页聊天产品 | 不直接支持 | 无本地文件系统和脚本执行能力时，无法完成耐久入库与 PDF/HTML 资产生成 |

当前发布版支持 macOS 和 Linux。Windows 可作为试卷来源，但 Peter Zhou 主运行环境尚未完成原生 Windows 验收。

## 开始使用

在 Agent 对话中直接说：

```text
开始使用 Peter Zhou
```

Navigator Skill 会先生成实时学习驾驶舱。也可以直接发出具体请求：

```text
检查待入库试卷
讲解一道优先级最高的数学错题
开始今日 10 分钟对话订正
生成一份可打印订正卷
系统学习完全平方公式
打开 Minecraft 知识世界
```

命令行查看同一份实时总览：

```bash
python3 skills/peter-zhou/scripts/chat_dashboard.py \
  --data-dir "$HOME/.peter-zhou/data" \
  --top-n 3
```

生成只读 Minecraft Dashboard：

```bash
python3 skills/peter-zhou/scripts/chat_dashboard.py \
  --data-dir "$HOME/.peter-zhou/data" \
  --top-n 5 \
  --minecraft-html "$HOME/.peter-zhou/data/dashboard/minecraft/index.html"
```

浏览器页面不会直接修改数据。Dashboard 将已掌握错题数与掌握总分并列展示；掌握总分由错题库现有订正计数实时汇总，不另建学习数据库。页面按钮复制自然语言指令，实际识别、出题、批改和持久化仍回到 Agent 与脚本完成。Dashboard JSON 中的每个动作同时提供稳定 `action_id` 和受控 `execution` 数据；Agent 优先使用其中的 `argv` 或子 Skill 路由，不再重新拼装命令。

Agent 集成使用同一命令的 `--json` 输出：发送其中的 `markdown` 给用户，并保留 `actions` 处理编号回复，一次调用即可完成展示和路由。

## 项目架构

```mermaid
flowchart TB
    U["学生 / 家长"] --> H["Agent Host<br/>Codex / Claude Code"]
    H --> N["Peter Zhou Navigator<br/>理解意图并路由"]
    N --> S["Focused Subskills<br/>识别 · 入库 · 详解 · 订正 · 系统学习 · 总览 · 电视投影"]
    S --> W["workflow.py<br/>可恢复工作流与唯一下一步"]
    W <--> A["Agent 判断层<br/>原生视觉 · 批改 · 错因推断 · 教学设计"]
    W --> P["确定性 Python 核心<br/>校验 · ID · 状态 · 裁图 · 计分 · 渲染"]
    C["私有 runtime config<br/>来源目录 · 数据目录 · 可选家庭控制 / 电视"] --> W
    P --> D[("本地学生数据<br/>JSON · 截图 · 学习资产")]
    P --> F["学生资产<br/>PDF · HTML · PNG"]
    P --> HC["可选家庭控制<br/>学习通行判定 · iKuai · DLNA"]
    P --> TV["按需电视投影<br/>原生 TV APK · 浏览器兼容"]
    HC --> HD["家庭网络 / 电视"]
    TV --> HD
    D --> B["Agent Dashboard<br/>进度 · 薄弱点 · 下一步"]
    F --> U
    B --> H
```

Peter Zhou 的主入口是 [Navigator Skill](skills/peter-zhou/SKILL.md)。它只负责路由，具体能力由独立子 Skill 完成。

| 子 Skill | 职责 |
| --- | --- |
| `recognition/` | 文件发现、PDF 渲染、原生视觉识别、豆包复核或 fallback |
| `mistake-bank/` | 错题校验、入库、审核、裁图与查询 |
| `explanation/` | 单题详解、HTML 页面和小黑教学漫画 |
| `correction-practice/` | 对话订正、电子卷、打印 PDF、扫描卷批改与计分 |
| `knowledge-learning/` | 图谱约束的系统知识课程与动态教学卡片 |
| `tv-display/` | 将已验证 Dashboard、错题讲解页或知识课程按需投到原生 TV APK；浏览器保留为兼容适配器 |
| `home-control/` | 可选的每日学习通行判定和受限家庭设备适配 |
| `overview/` | 掌握进度、薄弱知识点、资产入口和 Dashboard |

正常工作流统一使用：

```bash
python3 skills/peter-zhou/scripts/workflow.py start \
  --data-dir data \
  --kind <workflow-kind> \
  --json

python3 skills/peter-zhou/scripts/workflow.py resume \
  --data-dir data \
  --workflow-id <workflow-id> \
  --agent-output <structured-output.json> \
  --json

python3 skills/peter-zhou/scripts/workflow.py metrics \
  --data-dir data \
  --json
```

支持的 `workflow-kind`：

- `paper_recognition`
- `paper_recognition_batch`
- `answer_grading`
- `mistake_explanation`
- `knowledge_courseware`
- `correction_paper`
- `agent_chat_review`

每次调用都返回 `workflow_result.v1` 和唯一的 `next_action`。Agent 只完成当前需要视觉、批改或教学判断的一步；脚本控制状态转换、幂等写入和下一步路由。

多份待入库试卷使用一个批量父工作流，manifest 作为重复参数传入：

```bash
python3 skills/peter-zhou/scripts/workflow.py start \
  --data-dir data \
  --kind paper_recognition_batch \
  --source-manifest data/source-manifests/paper-0001.json \
  --source-manifest data/source-manifests/paper-0002.json \
  --json
```

批次每次只给 Agent 一份试卷的提示词和图像。每次 `resume` 后脚本自动推进，单卷失败不会阻塞后续试卷；相同批次会复用已完成和中断中的子工作流，只有显式 `--refresh` 才重新识别。

`metrics` 按工作流类型汇总脚本耗时、Agent 任务与等待、提示词/图片字节数、外部 fallback 和缓存命中。指标使用固定字段与枚举，只记录运行数据，不保存题干、答案、学生文本或文件路径。订正出题和答题批改的 Agent 任务包由脚本生成最小投影并去重，同一份耐久记录不会被反复塞入提示词。

“今日 10 分钟复习”在问题展示时提供仅供 Agent 读取的评分依据。学生回答后，Agent 用 `agent_chat_item_grading.v1` 与答案一起执行一次 `resume`，脚本仍通过统一答题提交和计分通道落库；旧的答案提交、再单独批改路径继续兼容。

系统知识课程先用一个命令准备图谱、错题证据与分层练习：

```bash
python3 skills/peter-zhou/scripts/knowledge_graph.py \
  prepare-courseware-inputs \
  --data-dir data \
  --subject math \
  --topic complete-square \
  --json
```

命令只返回一个结构化 `next_action`。Agent 按要求补充主题包或选择一个学习单元后，使用返回的 `resume_argv` 继续；脚本负责校验、复用中间产物，并给出准确的 `knowledge_courseware` 工作流命令。正常流程无需逐个调用图谱审计、切片和练习选择子命令。

## 数据与安全边界

所有学生数据默认保存在运行主机的 `~/.peter-zhou/data/`。仓库内 `data/` 同样被 Git 忽略，适合显式选择为已有数据目录。

```text
data/
├── source-documents.json       # 原始文件处理状态
├── mistake-bank/               # 分学科错题库
├── mistake-crops/              # 审核用错题截图
├── student-assets/             # 可安全用于试卷的题目配图
├── explanations/               # 结构化错题解析
├── explanation-pages/          # 错题详解 HTML
├── practice-questions/         # 可持久化举一反三题
├── correction-papers/          # PDF / HTML 订正卷
├── answer-submissions/         # 提交、处理与失败记录
├── knowledge-preparations/     # 可恢复的课程前置选择与图谱切片
├── knowledge-modules/          # 系统知识课程
└── workflows/                  # 可恢复工作流状态
```

关键约束：

- 模型不直接编辑耐久 JSON；所有写入经过 Python 校验器。
- 原始错题截图可包含学生答案和红笔批改，但绝不直接打印到订正卷。
- 可打印图表必须使用审核通过的安全真图裁剪或受控 SVG 重绘。
- API Key、SSH 密码、学生试卷和运行数据不得提交到 Git。
- 同一套生产数据只由一台运行主机负责写入；开发调试只使用一次性快照。

豆包仅作为原生视觉结果的复核或 fallback。需要时在运行机私有的 `~/.peter-zhou.env` 中配置：

```bash
ARK_API_KEY=<your-key>
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/plan/v3
ARK_MODEL=doubao-seed-2.0-pro
```

## 掌握度规则

```text
mastery_score = 原题答对次数 × 1.0 + 关联举一反三答对次数 × 1.0
```

- `mastery_score >= 1.0` 且最新一次原题订正不是错误，当前视为已掌握。
- 最新原题再次答错时，历史分保留，但派生 `needs_repeat_correction=true`。
- 下一次订正会优先包含该原题，并强制至少增加一道关联举一反三题。
- Agent 必须使用脚本返回的 `grading_summary` 报告分数，不能自行计算或口述另一套规则。

错题详解 HTML 中的“练一下”也走同一闭环：浏览器只导出已作答题目且不携带
答案键；脚本从归档解析中找到标准答案，能确定的直接批改，其他答案交给 Agent
复核。处理后的提交保留在 `answer-submissions/processed/`，答对一次给关联错题
增加 `1.0`。

## 可选电视投影

Dashboard、错题讲解页和已验证知识课程默认通过独立 Home Hub 与通用 Home Display
客户端显示；Peter Zhou 原生 APK 和电视浏览器只作为显式回退。DLNA 只保留网络状态短提醒
和明确标注的静态兜底，HTML 不通过 DLNA 发送。电视投影只读、按需调用，不会把 Peter Zhou
变成第二个常驻服务或让 Home Hub 持有学生数据。

正常投送由 Agent 调用薄 Adapter；当只有一台电视在线时无需设备配置：

```bash
python3 skills/peter-zhou/scripts/tv_display.py show-home-hub \
  --asset-kind explanation \
  --asset-ref explanation-pages/math/explanation-math-0001/index.html \
  --hub-url http://<private-hub-ip>:<port> \
  --json
```

Adapter 会生成无旧 manifest、资源相对引用、零服务器依赖的 portable 页面，再交给通用
`home-hub present` 编译和投送；只有收到 rendered Receipt 才报告成功。`status` 与 `stop`
复用本地归档的 Home Hub Session 路由元数据，不读取或改写错题与掌握度。Home Hub 页面
只复制其编译器支持的 HTML/CSS/图片/字体等资源；PDF 等下载文档在电视投影中保留标题但
变成无跳转链接，原始 Dashboard 和本机可下载文件保持不变。

原生 Android TV APK 已完成安装、遥控器和三类页面实机验收，实现记录见
[#28](https://github.com/szsip239/peter-zhou/issues/28)：APK 内置原生电视导航和
WebView 学习页运行时，不再调用电视系统浏览器。学生专属页面仍由运行主机动态生成、
校验并作为内容包推送，不会编译进公开 APK。原生客户端代码、离线 MathJax、内容包
构建和固定 ADB 适配器已实现。部分 TCL 固件会主动切回电视输入，因此原生模式使用
管理员安装时授权的只读全屏展示服务；服务只在 `show` 会话内运行，到期、返回或
`stop` 后撤下。`0.2.3` 已在 TCL Android 9 电视完成 Dashboard、错题详解和知识
课程三类实机验收；浏览器适配器继续作为其他设备的兼容路径。

以下是旧 Peter APK/ADB 回退路径的管理员配置，仅在明确回退时使用：

```bash
python3 skills/peter-zhou/scripts/runtime_config.py configure-tv-display \
  --host <private-tv-ip> \
  --adb-port 5555 \
  --adapter native \
  --session-seconds 1800 \
  --json

python3 skills/peter-zhou/scripts/doctor.py --workflow tv_display --json
python3 skills/peter-zhou/scripts/tv_display.py probe --json
```

需要 Google 官方 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)。
Skill 会从 `PETER_ZHOU_ADB`、`PATH` 或 `~/.local/bin/adb` 查找工具，但不会自动安装，
也不会绕过电视端的网络调试授权。

管理员在仓库根目录构建并安装固定客户端：

```bash
clients/android-tv/build.sh --json
clients/android-tv/install.sh --serial <private-tv-ip:5555> --json
```

已验证的 TCL 固件禁用了普通 `adb install` 时，管理员可以显式增加
`--tcl-vendor`。该选项只允许安装固定 `com.peterzhou.tv` APK；Agent 和学生对话均
不能传入包名、Activity、安装服务、远端路径或任意 ADB 参数。

多台管理员主机可以分别配置同一台电视。每台主机都保留自己的私有 runtime config
和 ADB 密钥，并在电视上独立授权一次；不要在主机之间复制 ADB 私钥或学生 `data/`。
开发机可以使用自己的非权威开发数据投屏，运行机仍以其本地 `data/` 为唯一学生数据源。

投放实时 Dashboard：

```bash
python3 skills/peter-zhou/scripts/chat_dashboard.py \
  --data-dir "$HOME/.peter-zhou/data" \
  --top-n 5 \
  --minecraft-html "$HOME/.peter-zhou/data/dashboard/minecraft/index.html"

python3 skills/peter-zhou/scripts/tv_display.py show \
  --asset-kind dashboard \
  --asset-ref dashboard/minecraft/index.html \
  --json
```

投放已验证知识课程：

```bash
python3 skills/peter-zhou/scripts/tv_display.py show \
  --asset-kind knowledge_courseware \
  --asset-ref knowledge-modules/<subject>/topic-*/courseware.html \
  --json
```

投放已归档错题讲解页：

```bash
python3 skills/peter-zhou/scripts/tv_display.py show \
  --asset-kind explanation \
  --asset-ref explanation-pages/<subject>/explanation-<id>/index.html \
  --json

python3 skills/peter-zhou/scripts/tv_display.py status --json
python3 skills/peter-zhou/scripts/tv_display.py stop --json
```

原生模式只接受配置数据目录内的三类固定资产。脚本递归收集 HTML、CSS、图片、SVG 和
本地 iframe，生成带逐文件 SHA-256 的 `tv_content_bundle.v1`，把外部 MathJax 替换
为 APK 内置 TeX-to-SVG 运行时，并只向固定应用目录推送一个 ZIP。APK 校验全部文件后
才显示，最多保留八份可删除缓存。电视版移除答题框和提交 JSON 脚本；答题和计分继续
在 MacBook 或手机上走原有批改流程。浏览器兼容模式仍使用原来的限时 token 会话。

## 可选学习通行控制

家庭控制默认关闭，并且不影响普通 Peter Zhou 安装。启用时仍使用私有
`~/.peter-zhou/config.json`，路由器凭据、家庭地址和流量日志不得进入 Git。

```bash
python3 skills/peter-zhou/scripts/runtime_config.py configure-home-control \
  --config "$HOME/.peter-zhou/config.json" \
  --timezone Asia/Shanghai \
  --daily-mastery-threshold 10 \
  --service bilibili=PZ_BLOCK_GAME \
  --service delta_force=PZ_BLOCK_GAME \
  --dlna-host <private-tv-ip> \
  --display-seconds 10 \
  --ikuai-url <local-ikuai-url> \
  --ikuai-username <web-admin-name> \
  --ikuai-password-env PETER_ZHOU_IKUAI_PASSWORD \
  --ikuai-rule-binding PZ_BLOCK_GAME=acl_l7:<pre-created-rule-name> \
  --json

python3 skills/peter-zhou/scripts/learning_access.py evaluate \
  --config "$HOME/.peter-zhou/config.json" \
  --at <offset-aware-iso-time> \
  --json

python3 skills/peter-zhou/scripts/learning_access.py refresh \
  --config "$HOME/.peter-zhou/config.json" \
  --trigger keyword \
  --adapter ikuai \
  --at <offset-aware-iso-time> \
  --json

python3 skills/peter-zhou/scripts/home_control_observation.py compile \
  --config "$HOME/.peter-zhou/config.json" \
  --input <private-bilibili-observation.json> \
  --input <private-delta-force-observation.json> \
  --at <offset-aware-iso-time> \
  --output <private-observation-report.json> \
  --json
```

`ikuai_control.py probe/status` 是管理员安装与开发阶段的只读诊断命令，不是学生
功能。当前密码环境变量接入只用于 POC；正式运行时，学生侧 Agent 不得获得路由器
密码、session 或通用开关命令。

当前 MVP 在可信管理员环境中运行：批改成功后只做单向解锁检查；用户明确提到
“网络”或“阻断”时执行一次完整策略检查，可能恢复阻断。Dashboard、午夜、启动和
唤醒都不会自动操作路由器。权限隔离和自动定时恢复留在
[#27](https://github.com/szsip239/peter-zhou/issues/27)。
配置只保存 API 地址、Web 用户名和密码环境变量名；密码、session cookie 和 API
响应中的家庭网络数据不会进入仓库。iKuai 的 SSH 远程维护账号进入的是受限控制台，
不用于访问控制自动化；浏览器自动化也不是生产依赖。

每日增量等于 Dashboard 当前 `total_mastery_score` 减去当天起始总分；达到
`10.0` 后两个全网服务一起解锁。当前代码已提供每日基线、批改单向解锁、
`网络`/`阻断` 完整检查，以及按预绑定 `acl_l7` 规则名称定位、幂等切换和回读验证
的 iKuai 适配器。DLNA 适配器使用标准 UPnP AVTransport，只在网络规则实际发生
锁定/解锁转换时显示 8–10 秒全屏 PNG；它会先读取当前媒体状态，结束后尽量恢复
原 URI，并回读确认提示图已经成为当前媒体。若电视不支持清空 URI，脚本会停止播放、
标记残留提示 URI 并在后续调用中忽略它，避免把失效临时地址当成用户媒体恢复。
通知失败不会回滚批改和网络变更。电视实机 A/B 验收进度见
[#26](https://github.com/szsip239/peter-zhou/issues/26)。

订正卷优先利用卷面空间：长阅读材料可以从当前页开始，并按打印页码自然跨页。
原题和举一反三题在出卷前必须分别归档非空 `correct_answer` 和
`expected_answer`；当前不带可打印资产合同的举一反三题不得依赖图片、图表或复杂
几何构造。不合格候选会在写入题库和生成 PDF 前被拒绝并要求修复或重新出题。
扫描回卷时，视觉模型只识别题目对应关系、学生答案及题干/配图缺陷。脚本先用归档
答案确认规范化精确文本、仅句末标点不同的短答案，以及数值相等的纯数字/分数字面量；
百分号、单位、变量、表达式和其他不匹配项仍交给 Agent 复核，再统一入库和计分。

## 开发与验证

安装开发依赖并运行完整测试：

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m unittest discover -s tests
```

其他诊断命令：

```bash
python3 skills/peter-zhou/scripts/data_doctor.py audit --data-dir data --json
python3 skills/peter-zhou/scripts/data_doctor.py storage --data-dir data --json
python3 skills/peter-zhou/scripts/data_doctor.py prune-cache --data-dir data --dry-run --json
python3 skills/peter-zhou/scripts/workflow.py metrics --data-dir data --json
```

只有 `rendered-pages/` 与 `recognition-runs/` 被视为可重建缓存。错题库、截图、安全配图、课程、讲解、订正卷和答题提交不会被缓存清理命令删除。

## 更新与发布维护

Peter Zhou 只维护一套公开代码，不维护“公开版”和“自用版”两个长期分支。机器差异全部放在 Git 之外的 `~/.peter-zhou/config.json`、环境变量和学生数据中。

普通安装更新：

```bash
git pull --ff-only origin main
python3 -m pip install -r requirements.txt
python3 skills/peter-zhou/scripts/doctor.py --json
python3 skills/peter-zhou/scripts/smoke_test.py --json
```

软链接继续指向同一仓库，无需重新安装 Skill；更新不会覆盖私有配置和学生数据。

本地开发遵循同一主线：从 `main` 拉取，建立功能分支，运行相关测试与完整测试，提交并推送到 GitHub，再由运行主机 `git pull --ff-only` 更新代码。不要把运行机配置、学生 `data/`、试卷、日志或环境文件复制进提交；确需真实数据调试时只拉取一次性快照，不反向写回。

## 参考与设计边界

Peter Zhou 借鉴了 K12 Smart Teacher、TeachAny、Marble、K12-KGraph、JSXGraph 和 Physics Notebook 的部分方法，但所有外部参考项目都隔离在本地 `.reference-projects/`，不作为运行依赖。

详细取舍见 [REFERENCE_PROJECTS.md](REFERENCE_PROJECTS.md) 和 [Reference Adaptation](docs/agents/REFERENCE_ADAPTATION.md)。产品原则见 [PRODUCT.md](PRODUCT.md)。

Peter Zhou 自有代码采用 [MIT License](LICENSE)。打包的 TeachAny、Marble 和 K12-KGraph 来源资产及其规范化数据保留上游许可证，详见 [Third-Party Notices](THIRD_PARTY_NOTICES.md)；其中 K12-KGraph 数据仍受 CC BY-NC-SA 4.0 的非商业与相同方式共享约束。

## 发布

版本记录见 [CHANGELOG.md](CHANGELOG.md)。

发布前必须通过：

```bash
python3 skills/peter-zhou/scripts/doctor.py --json
python3 skills/peter-zhou/scripts/smoke_test.py --json
python3 -m unittest discover -s tests
git diff --check
```

只打包 Skill 本体：

```bash
git archive --format=zip \
  --prefix=peter-zhou/ \
  --output=peter-zhou-skill.zip \
  HEAD:skills/peter-zhou
```

遇到可复现产品问题，可让已安装端 Agent 按 [Issue Reporting](skills/peter-zhou/references/issue-reporting.md) 提交脱敏 Issue；学生答案、试卷、密钥、绝对路径和未脱敏日志不得上传。
