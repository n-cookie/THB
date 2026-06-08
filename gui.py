"""屏幕图像识别点击 — GUI (基于 pywebview)。

可视化编辑流程配置, 启动/停止流程, 查看实时日志。
配置持久化到 config.json, main.py 也读同一文件。

启动: uv run python gui.py
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import queue
import sys
import threading
import time
from dataclasses import asdict

import webview

from main import (
    CONFIG_PATH, IMAGE_DIR, DEBUG_DIR, PROJECT_DIR,
    Config, load_config, save_config, run_flow, make_logger,
)


# ============ 日志队列 ============
LOG_QUEUE: "queue.Queue[str]" = queue.Queue(maxsize=2000)


def _queue_sink(msg: str) -> None:
    try:
        LOG_QUEUE.put_nowait(msg)
    except queue.Full:
        try:
            LOG_QUEUE.get_nowait()
            LOG_QUEUE.put_nowait(msg)
        except queue.Empty:
            pass
    print(msg, flush=True)  # 同时打到终端方便排查


# ============ 流程线程管理 ============
class FlowRunner:
    def __init__(self) -> None:
        self.thread: threading.Thread | None = None
        self.stop_flag: list[bool] = [False]
        self.exit_code: int | None = None

    def is_running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self, cfg: Config) -> tuple[bool, str]:
        if self.is_running():
            return False, "流程已在运行中"
        self.stop_flag = [False]
        self.exit_code = None
        log = make_logger(_queue_sink)

        def _target():
            try:
                self.exit_code = run_flow(cfg, self.stop_flag, log)
            except Exception as e:  # 兜底
                log(f"[致命] 流程线程崩溃: {e}")
                self.exit_code = 2

        self.thread = threading.Thread(target=_target, daemon=True, name="flow-runner")
        self.thread.start()
        return True, "已启动"

    def stop(self) -> tuple[bool, str]:
        if not self.is_running():
            return False, "流程未运行"
        self.stop_flag[0] = True
        return True, "停止信号已发送"


RUNNER = FlowRunner()


# ============ HTML 加载 ============
def _html_path() -> str:
    """gui.html 路径: 开发用源码同级; PyInstaller 打包用 _MEIPASS 解压目录。"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, "gui.html")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "gui.html")


HTML_PATH = _html_path()


def load_html() -> str:
    """从 gui.html 加载界面 (UTF-8)。缺失则致命错误。"""
    if not os.path.isfile(HTML_PATH):
        raise FileNotFoundError(f"gui.html 不存在: {HTML_PATH}")
    with open(HTML_PATH, "r", encoding="utf-8") as f:
        return f.read()


