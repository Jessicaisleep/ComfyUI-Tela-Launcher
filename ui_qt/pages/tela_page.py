"""tela 视频引擎页 (启停 / 端口 / 启动参数 / 日志).

参数按「谁来改」分成两层, 这一页只管第一层:

  启动时写死的  → 本页「启动参数」区 (43 项)
                  引擎在 h3_open() 时一次性读取, 进不了 /v1 请求体, 改一个就得重启.
                  典型: --quant / --vram-budget / --checkpoint / --vae / --lora 折叠.
  每次能调的    → ComfyUI 节点的输入框 (tela-zh 那套节点)
                  随请求发, 想试不同采样/尺寸/参考图不用重启引擎.
                  典型: 提示词 / 尺寸 / 采样器 / 步数 / 参考图 / spark 开关.

所以本页**不去重复节点那套参数 UI** —— 两边都做一份的话, 同一个值有两个真相,
用户在哪边改的都说不清. 边界依据是 tela 源码里的一个事实: serve 把引擎选项分成
policy.global_options (启动生效) 与 job_opts (每次覆盖), 见
native/apps/tela/render_spec.cpp build_effective_options() —— job_opts 追加在
global_options 之后, 所以节点的值确实能盖掉启动默认值.

参数清单不是手写猜的, 全部来自源码:
  serve  —— native/apps/tela/serve/http.cpp  parse_serve_args()
  engine —— native/src/engine/options.cpp:258 option_defs()
  h3     —— native/src/models/h3/options.cpp:421 option_defs()
见 core/companion/tela_runtime.py::launch_options().

为什么参数不写进请求体: serve 的 HttpPolicy::deny 列表里的 flag 只从进程启动
时的 argv 读, /v1 请求带上去会被忽略 —— 这也是「改参数要重启」的根因.
"""

from __future__ import annotations

import os
import sys

from PyQt5 import QtCore, QtGui, QtWidgets

from pathlib import Path

from .companion_service_page import CompanionServicePage
from ui_qt.widgets.dialog_helper import DialogHelper
from ui_qt.widgets.custom import NoWheelComboBox
from ui_qt.log_viewer import LogTailer, read_tail_lines, VirtualTerminal, strip_ansi

# 状态常量: 与 h3_page / openjutsu_page 同构, 各页自带一份 (页面间不互相 import,
# 避免 qt_app 的导入顺序把某页的数据类提前求值).
STATE_NOT_INSTALLED = "not_installed"
STATE_NO_DEPS = "no_deps"
STATE_READY = "ready"
STATE_RUNNING = "running"
STATE_STARTING = "starting"
STATE_STOPPING = "stopping"
STATE_CHECKING = "checking"
STATE_UPDATING = "updating"
STATE_REMOVING = "removing"

_BUSY_STATES = frozenset({
    STATE_CHECKING, STATE_STARTING, STATE_STOPPING,
    STATE_UPDATING, STATE_REMOVING,
})

_RECENT_HISTORY_LINES = 500
_BATCH_INTERVAL_MS = 50


class _LineEmitter(QtCore.QObject):
    line_received = QtCore.pyqtSignal(str)


