"""环境体检页面 —— tela 二次开发版新增.

职责（三块，按从上到下顺序）
============================
1. **运行依赖**：GPU / 驱动 / VC++ 运行库 / ffmpeg / Python / tela 引擎本体。
   缺哪一项就地给「安装」按钮，不用让用户去翻文档找下载地址。
2. **引擎权重**：DiT / 文本编码器 / VAE / 校准数据。会同时看 tela 自己的
   models 目录和 ComfyUI 的 models 目录（同名文件命中就不重复下）。
3. **一键补齐**：把「必需但缺失」的项目按顺序下完。

线程模型
========
所有耗时动作（nvidia-smi、注册表、扫目录、下载 20 GB）都在 QThreadPool 里
跑，主线程只收信号刷 UI。这是硬要求：扫描要遍历几十万个文件，下载要几百秒，
放主线程窗口直接白屏。

为什么不用 BasePage 的 page 约定之外的框架
==========================================
本页和 tela_page.py 同属「伴随服务」类页面，但要展示列表 + 进度，用
QTableWidget 更直接。主题通过 theme_manager.styles 取色，跟其它页面
保持一致。
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Dict, List, Optional

from PyQt5 import QtCore, QtGui, QtWidgets

from core import runtime_check as rc
from core import tela_weights as tw
from ui_qt.pages.base_page import BasePage
from ui_qt.widgets.dialog_helper import DialogHelper


# ---------------------------------------------------------------------------
#  后台任务
# ---------------------------------------------------------------------------

class _Signals(QtCore.QObject):
    """一个任务类用一组信号。用 object 传任意结构，避免为每种结果建信号。"""

    done = QtCore.pyqtSignal(object)          # dict
    progress = QtCore.pyqtSignal(int, int, str)  # 已下载, 总量, 速度文本
    status = QtCore.pyqtSignal(str)           # 一行状态文字
    log = QtCore.pyqtSignal(str)


def _emit_safe(signal, *args) -> None:
    """emit 一个信号；页面已销毁时静默丢弃。

    QRunnable 跑在 QThreadPool 上，页面被 switch 掉/关窗口时 C++ 侧对象可能已析构，
    这时 emit 会抛 RuntimeError('wrapped C/C++ object has been deleted')。
    任务本身没必要因此报错 —— 结果已经没人要了。
    """
    try:
        signal.emit(*args)
    except RuntimeError:
        pass


class _CheckTask(QtCore.QRunnable):
    """跑 runtime_check.run_all + tela_weights.check，一次拿两份报告。"""

    def __init__(self, exe: Optional[Path], comfy_python: Optional[Path],
                 pkg_root: Optional[Path], comfy_models: Optional[Path],
                 signals: _Signals):
        super().__init__()
        self._exe = exe
        self._comfy_python = comfy_python
        self._pkg_root = pkg_root
        self._comfy_models = comfy_models
        self._signals = signals

    def run(self):
        result: Dict[str, object] = {"runtime": None, "weights": None, "error": ""}
        try:
            result["runtime"] = rc.run_all(
                exe=self._exe, comfy_python=self._comfy_python, pkg_root=self._pkg_root,
            )
        except Exception as exc:      # 单项失败不能拖垮整页
            result["error"] = f"依赖检测异常：{exc}"
        try:
            result["weights"] = tw.check(self._pkg_root, self._comfy_models)
        except Exception as exc:
            result["error"] = (result["error"] + " " if result["error"] else "") + f"权重检查异常：{exc}"
        _emit_safe(self._signals.done, result)


class _InstallTask(QtCore.QRunnable):
    """装依赖（VC++ / ffmpeg / 引擎）或下权重。

    kind:
      "vcruntime" / "ffmpeg" / "winget" / "engine"  → 走 runtime_check.Installer
      "weights"                                       → 走 tela_weights.WeightDownloader
    """

    def __init__(self, kind: str, signals: _Signals, *,
                 pkg_root: Optional[Path] = None,
                 entry: Optional[dict] = None,
                 package_id: str = "",
                 version: str = ""):
        super().__init__()
        self._kind = kind
        self._signals = signals
        self._pkg_root = pkg_root
        self._entry = entry
        self._package_id = package_id
        self._version = version

    def run(self):
        sig = self._signals
        try:
            if self._kind == "weights":
                dl = tw.WeightDownloader(
                    log=lambda m: _emit_safe(sig.log, m),
                    on_progress=self._on_progress,
                    on_status=lambda m: _emit_safe(sig.status, m),
                )
                self._dl = dl
                res = dl.download(self._entry or {}, Path(self._pkg_root or "."))
                _emit_safe(sig.done, {"ok": res["ok"], "message": res["message"],
                               "path": res.get("path", "")})
                return

            inst = rc.Installer(log=lambda m: _emit_safe(sig.log, m), on_progress=self._on_progress,
                                on_status=lambda m: _emit_safe(sig.status, m))
            self._inst = inst
            if self._kind == "vcruntime":
                res = inst.install_vcruntime()
            elif self._kind == "ffmpeg":
                target = Path(self._pkg_root or ".") / "tools" / "ffmpeg"
                res = inst.install_ffmpeg(target)
            elif self._kind == "engine":
                res = inst.install_tela(Path(self._pkg_root or "."), version=self._version)
            elif self._kind == "winget":
                res = inst.install_via_winget(self._package_id)
            else:
                res = {"ok": False, "message": f"未知安装类型 {self._kind}", "path": ""}
            _emit_safe(sig.done, res)
        except Exception as exc:
            _emit_safe(sig.done, {"ok": False, "message": f"安装异常：{exc}", "path": ""})

    def _on_progress(self, got: int, total: int, text: str):
        _emit_safe(self._signals.progress, got, total, text)

    def cancel(self):
        for obj in (getattr(self, "_dl", None), getattr(self, "_inst", None)):
            try:
                if obj is not None:
                    obj.cancel()
            except Exception:
                pass


# ---------------------------------------------------------------------------
#  页面
# ---------------------------------------------------------------------------

ROLE_LABEL = {
    "dit": "主模型",
    "text": "文本编码器",
    "vae": "VAE",
    "calib": "校准",
    "lora": "LoRA",
}

STATUS_COLORS = {
    "ok": ("#5BD5A2", "#157A57"),
    "warn": ("#FBBF63", "#A75A14"),
    "fail": ("#F87171", "#B91C1C"),
    "info": ("#9CA3AF", "#4B5563"),
}


class EnvCheckPage(BasePage):
    """环境体检页。"""

    def __init__(self, app, theme_manager, parent=None):
        super().__init__(theme_manager, parent)
        self.app = app
        _s = theme_manager.styles if theme_manager else None
        self._px = _s._px if _s else (lambda b: b)
        self._pt = _s._pt if _s else (lambda b: b)
        self._runtime_report: Optional[dict] = None
        self._weights_report: Optional[dict] = None
        self._busy = False
        self._tasks: List[object] = []      # 保留引用，防 QRunnable 被提前回收
        self._setup_ui()
        QtCore.QTimer.singleShot(250, self.refresh)

    # ---------------- 路径 ----------------

    def _pkg_root(self) -> Optional[Path]:
        """tela 引擎安装根目录（bin/tela.exe 的上一级）。

        走 companion 的正式解析链而不是自己拼：registry.resolve_root_raw 会先看
        `services.tela.root` 的绝对路径覆盖，再退回「包根/tela-work」。
        tela 的便携包本来就常放在 comfyui_root 之外，只认相对路径会找不到。
        """
        try:
            from core.companion import registry
            from core.companion.spec import BUILTIN_SERVICES
            spec = BUILTIN_SERVICES["tela"]
            root = registry.resolve_root_raw(self.app, spec)
            if root and Path(root).is_dir():
                return Path(root)
        except Exception:
            pass
        return None

    def _svc_opts(self) -> dict:
        cfg = getattr(self.app, "config", None)
        if isinstance(cfg, dict):
            svcs = cfg.get("services")
            if isinstance(svcs, dict):
                o = svcs.get("tela")
                if isinstance(o, dict):
                    return o
        return {}

    def _tela_exe(self) -> Optional[Path]:
        root = self._pkg_root()
        if not root:
            return None
        for name in ("tela.exe", "tela"):
            p = root / "bin" / name
            if p.is_file():
                return p
        return None

    def _comfy_models(self) -> Optional[Path]:
        """ComfyUI 的 models 目录。

        解析顺序（都要求目录真实存在才采用）：
        1. `services.tela.comfyui_models` —— 显式指定，也是 tela 启动时
           通过 COMFYUI_MODELS 传给引擎的那一个，体检口径必须与之一致；
        2. `paths.comfyui_root` / `paths.comfyui_path` + /models —— 通用配置；
        3. 包根 /models —— 没有 ComfyUI 的纯 tela 部署。
        """
        cfg = getattr(self.app, "config", None) or {}
        try:
            svcs = cfg.get("services") or {}
            tela = svcs.get("tela") or {}
            explicit = (tela.get("comfyui_models") or "").strip()
            if explicit:
                p = Path(explicit)
                if p.is_dir():
                    return p
        except Exception:
            pass
        try:
            paths = (cfg.get("paths") or {})
            root = paths.get("comfyui_root") or paths.get("comfyui_path") or ""
            if root:
                p = Path(root) / "models"
                if p.is_dir():
                    return p
        except Exception:
            pass
        try:
            from core.companion import registry
            pkg = registry.resolve_pkg_root(getattr(self.app, "config", None))
            if pkg:
                p = Path(pkg) / "models"
                if p.is_dir():
                    return p
        except Exception:
            pass
        return None

    def _comfy_python(self) -> Optional[Path]:
        try:
            cfg = getattr(self.app, "config", None) or {}
            paths = (cfg.get("paths") or {})
            py = paths.get("python_embeded") or paths.get("python_path") or ""
            if py:
                return Path(py)
        except Exception:
            pass
        return None

    # ---------------- UI ----------------

    def _setup_ui(self):
        page = QtWidgets.QVBoxLayout(self)
        page.setContentsMargins(12, 12, 12, 12)
        page.setSpacing(8)

        # 顶部：一句话说明 + 刷新/一键补齐
        head = QtWidgets.QGroupBox("环境体检")
        head_l = QtWidgets.QVBoxLayout(head)
        head_l.setContentsMargins(8, 12, 8, 12)
        head_l.setSpacing(6)

        intro = QtWidgets.QLabel(
            "tela 是原生程序：不装 Python 环境，但需要显卡驱动、VC++ 运行库、"
            "ffmpeg，以及几份大权重（主模型 + 文本编码器 + VAE）。这一页把"
            "「能不能跑」和「还缺什么」列清楚，缺的在这里点一下就下。")
        intro.setWordWrap(True)
        head_l.addWidget(intro)

        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        self._btn_refresh = QtWidgets.QPushButton("重新检测")
        self._btn_refresh.clicked.connect(self.refresh)
        self._btn_fix = QtWidgets.QPushButton("一键补齐必需项")
        self._btn_fix.setToolTip("只处理标了「必需」且缺失的项，不会动已经有的东西")
        self._btn_fix.clicked.connect(self._on_fix_all)
        self._btn_cancel = QtWidgets.QPushButton("取消")
        self._btn_cancel.setEnabled(False)
        self._btn_cancel.clicked.connect(self._on_cancel)
        for b in (self._btn_refresh, self._btn_fix, self._btn_cancel):
            b.setCursor(QtCore.Qt.PointingHandCursor)
            bar.addWidget(b)
        bar.addStretch()
        self._summary = QtWidgets.QLabel("尚未检测")
        self._summary.setWordWrap(True)
        bar.addWidget(self._summary, 1)
        head_l.addLayout(bar)

        self._progress = QtWidgets.QProgressBar()
        self._progress.setRange(0, 1000)
        self._progress.setValue(0)
        self._progress.setTextVisible(True)
        self._progress.setFormat("%p%")
        self._progress.setVisible(False)
        head_l.addWidget(self._progress)
        self._status = QtWidgets.QLabel("")
        self._status.setWordWrap(True)
        self._status.setVisible(False)
        head_l.addWidget(self._status)
        page.addWidget(head)

        # 依赖表
        dep_box = QtWidgets.QGroupBox("运行依赖")
        dep_l = QtWidgets.QVBoxLayout(dep_box)
        dep_l.setContentsMargins(8, 12, 8, 12)
        dep_l.setSpacing(6)
        self._dep_table = self._make_table(
            ["项目", "状态", "详情", "操作"])
        dep_l.addWidget(self._dep_table, 1)
        page.addWidget(dep_box, 3)

        # 权重表
        w_box = QtWidgets.QGroupBox("引擎权重")
        w_l = QtWidgets.QVBoxLayout(w_box)
        w_l.setContentsMargins(8, 12, 8, 12)
        w_l.setSpacing(6)
        w_hint = QtWidgets.QLabel(
            "检查范围包含 tela 自己的 models 目录和 ComfyUI 的 models 目录 —— "
            "ComfyUI 里已经有的同名权重不会重复下载。")
        w_hint.setWordWrap(True)
        w_l.addWidget(w_hint)
        self._w_table = self._make_table(
            ["权重", "类别", "大小", "状态", "操作"])
        w_l.addWidget(self._w_table, 1)
        page.addWidget(w_box, 5)

        # 日志
        log_box = QtWidgets.QGroupBox("日志")
        log_l = QtWidgets.QVBoxLayout(log_box)
        log_l.setContentsMargins(8, 12, 8, 12)
        self._log = QtWidgets.QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(2000)
        self._log.setMinimumHeight(self._px(90))
        log_l.addWidget(self._log)
        page.addWidget(log_box, 2)

    def _make_table(self, headers: List[str]) -> QtWidgets.QTableWidget:
        t = QtWidgets.QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().setVisible(False)
        t.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        t.setWordWrap(True)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        hh.setStretchLastSection(False)
        t.setAlternatingRowColors(True)
        return t

    # ---------------- 检测 ----------------

    def refresh(self):
        if self._busy:
            return
        self._set_busy(True)
        self._append_log("开始检测…")
        sig = _Signals(self)
        sig.done.connect(self._on_check_done)
        sig.log.connect(self._append_log)
        task = _CheckTask(self._tela_exe(), self._comfy_python(),
                          self._pkg_root(), self._comfy_models(), sig)
        self._tasks.append((task, sig))
        QtCore.QThreadPool.globalInstance().start(task)

    def _on_check_done(self, result):
        self._set_busy(False)
        err = result.get("error") or ""
        if err:
            self._append_log(err)
        self._runtime_report = result.get("runtime")
        self._weights_report = result.get("weights")
        self._fill_deps(self._runtime_report or {})
        self._fill_weights(self._weights_report or {})
        self._update_summary()

    def _update_summary(self):
        parts = []
        rt = self._runtime_report or {}
        if rt:
            items = rt.get("items") or []
            blocking = rt.get("blocking") or []
            warns = [i for i in items
                     if i.get("ok") and str(i.get("warning") or "").strip()]
            if blocking:
                parts.append(f"依赖：{len(blocking)} 项待处理")
            elif warns:
                parts.append(f"依赖：可用，{len(warns)} 项需注意")
            else:
                parts.append("依赖：全部通过")
        wr = self._weights_report or {}
        if wr:
            missing_ids = set(wr.get("missing_required") or [])
            gb = (wr.get("total_missing_bytes") or 0) / (1024 ** 3)
            if missing_ids:
                # 只列真正阻塞的：missing_required 已经排除了「同组另一份已备」
                # 的成员（见 core.tela_weights.check 的 group 处理）。
                names = [i.get("name") or i.get("id") or "" for i in (wr.get("items") or [])
                         if i.get("id") in missing_ids and not i.get("downloaded")]
                names = [n for n in names if n]
                tail = f"：{'、'.join(names[:2])}" if names else ""
                parts.append(f"必需权重缺 {len(missing_ids)} 项{tail}（需下载约 {gb:.1f} GB）")
            else:
                parts.append("必需权重：齐全")
        self._summary.setText("　·　".join(parts) or "未检测到有效结果")

    # ---------------- 依赖表 ----------------

    def _fill_deps(self, report: dict):
        items = report.get("items") or []
        t = self._dep_table
        t.setRowCount(0)
        for it in items:
            r = t.rowCount()
            t.insertRow(r)
            t.setItem(r, 0, self._cell(it.get("name") or ""))

            # run_all 的字段是 ok / required / warning，不是 status：
            # 没通过且必需 → 不通过；没通过但非必需 / 有 warning → 注意；通过 → 通过。
            ok = bool(it.get("ok"))
            required = bool(it.get("required", True))
            warn = str(it.get("warning") or "").strip()
            if ok and warn:
                st_label = "注意"
            elif ok:
                st_label = "通过"
            elif required:
                st_label = "不通过"
            else:
                st_label = "注意"
            t.setItem(r, 1, self._status_cell(st_label))

            detail = it.get("detail") or ""
            if warn and warn not in detail:
                detail = f"{detail}｜{warn}" if detail else warn
            t.setItem(r, 2, self._cell(detail))

            w = QtWidgets.QWidget()
            hl = QtWidgets.QHBoxLayout(w)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(4)
            kind = it.get("fix_kind") or ""
            # run_all 里的修复合键是 id（tela_bin / vcruntime / ffmpeg），
            # 不是 key；两处都兼容，免得再对不上。
            fix_key = it.get("key") or it.get("id") or ""
            if kind and kind != "none" and it.get("fix_hint"):
                b = QtWidgets.QPushButton(self._fix_label(fix_key))
                b.clicked.connect(lambda _=False, k=fix_key: self._on_fix_dep(k))
                b.setToolTip(it.get("fix_hint") or "")
                hl.addWidget(b)
            elif ok:
                lbl = QtWidgets.QLabel("已就绪")
                lbl.setStyleSheet(f"color: {self._dim()};")
                hl.addWidget(lbl)
            else:
                lbl = QtWidgets.QLabel("需手动处理")
                lbl.setStyleSheet(f"color: {self._dim()};")
                lbl.setToolTip(it.get("fix_hint") or "无自动修复手段，请按提示手动处理")
                hl.addWidget(lbl)
            hl.addStretch()
            t.setCellWidget(r, 3, w)
            t.setRowHeight(r, self._px(34))

    def _fix_label(self, key: str) -> str:
        return {
            "tela": "下载引擎",
            "tela_bin": "下载引擎",
            "engine": "下载引擎",
            "vcruntime": "安装运行库",
            "ffmpeg": "下载 ffmpeg",
        }.get(key, "修复")

    # ---------------- 权重表 ----------------

    def _fill_weights(self, report: dict):
        items = report.get("items") or []
        t = self._w_table
        t.setRowCount(0)
        for it in items:
            r = t.rowCount()
            t.insertRow(r)
            name = it.get("name") or ""
            if it.get("required") and not it.get("missing_required_excused"):
                name += "  *"
            t.setItem(r, 0, self._cell(name))
            t.setItem(r, 1, self._cell(ROLE_LABEL.get(it.get("role") or "", it.get("role") or "")))
            t.setItem(r, 2, self._cell(it.get("size_text") or ""))

            if it.get("downloaded"):
                st = self._status_cell("已就绪")
                t.setItem(r, 3, st)
            elif it.get("missing_required_excused"):
                # 同组（如文本编码器 INT4/INT8）已备另一份，不算缺件
                st = self._status_cell("可选")
                st.setToolTip(f"同组已就绪：{it.get('excused_by') or ''}，本档不必再下")
                t.setItem(r, 3, st)
            elif not it.get("downloadable"):
                t.setItem(r, 3, self._status_cell("需自备"))
            else:
                t.setItem(r, 3, self._status_cell("缺失"))

            w = QtWidgets.QWidget()
            hl = QtWidgets.QHBoxLayout(w)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(4)
            if not it.get("downloaded") and it.get("downloadable"):
                b = QtWidgets.QPushButton("下载")
                b.clicked.connect(lambda _=False, eid=it.get("id"): self._on_download(eid))
                hl.addWidget(b)
            elif it.get("downloaded"):
                p = it.get("path") or ""
                lbl = QtWidgets.QLabel("已就绪")
                lbl.setStyleSheet(f"color: {self._dim()};")
                lbl.setToolTip(p)
                hl.addWidget(lbl)
            hl.addStretch()
            # 权重表 5 列：操作放在第 4 列
            t.setCellWidget(r, 4, w)
            t.setRowHeight(r, self._px(34))

    # ---------------- 单元格工具 ----------------

    def _cell(self, text: str) -> QtWidgets.QTableWidgetItem:
        it = QtWidgets.QTableWidgetItem(text)
        it.setToolTip(text)
        return it

    def _status_cell(self, text: str) -> QtWidgets.QTableWidgetItem:
        it = QtWidgets.QTableWidgetItem(text)
        color = self._status_color(text)
        it.setForeground(QtGui.QBrush(QtGui.QColor(color)))
        return it

    def _status_text(self, st: str) -> str:
        return {"ok": "通过", "warn": "注意", "fail": "不通过", "info": "—"}.get(st, st)

    def _status_color(self, text: str) -> str:
        dark = self.theme_manager.styles.c.dark if self.theme_manager else True
        idx = 0 if dark else 1
        if text == "通过" or text == "已就绪":
            return STATUS_COLORS["ok"][idx]
        if text == "注意" or text == "需自备":
            return STATUS_COLORS["warn"][idx]
        if text == "不通过" or text == "缺失":
            return STATUS_COLORS["fail"][idx]
        return STATUS_COLORS["info"][idx]

    def _dim(self) -> str:
        try:
            return self.theme_manager.styles.c.get("label_dim")
        except Exception:
            return "#9CA3AF"

    # ---------------- 动作 ----------------

    def _set_busy(self, busy: bool):
        self._busy = busy
        self._btn_refresh.setEnabled(not busy)
        self._btn_fix.setEnabled(not busy)
        self._btn_cancel.setEnabled(busy)
        if not busy:
            self._progress.setVisible(False)
            self._status.setVisible(False)

    def _on_cancel(self):
        for task, _sig in self._tasks:
            try:
                task.cancel()
            except Exception:
                pass
        self._append_log("已请求取消，正在等待当前块结束…")

    def _append_log(self, line: str):
        try:
            self._log.appendPlainText(str(line))
            sb = self._log.verticalScrollBar()
            sb.setValue(sb.maximum())
        except Exception:
            pass

    def _on_fix_dep(self, key: str):
        if self._busy:
            return
        if key == "tela":
            self._run_install("engine", "下载 tela 引擎")
        elif key == "vcruntime":
            self._run_install("vcruntime", "安装 VC++ 运行库")
        elif key == "ffmpeg":
            self._run_install("ffmpeg", "下载 ffmpeg")
        else:
            DialogHelper.show_info(self, "提示", "这一项需要手动安装。")

    def _on_download(self, entry_id: str):
        if self._busy:
            return
        entry = next((e for e in tw.MANIFEST if e["id"] == entry_id), None)
        if not entry:
            return
        root = self._pkg_root()
        if not root:
            DialogHelper.show_warning(self, "找不到引擎目录",
                                      "先在这一页把 tela 引擎装上，权重才有地方放。")
            return
        target = root / "models"
        need = (entry.get("bytes") or 0) / (1024 ** 3)
        free = self._free_gb(target)
        if free is not None and free < need * 1.05:
            DialogHelper.show_warning(
                self, "磁盘空间不足",
                f"{target} 所在磁盘剩余 {free:.1f} GB，这份权重需要 {need:.1f} GB。")
            return
        self._run_install("weights", f"下载 {entry['name']}", entry=entry)

    def _free_gb(self, path: Path) -> Optional[float]:
        try:
            import shutil
            p = path
            while not p.exists() and p.parent != p:
                p = p.parent
            return shutil.disk_usage(p).free / (1024 ** 3)
        except Exception:
            return None

    def _on_fix_all(self):
        if self._busy:
            return
        wr = self._weights_report or {}
        miss = wr.get("missing_required") or []
        deps: List[str] = []
        rt = self._runtime_report or {}
        # 字段名是 ok / id / required（见 core.runtime_check.run_all），
        # 不是 status / key —— 写错的话依赖项永远进不了"一键修复"。
        for it in (rt.get("items") or []):
            if it.get("ok"):
                continue
            kind = (it.get("fix_kind") or "").strip()
            if kind and kind != "none":
                deps.append(it.get("id") or "")
        if not miss and not deps:
            DialogHelper.show_info(self, "不用处理", "必需依赖与权重都已就绪。")
            return
        lines = []
        if deps:
            lines.append("依赖：" + "、".join(d or "?" for d in deps))
        if miss:
            names = []
            for eid in miss:
                e = next((x for x in tw.MANIFEST if x["id"] == eid), None)
                if e:
                    names.append(f"{e['name']}（{e['bytes'] / 1024 ** 3:.1f} GB）")
            lines.append("权重：" + "、".join(names))
        if not DialogHelper.show_confirmation(
                self, "一键补齐",
                "将依次处理：\n\n" + "\n".join(lines) +
                "\n\n整个过程可能要几十分钟，期间可以继续用别的页面。",
                yes_text="开始", destructive=False):
            return
        self._fix_queue: List[tuple] = [(k, None) for k in deps] + [("weights", e) for e in miss]
        self._fix_total = len(self._fix_queue)
        self._fix_done = 0
        self._run_next_fix()

    def _run_next_fix(self):
        if not getattr(self, "_fix_queue", None):
            self._append_log("一键补齐结束")
            self.refresh()
            return
        kind, entry_id = self._fix_queue.pop(0)
        if kind == "weights":
            entry = next((e for e in tw.MANIFEST if e["id"] == entry_id), None)
            self._run_install("weights", f"下载 {entry['name'] if entry else entry_id}",
                              entry=entry, chained=True)
        else:
            self._run_install(kind, f"处理 {kind}", chained=True)

    def _run_install(self, kind: str, label: str, *, entry: Optional[dict] = None,
                     chained: bool = False):
        root = self._pkg_root()
        if kind in ("weights", "engine") and not root:
            # 引擎可以自己找地方装：落到启动器包的 companion/tela 下
            root = self._default_pkg_root()
        self._set_busy(True)
        self._progress.setVisible(True)
        self._progress.setValue(0)
        self._status.setVisible(True)
        self._status.setText(f"{label}…")
        self._append_log(f"开始：{label}")

        sig = _Signals(self)
        sig.progress.connect(self._on_progress)
        sig.status.connect(self._on_status)
        sig.log.connect(self._append_log)
        sig.done.connect(lambda res, k=kind, c=chained: self._on_install_done(res, k, c))

        task = _InstallTask(kind, sig, pkg_root=root, entry=entry)
        self._tasks.append((task, sig))
        QtCore.QThreadPool.globalInstance().start(task)

    def _default_pkg_root(self) -> Path:
        """引擎还没装时该落到哪。

        优先用 `services.tela.root` 配过的绝对路径（用户可能指定了别处），
        否则退回包根下的 tela-work —— 与 TELA_SPEC.root 保持一致，这样装完
        entry_markers 立刻命中，不用用户再手动改路径。
        """
        try:
            from core.companion import registry
            from core.companion.spec import BUILTIN_SERVICES
            spec = BUILTIN_SERVICES["tela"]
            root = registry.resolve_root_raw(self.app, spec)
            if root:
                return Path(root)
        except Exception:
            pass
        try:
            from core.companion import registry
            pkg = registry.resolve_pkg_root(getattr(self.app, "config", None))
            if pkg:
                return Path(pkg) / "tela-work"
        except Exception:
            pass
        return Path(os.getcwd()) / "tela-work"

    def _on_progress(self, got: int, total: int, text: str):
        if total > 0:
            self._progress.setRange(0, 1000)
            self._progress.setValue(int(min(999, got * 1000 / total)))
        self._progress.setFormat(f"{text}  (%p%)")

    def _on_status(self, text: str):
        self._status.setText(text)
        self._append_log(text)

    def _on_install_done(self, res: dict, kind: str, chained: bool):
        self._set_busy(False)
        ok = bool(res.get("ok"))
        msg = res.get("message") or ("完成" if ok else "失败")
        self._append_log(("✔ " if ok else "✘ ") + msg)
        if ok and kind == "engine":
            self._append_log("引擎装好了，建议重新检测一次。")
        if chained:
            self._fix_done = getattr(self, "_fix_done", 0) + 1
            QtCore.QTimer.singleShot(100, self._run_next_fix)
            return
        if ok:
            self.refresh()
        else:
            DialogHelper.show_warning(self, "操作失败", msg)

    # ---------------- 主题 ----------------

    def update_theme(self, theme_styles=None):
        super().update_theme(theme_styles)
        try:
            if self._runtime_report:
                self._fill_deps(self._runtime_report)
            if self._weights_report:
                self._fill_weights(self._weights_report)
        except Exception:
            pass