# ============ JS Bridge API ============
class Api:
    """暴露给前端 JS 的方法。pywebview 自动把方法转成 window.pywebview.api.xxx()。"""

    def get_config(self) -> dict:
        cfg = load_config()
        return asdict(cfg)

    def save_config(self, data: dict) -> dict:
        """保存配置。返回 {ok, errors}。"""
        try:
            cfg = Config()
            for k, v in data.items():
                if hasattr(cfg, k):
                    # 类型安全转换
                    try:
                        if k == "steps":
                            if isinstance(v, list):
                                for s in v:
                                    if isinstance(s, dict):
                                        s.setdefault("max_clicks", 0)
                            else:
                                _queue_sink("[警告] 配置中 steps 应为列表，已忽略当前值")
                                continue
                        elif k in ("inner_loops", "outer_loops"):
                            v = int(v)
                        elif k == "match_threshold":
                            v = float(v)
                        elif k == "interval":
                            v = float(v)
                        elif k == "scales":
                            if isinstance(v, list):
                                v = [float(x) for x in v]
                            else:
                                _queue_sink("[警告] 配置中 scales 应为数字列表，已忽略当前值")
                                continue
                        elif k in ("inter_step_sleep", "inter_inner_sleep", "inter_outer_sleep", "click_pause"):
                            v = float(v) if v is not None else 0.0
                        elif k in ("warn_not_found_rounds", "warn_same_pos_clicks", "same_pos_tol_px"):
                            v = int(v)
                        elif k == "debug":
                            v = bool(v)
                        elif k == "scan_all_monitors":
                            v = bool(v)
                    except (TypeError, ValueError) as e:
                        _queue_sink(f"[警告] 配置键 '{k}' 类型转换失败 ({e})，已忽略")
                        continue
                    setattr(cfg, k, v)
            errs = cfg.validate()
            if errs:
                return {"ok": False, "errors": errs}
            save_config(cfg)
            return {"ok": True, "errors": []}
        except Exception as e:
            return {"ok": False, "errors": [f"保存失败: {e}"]}

    def list_images(self) -> list[str]:
        """列出 image/ 目录下所有图片文件名。"""
        if not os.path.isdir(IMAGE_DIR):
            return []
        exts = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
        try:
            return sorted(f for f in os.listdir(IMAGE_DIR)
                          if f.lower().endswith(exts) and os.path.isfile(os.path.join(IMAGE_DIR, f)))
        except OSError:
            return []

    def get_image_data_url(self, name: str) -> str | None:
        """读 image/<name> 返 base64 data URL (前端 <img src> 直接吃)。
        防越权: 仅允许 IMAGE_DIR 下文件, 拒绝路径分隔符/绝对路径。"""
        if not name or os.path.isabs(name) or "/" in name or "\\" in name or name in (".", ".."):
            return None
        path = os.path.join(IMAGE_DIR, name)
        if not os.path.isfile(path):
            return None
        # 防超大文件吃光内存; 模板图通常很小
        try:
            if os.path.getsize(path) > 8 * 1024 * 1024:
                return None
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            return None
        mime, _ = mimetypes.guess_type(name)
        if not mime:
            mime = "image/png"
        return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"

    def pick_image(self) -> str | None:
        """打开文件选择器,把所选图片复制到 image/ 目录,返回文件名。"""
        window = webview.windows[0] if webview.windows else None
        if window is None:
            return None
        result = window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("图片 (*.png;*.jpg;*.jpeg;*.bmp;*.webp)", "所有文件 (*.*)"),
        )
        if not result:
            return None
        src = result[0]
        basename = os.path.basename(src)
        dst = os.path.join(IMAGE_DIR, basename)
        if os.path.abspath(src) == os.path.abspath(dst):
            return basename
        try:
            os.makedirs(IMAGE_DIR, exist_ok=True)
            import shutil
            if os.path.isfile(dst):
                # 自动加后缀避免覆盖
                base, ext = os.path.splitext(basename)
                counter = 1
                while True:
                    new_basename = f"{base}_{counter}{ext}"
                    dst = os.path.join(IMAGE_DIR, new_basename)
                    if not os.path.isfile(dst):
                        break
                    counter += 1
                basename = new_basename
                _queue_sink(f"[提示] 同名文件已存在, 重命名为 {basename}")
            shutil.copy2(src, dst)
            return basename
        except OSError as e:
            _queue_sink(f"[错误] 复制图片失败: {e}")
            return None

    def start_flow(self, data: dict) -> dict:
        """先保存配置再启动流程。"""
        save_result = self.save_config(data)
        if not save_result["ok"]:
            return {"ok": False, "msg": "配置无效", "errors": save_result["errors"]}
        cfg = load_config()
        ok, msg = RUNNER.start(cfg)
        return {"ok": ok, "msg": msg, "errors": []}

    def stop_flow(self) -> dict:
        ok, msg = RUNNER.stop()
        return {"ok": ok, "msg": msg}

    def status(self) -> dict:
        return {
            "running": RUNNER.is_running(),
            "exit_code": RUNNER.exit_code,
        }

    def poll_logs(self) -> list[str]:
        """前端轮询拉取累积日志。"""
        out = []
        while True:
            try:
                out.append(LOG_QUEUE.get_nowait())
            except queue.Empty:
                break
        return out




def _show_fatal_dialog(msg: str) -> None:
    """无控制台时也能让用户看到错误。"""
    print(f"[致命] {msg}", file=sys.stderr)
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, msg, "THB 启动失败", 0x10)  # MB_ICONERROR
    except Exception:
        pass


def main() -> None:
    # 确保 config.json 存在 (首次运行)
    if not os.path.isfile(CONFIG_PATH):
        save_config(Config())
        _queue_sink(f"[初始化] 已生成默认 {CONFIG_PATH}")
    # 确保 image/ 和 debug/ 目录存在 (首次运行)
    os.makedirs(IMAGE_DIR, exist_ok=True)
    os.makedirs(DEBUG_DIR, exist_ok=True)
    try:
        html = load_html()
    except FileNotFoundError as e:
        _show_fatal_dialog(str(e))
        sys.exit(1)
    api = Api()
    webview.create_window(
        "屏幕识别点击 — 流程配置",
        html=html,
        js_api=api,
        width=1180,
        height=760,
        min_size=(900, 600),
    )
    webview.start(debug=False)


if __name__ == "__main__":
    main()
