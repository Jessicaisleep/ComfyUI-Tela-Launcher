# ComfyUI 启动器（tela 版）

Windows 上的 ComfyUI 整合包启动管理器，二次开发自 [黎黎原上咩 / MieMieeeee 的 ComfyUI-Mie-Package-Launcher](https://github.com/MieMieeeee/ComfyUI-Mie-Package-Launcher)，在原有启动/插件/依赖管理之上，集成了 **[tela](https://github.com/sfumato-ai/tela) 视频引擎**的安装、启动、参数配置与权重管理。

**本版本与上游原版的主要区别：**

- 内置 tela 视频引擎管理（安装、启停、43 项启动参数、日志）
- 新增「运行环境体检」页：依赖检测 + 权重本机检查 + 断点续传下载
- 移除启动器自动更新（自更新会拉上游发行包，覆盖掉 tela 适配）
- 移除作者页，作者信息与仓库地址只保留在公告栏
- 自带 tela ComfyUI 中文节点包（`tela-zh`，5 个节点）

**下载**：[本项目仓库](https://github.com/Jessicaisleep/ComfyUI-Tela-Launcher/releases/latest) · **原版**：[上游仓库](https://github.com/MieMieeeee/ComfyUI-Mie-Package-Launcher)

---

## 一、启动器该放在哪（先看这一节）

**核心规则：三个文件夹放在同一个根目录下，彼此平级。**

```
<任意根目录>\                    ← 例如 D:\ComfyUI
├─ tela-launcher\               ← ① 启动器（本程序，解压出来这个文件夹）
│  └─ ComfyUI启动器.exe
├─ COMFYUI\                     ← ② ComfyUI 整合包
│  └─ ComfyUI_ROB4101\
│     ├─ ComfyUI\
│     │  ├─ main.py
│     │  ├─ models\
│     │  └─ custom_nodes\
│     └─ python_embeded\
│        └─ python.exe
└─ tela-work\                   ← ③ tela 引擎包（由启动器自动安装，也可手动放）
   └─ pack\
      ├─ bin\tela.exe
      ├─ models\
      └─ assets\
```

**三条硬约束：**

| 约束 | 原因 |
| --- | --- |
| 启动器与 `COMFYUI\` 平级，**不要**放进 ComfyUI 目录内部 | 启动器扫描「包含 `ComfyUI/main.py` 的那一层」来识别环境；放进去会导致识别混乱，且 ComfyUI 更新会覆盖掉启动器 |
| `tela-work\` 与 `COMFYUI\` 平级，**不要**放进整合包内部 | 整合包更新会整包覆盖 ComfyUI 目录，tela 的 14 GB 引擎包会被一起冲掉 |
| `tela-work\` 建议放在**数据盘**而非 C 盘 | 引擎包 14.19 GB + 权重按需下载（INT8 全量约 100 GB） |

**实际验证过的部署路径**（本文档所有截图与数据出自这套）：

- 启动器 `D:\ComfyUI\tela-launcher`
- ComfyUI `D:\ComfyUI\COMFYUI\ComfyUI_ROB4101`
- tela 引擎 `D:\ComfyUI\tela-work`（`pack\` 子目录里是引擎本体）

> 如果你的整合包层级不同（比如 `COMFYUI\` 下直接就是 `ComfyUI\`，没有 `ComfyUI_ROB4101\` 这一层），不用改名。启动器会自动往下找含 `main.py` 的目录，也可以在「管理环境」里手动指定。

---

## 二、首次使用

1. **解压启动器**，双击 `ComfyUI启动器.exe`。
2. 打开「启动与更新」，看顶部「当前环境」是否正确。
   - 为空或多套整合包 → 点「管理环境」→「自动扫描」会自动列出同一根目录下的所有整合包；也可以「浏览」手动选目录。
   - 「ComfyUI 根目录」选**包含 `ComfyUI/` 子文件夹**的那一层（上图的 `ComfyUI_ROB4101`）。
   - 「Python 路径」选这套环境的 `python.exe`，便携版在 `python_embeded\`。
3. 切到「运行环境体检」，点「重新检测」。缺什么这里会列出来，能自动装的直接点按钮装。
4. 到「进阶服务 → tela 视频引擎」，点「安装」下载引擎（约 14 GB），装完点「一键启动」。
5. 启动成功后打开 ComfyUI，节点面板搜 `tela`，用「🔌 tela 连接检查」确认连通，就可以出片了。

---

## 三、功能说明

侧边栏分三组，共 11 个页面。

### 第一组：启动与更新

| 页面 | 做什么 |
| --- | --- |
| **启动与更新** | 一键启动 / 停止 / 重启 ComfyUI；启动选项（运行模式、端口、局域网访问、显存策略、注意力优化、自动打开浏览器、额外命令行选项与环境变量）；版本与更新（内核/前端/模板库/Python/Torch/驱动）；快捷目录（根目录、日志、输入、输出、插件、工作流、模型） |
| **进阶服务** | 四个标签页：WebUI 工作台、openjutsu、H3 短剧工作台（Beta）、**tela 视频引擎**。每个服务可独立安装/启动/更新，也能通过首页「同时启动」跟随 ComfyUI 一起起来 |
| **运行环境体检** | 见第四节，本版本新增 |
| **ComfyUI 实时日志** | 实时尾巴 ComfyUI 输出，INFO/WARN/ERROR 分级高亮，日志里的网址可点开；暂停、自动换行、新日志提醒、复制路径、保存为… |
| **后台任务** | 查看运行中与已完成的后台任务（插件更新、包安装、权重下载等），可切后台继续跑 |

### 第二组：插件与依赖

| 页面 | 做什么 |
| --- | --- |
| **插件管理** | 扫描 `custom_nodes`；搜索安装、URL 安装；按 Git/CNR/本地/可更新/已禁用筛选；批量启用、禁用、卸载、检查更新 |
| **Python 库管理** | 读当前环境的 Python 与 pip 版本；输入包名或粘贴 `pip install` 命令安装；搜索已装包，逐项升级/卸载 |
| **内核版本管理** | 查看内核/前端/模板库版本；更新到最新或仅稳定版；提交历史里切换任意 commit。**顶部有警告：更新会覆盖 `custom_nodes` 与模型映射** |
| **外置模型库管理** | 添加外部模型库（含 `checkpoints/`、`loras/` 等分类的根目录）；启用/设默认；生成并写入 `ComfyUI/extra_model_paths.yaml` |

### 第三组：系统

| 页面 | 做什么 |
| --- | --- |
| **系统设置** | 运行环境、窗口与托盘行为、界面渲染模式、缩放 |
| **关于** | 两个标签：「ComfyUI」与「启动器」。启动器标签里是版本号与仓库地址（**无自动更新按钮**，需自行去仓库下载） |

### 公告栏

首页公告栏为内置内容，写明：本版基于原作者「黎黎原上咩」的项目二次开发、原版与二次开发版各自的仓库地址、以及「本版已移除自动更新功能」。不再联网拉取远程公告。

---

## 四、运行环境体检（本版本新增）

这一页解决"装完不知道怎么算装好"的问题。分三块：

### 4.1 依赖体检

| 检测项 | 判定 | 可自动修 |
| --- | --- | --- |
| NVIDIA 显卡驱动 | 通过 `nvidia-smi` 读型号、驱动版本、显存、算力 | 否（提示去官网） |
| tela 引擎 | 跑 `tela --version` 验证可执行 + ABI 版本 | 是（直接下载对应 CUDA 变体） |
| VC++ 运行库 | 查注册表 x64 redistributable 版本 | 是（winget 安装） |
| ffmpeg / ffprobe | 找 PATH 或随包 ffmpeg，读版本号 | 是（下载解压） |
| Python 运行环境 | 读 ComfyUI 自带 `python_embeded` 的版本 | 否（版本偏高/偏低只给提示） |

状态三档：**通过** / **注意**（能用但有隐患，例如 Python 3.13 某些依赖没有预编译轮子）/ **不通过**（必需项缺失，阻塞启动）。

### 4.2 引擎权重

11 个权重项，分四类：主模型（DiT）、文本编码器、VAE、校准数据。每项显示大小、是否已就绪、以及下载按钮。

**同时扫描两个目录**，任一处命中即算已就绪：

1. `tela-work\pack\models\`（启动器装的位置）
2. `COMFYUI\...\ComfyUI\models\`（你原本 ComfyUI 里已有的权重）

这样已有的 INT8 权重不用重复下载。必备项标 `*`，缺了会阻塞出片；「图片 VAE」标为「需自备」——它不在公开分发里，自己放进 `models\vae\`。

下载支持断点续传，中途失败重试会接着传。

### 4.3 日志

检测过程与下载进度都在底部日志区，可复制。

---

## 五、tela 视频引擎

### 5.1 页面结构

「进阶服务 → tela 视频引擎」从上到下：

1. **启动控制** —— 一键启动/停止，运行状态，端口
2. **版本与更新** —— 安装目录、模型目录、引擎版本、ABI
3. **启动参数** —— 4 组共 43 项（见 5.2）
4. **怎么在 ComfyUI 里用** —— 节点清单与链路（见 5.3）
5. **引擎权重** —— 一行摘要 + 跳转「运行环境体检」
6. **实时日志** —— tela serve 的标准输出

### 5.2 启动参数（43 项，分 4 组）

这些是**引擎启动时一次性读取**的参数，改完必须重启服务才生效。

| 组 | 项数 | 内容 |
| --- | --- | --- |
| 服务 | 12 | 监听地址、API Key、CORS Origin、视频 CRF、像素格式、日志格式、任务保留秒数、最大排队数、请求体上限 MB、工作区上限 MB、允许本地路径、允许旧渲染端点 |
| 引擎 | 20 | 主模型 checkpoint、文本编码器、Tokenizer、量化方案、LoRA、激活校准表、预设、模型根、GPU 序号、GPU 利用率上限、Hadamard、常驻策略、Hessian 采集与目录、文本编码缓存、预载编解码器、重置状态、一次性模式、预览 |
| H3 模型 | 7 | 视频 VAE、解码 VAE、图像 VAE、音频 VAE、refmod、DWD 适配器、QKV 分块 |
| 显存与内存 | 4 | 显存预算、内存预算、溢写目录、CUDA Graph |

每组可折叠，默认只展开「引擎」。底部三个按钮：**保存参数**、**还原默认**、**预览命令行**（生成等价的 `tela serve ...` 命令，方便核对或手动跑）。

> **为什么这页不放提示词/尺寸/采样器**：那些是**每次请求**都能改的，在 ComfyUI 节点的输入框里调，改一次发一次请求，不用重启。两边各做一份 UI 会导致同一个值有两个真相，所以本页只做"启动时定死"的那一层。

### 5.3 在 ComfyUI 里用哪些节点

tela 在 ComfyUI 里是**以 `tela` 开头的一套中文节点**（节点包 `custom_nodes/tela-zh`，节点面板分类 `tela/中文面板`）。引擎先在上面的页面启动，节点通过「服务端口」连它。

| 节点显示名 | 用途 |
| --- | --- |
| 🚀 tela 启动命令 | 打印/生成 `tela serve` 启动命令，用来核对启动器里的参数 |
| 🔌 tela 连接检查 | 探活，确认节点能连上 `tela serve` |
| ⚡ tela 快速出片 | 9 个核心参数 + 可选参考图，日常出片先用这个 |
| 🎬 tela 专业视频 | 稀疏注意力、滑窗长视频、步缓存、参考缓存等进阶开关 |
| 🖼 tela 出图 | 单帧生成，返回 IMAGE 张量，可接后续节点 |

**典型链路：**

```
🔌 tela 连接检查 → ⚡ tela 快速出片 / 🎬 tela 专业视频 → VAEDecode → CreateVideo → SaveVideo
```

检查节点先跑通再出片——它能第一时间告诉你端口对不对、引擎在不在。

### 5.4 引擎包内容

`tela-work\pack\`（14.19 GB，1108 个文件）：

| 路径 | 内容 |
| --- | --- |
| `bin\` | `tela.exe` + `tela.dll` + `h3.dll` + `cudart64_13.dll` + `cublasLt64_13.dll` + 自带 ffmpeg |
| `models\diffusion_models\` | DiT 主模型（INT4 自量化版 10.97 GB） |
| `models\loras\` | `pika_h3_flex_ref2va_comfy_bf16`（1.82 GB） |
| `models\plato_keys\` | `qwen3vl_8b_to_h3_32b_ridge`（78 MB） |
| `assets\` | 激活校准表 `h3-act-scales`、`qwen3vl-act-scales`、qwen2 tokenizer |
| `comfyui-zh\` | tela 中文节点包（复制到 `custom_nodes\tela-zh`） |
| `presets\`、`prompts\`、`tools\`、`repo\` | 预设、示例提示词、工具脚本、源码副本 |
| `tela.cmd` | 手动启动入口（不经启动器时用） |

---

## 六、更新 ComfyUI 的注意事项

**更新内核、切换提交、应用整合包更新，都会重写 ComfyUI 目录内容。** 具体风险：

- `custom_nodes\tela-zh` 节点包可能被覆盖或清除 → ComfyUI 里 tela 节点消失
- `extra_model_paths.yaml` 里的外置模型映射可能被重置 → 权重找不回来
- 整合包整包更新时，若 `tela-work` 放在包内部，14 GB 引擎会被一起覆盖

「内核版本管理」与「整合包更新中心」两个页面顶部都有常驻警告。更新前建议：

1. 备份 `custom_nodes\tela-zh`（或记住它来自 `tela-work\pack\comfyui-zh`，随时能复制回来）
2. 确认 `tela-work` 与 `COMFYUI` 平级，不在包内
3. 更新完回「运行环境体检」重新检测一遍

**启动器本身不自动更新**，需要新版本请去 [本项目仓库](https://github.com/Jessicaisleep/ComfyUI-Tela-Launcher/releases) 下载。上游原版的自更新会拉上游发行包并覆盖安装，导致 tela 适配全部丢失，因此这一功能已被移除。

---

## 七、CLI 与开发

打包版的 `ComfyUI启动器-CLI.cmd` 支持 `status --json`、`start`、`stop`、`restart` 等命令，默认作用于 GUI 当前激活的环境。详见 [cli.md](cli.md)。

源码运行：`python __main__.py`。测试：`python -m pytest`。构建 Windows EXE：`python build.py`（见 [BUILD.md](BUILD.md)）。

- 仓库：https://github.com/Jessicaisleep/ComfyUI-Tela-Launcher
- 上游原版：https://github.com/MieMieeeee/ComfyUI-Mie-Package-Launcher
- tela 引擎：https://github.com/sfumato-ai/tela
