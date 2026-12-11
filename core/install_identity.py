"""安装目录身份 —— 单实例锁命名用。

本模块从已移除的自更新器（`core/launcher_upgrade.py`）里摘出来的唯一仍然
需要的部分：按「安装目录」派生一个稳定的身份串，让隔离 CWD 的测试实例
（`COMFYUI_LAUNCHER_KEEP_CWD=1`）拿到与正式实例不同的互斥锁名，从而不抢
用户正在用的那把锁。

自更新在二次开发版里已被整体移除（自更新会拉上游发行包、覆盖掉 tela 适配），
所以这里只保留纯计算，不含任何网络 / 签名 / 子进程逻辑。
"""

import hashlib
import os


def install_identity(directory):
    """把目录路径归一化后取 sha256，作为该安装位置的稳定身份。"""
    return hashlib.sha256(os.path.normcase(str(directory)).encode("utf-8")).hexdigest()


def isolated_gui_lock_name(directory):
    """隔离模式用的 GUI 单实例锁名（按安装目录区分，不与其他副本互斥）。"""
    return f"comfyui-launcher-isolated-{install_identity(directory)}.lock"
