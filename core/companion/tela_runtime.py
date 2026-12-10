"""tela 引擎的 runtime: 路径解析 / 命令构建 / 就绪探针 / 启动参数清单.

服务形态 (2026-12-11 接入, 全部事实以源码为准):
   tela 是 sfumato-ai 的裸金属 C++/CUDA 推理引擎 (MiniMax-H3 家族).
   整合包形态是 `tela serve` —— 一个长驻 HTTP 服务 (OpenAI 兼容), 默认 8765
   (native/apps/tela/cli.h:35 的 usage 文本与 serve/http.cpp 一致).

与 h3-engine 的关键差异 —— 决定了本页存在的理由:
   1. **大批引擎参数只能在启动时定**. `OptionDef.http` 默认是
      `HttpPolicy::deny` (native/src/engine/pipeline.h:27), 它们通过
      `--key value` 在命令行给出, 进了 HTTP 请求体就被 400 拒绝
      (native/apps/tela/render_spec.cpp:708). 所以「启动参数」不是附属信息,
      而是引擎配置的主体.
   2. **没有 pip 依赖** —— tela 是静态链接单文件 exe, 只需 bin\\tela.exe.
   3. **就绪判据** = GET /v1/models 返回合法 JSON (OpenAI 兼容探测).
      serve 起来后会打印 `tela serve: ready model=... ready_s=...`
      (serve/http.cpp:349), 但那是 stderr 文本; 用 HTTP 探更可靠.

环境变量 (全部在源码里逐个核对过, 无一个是猜的):
   TELA_MODELS         主模型根 (可写). parse.h:310 writable_models_dir()
   COMFYUI_MODELS      **只读回退根**. parse.h:319 model_search_roots()
                       —— 关键: 语义是「第二个搜索根」, 不是开关.
                       值 "off"/"none" 才关闭 (parse.h:322)
   TELA_CACHE          缓存根 (含编译缓存). parse.h:398 default_cache_dir()
   TELA_SPILL_DIR      溢写目录. parse.h:404 default_spill_dir() → 默认 cache/spill
   TELA_OUTPUT_DIR     出片目录. apps/tela/output_name.h:88
   TELA_OUTPUT_NAME    出片命名模板. output_name.h:94
   TELA_VRAM_BUDGET    显存预算. parse.h:408
   TELA_RAM_BUDGET     内存预算. core/os/mem.cpp:606
   TELA_GPU_LIMIT      GPU 百分比上限. parse.h:426 default_gpu_limit()
   TELA_PRELOAD_CODECS 预载编解码器. parse.h:412
   TELA_CRF            视频 CRF. engine/media.cpp:602
   TELA_WORK_DIR       serve 工作目录. serve/http.cpp:369
   TELA_LISTEN         serve 监听 (host:port). http.cpp:370, 优先级低于 --listen
   TELA_CORS_ORIGIN    serve CORS. http.cpp:368
   TELA_API_KEY        serve 鉴权. http.cpp:397
   CUDA_VISIBLE_DEVICES 由 device 选项间接读取. core/check.cpp:129

注意: **不存在 TELA_ASSETS_DIR**. act-scales / qwen2-tokenizer 的位置是
   `os::executable_dir()/assets` 与 `/../assets` 等相对路径自动探测
   (models/common/quantize.cpp:55-57, models/h3/codecs.cpp:84-85),
   也就是我们布局里的 bin\\..\\assets. 所以不需要也不应该注入它.
"""
from __future__ import annotations

import os
import json
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

# tela 包目录名 (相对包根). 与 spec.TELA_SPEC.root 一致.
TELA_DIR_NAME = "tela-work"
# 引擎入口 (相对 root)
TELA_EXE_REL = "bin/tela.exe"
# serve 默认端口 (cli.h:35 / serve/http.cpp 一致)
DEFAULT_PORT = 8765
# 就绪探针路径 (OpenAI 兼容)
READY_PATH = "/v1/models"
# 启动器默认只绑环回
DEFAULT_HOST = "127.0.0.1"


# ---------------- 路径解析 ----------------