class TelaPage(CompanionServicePage):
    """tela 视频引擎: 启停 / 端口 / 启动参数 / 日志."""

    SERVICE_ID = "tela"

    def __init__(self, app, theme_manager, parent=None):
        super().__init__(theme_manager, parent)
        self.app = app
        # DPI 缩放助手：与 env_check_page 同一惯例（theme_styles 提供 _px/_pt）
        _s = theme_manager.styles if theme_manager else None
        self._px = _s._px if _s else (lambda b: b)
        self._pt = _s._pt if _s else (lambda b: b)
        self._state: str = STATE_NOT_INSTALLED
        self._state_check_timer = None
        self._deps_cache_key = None
        self._deps_cache_result = None
        self._tailer = None
        self._emitter = None
        self._batch_buffer = []
        self._batch_timer = None
        self._log_path = None
        self._history_loaded = False
        self._vt = VirtualTerminal()
        self._has_active_line = False
        # 参数表单: key -> 控件 / key -> {"kind","label","options"...}
        self._param_widgets = {}
        self._param_meta = {}
        self._param_dirty = False
        self._setup_ui()
        self._refresh_state()
        self._start_log_tail()
        self.update_theme()
        self._start_status_polling()

    # ---------------- manager / registry ----------------

    def _mgr(self):
        from core.companion.manager import CompanionServiceManager
        return CompanionServiceManager(self.app, self.SERVICE_ID)

    def _spec(self):
        from core.companion.spec import BUILTIN_SERVICES
        return BUILTIN_SERVICES[self.SERVICE_ID]

    def _availability(self) -> dict:
        from core.companion import registry
        return registry.availability(self.app, self._spec())

    def _is_busy(self) -> bool:
        return self._state in _BUSY_STATES

    # ---------------- 配置读写 (services.tela) ----------------

    def _svc_options(self) -> dict:
        cfg = getattr(self.app, "config", None)
        if isinstance(cfg, dict):
            svcs = cfg.get("services")
            if isinstance(svcs, dict):
                o = svcs.get(self.SERVICE_ID)
                if isinstance(o, dict):
                    return o
        return {}

    def _save_svc_option(self, key, value) -> None:
        try:
            cfg = getattr(self.app, "config", None)
            if not isinstance(cfg, dict):
                return
            svcs = cfg.setdefault("services", {})
            opts = svcs.setdefault(self.SERVICE_ID, {})
            opts[key] = value
            svc = getattr(self.app, "services", None)
            cfg_mgr = getattr(svc, "config", None) if svc else None
            if cfg_mgr is not None:
                saved = cfg_mgr.save(cfg)
                if saved is not None:
                    self.app.config = saved
        except Exception as e:
            try:
                self.app.logger.warning("保存 services.%s.%s 失败: %s",
                                        self.SERVICE_ID, key, e)
            except Exception:
                pass

    # ---------------- UI ----------------

    def _setup_ui(self):
        self._setup_service_ui("tela 视频引擎", self._svc_options, self._save_svc_option)
        self._btn_update.setToolTip("tela 是单文件二进制，用「更新」重新下载对应版本的发行包。")
        self._btn_remove.setToolTip("停止 tela 后可移除，安装目录会完整保留到备份位置。")
        # 版本卡里补两行: 包根 / 模型根 (排错时最先要看的两个路径)
        self._root_item = self._add_version_item("安装目录", "folder", 1, 0, detail=True)
        self._models_item = self._add_version_item("模型目录", "archive", 2, 0, detail=True)
        self._add_version_note(
            "启动参数在下面的「启动参数」区修改；引擎级参数只在启动时读取，改完需要重启服务。", 3)
        self._setup_param_panel()
        self._setup_node_guide()
        self._setup_weights_panel()

    # ---------------- ComfyUI 节点指引（任务 5）----------------

    def _setup_node_guide(self):
        """写清楚「进 ComfyUI 该用哪个节点」——这是 launcher 侧唯一的入口说明。

        节点清单不是猜的，来自已装节点包 `custom_nodes/tela-zh/tela_zh_nodes.py`
        的 NODE_CLASS_MAPPINGS / NODE_DISPLAY_NAME_MAPPINGS。用户刚装完 tela 时
        最容易卡住的地方就是「引擎跑起来了，然后呢」——所以这一块直接给
        节点显示名 + 端口对应关系 + 出片链路。
        """
        page = self.layout()
        holder = QtWidgets.QGroupBox("怎么在 ComfyUI 里用")
        outer = QtWidgets.QVBoxLayout(holder)
        outer.setContentsMargins(8, 12, 8, 12)
        outer.setSpacing(8)
        self._sections.append(holder)

        port_edit = getattr(self, "_port_edit", None)
        port_hint = "8765"
        try:
            if port_edit is not None:
                port_hint = str(port_edit.text() or "8765").strip() or "8765"
        except Exception:
            pass

        intro = QtWidgets.QLabel(
            "tela 在 ComfyUI 里是一套以 “tela” 开头的节点（节点包 "
            "custom_nodes/tela-zh，侧边栏分类「tela/中文面板」）。"
            "引擎先在本页启动，下面这些节点通过本页的端口连它。")
        intro.setWordWrap(True)
        intro.setProperty("paramHint", True)
        outer.addWidget(intro)

        table = QtWidgets.QTableWidget(0, 2)
        table.setHorizontalHeaderLabels(["节点（在 ComfyUI 里显示为）", "用途"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        table.setFocusPolicy(QtCore.Qt.NoFocus)
        table.horizontalHeader().setStretchLastSection(True)
        try:
            table.horizontalHeader().setSectionResizeMode(
                0, QtWidgets.QHeaderView.ResizeToContents)
        except Exception:
            pass
        table.setMinimumHeight(150)

        rows = [
            ("🚀 tela 启动命令", "打印/生成 tela serve 的启动命令，用来核对本页参数"),
            ("🔌 tela 连接检查", f"探活，确认节点能连上 tela serve（端口 {port_hint}）"),
            ("⚡ tela 快速出片", "9 个核心参数 + 可选参考图，日常出片先用这个"),
            ("🎬 tela 专业视频", "稀疏注意力、滑窗长视频、步缓存、参考缓存"),
            ("🖼 tela 出图", "单帧生成，直接返回 IMAGE 张量，可接后续节点"),
        ]
        for name, desc in rows:
            r = table.rowCount()
            table.insertRow(r)
            it0 = QtWidgets.QTableWidgetItem(name)
            it0.setToolTip(name)
            it1 = QtWidgets.QTableWidgetItem(desc)
            it1.setToolTip(desc)
            table.setItem(r, 0, it0)
            table.setItem(r, 1, it1)
            table.setRowHeight(r, self._px(30))
        outer.addWidget(table)

        flow = QtWidgets.QLabel(
            "典型链路：🔌 连接检查 → ⚡ 快速出片 / 🎬 专业视频 → VAEDecode / CreateVideo → SaveVideo。"
            "提示词、尺寸、采样器、步数、参考图都在节点输入框里改，改一次发一次请求，不用重启引擎。")
        flow.setWordWrap(True)
        flow.setProperty("paramHint", True)
        outer.addWidget(flow)

        # 插到「启动参数」之后、实时日志之前（日志恒为最后一节）
        page.insertWidget(max(0, page.count() - 1), holder, 0)

    # ---------------- 权重检查入口（任务 5）----------------

    def _setup_weights_panel(self):
        """tela 引擎页的权重体检入口：一句话状态 + 跳到「环境体检」页。

        不与 env_check_page 重复建表 —— 权重清单的唯一真相在那边，
        这里只给摘要和一个跳转按钮，避免两处各存一份。
        """
        page = self.layout()
        holder = QtWidgets.QGroupBox("引擎权重")
        outer = QtWidgets.QVBoxLayout(holder)
        outer.setContentsMargins(8, 12, 8, 12)
        outer.setSpacing(8)
        self._sections.append(holder)

        self._weights_summary = QtWidgets.QLabel("正在读取权重状态…")
        self._weights_summary.setWordWrap(True)
        self._weights_summary.setProperty("paramHint", True)
        outer.addWidget(self._weights_summary)

        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        self._btn_check_weights = self._button("重新检查权重", self._on_check_weights)
        self._btn_open_envcheck = self._button("打开环境体检", self._on_open_envcheck)
        bar.addWidget(self._btn_check_weights)
        bar.addWidget(self._btn_open_envcheck)
        bar.addStretch()
        outer.addLayout(bar)

        page.insertWidget(max(0, page.count() - 1), holder, 0)
        QtCore.QTimer.singleShot(0, self._refresh_weights_summary)

    def _on_check_weights(self):
        self._refresh_weights_summary(force=True)

    def _on_open_envcheck(self):
        """跳到「环境体检」页（侧边栏 envcheck）。找不到就提示，不静默失败。"""
        win = self.window()
        nav = getattr(win, "_nav_buttons", None) or getattr(win, "nav_buttons", None)
        for key in ("envcheck",):
            try:
                if isinstance(nav, dict) and key in nav:
                    nav[key].click()
                    return
            except Exception:
                pass
        try:
            pages = getattr(win, "_new_pages", None)
            if isinstance(pages, dict) and pages.get("envcheck") is not None:
                # 兼容有 switch_page / _switch_page 的实现
                for meth in ("switch_page", "_switch_page", "set_current_page"):
                    fn = getattr(win, meth, None)
                    if callable(fn):
                        fn("envcheck")
                        return
        except Exception:
            pass
        DialogHelper.show_info(
            self, "在左侧打开",
            "请点左侧边栏的「环境体检」，那里有完整的依赖与权重清单，可逐项下载。")

    def _refresh_weights_summary(self, force=False):
        """异步跑 tela_weights.check，别卡 UI。没有引擎包时安静跳过。"""
        try:
            from core import tela_weights as tw
            from core.companion import registry
        except Exception as e:
            self._weights_summary.setText(f"权重检查不可用：{e}")
            return

        pkg_root = None
        try:
            root = registry.resolve_root_raw(self.app, self._spec())
            if root:
                pkg_root = Path(root)
        except Exception:
            pkg_root = None
        if not pkg_root or not pkg_root.is_dir():
            self._weights_summary.setText(
                "还没检测到 tela 引擎安装目录。先在「启动控制」里安装引擎，再回来检查权重。")
            self._btn_check_weights.setEnabled(False)
            return
        self._btn_check_weights.setEnabled(True)

        comfy_models = None
        try:
            cm = (self._svc_options() or {}).get("comfyui_models")
            if cm:
                comfy_models = Path(cm)
        except Exception:
            comfy_models = None

        from PyQt5 import QtCore as _QC

        class _Sig(_QC.QObject):
            done = _QC.pyqtSignal(object)

        sig = _Sig(self)
        app_ref = self

        def _run():
            try:
                rep = tw.check(pkg_root, comfy_models)
            except Exception as e:  # noqa: BLE001
                rep = {"error": str(e)}
            try:
                sig.done.emit(rep)
            except RuntimeError:
                pass

        def _apply(rep):
            try:
                if rep.get("error"):
                    self._weights_summary.setText(f"权重检查失败：{rep['error']}")
                    return
                items = rep.get("items") or []
                ready = sum(1 for i in items if i.get("downloaded"))
                miss = rep.get("missing_required") or []
                gb = (rep.get("total_missing_bytes") or 0) / (1024 ** 3)
                if not miss:
                    self._weights_summary.setText(
                        f"权重齐全（{ready}/{len(items)} 项已就绪），可以直接启动引擎。")
                else:
                    self._weights_summary.setText(
                        f"已就绪 {ready}/{len(items)} 项；必需权重还缺 {len(miss)} 项，"
                        f"约 {gb:.1f} GB。点「打开环境体检」逐项下载。")
            except RuntimeError:
                pass
            finally:
                try:
                    sig.deleteLater()
                except Exception:
                    pass

        sig.done.connect(_apply)
        _QC.QThreadPool.globalInstance().start(_WeightProbe(_run, sig))

    def _setup_port_fields(self):
        self._port_edit = self._add_port(
            "服务端口", "port", 8765, "tela serve 默认 8765；ComfyUI 节点连这个端口",
            self._svc_options, self._save_svc_option,
        )

    # ---------------- 启动参数面板 ----------------

    def _setup_param_panel(self):
        """把「启动时才能定」的参数做成可折叠分组表单 (当前 43 项, 由
        launch_options() 决定, 不要在这里写死数字).

        放独立 section 而不是挤进「启动控制」: 参数多且分组明确, 与启停按钮
        混排会让每次启动都要滚一屏. 折叠后默认只展开第一组, 兼顾可发现性.
        """
        from core.companion import tela_runtime as rt
        groups = rt.launch_options()
        saved = self._svc_options().get("launch") or {}
        if not isinstance(saved, dict):
            saved = {}

        wrap = None
        # 直接往页面主布局追加一个 section (与 _setup_service_ui 建的同级)
        page = self.layout()
        holder = QtWidgets.QGroupBox("启动参数")
        outer = QtWidgets.QVBoxLayout(holder)
        outer.setContentsMargins(8, 12, 8, 12)
        outer.setSpacing(6)
        self._sections.append(holder)

        hint = QtWidgets.QLabel(
            "这些参数在 tela 启动时一次性读取，改完要重启服务才生效。"
            "提示词、尺寸、采样器、步数、参考图这些「每次都能改」的参数不在这里，"
            "它们在 ComfyUI 的 tela 节点上直接调（改一次发一次请求，不用重启）。")
        hint.setWordWrap(True)
        hint.setProperty("paramHint", True)
        outer.addWidget(hint)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        inner = QtWidgets.QWidget()
        inner.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        inner.setStyleSheet("QWidget { background: transparent; }")
        vbox = QtWidgets.QVBoxLayout(inner)
        vbox.setContentsMargins(0, 0, 4, 0)
        vbox.setSpacing(6)

        for idx, (gkey, group) in enumerate(groups.items()):
            vbox.addWidget(self._build_group(gkey, group, saved))
        vbox.addStretch(1)
        scroll.setWidget(inner)
        scroll.setMinimumHeight(220)
        outer.addWidget(scroll, 1)

        # 底部动作条: 保存 / 还原 / 预览命令行
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        self._btn_save_params = self._button("保存参数", self._on_save_params)
        self._btn_reset_params = self._button("还原默认", self._on_reset_params)
        self._btn_preview_cmd = self._button("预览命令行", self._on_preview_cmd)
        for b in (self._btn_save_params, self._btn_reset_params, self._btn_preview_cmd):
            bar.addWidget(b)
        bar.addStretch()
        self._param_status = QtWidgets.QLabel("")
        self._param_status.setProperty("paramStatus", True)
        bar.addWidget(self._param_status)
        outer.addLayout(bar)

        # 插到「实时日志」之前: _setup_service_ui 末尾才建日志区 (stretch=1),
        # 直接 addWidget 会落到页面最底下 —— 参数区是有事要改的地方, 不该
        # 被日志挤到需要滚很远. 日志区恒是 _sections 的最后一个.
        page.insertWidget(max(0, page.count() - 1), holder, 0)

    def _build_group(self, gkey, group, saved):
        box = QtWidgets.QGroupBox(group.get("title") or gkey)
        box.setCheckable(True)
        box.setChecked(gkey == "engine")   # 默认只展开引擎组 (最常改)
        form = QtWidgets.QGridLayout(box)
        form.setContentsMargins(8, 10, 8, 8)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(6)
        form.setColumnStretch(1, 1)

        src = group.get("source") or ""
        if src:
            src_label = QtWidgets.QLabel(f"来源: {src}")
            src_label.setProperty("paramSource", True)
            src_label.setWordWrap(True)
            form.addWidget(src_label, 0, 0, 1, 2)

        row = 1
        for field in group.get("fields") or []:
            key = field.get("key")
            if not key:
                continue
            self._param_meta[key] = field
            widget = self._make_param_widget(field, saved.get(key))
            label = QtWidgets.QLabel((field.get("label") or key) + "：")
            label.setBuddy(widget)
            self._form_labels.append(label)
            desc = field.get("desc") or ""
            if desc:
                label.setToolTip(desc)
                widget.setToolTip(desc)
            form.addWidget(label, row, 0)
            form.addWidget(widget, row, 1)
            if desc:
                sub = QtWidgets.QLabel(desc)
                sub.setProperty("paramDesc", True)
                sub.setWordWrap(True)
                form.addWidget(sub, row + 1, 1)
                row += 2
            else:
                row += 1
        return box

    def _make_param_widget(self, field, value):
        """按 kind 造控件. 全部登记到 self._param_widgets, 供保存/还原使用."""
        key = field["key"]
        kind = field.get("kind") or "text"

        if kind in ("select", "model"):
            w = NoWheelComboBox()
            _PLACEHOLDER = "（默认）"
            if kind == "select":
                w.addItem(_PLACEHOLDER, "")
                for opt in field.get("options") or []:
                    w.addItem(str(opt), str(opt))
            else:
                # model: 扫模型目录给候选, 同时允许手输 (bare 文件名引擎自己会搜)
                w.setEditable(True)
                w.addItem(_PLACEHOLDER, "")
                for name in self._list_models(field.get("subdir")):
                    w.addItem(name, name)
                # 可编辑 ComboBox 的 index 0 也能被改成别的文字, 这时它就是真值.
                # 清空编辑框即视为选了占位项 —— 否则 currentText() 会返回占位文案.
                w.lineEdit().setPlaceholderText("留空 = 默认")
            cur = value if isinstance(value, str) else ""
            if cur:
                i = w.findData(cur)
                if i >= 0:
                    w.setCurrentIndex(i)
                elif w.isEditable():
                    w.setEditText(cur)
                else:
                    w.setCurrentIndex(0)
            else:
                w.setCurrentIndex(0)
                if w.isEditable():
                    w.setEditText("")
            w.currentTextChanged.connect(lambda _=None: self._mark_dirty())
            self._param_widgets[key] = (w, kind)
            return w

        if kind == "flag":
            w = QtWidgets.QCheckBox("启用")
            w.setChecked(bool(value))
            w.toggled.connect(lambda _=None: self._mark_dirty())
            self._param_widgets[key] = (w, kind)
            return w

        w = QtWidgets.QLineEdit("" if value is None else str(value))
        if kind == "password":
            w.setEchoMode(QtWidgets.QLineEdit.Password)
        if field.get("placeholder"):
            w.setPlaceholderText(str(field["placeholder"]))
        w.textChanged.connect(lambda _=None: self._mark_dirty())
        self._param_widgets[key] = (w, kind)
        return w

    def _list_models(self, subdir):
        """列出模型候选 (只读探测, 失败就当没有)."""
        if not subdir:
            return []
        try:
            from core.companion import tela_runtime as rt
            paths = rt.resolve_paths(self.app)
            base = paths.get("models")
            if not base:
                return []
            d = base / subdir
            if not d.is_dir():
                return []
            return sorted(p.name for p in d.iterdir()
                          if p.is_file() and p.suffix.lower() == ".safetensors")
        except Exception:
            return []

    def _collect_params(self) -> dict:
        """从控件读回 {key: value}, 跳空值 (跳空 = 不覆盖引擎默认)."""
        out = {}
        for key, (w, kind) in self._param_widgets.items():
            if kind == "flag":
                if w.isChecked():
                    out[key] = True
                continue
            if kind in ("select", "model"):
                if w.isEditable():
                    val = w.currentText().strip()
                    # 占位文案不是真值: 用户没改过编辑框时 currentText() 会回占位项
                    if val == "（默认）":
                        val = ""
                else:
                    val = w.currentData() or ""
                if val:
                    out[key] = val
                continue
            val = w.text().strip()
            if val:
                out[key] = val
        return out

    def _mark_dirty(self):
        self._param_dirty = True
        try:
            self._param_status.setText("有未保存的修改")
        except Exception:
            pass

    def _on_save_params(self):
        params = self._collect_params()
        self._save_svc_option("launch", params)
        self._param_dirty = False
        running = self._state == STATE_RUNNING
        self._param_status.setText(
            "已保存 · 重启服务后生效" if running else "已保存")
        if running:
            DialogHelper.show_info(
                self, "参数已保存",
                "引擎级参数只在启动时读取，当前正在运行的实例仍是旧参数。\n"
                "需要新参数生效请重启服务。")

    def _on_reset_params(self):
        if not DialogHelper.show_confirmation(
                self, "还原默认", "清空所有启动参数，恢复引擎默认值？",
                yes_text="还原", no_text="取消", destructive=True):
            return
        self._save_svc_option("launch", {})
        for key, (w, kind) in self._param_widgets.items():
            w.blockSignals(True)
            try:
                if kind == "flag":
                    w.setChecked(False)
                elif kind in ("select", "model"):
                    w.setCurrentIndex(0)
                    if w.isEditable():
                        w.setEditText("")
                else:
                    w.setText("")
            finally:
                w.blockSignals(False)
        self._param_dirty = False
        self._param_status.setText("已还原默认")

    def _on_preview_cmd(self):
        """把当前表单拼成真实命令行给用户看 (顺手验证拼装是否与引擎一致)."""
        try:
            from core.companion import tela_runtime as rt
            argv = rt.build_argv(self._collect_params())
            paths = rt.resolve_paths(self.app)
            exe = paths.get("exe")
            port = self._svc_options().get("port") or 8765
            line = " ".join([str(exe or "tela.exe"), "serve"] + argv + ["--port", str(port)])
        except Exception as exc:
            line = f"拼装失败: {exc}"
        DialogHelper.show_info(self, "启动命令行", line)

    # ---------------- 状态机 ----------------

    def _detect_state(self) -> str:
        avail = self._availability()
        if not avail["available"]:
            return STATE_NOT_INSTALLED
        try:
            if self._mgr().is_running():
                return STATE_RUNNING
        except Exception:
            pass
        deps = self._deps_cached()
        if not deps.get("ok"):
            return STATE_NO_DEPS
        return STATE_READY

    def _deps_cached(self) -> dict:
        avail = self._availability()
        root = avail.get("root")
        if not root:
            return {"ok": False, "missing": ["服务未安装"]}
        key = (root,)
        if self._deps_cache_key == key and self._deps_cache_result is not None:
            return self._deps_cache_result
        try:
            from core.companion import tela_runtime
            paths = tela_runtime.resolve_paths(self.app)
            res = tela_runtime.check_deps(paths)
        except Exception:
            res = {"ok": False, "missing": ["依赖探测失败"]}
        self._deps_cache_key = key
        self._deps_cache_result = res
        return res

    def _reset_deps_cache(self):
        self._deps_cache_key = None
        self._deps_cache_result = None

    def _read_version(self) -> str:
        try:
            from core.companion import tela_runtime
            return tela_runtime.read_version(self._availability().get("root"))
        except Exception:
            return "—"

    def _env_paths(self) -> dict:
        try:
            from core.companion import tela_runtime
            return tela_runtime.resolve_paths(self.app)
        except Exception:
            return {}

    def _refresh_state(self, force: bool = False):
        if self._is_busy() and not force:
            return
        self._set_state(self._detect_state())

    def _poll_status(self):
        if self._is_busy():
            return
        if getattr(self, "_poll_inflight", False):
            return
        self._poll_inflight = True

        def _worker():
            try:
                state = self._detect_state()
            except Exception:
                return
            finally:
                try:
                    self._poll_inflight = False
                except Exception:
                    pass
            try:
                QtCore.QMetaObject.invokeMethod(
                    self, "_apply_polled_state",
                    QtCore.Qt.QueuedConnection,
                    QtCore.Q_ARG(str, state),
                )
            except Exception:
                pass

        try:
            import threading
            threading.Thread(target=_worker, daemon=True).start()
        except Exception:
            self._poll_inflight = False

    @QtCore.pyqtSlot(str)
    def _apply_polled_state(self, state: str):
        try:
            if self._is_busy():
                return
            self._set_state(state)
        except Exception:
            pass

    def _update_ui_for_state(self):
        avail = self._availability()
        paths = self._env_paths()
        ver_txt = self._read_version() if avail["available"] else "—"
        try:
            self._version_item.setToolTip(
                f"解析 root: {avail.get('root')}\n"
                f"缺失: {', '.join(avail['missing_markers']) or '无'}")
        except Exception:
            pass

        _STATUS_TXT = {
            STATE_NOT_INSTALLED: "未安装",
            STATE_NO_DEPS: "依赖缺失",
            STATE_READY: "已安装 · 已停止",
            STATE_RUNNING: "运行中",
            STATE_CHECKING: "检测中…",
            STATE_STARTING: "启动中…",
            STATE_STOPPING: "停止中…",
            STATE_UPDATING: "更新中…",
            STATE_REMOVING: "移除中…",
        }
        self._set_version_item_value(self._config_status_item,
                                     _STATUS_TXT.get(self._state, self._state),
                                     is_error=self._state in (STATE_NOT_INSTALLED, STATE_NO_DEPS))
        self._set_version_item_value(self._version_item, ver_txt)

        root = paths.get("root")
        self._set_version_item_value(
            self._root_item, str(root) if root else "—",
            notice="" if root and root.is_dir() else "目录不存在")
        models = paths.get("models")
        n_models = 0
        if models and models.is_dir():
            try:
                n_models = sum(1 for _ in models.glob("*/*.safetensors"))
            except Exception:
                n_models = 0
        self._set_version_item_value(
            self._models_item,
            f"{models}  ({n_models} 个权重)" if models else "—",
            notice="" if n_models else "没有找到模型文件")

        _BTN_TEXT = {
            STATE_NOT_INSTALLED: "未找到安装",
            STATE_NO_DEPS: "依赖缺失",
            STATE_READY: "一键启动",
            STATE_RUNNING: "停止",
            STATE_CHECKING: "检测中…",
            STATE_STARTING: "启动中…",
            STATE_STOPPING: "停止中…",
            STATE_UPDATING: "更新中…",
            STATE_REMOVING: "移除中…",
        }
        self._set_primary_action(_BTN_TEXT.get(self._state, "…"))
        self._btn_primary.setEnabled(not self._is_busy()
                                    and self._state in (STATE_READY, STATE_RUNNING))
        self._btn_open.setEnabled(self._state == STATE_RUNNING)
        self._btn_update.setEnabled(False)     # 手工放置的包不提供自动更新
        self._btn_remove.setEnabled(self._state in (STATE_READY, STATE_NO_DEPS))
        self._port_edit.setEnabled(self._state != STATE_RUNNING)
        for w, _kind in self._param_widgets.values():
            w.setEnabled(self._state != STATE_RUNNING)

    # ---------------- 启停 ----------------

    def _on_primary_clicked(self):
        if self._is_busy():
            return
        if self._state == STATE_READY:
            self._start_service()
        elif self._state == STATE_RUNNING:
            self._stop_service()

    def _start_home_service(self, auto_open):
        self._start_service(auto_open=auto_open)

    def stop_from_home(self):
        if self._state == STATE_RUNNING:
            self._stop_service()

    def _start_service(self, *, auto_open=True):
        if self._param_dirty:
            if not DialogHelper.show_confirmation(
                    self, "启动参数未保存",
                    "启动参数有未保存的修改，要用新参数启动吗？",
                    yes_text="保存并启动", no_text="用已保存的启动"):
                self._on_save_params()
        self._set_state(STATE_STARTING)

        def _worker():
            try:
                res = self._mgr().start(timeout=180)
            except Exception as exc:
                res = {"ok": False, "error": str(exc)}
            started_ok = bool(res.get("ok"))
            err = res.get("error")
            QtCore.QMetaObject.invokeMethod(
                self, "_after_action_done",
                QtCore.Qt.QueuedConnection,
                QtCore.Q_ARG(bool, started_ok),
                QtCore.Q_ARG(str, err or ""),
            )
            if started_ok and auto_open and self._should_auto_open():
                QtCore.QMetaObject.invokeMethod(
                    self, "_open_url_after_start",
                    QtCore.Qt.QueuedConnection,
                )

        import threading
        threading.Thread(target=_worker, daemon=True).start()

    def _stop_service(self):
        manager = self._mgr()
        self._set_state(STATE_STOPPING)

        def _worker():
            res = manager.stop(timeout=15)
            err = res.get("error")
            QtCore.QMetaObject.invokeMethod(
                self, "_after_action_done",
                QtCore.Qt.QueuedConnection,
                QtCore.Q_ARG(bool, bool(res.get("ok"))),
                QtCore.Q_ARG(str, err or ""),
            )

        import threading
        threading.Thread(target=_worker, daemon=True).start()

    @QtCore.pyqtSlot(bool, str)
    def _after_action_done(self, started_ok: bool, err: str):
        home_start = self._finish_home_start(started_ok, err)
        if not home_start and not started_ok and err:
            DialogHelper.show_warning(
                self, "tela 操作失败",
                "%s\n\n详细日志: launcher/tela.log" % err,
            )
        self._reset_deps_cache()
        self._set_state(self._detect_state())

    @QtCore.pyqtSlot()
    def _open_url_after_start(self):
        self._open_url(self._browser_url())

    # ---------------- 浏览器 ----------------

    def _should_auto_open(self) -> bool:
        mode = (self._svc_options().get("browser_open_mode") or "default").strip().lower()
        return mode not in ("disable", "none")

    def _open_url(self, url: str) -> None:
        opts = self._svc_options()
        mode = opts.get("browser_open_mode") or "default"
        if mode == "disable":
            return
        if mode == "webbrowser":
            cpath = (opts.get("custom_browser_path") or "").strip()
            if cpath and os.path.exists(cpath):
                try:
                    import subprocess
                    subprocess.Popen([cpath, url])
                    return
                except Exception:
                    pass
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass

    def _browser_url(self) -> str:
        from core.companion import registry
        ports = registry.resolved_ports(self.app, self._spec())
        return "http://127.0.0.1:%s/v1/models" % ports.get("app", 8765)

    def _on_open_browser(self):
        if self._state != STATE_RUNNING:
            return
        self._open_url(self._browser_url())

    def _on_update_clicked(self):
        DialogHelper.show_info(
            self, "不支持自动更新",
            "tela 是手工放置的单文件发行包，没有 git 仓库可更新。\n"
            "升级请下载新版发行包后替换 bin/ 目录。")

    def _on_remove_clicked(self):
        self._remove_companion_service(self._mgr(), STATE_REMOVING)

    # ---------------- 日志 ----------------

    def _resolve_log_path(self):
        try:
            cwd = Path(getattr(self.app, "_cwd", ".") or ".")
        except Exception:
            cwd = Path(".")
        return cwd / "launcher" / "tela.log"

    def showEvent(self, event):
        super().showEvent(event)
        if not self._history_loaded:
            self._history_loaded = True
            try:
                self._load_recent_history()
            except Exception:
                pass

    def _load_recent_history(self):
        path = self._log_path
        if path is None:
            return
        try:
            lines = read_tail_lines(path, _RECENT_HISTORY_LINES)
        except Exception:
            return
        for line in lines:
            self._enqueue_batch(strip_ansi(line))

    def _start_log_tail(self) -> None:
        self._log_path = self._resolve_log_path()
        if self._log_path is None:
            return
        if self._tailer is not None:
            return
        self._tailer = LogTailer(self._log_path,
                                 on_line=self._on_line_from_tailer,
                                 start_from_beginning=False)
        self._emitter = _LineEmitter()
        try:
            self._emitter.line_received.connect(
                self._on_line_main,
                QtCore.Qt.QueuedConnection | QtCore.Qt.UniqueConnection)
        except TypeError:
            self._emitter.line_received.connect(self._on_line_main,
                                                QtCore.Qt.QueuedConnection)
        self._tailer.start()

    def _stop_log_tail(self) -> None:
        if self._tailer is not None:
            try:
                self._tailer.stop()
            except Exception:
                pass
            self._tailer = None
        self._emitter = None

    def _on_line_from_tailer(self, line: str) -> None:
        emitter = self._emitter
        if emitter is not None:
            emitter.line_received.emit(line)

    def _on_line_main(self, line: str) -> None:
        finalized = self._vt.feed(line)
        for fl in finalized:
            if fl:
                self._enqueue_batch(strip_ansi(fl))
        self._enqueue_batch(None)

    def _enqueue_batch(self, line) -> None:
        if line is not None:
            self._batch_buffer.append(line)
            if len(self._batch_buffer) > 5000:
                self._batch_buffer = self._batch_buffer[-3000:]
        if self._batch_timer is None:
            self._batch_timer = QtCore.QTimer(self)
            self._batch_timer.setInterval(_BATCH_INTERVAL_MS)
            self._batch_timer.timeout.connect(self._flush_batch)
        if not self._batch_timer.isActive():
            self._batch_timer.start(_BATCH_INTERVAL_MS)

    def _flush_batch(self) -> None:
        active = strip_ansi(self._vt.active_line)
        if not self._batch_buffer and not active and not self._has_active_line:
            return
        text = "\n".join(self._batch_buffer)
        self._batch_buffer.clear()
        cursor = self._log_view.textCursor()
        cursor.movePosition(QtGui.QTextCursor.End)
        if self._has_active_line:
            cursor.movePosition(QtGui.QTextCursor.StartOfBlock)
            cursor.movePosition(QtGui.QTextCursor.EndOfBlock, QtGui.QTextCursor.KeepAnchor)
            cursor.removeSelectedText()
            self._has_active_line = False
        if text:
            cursor.insertText(text + "\n")
        if active:
            cursor.insertText(active)
            self._has_active_line = True
        bar = self._log_view.verticalScrollBar()
        if bar is not None:
            bar.setValue(bar.maximum())

    def _on_clear_log(self):
        self._log_view.clear()
        self._vt.reset()
        self._has_active_line = False
        self._batch_buffer.clear()

    def _open_log_file(self):
        log_path = self._resolve_log_path()
        try:
            if sys.platform == "win32":
                os.startfile(str(log_path.parent))
            else:
                import webbrowser
                webbrowser.open("file://" + str(log_path))
        except Exception:
            pass

    # ---------------- 主题 / 外部 hook ----------------

    def update_theme(self, theme_styles=None):
        super().update_theme(theme_styles)
        styles = theme_styles or (self.theme_manager.styles if self.theme_manager else None)
        if styles is None:
            return
        muted = styles.c.get("label_muted", "#9CA3AF")
        for widget in (getattr(self, "_btn_save_params", None),
                       getattr(self, "_btn_reset_params", None),
                       getattr(self, "_btn_preview_cmd", None)):
            if widget is not None:
                widget.setStyleSheet(styles.secondary_button_style())
        for lbl in self.findChildren(QtWidgets.QLabel):
            prop = lbl.property("paramDesc") or lbl.property("paramSource")
            if lbl.property("paramHint"):
                lbl.setStyleSheet(f"color: {muted}; font-size: {styles._pt(9)}pt;")
            elif prop:
                lbl.setStyleSheet(f"color: {muted}; font-size: {styles._pt(8)}pt;")
        st = getattr(self, "_param_status", None)
        if st is not None:
            st.setStyleSheet(f"color: {muted};")

    def refresh_after_env_switch(self):
        self._reset_deps_cache()
        try:
            self._port_edit.setText(str(self._svc_options().get("port") or 8765))
        except Exception:
            pass
        self._refresh_state(force=True)


class _WeightProbe(QtCore.QRunnable):
    """在 QThreadPool 上跑权重检查，避免阻塞 UI。

    结果通过 sig.done 回传；页面先销毁时 emit 会抛 RuntimeError，
    由调用方的 try/except 吞掉（与 env_check_page 的 _emit_safe 同思路）。
    """

    def __init__(self, fn, sig):
        super().__init__()
        self._fn = fn
        self._sig = sig

    def run(self):
        try:
            self._fn()
        finally:
            try:
                self._sig.deleteLater()
            except Exception:
                pass
