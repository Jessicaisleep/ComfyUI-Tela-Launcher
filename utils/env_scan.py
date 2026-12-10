"""环境自动扫描: 在给定根目录下找可用的 ComfyUI 安装。

为什么需要它: 启动器的环境是「一个根目录 + 一个 python」的手填组合, 换机器
或整合包换了版本号之后, config 里那几条 F 盘路径集体失效, 用户只能一个个
手点浏览。这个模块把「扫一遍就能用」这件事自动化。

判据刻意保守 —— **宁可少认, 不可错认**:

  1. ``<X>/ComfyUI/main.py`` 存在, 则 X 是一个根目录
     (整合包标配结构; 只认 main.py 能排除同名样例目录)
  2. X 本身叫 ComfyUI 且 X/main.py 存在, 则 X 的**父目录**是根目录
  3. python: 依次试
       ``<root>/python_embeded/python.exe``
       ``<root>/python/python.exe``
       ``<comfyui_dir>/../python_embeded/python.exe``
     找不到就留空 —— 空值不等于不可用, 启动器自己还会再探测

递归是有代价的: D 盘全盘递归要几十秒。所以 ``max_depth`` 默认 3 (够覆盖
``D:/ComfyUI/COMFYUI/ComfyUI_ROB4101`` 这种三层嵌套), 且遇到 ``models``
``.git`` ``__pycache__`` 这类巨型/无关目录直接跳过 —— 它们下面不可能再出现
一个 ComfyUI 根, 但会有几万个文件。

用法::

    from utils.env_scan import scan_for_environments
    found = scan_for_environments([r"D:/ComfyUI", r"E:/AI"])
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, List, Optional, Set

#: 找 ComfyUI 目录时比较用的名字 (大小写不敏感, startswith 匹配)
_COMFY_NAME_PREFIX = "comfyui"

#: python 相对根目录的候选位置 (按优先级)
_PY_CANDIDATES = (
    Path("python_embeded") / "python.exe",
    Path("python_embedded") / "python.exe",
    Path("python") / "python.exe",
)

#: 递归时直接跳过的目录名 —— 下面不可能有 ComfyUI 根, 但文件量巨大
_SKIP_DIRS = frozenset(
    {
        "models",
        "custom_nodes",
        ".git",
        "__pycache__",
        "node_modules",
        ".venv",
        "venv",
        "site-packages",
        "output",
        "temp",
        "input",
        "web",
        "web_extensions",
        "$recycle.bin",
        "system volume information",
        "windows",
        "program files",
        "program files (x86)",
    }
)


def _find_comfy_dir(root: Path) -> Optional[Path]:
    """在 root 下找 ComfyUI 目录 (必须含 main.py)。返回目录或 None。"""
    try:
        for child in root.iterdir():
            if not child.is_dir():
                continue
            if not child.name.lower().startswith(_COMFY_NAME_PREFIX):
                continue
            if (child / "main.py").is_file():
                return child
    except OSError:
        return None
    return None


def _find_python(root: Path, comfy_dir: Optional[Path] = None) -> str:
    """找 python.exe。找不到返回空串 (空 = 交给启动器再探测)。"""
    bases = [root]
    if comfy_dir is not None:
        bases.append(comfy_dir.parent)
        bases.append(comfy_dir)
    for base in bases:
        for rel in _PY_CANDIDATES:
            try:
                p = base / rel
                if p.is_file():
                    return str(p)
            except OSError:
                continue
    return ""


def _default_name(root: Path, comfy_dir: Path) -> str:
    """给环境起名。

    ``D:/ComfyUI/COMFYUI/ComfyUI_ROB4101`` 这种, 根目录名 ROB4101 有区分度,
    直接用; 但如果根目录名本身就是 COMFYUI (等于没信息), 就拼上它的子目录名,
    变成 ``COMFYUI/ROB4101`` 那种能区分的形式。
    """
    name = root.name or str(root)
    if name.lower().startswith(_COMFY_NAME_PREFIX):
        inner = comfy_dir.parent.name
        if inner and inner.lower() != name.lower():
            return f"{name}/{inner}"
    return name


def scan_one(root: Path) -> Optional[dict]:
    """检查单个目录是否是可用 ComfyUI 根目录 (即 <root>/ComfyUI/main.py 存在)。"""
    try:
        root = Path(root).expanduser()
        if not root.is_dir():
            return None
        comfy_dir = _find_comfy_dir(root)
        if comfy_dir is None:
            return None
        return {
            "name": _default_name(root, comfy_dir),
            "comfyui_root": str(root),
            "comfyui_dir": str(comfy_dir),
            "python_path": _find_python(root, comfy_dir),
            "main_py_exists": True,
            "source_root": None,
        }
    except OSError:
        return None


def _scan_self_is_comfy(base: Path) -> Optional[dict]:
    """处理「传进来的目录自己就是 ComfyUI 目录」的情况。

    用户很可能直接把 ``.../ComfyUI_ROB4101/ComfyUI`` 填进扫描框。这时根目录
    应该取它的父目录 (整合包结构里 python_embeded 在父目录), 而不是要求用户
    自己往上退一层。
    """
    try:
        if not (base / "main.py").is_file():
            return None
        if not base.name.lower().startswith(_COMFY_NAME_PREFIX):
            return None
        parent = base.parent
        return {
            "name": _default_name(parent, base),
            "comfyui_root": str(parent),
            "comfyui_dir": str(base),
            "python_path": _find_python(parent, base),
            "main_py_exists": True,
            "source_root": None,
        }
    except OSError:
        return None


def scan_for_environments(
    roots: Iterable[str | os.PathLike],
    max_depth: int = 3,
) -> List[dict]:
    """扫一批根目录, 返回发现的 ComfyUI 安装。

    Args:
        roots: 要扫的根目录 (不存在会被跳过)
        max_depth: 往下递归几层。0 = 只看根目录自身。

    Returns:
        去重列表, 按 comfyui_root 字典序。每个元素::

            {"name", "comfyui_root", "comfyui_dir", "python_path",
             "main_py_exists", "source_root"}
    """
    seen: Set[str] = set()
    found: List[dict] = []

    def _add(hit: Optional[dict], source_root: Path) -> None:
        if not hit:
            return
        key = os.path.normcase(os.path.abspath(hit["comfyui_root"]))
        if key in seen:
            return
        seen.add(key)
        hit["source_root"] = str(source_root)
        found.append(hit)

    def _walk(base: Path, depth: int, source_root: Path) -> None:
        _add(scan_one(base), source_root)
        _add(_scan_self_is_comfy(base), source_root)
        if depth <= 0:
            return
        try:
            children = list(base.iterdir())
        except OSError:
            return
        for child in children:
            try:
                if not child.is_dir():
                    continue
            except OSError:
                continue
            if child.name.lower() in _SKIP_DIRS:
                continue
            _walk(child, depth - 1, source_root)

    for raw in roots:
        try:
            base = Path(raw).expanduser()
            if not base.is_dir():
                continue
        except OSError:
            continue
        _walk(base, max_depth, base)

    found.sort(key=lambda e: e["comfyui_root"].lower())
    return found


def default_scan_roots() -> List[str]:
    """猜一组「大概率有 ComfyUI」的根目录, 供 UI 一键扫描用。

    只返回**存在**的目录。顺序:
      1. 启动器自己所在的盘下的 ComfyUI (最可能)
      2. D/E/F/C 盘下的 ComfyUI / AI / comfy 目录
    """
    roots: List[str] = []

    def _push(p: Path) -> None:
        try:
            s = str(p)
            if p.is_dir() and s not in roots:
                roots.append(s)
        except OSError:
            pass

    try:
        here = Path(__file__).resolve()
        _push(Path(here.drive + os.sep) / "ComfyUI")
    except Exception:
        pass

    for drive in ("D:", "E:", "F:", "C:"):
        try:
            if not Path(drive + os.sep).exists():
                continue
        except OSError:
            continue
        for sub in ("ComfyUI", "comfy", "AI", "AI_ComfyUI"):
            _push(Path(drive + os.sep) / sub)
    return roots