def resolve_paths(app: Any, env_id: Optional[str] = None) -> Dict[str, Any]:
    """解析 tela 运行所需的全部路径.

    返 {pkg_root, root, exe, models, comfyui_models, assets, outputs,
        cache, spill, presets, env_id}.
    """
    from core.companion import registry
    from core.companion.spec import TELA_SPEC

    cfg = getattr(app, "config", None)
    cfg = cfg if isinstance(cfg, dict) else {}
    pkg_root = registry.resolve_pkg_root(cfg, env_id=env_id)
    if pkg_root is None:
        raise RuntimeError("comfyui_root 解析失败 (config 环境 defective)")

    # root 用未 resolve 形态: 命令行里带各环境自己的路径 (junction 也保留)
    # configured_root 优先 (services.tela.root 配了绝对路径时) —— tela 的便携包
    # 常放在 comfyui_root 之外的独立目录, 靠 spec.root 相对包根够不到.
    root = registry.resolve_root_raw(app, TELA_SPEC, env_id=env_id)
    if root is None:
        root = Path(pkg_root) / TELA_DIR_NAME

    # tela 私有模型根: 包内 tela-work\models, 没有就回落 <包根>\models
    models = root / "models"
    if not models.is_dir():
        models = Path(pkg_root) / "models"

    # 共享 ComfyUI 权重根: tela 认 COMFYUI_MODELS 作为只读第二搜索根.
    #
    # 三级回退 —— 因为「环境配的 comfyui_root」经常和真实 ComfyUI 不在一起
    # (本机就是: config 里三个环境全是 E:\FF|E:\HH 的历史路径, 一个都不存在,
    #  真实 ComfyUI 在 D:\ComfyUI\COMFYUI\ComfyUI_ROB4101):
    #   1) services.tela.comfyui_models 显式覆盖 (绝对路径且存在)
    #   2) <包根>/ComfyUI/models 存在
    #   3) 都没有 -> None, 干脆不注入 COMFYUI_MODELS
    # 第 3 条很关键: 注一个不存在的根进环境变量, tela 会在报错里带上这个假路径
    # 去搜权重, 用户看到的是「checkpoint not found (searched: <不存在的目录>)」,
    # 比不注入更难排查.
    comfy_models = None
    override = _cfg_services(cfg).get("comfyui_models")
    if isinstance(override, str) and override.strip():
        p = Path(override.strip())
        if p.is_dir():
            comfy_models = p
    if comfy_models is None:
        p = Path(pkg_root) / "ComfyUI" / "models"
        if p.is_dir():
            comfy_models = p

    # 启动参数: 由「启动参数」页写进 config, 这里读出来.
    # 放在 paths 里是为了不改 manager._build_steps 的 3 参数签名 —— manager 里
    # 有 26 处 `spec.id == "openjutsu"/"h3-engine"` 硬分支, 动它风险大于收益.
    launch_args = _read_launch_args(cfg)

    return {
        "pkg_root": Path(pkg_root),
        "root": root,
        "exe": root / "bin" / "tela.exe",
        "models": models,
        "comfyui_models": comfy_models,
        "assets": root / "assets",
        "outputs": root / "outputs",
        "cache": root / "cache",
        "spill": root / "cache" / "spill",
        "presets": root / "presets",
        "launch_args": launch_args,
        "env_id": cfg.get("active_env_id") if not env_id else env_id,
    }


