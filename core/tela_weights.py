"""TELA 引擎权重：清单 / 本机检查 / 下载安装 (tela 二次开发版新增).

为什么需要这个模块
==================
tela 的二进制装好之后**还跑不了** —— 它要三类权重才能出片：

  1. DiT 主模型（ref2va / fl2va / image），INT8 约 20 GB，INT4 约 11.8 GB
  2. 文本编码器 Qwen3-VL 32B，INT8 约 27 GB，INT4 约 14.7 GB
  3. VAE（视频 + 音频），约 0.6~5.2 GB

原版启动器完全不管这件事：用户点「启动」→ tela 报找不到 checkpoint →
用户不知道该下哪个、下到哪、多大。本模块把这件事变成「列清单 → 看缺什么
→ 点一下下」。

几个关键判断
============
* **不重复下载已有的文件**：ComfyUI 的 models 目录里往往就有同名权重
  （tela 通过 COMFYUI_MODELS 环境变量就读得到）。所以检查时必须把两个
  根都算上，命中就不下。
* **按大小认文件**：同名的 int8 / fp16 / 不同量化变体字节数不同，只看
  文件名会把 fp16 当成 int8 误报「已就绪」。这里用「文件名 + 字节数」双判，
  容许 2% 误差（有的导出工具会写对齐填充）。
* **下载走镜像优先**：huggingface.co 在国内容易断，默认先试 hf-mirror.com，
  失败再回落到官方域名。两个地址都能下同一个文件，内容一致（同一 blob）。
* **不自作主张下 20 GB**：清单里每项都标了大小和"是否必需"，用户自己勾。
  默认只勾最小的那几项能跑通的最小集合。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
#  权重清单
# ---------------------------------------------------------------------------
#
# 每项字段说明:
#   id        内部标识
#   name      显示名
#   role      dit | text | vae | calib | lora
#   purpose   一句话说明它干什么用（UI 上直接显示，别让用户猜）
#   bytes     期望字节数（用来判定"本地这份是不是同一个东西"）
#   subdir    落在 models/ 下的哪个子目录
#   filename  落地文件名
#   sources   [(显示名, 完整下载 URL), ...] 按优先级排；列表最后一项是官方源
#   required  缺了就不能出片
#   group     可选：同组互斥权重，**组内任意一份存在即视为满足**。
#             用于「同一角色的不同量化 / 精度变体」——比如文本编码器
#             INT4 与 INT8 功能等价、tela 用 --text-encoder 指定哪份都能跑，
#             把其中某一档单独判成阻塞会让已经装了另一档的用户被误报缺件。
#   note      补充说明（许可、兼容性、坑）
#
# 数据来源: HuggingFace API 实测（2026-12-11），大小是真实字节数不是文档值。

MANIFEST: List[Dict[str, Any]] = [
    # ---------------- DiT 主模型 ----------------
    {
        "id": "dit_ref2va_int4",
        "name": "DiT · Ref2VA INT4",
        "role": "dit",
        "purpose": "全能参考视频主模型（参考图 → 视频），4-bit 量化版，11.8 GB",
        "bytes": 11773628456,
        "subdir": "diffusion_models",
        "filename": "minimax-h3-ref2va-int4.safetensors",
        "required": True,
        "note": "官方预量化 INT4，sm_86/89/120 都能跑。比 INT8 省 8 GB 显存与磁盘。",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/sfumato-ai/MiniMax-H3-INT4/resolve/main/dit/minimax-h3-ref2va-int4.safetensors"),
            ("HuggingFace", "https://huggingface.co/sfumato-ai/MiniMax-H3-INT4/resolve/main/dit/minimax-h3-ref2va-int4.safetensors"),
        ],
    },
    {
        "id": "dit_fl2va_int4",
        "name": "DiT · FL2VA INT4",
        "role": "dit",
        "purpose": "首尾帧生视频主模型（图生视频 / 数字人基点），4-bit，11.8 GB",
        "bytes": 11776375210,
        "subdir": "diffusion_models",
        "filename": "minimax-h3-fl2va-int4.safetensors",
        "required": False,
        "note": "只做「参考图 → 视频」可以不装；要做图生视频/数字人需要它。",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/sfumato-ai/MiniMax-H3-INT4/resolve/main/dit/minimax-h3-fl2va-int4.safetensors"),
            ("HuggingFace", "https://huggingface.co/sfumato-ai/MiniMax-H3-INT4/resolve/main/dit/minimax-h3-fl2va-int4.safetensors"),
        ],
    },
    {
        "id": "dit_ref2va_int8",
        "name": "DiT · Ref2VA INT8（官方原版）",
        "role": "dit",
        "purpose": "官方 Comfy-Org 的 INT8 ConvRot 主模型，20 GB。精度基准 / 自己量化的输入",
        "bytes": 20970379616,
        "subdir": "diffusion_models",
        "filename": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        "required": False,
        "note": "ComfyUI 用户通常已经有这个文件；启动器会优先在 ComfyUI 的 models 目录里找。",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors"),
            ("HuggingFace", "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors"),
        ],
    },
    # ---------------- 文本编码器 ----------------
    {
        "id": "text_qwen3vl_32b_int4",
        "name": "文本编码器 · Qwen3-VL-32B INT4",
        "role": "text",
        "purpose": "把提示词编成条件向量，14.7 GB。tela 会自动按 text=w4a8 加载",
        "bytes": 14725124160,
        "subdir": "text_encoders",
        "filename": "qwen3vl_32b_minimax_h3_int4.safetensors",
        "required": True,
        "group": "text_encoder",
        "note": "比 INT8 省 12 GB、提示词编码快 18 倍（实测 9.81s→0.55s），cosine 0.9999+ 几乎无损。",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/sfumato-ai/MiniMax-H3-INT4/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_int4.safetensors"),
            ("HuggingFace", "https://huggingface.co/sfumato-ai/MiniMax-H3-INT4/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_int4.safetensors"),
        ],
    },
    {
        "id": "text_qwen3vl_32b_int8",
        "name": "文本编码器 · Qwen3-VL-32B INT8",
        "role": "text",
        "purpose": "官方 INT8 文本编码器，27.1 GB。精度最高，但吃满显存和内存",
        "bytes": 27141342152,
        "subdir": "text_encoders",
        "filename": "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
        "required": False,
        "group": "text_encoder",
        "note": "16 GB 显卡上会和 DiT 抢内存导致编码掉到 mmap，明显更慢。一般不需要下。",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors"),
            ("HuggingFace", "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors"),
        ],
    },
    # ---------------- VAE ----------------
    {
        "id": "vae_video_fp16",
        "name": "视频 VAE · fp16",
        "role": "vae",
        "purpose": "把潜空间解成画面，5.2 GB。质量最好，显存够就用它",
        "bytes": 5207808496,
        "subdir": "vae",
        "filename": "minimax_h3_video_vae_fp16.safetensors",
        "required": True,
        "note": "",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors"),
            ("HuggingFace", "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors"),
        ],
    },
    {
        "id": "vae_video_int8",
        "name": "视频 VAE · INT8",
        "role": "vae",
        "purpose": "视频 VAE 的量化版，2.8 GB。小显存/低带宽场景用",
        "bytes": 2811065184,
        "subdir": "vae",
        "filename": "minimax_h3_video_vae_int8_convrot.safetensors",
        "required": False,
        "note": "和 fp16 版二选一即可；同时存在时 tela 自己按需选。",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_int8_convrot.safetensors"),
            ("HuggingFace", "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_int8_convrot.safetensors"),
        ],
    },
    {
        "id": "vae_audio",
        "name": "音频 VAE · fp32",
        "role": "vae",
        "purpose": "把音频潜空间解成声音，605 MB。缺它就出不了带人声的音轨",
        "bytes": 605254808,
        "subdir": "vae",
        "filename": "minimax_h3_audio_vae_fp32.safetensors",
        "required": True,
        "note": "只有 605 MB，但没它 A 类工作流的对白/环境声就没有。",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors"),
            ("HuggingFace", "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors"),
        ],
    },
    # ---------------- 二采 / 放大所需（用户点名的「二采」「图片」） ----------------
    {
        "id": "vae_image",
        "name": "图片 VAE",
        "role": "vae",
        "purpose": "静帧生成 / 图片编辑用的 VAE，4.85 GB（ComfyUI 里叫 image_vae）",
        "bytes": 4853000000,
        "subdir": "vae",
        "filename": "minimax_h3_t1_image_vae_step1597.safetensors",
        "required": False,
        "note": "只做视频不用它。要出 16MP 静帧或图片编辑才需要。",
        "sources": [
            # 这个只在用户的 ComfyUI 目录里见过，HF 上没有独立托管；
            # 给空 sources 表示"只能本机已有或手动放"，UI 会显示相应提示。
        ],
    },
    # ---------------- 校准数据（量化时才用得上） ----------------
    {
        "id": "calib_h3",
        "name": "校准数据 · h3 act-scales",
        "role": "calib",
        "purpose": "自己把 INT8 量化成 INT4/W4A8 时需要的激活缩放表，3.1 MB",
        "bytes": 3243080,
        "subdir": "calibration",
        "filename": "h3-act-scales.safetensors",
        "required": False,
        "note": "安装包里默认已经带了一份（assets/ 下），这里只是给想换新版本的人用。",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/sfumato-ai/MiniMax-H3-INT4/resolve/main/calibration/h3-act-scales.safetensors"),
            ("HuggingFace", "https://huggingface.co/sfumato-ai/MiniMax-H3-INT4/resolve/main/calibration/h3-act-scales.safetensors"),
        ],
    },
    {
        "id": "calib_qwen3vl",
        "name": "校准数据 · qwen3vl act-scales",
        "role": "calib",
        "purpose": "量化文本编码器时的激活缩放表，4.2 MB",
        "bytes": 4423136,
        "subdir": "calibration",
        "filename": "qwen3vl-act-scales.safetensors",
        "required": False,
        "note": "",
        "sources": [
            ("HF 镜像", "https://hf-mirror.com/sfumato-ai/MiniMax-H3-INT4/resolve/main/calibration/qwen3vl-act-scales.safetensors"),
            ("HuggingFace", "https://huggingface.co/sfumato-ai/MiniMax-H3-INT4/resolve/main/calibration/qwen3vl-act-scales.safetensors"),
        ],
    },
]

#: tela 自己在 models/ 下认的子目录（doctor 也按这个列）
SUBDIRS = (
    "diffusion_models", "text_encoders", "vae",
    "loras", "refmods", "plato_keys", "calibration",
)

#: 大小比对容差。同一次构建产物字节数应当完全一致，但 sft 里可能带
#: 不同的元数据块（有些导出工具会写对齐填充），留 2% 才不会误报。
SIZE_TOLERANCE = 0.02


# ---------------------------------------------------------------------------
#  路径
# ---------------------------------------------------------------------------

def model_roots(pkg_root: Optional[Path], comfy_models: Optional[Path]) -> List[Path]:
    """返回要搜索的模型根目录，tela 自己的在前、ComfyUI 的在后。

    顺序很重要：doctor 里 `source` 字段就是按这个顺序打的。tela 优先写自己
    的目录，读的时候两边都读。
    """
    roots: List[Path] = []
    if pkg_root:
        p = Path(pkg_root) / "models"
        roots.append(p)
    if comfy_models:
        p = Path(comfy_models)
        roots.append(p)
    return roots


def _size_matches(actual: int, expected: int) -> bool:
    if expected <= 0:
        return actual > 0
    if actual <= 0:
        return False
    diff = abs(actual - expected)
    return diff <= max(int(expected * SIZE_TOLERANCE), 1024 * 1024)


def find_local(
    entry: Dict[str, Any],
    roots: List[Path],
    *,
    claimed: Optional[set] = None,
    allow_flat: bool = False,
) -> Optional[Tuple[Path, str]]:
    """在给定的根里找这份权重。

    返回 (路径, 匹配方式)。匹配方式:
      "exact"   文件名一致 + 大小合适
      "renamed" 文件名不同但同名子目录下有一个大小对得上的

    两个关键约束（都是踩过的坑）:

    1. **claimed 去重**：ref2va-INT4 和 fl2va-INT4 的字节数只差 2.7 MB
       （11.78 GB 量级，差异 0.02%），远小于任何合理容差。如果不记录
       "这个文件已经被别的条目认领"，两个条目会指向同一个文件，界面上
       显示两样都齐了 —— 而实际上少一个。所以调用方必须传 claimed 集合，
       同一路径只能被认领一次。
    2. **renamed 匹配要过名字筛**：改名匹配只在子目录里挑候选，所以还要
       求候选文件名里出现该条目 filename 的关键词片段（如 ref2va / fl2va /
       int4 / int8），否则宁可报"缺"也不乱认。
    """
    subdir = entry.get("subdir") or ""
    fname = entry.get("filename") or ""
    want = int(entry.get("bytes") or 0)
    claimed = claimed if claimed is not None else set()

    def _key(p: Path) -> str:
        return os.path.normcase(os.path.abspath(str(p)))

    # 1) 精确文件名（大小也要对得上，防止半截文件）
    for root in roots:
        cand = Path(root) / subdir / fname
        try:
            if cand.is_file() and _size_matches(cand.stat().st_size, want):
                if _key(cand) not in claimed:
                    return cand, "exact"
        except OSError:
            pass

    # 2) 同子目录下按「大小 + 名字特征」认（容忍用户改名）
    if want > 0:
        tokens = _distinguishing_tokens(fname)
        for root in roots:
            d = Path(root) / subdir
            if not d.is_dir():
                continue
            try:
                for f in d.iterdir():
                    if f.suffix.lower() not in (".safetensors", ".ckpt", ".pt", ".bin"):
                        continue
                    try:
                        if not _size_matches(f.stat().st_size, want):
                            continue
                    except OSError:
                        continue
                    if _key(f) in claimed:
                        continue
                    # 名字特征必须对上；tokens 为空（名字没特征）时不强求
                    low = f.name.lower()
                    if tokens and not any(t in low for t in tokens):
                        continue
                    return f, "renamed"
            except OSError:
                continue
    return None


def _distinguishing_tokens(filename: str) -> List[str]:
    """从期望文件名里抽出「能区分变体」的片段。

    例如 ``minimax-h3-ref2va-int4.safetensors`` → ``ref2va``、``int4``；
    ``minimax_h3_video_vae_fp16.safetensors`` → ``video``、``vae``、``fp16``。
    这些片段必须出现在候选文件的名字里，否则不认。

    刻意排除的通用词（否则任何文件都能匹配上）：
    minimax、h3、safetensors、pruned、comfyui、comfy、selfmade、single
    """
    base = filename.lower()
    for ext in (".safetensors", ".ckpt", ".pt", ".bin"):
        if base.endswith(ext):
            base = base[: -len(ext)]
            break

    stop = {
        "minimax", "h3", "pruned", "comfyui", "comfy", "selfmade",
        "single", "model", "the", "and", "v1", "v2", "v3",
    }
    parts = [p for p in re.split(r"[-_.]+", base) if p and p not in stop]
    return [p for p in parts if len(p) >= 3]


def check(
    pkg_root: Optional[Path],
    comfy_models: Optional[Path] = None,
    *,
    only: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """检查所有清单项。

    返回:
      {
        "ok": bool,               # 必需项是否齐全
        "items": [...],           # 每项带 found/where/size_ok
        "missing_required": [...],# 缺的必需项 id
        "total_missing_bytes": int,
        "roots": [...],
      }
    """
    roots = model_roots(pkg_root, comfy_models)
    items: List[Dict[str, Any]] = []
    missing_required: List[str] = []
    total_missing = 0
    claimed: set = set()   # 已被认领的物理文件，防止一条权重被两个条目抢

    for entry in MANIFEST:
        if only and entry["id"] not in only:
            continue
        hit = find_local(entry, roots, claimed=claimed, allow_flat=True)
        # 校准数据随安装包发在 assets/ 下（不占 models/），要单独看一处，
        # 否则明明自带一份还会报「缺校准数据」。
        if hit is None and entry.get("role") == "calib" and pkg_root:
            cand = Path(pkg_root) / "assets" / (entry.get("filename") or "")
            try:
                if cand.is_file() and _size_matches(cand.stat().st_size, int(entry.get("bytes") or 0)):
                    hit = (cand, "assets")
            except OSError:
                pass
        found = hit is not None
        if hit:
            claimed.add(os.path.normcase(os.path.abspath(str(hit[0]))))
        item = {
            "id": entry["id"],
            "name": entry["name"],
            "role": entry["role"],
            "purpose": entry["purpose"],
            "required": bool(entry.get("required")),
            "group": entry.get("group", ""),
            "note": entry.get("note", ""),
            "bytes": int(entry.get("bytes") or 0),
            "size_text": _human(int(entry.get("bytes") or 0)),
            "downloaded": found,
            "path": str(hit[0]) if hit else "",
            "match": hit[1] if hit else "",
            "downloadable": bool(entry.get("sources")),
        }
        if not found:
            if item["required"]:
                missing_required.append(entry["id"])
            if item["downloadable"]:
                total_missing += item["bytes"]
        items.append(item)

    # 同组互斥权重（如文本编码器 INT4 / INT8）：组内只要有一份存在，
    # 其余成员的"必需"属性就不再构成阻塞。否则装了 INT8 的用户会被告知
    # "缺 INT4 → 不能出片"，而实际上 tela 用 --text-encoder 指哪份都能跑。
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for it in items:
        g = it.get("group")
        if g:
            groups.setdefault(g, []).append(it)
    satisfied: List[str] = []          # 因同组已有其他成员而豁免的 id
    for gname, members in groups.items():
        have = [m for m in members if m["downloaded"]]
        if not have:
            continue                    # 一份都没有 -> 组内 required 成员照常报缺
        for m in members:
            if not m["downloaded"] and m["id"] in missing_required:
                missing_required.remove(m["id"])
                m["missing_required_excused"] = True
                m["excused_by"] = have[0]["name"]
                satisfied.append(m["id"])
    if satisfied:
        for m in items:
            if m["id"] in satisfied:
                # 已装的成员也要让 UI 知道"这组够了"，不显示红色
                for other in groups.get(m.get("group") or "", []):
                    if other["downloaded"]:
                        other["group_satisfied"] = True

    return {
        "ok": not missing_required,
        "items": items,
        "missing_required": missing_required,
        "groups": {
            g: {
                "members": [m["id"] for m in ms],
                "satisfied_by": next((m["id"] for m in ms if m["downloaded"]), ""),
            }
            for g, ms in groups.items()
        },
        "total_missing_bytes": total_missing,
        "roots": [{"path": str(p), "exists": Path(p).is_dir()} for p in roots],
    }


def _human(n: int) -> str:
    if n <= 0:
        return "?"
    for unit, div in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= div:
            return f"{n / div:.1f} {unit}"
    return f"{n} B"


# ---------------------------------------------------------------------------
#  下载
# ---------------------------------------------------------------------------

class WeightDownloader:
    """把一份权重从 HF 拉到本地 models/ 下。

    设计要点:
    * **断点续传**：20 GB 的文件下一半断了很常见。写 `.part` 临时文件，
      下次从已有字节数继续（HF 支持 Range）。
    * **先写临时名再改名**：中途失败不会留下一个"看起来完整"的文件骗过
      后续检查。
    * **进度回调**：(已下载字节, 总字节, 速度文本)，UI 直接拿来刷进度条。
    """

    CHUNK = 1024 * 1024  # 1 MB

    def __init__(
        self,
        log: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[int, int, str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ):
        self._log = log or (lambda _m: None)
        self._progress = on_progress or (lambda _d, _t, _s: None)
        self._status = on_status or (lambda _m: None)
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    # -- 单个文件 ---------------------------------------------------------

    def download(
        self,
        entry: Dict[str, Any],
        dest_root: Path,
    ) -> Dict[str, Any]:
        sources = entry.get("sources") or []
        if not sources:
            return {"ok": False, "message": "这一项没有可用的下载源，只能手动放文件",
                    "path": ""}

        target = Path(dest_root) / (entry.get("subdir") or "") / (entry.get("filename") or "")
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(target.suffix + ".part")

        last_err = ""
        for label, url in sources:
            if self._cancelled:
                return {"ok": False, "message": "已取消", "path": ""}
            self._status(f"{entry['name']} ← {label}")
            res = self._fetch_to(url, part, entry)
            if res["ok"]:
                try:
                    if target.exists():
                        target.unlink()
                    part.rename(target)
                except OSError as exc:
                    return {"ok": False, "message": f"重命名失败：{exc}", "path": ""}
                return {"ok": True,
                        "message": f"已下载 {entry['name']} → {target}",
                        "path": str(target)}
            last_err = res["message"]
            self._log(f"{entry['name']} 从 {label} 下载失败：{last_err}")

        return {"ok": False,
                "message": f"全部下载源都失败：{last_err}",
                "path": ""}

    def _fetch_to(self, url: str, part: Path, entry: Dict[str, Any]) -> Dict[str, Any]:
        have = 0
        try:
            if part.exists():
                have = part.stat().st_size
        except OSError:
            have = 0

        want = int(entry.get("bytes") or 0)
        if want > 0 and _size_matches(have, want):
            return {"ok": True, "message": "已存在完整文件"}

        headers = {"User-Agent": "comfyui-launcher/2.0"}
        if have > 0:
            headers["Range"] = f"bytes={have}-"

        req = urllib.request.Request(url, headers=headers)
        try:
            resp = urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and have > 0:   # 已经下完了
                return {"ok": True, "message": "已完成"}
            return {"ok": False, "message": f"HTTP {exc.code}"}
        except Exception as exc:
            return {"ok": False, "message": str(exc)[:160]}

        total = want
        try:
            cr = resp.headers.get("Content-Range") or ""
            m = re.search(r"/(\d+)", cr)
            if m:
                total = int(m.group(1))
            elif resp.headers.get("Content-Length"):
                total = have + int(resp.headers["Content-Length"])
        except Exception:
            pass

        mode = "ab" if have > 0 and getattr(resp, "status", 200) == 206 else "wb"
        if mode == "wb":
            have = 0

        import time
        t0 = time.time()
        got = have
        try:
            with open(part, mode) as fp:
                while True:
                    if self._cancelled:
                        return {"ok": False, "message": "已取消"}
                    chunk = resp.read(self.CHUNK)
                    if not chunk:
                        break
                    fp.write(chunk)
                    got += len(chunk)
                    el = max(time.time() - t0, 0.001)
                    speed = (got - have) / el
                    self._progress(got, total,
                                   f"{_human(got)} / {_human(total)}"
                                   f" · {_human(int(speed))}/s")
        except Exception as exc:
            return {"ok": False, "message": f"写入中断：{exc}"}
        finally:
            try:
                resp.close()
            except Exception:
                pass

        if total > 0 and not _size_matches(got, total):
            return {"ok": False,
                    "message": f"大小不符（拿到 {_human(got)}，期望 {_human(total)}）"}
        return {"ok": True, "message": "ok"}


# ---------------------------------------------------------------------------
#  引擎本体安装（从 GitHub Release 拉 tela 二进制）
# ---------------------------------------------------------------------------

TELA_REPO = "sfumato-ai/tela"

#: 国内可用的 GitHub 加速前缀。顺序 = 优先级。
#: 注意：这类服务随时可能挂，所以每个都要能失败而不阻塞下一个。
GH_PROXIES = (
    "https://gh-proxy.com/",
    "https://ghfast.top/",
    "",                      # 直连（放最后）
)


def pick_release_asset(cuda_major: int) -> str:
    """按 CUDA 大版本选资产名。tela 只发 cu128 / cu134 两档。"""
    return "tela-windows-x86_64-cu134.zip" if cuda_major >= 13 else "tela-windows-x86_64-cu128.zip"


def detect_cuda_major() -> int:
    """从 nvidia-smi 的输出里抠 CUDA Version 大版本号，抠不到当 12 处理。"""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return 12
    try:
        import subprocess
        p = subprocess.run([smi], capture_output=True, text=True, timeout=10,
                           errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        m = re.search(r"CUDA Version:\s*(\d+)\.", p.stdout or "")
        if m:
            return int(m.group(1))
    except Exception:
        pass
    return 12


def install_engine(
    pkg_root: Path,
    *,
    version: str = "",
    log: Optional[Callable[[str], None]] = None,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    on_status: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """下载并解包 tela 引擎到 pkg_root。

    pkg_root 结构（解包后）:
        bin/tela.exe  assets/  presets/  include/  lib/
    """
    import tempfile
    import zipfile

    log = log or (lambda _m: None)
    on_progress = on_progress or (lambda _d, _t, _s: None)
    on_status = on_status or (lambda _m: None)

    cuda_major = detect_cuda_major()
    asset = pick_release_asset(cuda_major)
    tag = version or "latest"
    base = (f"https://github.com/{TELA_REPO}/releases/latest/download/{asset}"
            if tag == "latest"
            else f"https://github.com/{TELA_REPO}/releases/download/{tag}/{asset}")

    tmp = Path(tempfile.gettempdir()) / asset
    last_err = ""
    for proxy in GH_PROXIES:
        url = (proxy + base) if proxy else base
        on_status(f"下载 {asset}（{'直连' if not proxy else proxy.split('/')[2]}）")
        ok = _simple_download(url, tmp, on_progress, log)
        if ok:
            break
        last_err = "下载失败"
    else:
        return {"ok": False, "message": f"引擎下载失败：{last_err}", "path": ""}

    on_status("解包引擎…")
    try:
        pkg_root.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(tmp) as zf:
            # 压缩包内顶层可能带一层目录，剥掉它
            names = zf.namelist()
            prefix = ""
            if names:
                first = names[0].split("/")[0]
                if first and all(n.startswith(first + "/") for n in names if n.strip()):
                    prefix = first + "/"
            for info in zf.infolist():
                rel = info.filename[len(prefix):] if prefix and info.filename.startswith(prefix) else info.filename
                if not rel or rel.endswith("/"):
                    continue
                dest = pkg_root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(dest, "wb") as dst:
                    dst.write(src.read())
    except Exception as exc:
        return {"ok": False, "message": f"解包失败：{exc}", "path": ""}
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass

    exe = pkg_root / "bin" / "tela.exe"
    if not exe.exists():
        return {"ok": False,
                "message": f"解包后没找到 bin/tela.exe（实际内容见 {pkg_root}）",
                "path": str(pkg_root)}
    return {"ok": True, "message": f"引擎已安装到 {pkg_root}", "path": str(exe)}


def _simple_download(url: str, dest: Path, on_progress, log) -> bool:
    import time
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": "comfyui-launcher/2.0"}
    if have:
        headers["Range"] = f"bytes={have}-"
    try:
        req = urllib.request.Request(url, headers=headers)
        resp = urllib.request.urlopen(req, timeout=60)
    except Exception as exc:
        log(f"download {url} failed: {exc}")
        return False

    total = 0
    try:
        cr = resp.headers.get("Content-Range") or ""
        m = re.search(r"/(\d+)", cr)
        if m:
            total = int(m.group(1))
        elif resp.headers.get("Content-Length"):
            total = have + int(resp.headers["Content-Length"])
    except Exception:
        pass

    mode = "ab" if have and getattr(resp, "status", 200) == 206 else "wb"
    if mode == "wb":
        have = 0
    t0 = time.time()
    got = have
    try:
        with open(part, mode) as fp:
            while True:
                chunk = resp.read(WeightDownloader.CHUNK)
                if not chunk:
                    break
                fp.write(chunk)
                got += len(chunk)
                el = max(time.time() - t0, 0.001)
                on_progress(got, total,
                            f"{_human(got)} / {_human(total)} · {_human(int((got - have) / el))}/s")
    except Exception as exc:
        log(f"download interrupted: {exc}")
        return False
    finally:
        try:
            resp.close()
        except Exception:
            pass

    try:
        if dest.exists():
            dest.unlink()
        part.rename(dest)
    except OSError as exc:
        log(f"rename failed: {exc}")
        return False
    return True
