"""
关于启动器页面
"""

from PyQt5 import QtWidgets, QtCore, QtGui
from .base_page import BasePage
from ui_qt.widgets import LinkButton
from ui_qt.theme_styles import ThemeStyles


# 二次开发版仓库地址（唯一事实源：公告栏、关于页、README 都引用这里）
LAUNCHER_REPO_URL = "https://github.com/Jessicaisleep/ComfyUI-Tela-Launcher"
UPSTREAM_REPO_URL = "https://github.com/MieMieeeee/ComfyUI-Mie-Package-Launcher"


class AboutLauncherPage(BasePage):
    """关于启动器页面"""

    def __init__(self, app, theme_manager, parent=None):
        super().__init__(theme_manager, parent)
        _styles = theme_manager.styles if theme_manager else None
        self._px = _styles._px if _styles else (lambda b: b)
        self._pt = _styles._pt if _styles else (lambda b: b)
        self.app = app
        self._checking_update = False
        self._setup_ui()

    def _setup_ui(self):
        """设置 UI"""
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(25, 25, 25, 25)
        layout.setSpacing(15)

        # 外部容器
        outer = QtWidgets.QHBoxLayout()
        outer.addStretch(1)

        container = QtWidgets.QFrame()
        container.setObjectName("ContentWrapper")
        container.setStyleSheet("background: transparent; border: none;")
        container.setMaximumWidth(self._px(800))

        # 内容区域
        inner_layout = QtWidgets.QVBoxLayout(container)
        inner_layout.setContentsMargins(20, 10, 20, 10)
        inner_layout.setSpacing(10)

        # 英雄卡片
        hero_card = self._create_hero_card()
        inner_layout.addWidget(hero_card)
        inner_layout.addSpacing(10)

        # 资源卡片（同关于我页面样式）

        # 启动器相关链接
        launcher_links = [
            {
                "icon": "commit",
                "text": "本项目仓库 GitHub（二次开发版）",
                "url": LAUNCHER_REPO_URL,
                "tooltip": "本启动器的代码与发行包，需要更新就来这里"
            },
            {
                "icon": "commit",
                "text": "上游原版仓库（原作者）",
                "url": UPSTREAM_REPO_URL,
                "tooltip": "本启动器基于该项目二次开发"
            },
            {
                "icon": "info",
                "text": "查看公告",
                "url": "internal:announcement",
                "tooltip": "查看项目公告与仓库地址",
                "internal": True
            },
        ]

        resources_card = self._create_card("相关链接", launcher_links)
        inner_layout.addWidget(resources_card)
        inner_layout.addSpacing(15)

        # 更新检查卡片
        update_card = self._create_update_card()
        inner_layout.addWidget(update_card)

        inner_layout.addStretch(1)

        outer.addWidget(container)
        outer.addStretch(1)

        layout.addLayout(outer)

    def _create_hero_card(self):
        """创建英雄卡片"""
        from ui_qt.widgets.cards import HeroCard
        from ui import assets_helper as ASSETS

        card = HeroCard("ComfyUI 启动器", self.theme_manager.styles, title_font_size=26)

        layout = card.layout()
        layout.setContentsMargins(0, 24, 0, 16)
        # 增大 spacing: 兔子和描述之间留足明确间距. 原来靠 minimumHeight 勉强塞下,
        # offscreen 算出 gap 仅 3px, 实际 Windows + DPI 缩放下字体/图标度量略大,
        # 3px 余量会变负 -> 兔子和描述重叠. 这里直接拉大 spacing 留足余量.
        layout.setSpacing(20)
        layout.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignHCenter)
        # minimumHeight 留足余量 (标题 + 兔子 180 + 描述 + 间距), 不靠刚好塞下.
        card.setMinimumHeight(self._px(420))

        # Logo (Rabbit Image)
        logo_label = QtWidgets.QLabel()
        logo_label.setAlignment(QtCore.Qt.AlignCenter)
        logo_label.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
        logo_label.setStyleSheet("background: transparent;")

        # 尝试加载 Logo 图片
        rabbit_path = ASSETS.resolve_asset('rabbit.png')
        if rabbit_path and rabbit_path.exists():
            pix = QtGui.QPixmap(str(rabbit_path))
            if not pix.isNull():
                scaled = pix.scaled(self._px(180), self._px(180), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
                logo_label.setPixmap(scaled)
                logo_label.setFixedSize(scaled.size())
            else:
                logo_label.setText("ComfyUI")
                logo_label.setStyleSheet(f"font: bold {self._pt(30)}pt 'Microsoft YaHei UI'; color: {self.theme_manager.colors.get('text')}; background: transparent;")
        else:
            logo_label.setStyleSheet(f"""
                QLabel {{
                    font: bold {self._pt(30)}pt "Microsoft YaHei UI";
                    color: {self.theme_manager.colors.get('text')};
                    background: transparent;
                }}
            """)

        layout.addWidget(logo_label, 0, QtCore.Qt.AlignHCenter)

        # 描述文本和版本信息

        muted_color = self.theme_manager.colors.get('label_muted')

        desc = QtWidgets.QLabel(
            "<div style='text-align: center;'>"
            f"<p style='font-size: {self._pt(10)}pt; color: {muted_color}; line-height: 160%;'>"
            "专为 ComfyUI 设计的轻巧、友好的桌面管理工具。<br>"
            "让环境配置、版本管理与日常使用变得简单而优雅。"
            "</p>"
            f"<p style='font-size: {self._pt(9)}pt; color: {muted_color}; line-height: 160%;'>"
            "本版本为二次开发分支，新增 tela 视频引擎集成、运行环境体检与权重管理。<br>"
            "作者与仓库地址见「关于 → 作者」与公告栏。"
            "</p>"
            "</div>"
        )
        desc.setStyleSheet("background: transparent;")
        desc.setWordWrap(True)
        desc.setAlignment(QtCore.Qt.AlignCenter)
        try:
            desc.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        except Exception:
            pass

        content = QtWidgets.QWidget()
        content.setStyleSheet("background: transparent;")
        content_layout = QtWidgets.QVBoxLayout(content)
        content_layout.setAlignment(QtCore.Qt.AlignCenter)
        # 对称小 margins, 不再收窄描述行宽 (原 40/30 非对称把文字挤在窄区).
        content_layout.setContentsMargins(10, 0, 10, 0)
        content_layout.setSpacing(10)
        content_layout.addWidget(desc)

        layout.addWidget(content)

        return card

    def _create_card(self, title: str, links: list):
        """创建链接卡片（同关于我页面样式）"""
        from ui_qt.widgets.cards import InfoCard
        card = InfoCard(title=title, theme_styles=self.theme_manager.styles)
        for item in links:
            # 创建链接按钮
            btn = LinkButton(text=item["text"], theme_styles=self.theme_manager.styles, icon_name=item["icon"])
            btn.setToolTip(item.get("tooltip", item["text"]))
            if item.get("internal", False):
                btn.clicked.connect(lambda _, u=item["url"]: self._handle_link_click(u))
            else:
                btn.clicked.connect(lambda _, u=item["url"]: self._handle_link_click(u))
            try:
                if card.layout():
                    card.layout().addWidget(btn)
            except Exception:
                pass
        return card

    def _create_update_card(self):
        """创建「版本与获取更新」卡片。

        本启动器是二次开发版，**不做自更新**：原版的自更新会从原作者仓库拉
        最新发行包，直接覆盖掉这里对 tela 引擎适配的改动。所以这一块只显示
        当前版本 + 指路到我们自己的仓库，让用户自己去拉。
        """
        from ui_qt.widgets.cards import InfoCard

        card = InfoCard(title="版本与更新", theme_styles=self.theme_manager.styles)

        content = QtWidgets.QWidget()
        content.setStyleSheet("background: transparent;")
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(10)

        # 版本信息（点击复制）
        version_str = self._get_version_display()
        version_label = QtWidgets.QPushButton(f"当前版本: {version_str}")
        version_label.setObjectName("launcherVersionCopy")
        version_label.setFlat(True)
        version_label.setCursor(QtCore.Qt.PointingHandCursor)
        version_label.setToolTip("点击复制版本和构建时间")
        version_label.setAccessibleName("复制启动器版本和构建时间")
        version_label.setStyleSheet(f"""
            QPushButton {{
                color: {self.theme_manager.colors.get('text', '#E5E7EB')};
                font: {self._pt(10)}pt "Microsoft YaHei UI";
                background: transparent;
                text-align: left;
            }}
            QPushButton:hover, QPushButton:focus {{ text-decoration: underline; }}
        """)

        def copy_version():
            QtWidgets.QApplication.clipboard().setText(version_str)
            QtWidgets.QToolTip.showText(
                version_label.mapToGlobal(version_label.rect().bottomLeft()), "已复制", version_label)

        version_label.clicked.connect(copy_version)
        layout.addWidget(version_label)

        # 更新说明
        note = QtWidgets.QLabel(
            "本启动器为二次开发版，已移除自动更新功能。"
            "原版自动更新会从原作者仓库下载并覆盖安装，导致 tela 引擎适配丢失。\n"
            "需要新版本请前往本项目的 GitHub 仓库自行下载发行包。"
        )
        note.setWordWrap(True)
        note.setStyleSheet(
            f"color: {self.theme_manager.colors.get('label_muted', '#9CA3AF')};"
            f" font: {self._pt(9)}pt \"Microsoft YaHei UI\"; background: transparent;")
        layout.addWidget(note)

        # 指路按钮
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        self.btn_check_update = QtWidgets.QPushButton("前往仓库下载")
        self.btn_check_update.setCursor(QtCore.Qt.PointingHandCursor)
        btn_bg = self.theme_manager.colors.get('btn_primary_bg', '#6366F1')
        btn_hover = self.theme_manager.colors.get('btn_primary_hover', '#818CF8')
        self.btn_check_update.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_bg};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font: bold {self._pt(10)}pt "Microsoft YaHei UI";
            }}
            QPushButton:hover {{ background-color: {btn_hover}; }}
        """)
        self.btn_check_update.clicked.connect(
            lambda: self._handle_link_click(LAUNCHER_REPO_URL))
        row.addWidget(self.btn_check_update)
        row.addStretch()
        layout.addLayout(row)

        try:
            if card.layout():
                card.layout().addWidget(content)
        except Exception:
            pass

        return card

    def _get_version_only(self) -> str:
        """只获取版本号：代码常量 + build_parameters.json 的 built_at 拼展示。"""
        try:
            from core.version import LAUNCHER_VERSION
            from core.build_meta import (
                actual_build_time, format_version_display,
            )
            return format_version_display(LAUNCHER_VERSION, actual_build_time())
        except Exception:
            return "Dev Build"

    def _get_version_display(self) -> str:
        return self._get_version_only()

    def check_on_startup(self):
        """二次开发版不做启动检查更新（自更新会覆盖 tela 适配）。保留空实现，
        以免 qt_app 里的启动定时器调用时报 AttributeError。"""
        return

    def _handle_link_click(self, url: str):
        """处理链接点击"""

        if url == "internal:announcement":
            # 显示公告
            try:
                if hasattr(self.app, 'services') and hasattr(self.app.services, 'announcement'):
                    self.app.services.announcement.show_cached_popup()
                else:
                    from ui_qt.widgets.dialog_helper import DialogHelper
                    DialogHelper.show_info(self.window(), "公告", "公告服务不可用")
            except Exception:
                pass
        else:
            # 打开外部链接
            try:
                from PyQt5.QtGui import QDesktopServices
                from PyQt5.QtCore import QUrl
                QDesktopServices.openUrl(QUrl(url))
            except Exception:
                pass

    def _get_build_badge_str(self):
        """获取构建版本字符串"""
        try:
            from pathlib import Path
            import json, sys
            p_base = Path(getattr(self, "base_root", Path.cwd()))
            candidates = []
            try:
                candidates.append(Path(getattr(sys, "_MEIPASS", "")) / "build_parameters.json")
            except Exception:
                pass
            try:
                candidates.append(Path(sys.executable).resolve().parent / "build_parameters.json")
            except Exception:
                pass
            try:
                candidates.append(p_base / "build_parameters.json")
                candidates.append(p_base / "launcher" / "build_parameters.json")
                candidates.append(Path(__file__).resolve().parents[1] / "build_parameters.json")
            except Exception:
                pass
            target = None
            for p in candidates:
                try:
                    if p and p.exists():
                        target = p
                        break
                except Exception:
                    pass
            if target and target.exists():
                with open(target, "r", encoding="utf-8") as f:
                    params = json.load(f) or {}
                ver = str(params.get("version") or "").strip()
                suf = str(params.get("suffix") or "").strip()
                if ver and suf:
                    return f"{ver} {suf}"
                if ver:
                    return f"{ver}"
                if suf:
                    return suf
        except Exception:
            pass
        return "Dev Build"

    def update_theme(self, theme_styles: ThemeStyles):
        """更新主题样式"""
        super().update_theme(theme_styles)
        # 更新英雄卡片和CTA单元卡片样式
        try:
            # 遍历顶层布局内的所有控件，更新卡片样式
            layout = self.layout()
            if layout:
                def _update_widget_styles(item):
                    w = item.widget()
                    if w and hasattr(w, "update_theme"):
                        try:
                            w.update_theme(self.theme_manager.styles)
                        except Exception:
                            pass
                    child_layout = item.layout()
                    if child_layout:
                        for i in range(child_layout.count()):
                            _update_widget_styles(child_layout.itemAt(i))
                for i in range(layout.count()):
                    _update_widget_styles(layout.itemAt(i))
        except Exception:
            pass