def _cfg_services(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """`config["services"]["tela"]` 节点 (没有就空 dict).

    config 可能是任意脏数据 (手工编辑/旧版本), 所以逐层 isinstance 检查.
    """
    try:
        node = cfg.get("services")
        node = node.get("tela") if isinstance(node, dict) else None
        return node if isinstance(node, dict) else {}
    except Exception:
        return {}


def _read_launch_args(cfg: Dict[str, Any]) -> List[str]:
    """从 config 读「启动参数」页的已存 argv.

    两种形态都认:
      services.tela.launch_argv : 已经是拼好的 list (页面保存时 build_argv 的结果)
      services.tela.launch      : 表单值 dict {key: value}, 现场拼
    拼装失败不影响启动 —— 退化成空, 让引擎全用默认 (宁可不启动配置也不要
    因为一条脏数据起不来).
    """
    try:
        node = cfg.get("services") or {}
        node = node.get("tela") or {}
        argv = node.get("launch_argv")
        if isinstance(argv, list) and argv:
            return [str(a) for a in argv]
        form = node.get("launch")
        if isinstance(form, dict) and form:
            return build_argv(form)
    except Exception:
        pass
    return []


def check_deps(paths: Dict[str, Any], *, timeout: int = 20) -> Dict[str, Any]:
    """依赖闸门: tela 唯一硬依赖是 bin\\tela.exe 存在且能跑.

    tela 是静态链接的单文件 exe, 没有 pip 依赖 —— 所以这里不做 pip 检查,
    只验可执行文件 + 同目录 CUDA 运行库. 真正确认「能跑」由 ready_probe 做.
    """
    exe = Path(paths["exe"])
    if not exe.exists():
        return {"ok": False, "missing": ["bin/tela.exe"],
                "detail": "tela 引擎未就位: 找不到 %s" % exe}
    bindir = exe.parent
    dlls = [p.name for p in bindir.glob("*.dll")]
    warns: List[str] = []
    if not any("cudart" in d.lower() for d in dlls):
        warns.append("bin 下没有 cudart*.dll —— tela.exe 可能加载不到 CUDA 运行时")
    if not any("cublas" in d.lower() for d in dlls):
        warns.append("bin 下没有 cublas*.dll —— 量化/大矩阵乘可能失败")
    return {"ok": True, "missing": [], "warnings": warns,
            "detail": "tela.exe 就位 (%d 个 DLL)" % len(dlls)}


# ---------------- 命令构建 ----------------

def build_env(paths: Dict[str, Any]) -> Dict[str, str]:
    """构造子进程环境: 继承系统 env, 再注入 tela 认识的变量.

    只注入真实存在的变量名 (见模块 docstring 的核对表). 不注入
    TELA_ASSETS_DIR —— 它不存在, assets 靠 exe 相对路径自动发现.

    COMFYUI_MODELS 给的是「共享 ComfyUI 权重」: tela 会把它当第二搜索根,
    所以我们 tela-work\\models 里只放 ComfyUI 没有的那几个, 其余全复用.
    """
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["TELA_MODELS"] = str(paths["models"])
    env["TELA_CACHE"] = str(paths["cache"])
    env["TELA_SPILL_DIR"] = str(paths["spill"])
    env["TELA_OUTPUT_DIR"] = str(paths["outputs"])
    # 只有真解析到共享权重根才注入; None 时把继承来的也删掉, 免得父进程环境里的
    # 一个失效路径被子进程继承过去 (见 resolve_paths 的三级回退注释).
    comfy_models = paths.get("comfyui_models")
    if comfy_models:
        env["COMFYUI_MODELS"] = str(comfy_models)
    else:
        env.pop("COMFYUI_MODELS", None)
    return env


def build_steps(paths: Dict[str, Any], ports: Dict[str, int],
                comfy_port: int, launch_args: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """tela serve 的启动步骤 (唯一一个长驻进程).

    命令: <root>\\bin\\tela.exe serve [launch_args...] --port <port>
    工作目录 = root (tela 按 cwd 解析 presets/ 与 assets/ 相对路径)

    launch_args 由「启动参数」页组装 (见 build_argv); 空则起最小 serve.
    注意 --port 放在最后: serve/http.cpp:377 的 FlagCursor 顺序无关,
    但把我们的端口放末尾可读性最好且不会被用户串覆盖.
    """
    port = int(ports.get("app", DEFAULT_PORT))
    root = Path(paths["root"])
    env = build_env(paths)

    cmd: List[str] = [str(paths["exe"]), "serve"]
    if launch_args is None:
        launch_args = paths.get("launch_args") or []
    if launch_args:
        cmd.extend(str(a) for a in launch_args)
    cmd.extend(["--port", str(port)])

    return [{"role": "app", "kind": "long", "cmd": cmd, "env": env,
             "cwd": str(root)}]


def log_mode() -> str:
    """子进程输出直写日志文件.

    与 h3_runtime 同理: launcher 退出后管道读端就没了, 长驻服务再写 stdout
    会 BrokenPipeError. tela serve 每个请求都写日志, 必须走文件.
    """
    return "file"


# (exe 路径, mtime_ns, size) -> 版本串. 刷新页面会很频繁地调 read_version,
# 每次 spawn 一个 100 MB 的进程(150 ms) 太亏, 所以按"二进制本身变了才重读"缓存.
_VERSION_CACHE: Dict[tuple, str] = {}


def read_version(root: Optional[str]) -> str:
    """读 tela 版本串, 形如 "0.5.18 (abi v5)".
    `tela --version` 是合法用法, 且**不初始化 CUDA**(实测 138–176 ms, 纯读 .rdata
    并打印). 所以这里直接跑它, 比刮 100 MB exe 或看文件尺寸靠谱得多 —— 原先那版
    注释写的「tela 没有 --version flag」是错的, 已实测纠正.

    结果按 (exe 路径, mtime, size) 缓存: 每次刷新页面都 spawn 一个进程太浪费.
    """
    if not root:
        return "未安装"
    try:
        exe = Path(root) / TELA_EXE_REL
        if not exe.is_file():
            return "未安装"
        st = exe.stat()
        key = (str(exe), st.st_mtime_ns, st.st_size)
        cached = _VERSION_CACHE.get(key)
        if cached is not None:
            return cached

        version = ""
        try:
            import subprocess
            out = subprocess.run(
                [str(exe), "--version"],
                capture_output=True, text=True, errors="ignore",
                timeout=10,
                # 别让子进程弹窗 / 继承控制台
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            text = ((out.stdout or "") + (out.stderr or "")).strip()
            # 输出: "sfumato tela 0.5.18 (abi v5)" -> 取 "tela " 之后的部分
            if text:
                marker = "tela "
                i = text.find(marker)
                version = text[i + len(marker):].strip() if i >= 0 else text.splitlines()[0].strip()
        except Exception:
            version = ""

        if not version:
            # 拿不到版本号时退回到尺寸+日期, 至少可辨认
            import datetime
            size_mb = st.st_size / (1024 * 1024)
            ts = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d")
            version = f"{size_mb:.1f} MB · {ts}"

        _VERSION_CACHE.clear()
        _VERSION_CACHE[key] = version
        return version
    except Exception:
        return "未知"


# ---------------- 启动参数 → argv ----------------

def build_argv(fields_values: Dict[str, Any], options_meta: Optional[Dict[str, Any]] = None) -> List[str]:
    """把「启动参数」页的表单值拼成 argv.

    fields_values: {key: value}. value 形状由字段 kind 决定:
        flag      -> truthy 才发 `--key`
        text/int  -> 非空才发 `--key value`
        path/model-> 非空才发 `--key value`
        model/multi (repeatable=True) -> list[str], 每项发一次
    空值一律跳过 —— 让引擎用自己的默认, 不要发空串把它覆盖成空.

    单值里的空格不转义: tela 的 FlagCursor 按 token 切分 (argv 已是数组,
    系统层已处理好引号), 我们把每个值作为独立 argv 元素给出即可.
    """
    meta = options_meta or launch_options()
    kinds: Dict[str, Dict[str, Any]] = {}
    for group in meta.values():
        for f in group.get("fields", []):
            kinds[f["key"]] = f

    argv: List[str] = []
    for key, value in (fields_values or {}).items():
        f = kinds.get(key, {})
        kind = f.get("kind", "text")
        repeatable = bool(f.get("repeatable"))

        if kind == "flag":
            if value:
                argv.append("--" + key)
            continue

        if repeatable:
            items = value if isinstance(value, (list, tuple)) else [value]
            for item in items:
                s = str(item).strip() if item is not None else ""
                if s:
                    argv.extend(["--" + key, s])
            continue

        s = "" if value is None else str(value).strip()
        if not s:
            continue
        # device 是 serve 自己的 flag (http.cpp:383), 格式同为 --device N
        argv.extend(["--" + key, s])
    return argv


# ---------------- 就绪探针 ----------------

def _ready_payload(port: int, timeout: float = 2.0) -> Optional[Dict[str, Any]]:
    """GET /v1/models 的 JSON (拿不到返 None)."""
    url = "http://127.0.0.1:%d%s" % (int(port), READY_PATH)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            raw = resp.read() or b"{}"
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return None


def ready_probe(paths: Dict[str, Any], ports: Dict[str, int]) -> bool:
    """语义就绪: /v1/models 能返回合法 JSON 才算我们的服务在跑.

    端口通不等于跑的是 tela —— 端口被别的 app 抢走时端口照样通.
    """
    port = int(ports.get("app", DEFAULT_PORT))
    return _ready_payload(port) is not None


def health_info(paths: Dict[str, Any], ports: Dict[str, int]) -> Optional[Dict[str, Any]]:
    """就绪后拿一份 /v1/models 摘要, 给 UI 显示已加载模型."""
    port = int(ports.get("app", DEFAULT_PORT))
    payload = _ready_payload(port)
    if payload is None:
        return None
    data = payload.get("data") or []
    ids = [m.get("id") for m in data if isinstance(m, dict)]
    return {"port": port, "url": "http://127.0.0.1:%d" % port,
            "model_count": len(data), "models": ids[:8]}


# ---------------- 启动参数清单 (页面数据源) ----------------

def launch_options() -> Dict[str, Any]:
    """tela serve 的启动参数清单.

    分四组:
      serve   —— serve 专属 flag, 来自 serve/http.cpp:377-395 的分支
      engine  —— 引擎级 OptionDef, 来自 engine/options.cpp:258 option_defs()
      h3      —— H3 模型级 OptionDef, 来自 models/h3/options.cpp:421 option_defs()
      vram    —— 显存/内存预算族, 实为 engine 的子集但单独成组便于调

    只收 HttpPolicy::deny 与 serve 自有 flag —— 这些才是「只能启动时定」的.
    allow 的运行时参数不在这里 (它们在请求体里, 起完还能改).
    """
    return {
        "serve": {
            "title": "服务",
            "source": "native/apps/tela/serve/http.cpp parse_serve_args()",
            "fields": [
                {"key": "listen", "kind": "text", "label": "监听地址",
                 "desc": "host:port 形式, 留空用 --port 单独指定",
                 "placeholder": "127.0.0.1:8765"},
                {"key": "api-key", "kind": "password", "label": "API Key",
                 "desc": "非空则请求需带 Authorization. 留空 = 不鉴权"},
                {"key": "cors-origin", "kind": "text", "label": "CORS Origin",
                 "desc": "跨域来源, 供浏览器端直接调用"},
                {"key": "crf", "kind": "int", "label": "视频 CRF",
                 "desc": "0-51, 越小质量越高体积越大. 默认 16"},
                {"key": "pix-fmt", "kind": "select", "options": ["yuv420p", "yuv444p"],
                 "label": "像素格式", "desc": "yuv444p 保色度但体积大"},
                {"key": "log-format", "kind": "select", "options": ["text", "json"],
                 "label": "日志格式", "desc": "text 可读 / json 好解析"},
                {"key": "job-ttl-s", "kind": "int", "label": "任务保留秒数",
                 "desc": "异步视频任务的 TTL, 0 = 不回收"},
                {"key": "max-queue", "kind": "int", "label": "最大排队数",
                 "desc": "同时挂起的视频任务上限"},
                {"key": "max-body-mb", "kind": "int", "label": "请求体上限 MB",
                 "desc": "图生视频传参考图时可能超默认"},
                {"key": "max-work-mb", "kind": "int", "label": "工作区上限 MB",
                 "desc": "临时文件占用上限"},
                {"key": "allow-local-paths", "kind": "flag", "label": "允许本地路径",
                 "desc": "请求体里给绝对路径 (方便本机调试, 对外暴露有风险)"},
                {"key": "allow-legacy-render", "kind": "flag", "label": "允许旧渲染端点",
                 "desc": "启用 /render 等老接口"},
            ],
        },
        "engine": {
            "title": "引擎",
            "source": "native/src/engine/options.cpp:258 option_defs()",
            "fields": [
                {"key": "checkpoint", "kind": "model", "subdir": "diffusion_models",
                 "label": "主模型", "desc": "H3 checkpoint. 可给 bare 文件名自动搜模型根"},
                {"key": "text-encoder", "kind": "model", "subdir": "text_encoders",
                 "label": "文本编码器", "desc": "Qwen3-VL 文本编码器"},
                {"key": "tokenizer", "kind": "model", "subdir": "text_encoders",
                 "label": "Tokenizer", "desc": "通常留空, 引擎会自动找"},
                {"key": "quant", "kind": "text", "repeatable": True,
                 "label": "量化方案", "desc": "<part>=<type>, 可多条",
                 "placeholder": "dit=w4a8"},
                {"key": "lora", "kind": "model", "subdir": "loras", "repeatable": True,
                 "label": "LoRA", "desc": "file[:scale[:fold|branch|ref]], 可多条",
                 "placeholder": "xxx.safetensors:1.0:branch"},
                {"key": "act-scales", "kind": "path", "label": "激活校准表",
                 "desc": "INT4/NVFP4 量化用. 留空让引擎在 assets/ 自动找"},
                {"key": "preset", "kind": "path", "label": "预设文件",
                 "desc": "presets\\*.txt (default / anyflow2-t2va / anyflow2-ref2va / viggle-remake)"},
                {"key": "models", "kind": "path", "label": "模型根",
                 "desc": "覆盖 TELA_MODELS. 留空用包内 models"},
                {"key": "device", "kind": "int", "label": "GPU 序号",
                 "desc": "多卡时选第几张 (同时写 CUDA_VISIBLE_DEVICES)"},
                {"key": "gpu-limit", "kind": "text", "label": "GPU 利用率上限",
                 "desc": "10..100[%] / off / auto. 给 ComfyUI 留余量时调低",
                 "placeholder": "100"},
                {"key": "format", "kind": "text", "label": "format (内部)",
                 "desc": "内部格式开关, 通常留空"},
                {"key": "hadamard", "kind": "text", "label": "Hadamard",
                 "desc": "none/16. 量化前的旋转, 改善 INT4 质量"},
                {"key": "residency", "kind": "text", "label": "常驻策略",
                 "desc": "权重常驻显存方式, 通常 auto"},
                {"key": "capture-hessians", "kind": "path", "label": "采集 Hessian 到",
                 "desc": "GPTQ 量化时导出 Hessian 的目录"},
                {"key": "hessians", "kind": "path", "label": "Hessian 目录",
                 "desc": "复用既有 Hessian"},
                {"key": "encode-cache", "kind": "flag", "label": "文本编码缓存",
                 "desc": "同 prompt 复用时省一次编码"},
                {"key": "preload-codecs", "kind": "flag", "label": "预载编解码器",
                 "desc": "启动时加载 ffmpeg 编解码器 (启动慢一点, 首次出片快)"},
                {"key": "reset", "kind": "flag", "label": "重置状态",
                 "desc": "启动时清掉持久化状态"},
                {"key": "one-shot", "kind": "flag", "label": "一次性模式",
                 "desc": "serve 下不建议开启"},
                {"key": "preview", "kind": "text", "label": "预览",
                 "desc": "auto/on/off. serve 下通常 off (无 TTY)"},
            ],
        },
        "h3": {
            "title": "H3 模型",
            "source": "native/src/models/h3/options.cpp:421 option_defs()",
            "fields": [
                {"key": "video-vae", "kind": "model", "subdir": "vae",
                 "label": "视频 VAE", "desc": "minimax_h3_video_vae_fp16 / int8"},
                {"key": "video-vae-decode", "kind": "model", "subdir": "vae",
                 "label": "解码 VAE", "desc": "解码专用, 可与编码不同"},
                {"key": "image-vae", "kind": "model", "subdir": "vae",
                 "label": "图像 VAE", "desc": "静帧用的 VAE"},
                {"key": "audio-vae", "kind": "model", "subdir": "vae",
                 "label": "音频 VAE", "desc": "minimax_h3_audio_vae_fp32"},
                {"key": "refmod", "kind": "model", "subdir": "refmods", "repeatable": True,
                 "label": "refmod", "desc": "参考角色模型, 可多条"},
                {"key": "dwd-adapter", "kind": "model", "subdir": "diffusion_models",
                 "label": "DWD 适配器", "desc": "去水印/降噪适配器"},
                {"key": "qkv-chunk", "kind": "text", "label": "QKV 分块",
                 "desc": "auto/off/N. 注意力分块, 省显存"},
            ],
        },
        "vram": {
            "title": "显存与内存",
            "source": "native/src/core/parse.h / models/common/vram.h",
            "fields": [
                {"key": "vram-budget", "kind": "select",
                 "options": ["auto", "3gb", "4gb", "6gb", "8gb", "12gb", "16gb", "24gb"],
                 "label": "显存预算",
                 "desc": "越低越省显存越慢. 视频对降档容忍度高, 静帧敏感"},
                {"key": "ram-budget", "kind": "text", "label": "内存预算",
                 "desc": "auto 或 8gb/16gb", "placeholder": "auto"},
                {"key": "spill-dir", "kind": "path", "label": "溢写目录",
                 "desc": "显存不足时把权重溢到 NVMe. 留空用 cache\\spill"},
                {"key": "cuda-graph", "kind": "select", "options": ["off", "on", "auto"],
                 "label": "CUDA Graph",
                 "desc": "on 可提速但吃显存, 参数组合固定时收益最大"},
            ],
        },
    }
