"""tela 运行时生成参数 + HTTP 调用。

分两件事:

1. **参数清单** (``render_options()``) —— 从 tela 源码里抄出来的、走请求体的字段。
   与 ``launch_options()`` 的区别:
     - 启动参数 (launch) 只能 serve 起来之前定, 改一个就要重启进程
     - 生成参数 (render) 每次请求随 JSON 发过去, 不重启就能变

   字段来源 ``native/apps/tela/render_spec.cpp`` 的 ``apply_spec_field()``:
   它是 HTTP 侧唯一的字段派发表, 认不出的 key 直接 400 ``unknown_parameter``。

2. **调用** (``submit_video`` / ``poll_video`` / ``download_video``) ——
   只依赖标准库 urllib, 不引第三方。tela 的异步任务模型是提交拿 id、
   再轮询 status, 所以拆成三个动作让界面能自己控节奏。

为什么把字段清单也放这里: 清单和调用必须同步演进 —— 加一个参数却忘了
把它拼进请求体 (或反过来) 是最常见的失效方式, 放同一个文件里 diff 时看得见。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

#: tela 的默认视频 fps (jobs.cpp: k_default_video_fps)
DEFAULT_FPS = 24

#: /v1/videos 提交后轮询的终态
TERMINAL_STATES = ("completed", "failed", "cancelled")


def render_options() -> Dict[str, Any]:
    """生成参数清单 (走请求体, 不重启就能改).

    分三组:
      basic   —— 每次必调的 (prompt/尺寸/时长/种子)
      sampling —— 采样器与步数, 影响质量/速度的旋钮
      spark   —— 稀疏注意力与步进缓存, H3 专属加速开关

    每个 field::

        {"key", "kind", "label", "desc", "placeholder"?, "options"?, "subdir"?}

    ``kind``: text / int / float / select / model / flag / path
    ``key`` 就是请求 JSON 的字段名, 也是 CLI 的 ``--<key>`` 名 —— 同一个
    派发表 ``apply_spec_field()`` 两边共用, 不要自己造名字。
    """
    return {
        "basic": {
            "title": "基本参数",
            "source": "native/apps/tela/render_spec.cpp apply_spec_field()",
            "fields": [
                {"key": "prompt", "kind": "text", "label": "提示词",
                 "desc": "参考图用 <Picture 1> <Picture 2> 占位（不是 <图1>）",
                 "placeholder": "电影感写实风格。<Picture 1> 中的女人站在街头…"},
                {"key": "prompt-neg", "kind": "text", "label": "负向提示词",
                 "desc": "不想出现的内容。留空用默认"},
                {"key": "size", "kind": "text", "label": "尺寸",
                 "desc": "WxH，或 auto（用参考图尺寸）",
                 "placeholder": "1024x576"},
                {"key": "seconds", "kind": "float", "label": "时长(秒)",
                 "desc": "0 < s <= 120。与「帧数」二选一，填帧数优先",
                 "placeholder": "8"},
                {"key": "frames", "kind": "int", "label": "帧数",
                 "desc": "直接给帧数，优先于时长。1024x576 下 124 帧约 5.2 秒",
                 "placeholder": "124"},
                {"key": "seed", "kind": "text", "label": "种子",
                 "desc": "-1 或 random = 每次随机；固定数字可复现",
                 "placeholder": "-1"},
                {"key": "model", "kind": "model", "subdir": "diffusion_models",
                 "label": "checkpoint",
                 "desc": "留空 = 用 serve 启动时加载的那个（改了会自动换模型，很慢）"},
                {"key": "ref", "kind": "text", "label": "参考图",
                 "desc": "本地路径或多个用逗号分隔。也可走 input_reference 上传"},
            ],
        },
        "sampling": {
            "title": "采样",
            "source": "models/h3/options.cpp + models/common/sampler.h",
            "fields": [
                {"key": "sampler", "kind": "select",
                 "options": ["lcm", "euler", "piflow", "res_multistep", "res_2s", "er_sde",
                             "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_3m_sde"],
                 "label": "采样器",
                 "desc": "ComfyUI 的 res_multistep 对应这里的 res_multistep"},
                {"key": "steps", "kind": "int", "label": "步数",
                 "desc": "20 步是质量档；配 turbo LoRA 可降到 4-8 步", "placeholder": "20"},
                {"key": "cfg", "kind": "float", "label": "CFG",
                 "desc": "0 或更多。8 是常见强引导值", "placeholder": "8"},
                {"key": "shift", "kind": "float", "label": "shift",
                 "desc": "调度器偏移。留空用默认（H3 sampler default steps=6 shift=12/3）"},
            ],
        },
        "spark": {
            "title": "稀疏注意力 / 缓存（提速档）",
            "source": "native/src/plan/plan.h Settings",
            "fields": [
                {"key": "spark", "kind": "select", "options": ["", "dense", "spark"],
                 "label": "注意力模式",
                 "desc": "dense = 全注意力（准）; spark = 块稀疏（快，质量略降）"},
                {"key": "spark-topk", "kind": "float", "label": "spark topk",
                 "desc": "稀疏保留比例，默认 0.2。降它更快但更糊"},
                {"key": "spark-min-rows", "kind": "int", "label": "spark 最小行数",
                 "desc": "默认 12288。短序列不启用稀疏，避免小图掉质量"},
                {"key": "step-cache", "kind": "select",
                 "options": ["", "off", "reuse", "tea", "taylor"],
                 "label": "步进缓存",
                 "desc": "跨步复用中间结果。tea/taylor 是近似法，更快精度略低"},
                {"key": "step-cache-thresh", "kind": "float", "label": "缓存阈值",
                 "desc": "默认 0.22。越大越激进"},
                {"key": "reuse", "kind": "float", "label": "reuse 比例",
                 "desc": "默认 0.6。块级复用强度"},
            ],
        },
    }


# ---------------- HTTP 调用 ----------------

def _base_url(port: int) -> str:
    return "http://127.0.0.1:%d" % int(port)


def _request(url: str, *, method: str = "GET", body: Optional[dict] = None,
             timeout: float = 30.0, api_key: str = "") -> Any:
    """发一个 JSON 请求, 返回解析后的对象。失败抛 RuntimeError(带服务端消息)。"""
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read() or b"{}"
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.loads((exc.read() or b"{}").decode("utf-8", "replace"))
            err = payload.get("error") or {}
            detail = err.get("message") or err.get("code") or ""
            param = err.get("param")
            if param:
                detail += "（字段: %s）" % param
        except Exception:
            detail = ""
        raise RuntimeError("HTTP %d%s" % (exc.code, ("：" + detail) if detail else "")) from None
    except urllib.error.URLError as exc:
        raise RuntimeError("连不上 tela（%s）。服务起来了吗？" % exc.reason) from None
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return {}


def _clean(body: Dict[str, Any]) -> Dict[str, Any]:
    """去掉空值 —— 空字符串会让服务端把字段当成「显式设为空」而不是「用默认」。"""
    out: Dict[str, Any] = {}
    for k, v in body.items():
        if v is None:
            continue
        if isinstance(v, str):
            v = v.strip()
            if not v:
                continue
        out[k] = v
    return out


def submit_video(port: int, params: Dict[str, Any], *, api_key: str = "",
                 timeout: float = 60.0) -> Dict[str, Any]:
    """POST /v1/videos，返回任务记录（含 id / status）。

    params 的 key 直接用 ``render_options()`` 里的 key。数值字段（seconds/cfg/
    spark-topk…）在清单里是 float/int kind，界面已经转好类型；这里再兜一层，
    防止 callers 传字符串把 "8" 发成 "08" 之类。
    """
    body = _clean(params)
    for k in ("seconds", "cfg", "shift", "spark-topk", "step-cache-thresh", "reuse"):
        if k in body:
            try:
                body[k] = float(body[k])
            except (TypeError, ValueError):
                body.pop(k, None)
    for k in ("frames", "steps", "spark-min-rows"):
        if k in body:
            try:
                body[k] = int(float(body[k]))
            except (TypeError, ValueError):
                body.pop(k, None)
    return _request(_base_url(port) + "/v1/videos", method="POST", body=body,
                    timeout=timeout, api_key=api_key)


def poll_video(port: int, job_id: str, *, api_key: str = "",
               timeout: float = 20.0) -> Dict[str, Any]:
    """GET /v1/videos/<id>，返回任务状态。"""
    return _request(_base_url(port) + "/v1/videos/" + job_id, timeout=timeout,
                    api_key=api_key)


def video_content_url(port: int, job_id: str) -> str:
    return _base_url(port) + "/v1/videos/" + job_id + "/content"


def download_video(port: int, job_id: str, dest_path: str, *, api_key: str = "",
                   timeout: float = 300.0) -> str:
    """GET /v1/videos/<id>/content 存到本地。返回落盘路径。"""
    url = video_content_url(port, job_id)
    headers = {}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    req = urllib.request.Request(url, headers=headers)
    parent = os.path.dirname(os.path.abspath(dest_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest_path, "wb") as fh:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
    except urllib.error.HTTPError as exc:
        raise RuntimeError("取视频失败：HTTP %d" % exc.code) from None
    return dest_path


def list_served_models(port: int, *, api_key: str = "", timeout: float = 5.0) -> List[str]:
    """GET /v1/models 拿当前 serve 能用的模型 id 列表（用于下拉候选）。"""
    try:
        payload = _request(_base_url(port) + "/v1/models", timeout=timeout, api_key=api_key)
    except Exception:
        return []
    out = []
    for m in payload.get("data") or []:
        if isinstance(m, dict) and m.get("id"):
            out.append(str(m["id"]))
    return out


def default_output_path(out_dir: str, job_id: str, ext: str = ".mp4") -> str:
    """给任务生成一个不撞车的落盘路径。"""
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in (job_id or "video"))[:40]
    base = os.path.join(out_dir, "tela_" + safe)
    path = base + ext
    idx = 2
    while os.path.exists(path):
        path = "%s_%d%s" % (base, idx, ext)
        idx += 1
    return path
