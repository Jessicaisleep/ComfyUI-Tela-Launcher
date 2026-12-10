"""运行依赖检测与安装 (tela 二次开发版新增).

为什么要这个模块
================
tela 是静态链接的单文件 exe, **不需要 pip 依赖**, 但它真正跑起来还依赖四样
外部东西, 而原版启动器一个都不查:

  1. NVIDIA 驱动 —— 没有 / 太旧, tela.exe 直接报 CUDA 错
  2. VC++ 运行库 —— MSVC 编出来的 exe, 缺 vcruntime140 起不来
  3. ffmpeg / ffprobe —— tela 用它们解码输入、封装输出 mp4 (带音轨)
  4. Python (仅 ComfyUI 侧) —— 插件节点、我们的脚本工具要它

原版启动器里的 `core/webui_dependencies.py` 只查 WebUI 的 pip 包,
`core/version_workers.py` 只查 Python 版本号, 没有一个统一入口回答
「这台机器现在能不能跑 tela」。本模块补这个缺口, 并把「能查」升级为
「能装」—— 每一项都给出可执行的安装动作, 装不了的明确说清为什么。

设计口径
========
* 每个检查项返回同构 dict, UI 才能无脑渲染:
    {"id", "name", "required", "ok", "detail", "version", "fix_kind", "fix_hint"}
  fix_kind: "none"(无需修/修不了) | "download"(下载安装包) | "winget" | "manual"
* 检查必须快 —— 全部走本地命令/注册表, 不发网络请求 (除了 GPU 的 nvidia-smi,
  它是本地可执行文件)。耗时控制在 ~1s, 可以随便点。
* 绝不静默装东西: 每个安装动作要么由用户点按钮触发, 要么在报告里写清
  "运行 winget install ..." 让用户自己决定。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
#  常量
# ---------------------------------------------------------------------------

#: tela 支持的 GPU compute capability。低于 8.6 的卡跑不了 (tela 只编了
#: sm_86/89/120/121), 这是硬门槛, 详见 repo/native/CMakeLists.txt。
TELA_MIN_CC = 8.6

#: ffmpeg 兜底路径: 打包时通常放 bin/ 或 tools/, 也认系统 PATH
FFMPEG_CANDIDATES = (
    r"D:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
    r"C:\ffmpeg\bin\ffmpeg.exe",
    r"D:\ffmpeg\bin\ffmpeg.exe",
)

#: VC++ 运行库的注册表位置 (x64)
VCRUNTIME_REG = r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"

_STATUS_OK = "ok"
_STATUS_WARN = "warn"
_STATUS_FAIL = "fail"


def _run(cmd: List[str], timeout: float = 8.0) -> Tuple[int, str, str]:
    """跑一个本地命令, 返回 (rc, stdout, stderr)。失败不抛, rc=-1。"""
    try:
        p = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return p.returncode, p.stdout or "", p.stderr or ""
    except Exception as exc:  # FileNotFoundError / TimeoutExpired / ...
        return -1, "", str(exc)


def _item(
    item_id: str,
    name: str,
    *,
    required: bool,
    ok: bool,
    detail: str = "",
    version: str = "",
    fix_kind: str = "none",
    fix_hint: str = "",
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    out = {
        "id": item_id,
        "name": name,
        "required": required,
        "ok": bool(ok),
        "detail": detail,
        "version": version,
        "fix_kind": fix_kind,
        "fix_hint": fix_hint,
    }
    if extra:
        out.update(extra)
    return out


# ---------------------------------------------------------------------------
#  1. NVIDIA 驱动 / GPU
# ---------------------------------------------------------------------------

def check_gpu() -> Dict[str, Any]:
    """查 GPU + 驱动 + compute capability。

    走 nvidia-smi (驱动自带的本地 exe, 不联网)。拿不到不等于没卡 ——
    nvidia-smi 可能不在 PATH, 所以再试几个默认位置。
    """
    smi = shutil.which("nvidia-smi")
    if not smi:
        for cand in (
            r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
            r"C:\Windows\System32\nvidia-smi.exe",
        ):
            if Path(cand).exists():
                smi = cand
                break
    if not smi:
        return _item(
            "gpu",
            "NVIDIA 显卡驱动",
            required=True,
            ok=False,
            detail="找不到 nvidia-smi：没装 NVIDIA 驱动，或装的是非 NVIDIA 显卡",
            fix_kind="manual",
            fix_hint="到 https://www.nvidia.cn/drivers/ 下载对应型号驱动；"
                     "tela 只支持 NVIDIA（RTX 30/40/50 系）",
        )

    rc, out, err = _run(
        [
            smi,
            "--query-gpu=name,driver_version,memory.total,compute_cap",
            "--format=csv,noheader",
        ]
    )
    if rc != 0 or not out.strip():
        return _item(
            "gpu",
            "NVIDIA 显卡驱动",
            required=True,
            ok=False,
            detail="nvidia-smi 执行失败：" + (err.strip() or "无输出")[:160],
            fix_kind="manual",
            fix_hint="驱动可能损坏，重装 NVIDIA 驱动",
        )

    first = out.strip().splitlines()[0]
    parts = [p.strip() for p in first.split(",")]
    name = parts[0] if parts else "?"
    driver = parts[1] if len(parts) > 1 else "?"
    vram = parts[2] if len(parts) > 2 else "?"
    cc_text = parts[3] if len(parts) > 3 else ""

    try:
        cc = float(cc_text)
    except (TypeError, ValueError):
        cc = 0.0

    supported = cc >= TELA_MIN_CC
    # tela 只编了 sm_86/89/120/121 —— 同一个 major 内的小版本能跑 (PTX 向上兼容),
    # 但 Turing(7.5) 和 A100/H100(8.0) 明确不支持。
    if cc == 0:
        detail = f"{name}｜驱动 {driver}｜显存 {vram}"
        ok = True  # 查不到算力时不要误报成故障
        hint = ""
        fix_kind = "none"
    elif supported:
        detail = f"{name}｜驱动 {driver}｜显存 {vram}｜算力 {cc_text}"
        ok = True
        hint = ""
        fix_kind = "none"
    else:
        detail = (
            f"{name}｜算力 {cc_text} 低于 tela 要求的 {TELA_MIN_CC}"
            f"（tela 只编了 sm_86/89/120/121）"
        )
        ok = False
        fix_kind = "manual"
        hint = "换 RTX 30/40/50 系显卡；Turing(20 系) 和 A100/H100 跑不了 tela"

    return _item(
        "gpu",
        "NVIDIA 显卡驱动",
        required=True,
        ok=ok,
        detail=detail,
        version=driver if driver != "?" else "",
        fix_kind=fix_kind,
        fix_hint=hint,
    )


# ---------------------------------------------------------------------------
#  2. VC++ 运行库
# ---------------------------------------------------------------------------

def check_vcruntime() -> Dict[str, Any]:
    """查 MSVC 2015-2022 x64 运行库。

    tela.exe 和 tela_w4a4.dll 都是 MSVC 编的，缺 vcruntime140.dll 会以
    0xC0000135 起不来；而这个错误信息对普通人毫无指向性，所以必须提前查出来。
    """
    try:
        import winreg  # type: ignore
    except Exception:
        return _item(
            "vcruntime", "VC++ 运行库", required=True, ok=True,
            detail="非 Windows 或无法读注册表，跳过", fix_kind="none",
        )

    installed = False
    version = ""
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, VCRUNTIME_REG) as key:
                installed = True
                for vname in ("Version", "Bld"):
                    try:
                        val, _ = winreg.QueryValueEx(key, vname)
                        if val:
                            version = str(val)
                            break
                    except OSError:
                        continue
                break
        except OSError:
            continue

    if installed:
        # 注册表里的 Version 值本身常带前缀 v（实测 "v14.27.29112.00"），
        # 去重后再加，否则会显示成 vv14.x
        shown = version.lstrip("vV") if version else ""
        return _item(
            "vcruntime", "VC++ 运行库", required=True, ok=True,
            detail=f"已安装 x64 运行库 {('v' + shown) if shown else ''}".strip(),
            version=shown,
        )

    # 注册表没有时, 再看 dll 在不在 System32 —— 有些精简版系统注册表项被清了
    sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    if (sys32 / "vcruntime140.dll").exists():
        return _item(
            "vcruntime", "VC++ 运行库", required=True, ok=True,
            detail="vcruntime140.dll 存在于 System32（注册表项缺失但库在）",
        )

    return _item(
        "vcruntime", "VC++ 运行库", required=True, ok=False,
        detail="缺 Microsoft Visual C++ 2015-2022 Redistributable (x64)，"
               "tela.exe 会以 0xC0000135 启动失败",
        fix_kind="download",
        fix_hint="点击右侧「安装」自动下载安装，或手动装 vc_redist.x64.exe",
        extra={"download_url": "https://aka.ms/vs/17/release/vc_redist.x64.exe"},
    )


# ---------------------------------------------------------------------------
#  3. ffmpeg / ffprobe
# ---------------------------------------------------------------------------

def _find_exe(name: str, extra: Tuple[str, ...] = ()) -> Optional[str]:
    hit = shutil.which(name)
    if hit:
        return hit
    for cand in extra:
        if Path(cand).exists():
            return cand
    return None


def check_ffmpeg(pkg_root: Optional[Path] = None) -> Dict[str, Any]:
    """查 ffmpeg / ffprobe。

    tela 用它们把输出封成带音轨的 mp4、解码参考视频。缺了照样能出片，
    但只能出无声/无封装的裸流，实际等于不能用于带音频的 A 类工作流 ——
    所以标为 required。
    """
    ffmpeg = _find_exe("ffmpeg", FFMPEG_CANDIDATES)
    ffprobe = _find_exe("ffprobe", FFMPEG_CANDIDATES)

    # 包内自带也算
    if pkg_root:
        for sub in ("bin", "tools", "ffmpeg/bin"):
            for nm in ("ffmpeg.exe", "ffprobe.exe"):
                p = Path(pkg_root) / sub / nm
                if p.exists():
                    if nm == "ffmpeg.exe" and not ffmpeg:
                        ffmpeg = str(p)
                    if nm == "ffprobe.exe" and not ffprobe:
                        ffprobe = str(p)

    version = ""
    if ffmpeg:
        rc, out, _ = _run([ffmpeg, "-version"], timeout=6.0)
        if rc == 0 and out:
            m = re.search(r"ffmpeg version (\S+)", out)
            if m:
                version = m.group(1)

    ok = bool(ffmpeg and ffprobe)
    if ok:
        return _item(
            "ffmpeg", "ffmpeg / ffprobe", required=True, ok=True,
            detail=f"ffmpeg {version}｜{Path(ffmpeg).parent}",
            version=version,
            extra={"ffmpeg_path": ffmpeg, "ffprobe_path": ffprobe},
        )

    missing = []
    if not ffmpeg:
        missing.append("ffmpeg")
    if not ffprobe:
        missing.append("ffprobe")
    return _item(
        "ffmpeg", "ffmpeg / ffprobe", required=True, ok=False,
        detail="缺 " + " / ".join(missing) + "（tela 封装带音轨的 mp4 需要它）",
        fix_kind="download",
        fix_hint="点击「安装」自动下载解压到启动器 bin/ 目录",
        extra={"download_url": "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"},
    )


# ---------------------------------------------------------------------------
#  4. Python（ComfyUI 侧）
# ---------------------------------------------------------------------------

def check_python(comfy_python: Optional[str] = None) -> Dict[str, Any]:
    """查 Python 运行环境。

    注意分工: **tela 引擎自己不需要 Python**。这里查的是 ComfyUI 侧 ——
    跑 ComfyUI 主程序、装插件节点（含我们的 tela-zh 节点）要用。

    优先查环境里配的 python_embeded（整合包通常自带），没有才看系统 Python。
    """
    candidates: List[Tuple[str, str]] = []
    if comfy_python:
        candidates.append((comfy_python, "ComfyUI 自带"))
    for name, label in (("python", "系统 PATH"), ("py", "系统 launcher")):
        hit = shutil.which(name)
        if hit:
            candidates.append((hit, label))

    for path, label in candidates:
        rc, out, err = _run([path, "-c", "import sys;print(sys.version.split()[0])"], timeout=10.0)
        if rc == 0 and out.strip():
            ver = out.strip().splitlines()[-1].strip()
            major_minor = ver.rsplit(".", 1)[0]
            # ComfyUI 现在的主力是 3.10~3.12; 3.13 部分轮子还没跟上
            warn = ""
            try:
                mm = float(major_minor)
                if mm < 3.10:
                    warn = f"｜版本偏低（{ver}），部分节点可能装不上"
                elif mm >= 3.13:
                    warn = f"｜版本偏高（{ver}），个别依赖可能没有预编译轮子"
            except ValueError:
                pass
            return _item(
                "python", "Python 运行环境", required=False, ok=True,
                detail=f"{label}｜Python {ver}｜{path}{warn}",
                version=ver,
                extra={"python_path": path, "source": label,
                       "warning": warn.strip("｜")},
            )

    return _item(
        "python", "Python 运行环境", required=False, ok=False,
        detail="没找到可用的 Python（ComfyUI 侧需要：主程序与节点都靠它）",
        fix_kind="download",
        fix_hint="整合包一般自带 python_embeded，检查环境设置里的 python 路径；"
                 "或到 python.org 装 3.12",
        extra={"download_url": "https://www.python.org/downloads/windows/"},
    )


# ---------------------------------------------------------------------------
#  5. tela 引擎本体
# ---------------------------------------------------------------------------

def check_tela_binary(exe: Optional[str]) -> Dict[str, Any]:
    """查 tela.exe 在不在、能不能跑、什么版本。"""
    if not exe:
        return _item(
            "tela_bin", "tela 引擎", required=True, ok=False,
            detail="路径未配置", fix_kind="manual",
            fix_hint="在页面顶部填 tela-work 目录后点「检测」",
        )
    p = Path(exe)
    if not p.exists():
        return _item(
            "tela_bin", "tela 引擎", required=True, ok=False,
            detail=f"找不到 {p}", fix_kind="manual",
            fix_hint="先装 tela 引擎（见「模型权重」区的引擎安装），或手动指定路径",
        )

    rc, out, err = _run([str(p), "--version"], timeout=15.0)
    text = (out or err).strip()
    if rc != 0 and not text:
        return _item(
            "tela_bin", "tela 引擎", required=True, ok=False,
            detail=f"{p.name} 存在但无法执行（可能缺 VC++ 运行库或 CUDA）",
            fix_kind="manual",
            fix_hint="先修 VC++ 运行库与显卡驱动，再回来看这项",
        )

    m = re.search(r"(\d+\.\d+\.\d+)\s*\(abi v(\d+)\)", text)
    version = m.group(1) if m else ""
    abi = m.group(2) if m else ""
    return _item(
        "tela_bin", "tela 引擎", required=True, ok=True,
        detail=(f"tela {version} (abi v{abi})" if version else text[:80]) + f"｜{p}",
        version=version,
        extra={"abi": abi, "exe": str(p)},
    )


# ---------------------------------------------------------------------------
#  汇总
# ---------------------------------------------------------------------------

def run_all(
    *,
    exe: Optional[str] = None,
    comfy_python: Optional[str] = None,
    pkg_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """跑全部检查, 返回 {'ok','items','blocking'}.

    ok       —— 所有 required 项都通过（warn 不算失败）
    blocking —— 未通过的 required 项 id 列表, UI 用它决定要不要红条
    """
    items = [
        check_gpu(),
        check_tela_binary(exe),
        check_vcruntime(),
        check_ffmpeg(pkg_root),
        check_python(comfy_python),
    ]
    blocking = [i["id"] for i in items if i["required"] and not i["ok"]]
    return {
        "ok": not blocking,
        "blocking": blocking,
        "items": items,
    }


def summarize(report: Dict[str, Any]) -> str:
    """一行摘要, 给标题栏/日志用。"""
    items = report.get("items") or []
    bad = [i["name"] for i in items if i["required"] and not i["ok"]]
    if not bad:
        warn = [i["name"] for i in items if not i["required"] and not i["ok"]]
        if warn:
            return f"必需依赖齐全（{len(warn)} 项可选未满足：{'、'.join(warn)}）"
        return f"全部 {len(items)} 项依赖正常"
    return f"缺 {len(bad)} 项必需依赖：{'、'.join(bad)}"


# ---------------------------------------------------------------------------
#  安装动作
# ---------------------------------------------------------------------------

class Installer:
    """依赖安装动作集合。

    每个方法返回 {'ok', 'message', 'path'}，UI 只认这三个键。
    全部是**用户主动点按钮**才会跑 —— 不在检测阶段偷偷装东西。
    """

    def __init__(self, log: Optional[Callable[[str], None]] = None,
                 on_progress: Optional[Callable[[int, int, str], None]] = None,
                 on_status: Optional[Callable[[str], None]] = None):
        self._log = log or (lambda _m: None)
        # 进度回调统一成 (已下载字节, 总字节, 文案)，与 tela_weights.WeightDownloader
        # 同签名 —— 页面里一个槽函数就能同时接两种任务。
        self._progress = on_progress or (lambda _g, _t, _s: None)
        self._status = on_status or (lambda _m: None)
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    # -- 通用下载 ---------------------------------------------------------

    def _download(self, url: str, dest: Path, label: str = "") -> Dict[str, Any]:
        from urllib.request import Request, urlopen

        dest.parent.mkdir(parents=True, exist_ok=True)
        req = Request(url, headers={"User-Agent": "comfyui-launcher/2.0"})
        try:
            with urlopen(req, timeout=30) as resp, open(dest, "wb") as fp:
                total = int(resp.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    if self._cancelled:
                        raise RuntimeError("已取消")
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    fp.write(chunk)
                    got += len(chunk)
                    self._progress(got, total,
                                   f"{label} {got // (1024 * 1024)}/"
                                   f"{total // (1024 * 1024)} MB")
        except Exception as exc:
            try:
                dest.unlink(missing_ok=True)
            except Exception:
                pass
            return {"ok": False, "message": f"下载失败：{exc}", "path": ""}
        self._progress(1, 1, f"{label} 完成")
        return {"ok": True, "message": f"已下载到 {dest}", "path": str(dest)}

    # -- VC++ -------------------------------------------------------------

    def install_vcruntime(self) -> Dict[str, Any]:
        """下载并静默安装 VC++ 2015-2022 x64。"""
        import tempfile

        url = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
        tmp = Path(tempfile.gettempdir()) / "vc_redist.x64.exe"
        res = self._download(url, tmp, "VC++ 运行库")
        if not res["ok"]:
            return res
        self._progress(100, "安装 VC++ 运行库…")
        rc, out, err = _run([str(tmp), "/install", "/quiet", "/norestart"], timeout=300.0)
        # 3010 = 装好了但要重启；0 = 装好了
        if rc in (0, 3010):
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
            msg = "VC++ 运行库已安装" + ("（建议重启一次）" if rc == 3010 else "")
            return {"ok": True, "message": msg, "path": ""}
        return {"ok": False,
                "message": f"安装器返回 {rc}：{(err or out).strip()[:200]}",
                "path": str(tmp)}

    # -- ffmpeg -----------------------------------------------------------

    def install_ffmpeg(self, target_dir: Path) -> Dict[str, Any]:
        """下载 ffmpeg essentials 并解压到 target_dir（只取 bin/ 下的两个 exe）。"""
        import tempfile
        import zipfile

        url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
        tmp = Path(tempfile.gettempdir()) / "ffmpeg-essentials.zip"
        res = self._download(url, tmp, "ffmpeg")
        if not res["ok"]:
            return res

        self._progress(100, "解压 ffmpeg…")
        target_dir.mkdir(parents=True, exist_ok=True)
        wanted = {"ffmpeg.exe", "ffprobe.exe"}
        got: List[str] = []
        try:
            with zipfile.ZipFile(tmp) as zf:
                for info in zf.infolist():
                    base = os.path.basename(info.filename)
                    if base.lower() in wanted:
                        with zf.open(info) as src, open(target_dir / base, "wb") as dst:
                            dst.write(src.read())
                        got.append(base)
        except Exception as exc:
            return {"ok": False, "message": f"解压失败：{exc}", "path": ""}
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass

        if not got:
            return {"ok": False, "message": "压缩包里没找到 ffmpeg.exe", "path": ""}
        return {"ok": True,
                "message": f"已解压 {', '.join(got)} 到 {target_dir}",
                "path": str(target_dir)}

    # -- tela 引擎本体 -----------------------------------------------------

    def install_tela(self, pkg_root: Path, version: str = "") -> Dict[str, Any]:
        """下载 tela 官方发行包并解包到 pkg_root（委托 tela_weights.install_engine）。

        为什么委托而不是在这里重写一遍：版本选择（cu128/cu134）、GitHub 代理
        回退、压缩包顶层目录剥离这些逻辑在 tela_weights 里已经和权重下载共用
        一套，重复实现只会两边漂移。
        """
        try:
            from core.tela_weights import install_engine
        except Exception as exc:
            return {"ok": False, "message": f"引擎安装模块不可用：{exc}", "path": ""}

        def _prog(got: int, total: int, text: str) -> None:
            self._progress(got, total, text)

        def _stat(msg: str) -> None:
            self._status(msg)

        try:
            return install_engine(Path(pkg_root), version=version, log=self._log,
                                  on_progress=_prog, on_status=_stat)
        except Exception as exc:
            return {"ok": False, "message": f"安装失败：{exc}", "path": ""}

    # -- winget 兜底 ------------------------------------------------------

    def install_via_winget(self, package_id: str) -> Dict[str, Any]:
        """winget 兜底安装（用户明确点了才走）。"""
        winget = shutil.which("winget")
        if not winget:
            return {"ok": False, "message": "系统没有 winget，请手动安装", "path": ""}
        self._progress(0, f"winget install {package_id} …")
        rc, out, err = _run(
            [winget, "install", "--id", package_id, "-e",
             "--accept-package-agreements", "--accept-source-agreements"],
            timeout=900.0,
        )
        tail = (out or err).strip().splitlines()[-3:]
        return {
            "ok": rc == 0,
            "message": ("winget 安装完成" if rc == 0 else f"winget 返回 {rc}")
                       + ("：" + " / ".join(tail) if tail else ""),
            "path": "",
        }
