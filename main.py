"""屏幕图像识别点击脚本 — 跨平台 (macOS / Windows / Linux) — 流程版。

按 STEPS 顺序执行多步骤流程：每步在 N 秒内反复查找并点击对应图片，
N 秒到点切下一步。整套流程跑 INNER_LOOPS 次为一组，
整组再跑 OUTER_LOOPS 次。

配置从 config.json 读取（缺失则用默认）；也提供 run_flow() 函数供 GUI 调用。

依赖: opencv-python, numpy, pyautogui, mss

特性:
- 流程化 (多步骤 / 双层循环)
- 跨平台 DPI 适配 (macOS retina / Windows 高 DPI 缩放)
- 多显示器支持
- 多尺度 + 灰度匹配
- 中文路径兼容
- 健壮错误处理 (单轮异常不中断流程)
- 连续未命中提示 / 同位置反复点击警告
- 优雅退出 (Ctrl+C / pyautogui failsafe / stop_flag)
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import signal
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field, asdict, fields
from datetime import datetime
from typing import Callable, Optional

import cv2
import numpy as np
import pyautogui
from mss import MSS

try:
    import keyboard as _keyboard
except ImportError:
    _keyboard = None

def _user_data_dir() -> str:
    """运行时用户数据目录 (config.json / image/ / debug/ 所在地)。

    - 开发模式: 项目源码目录
    - PyInstaller 打包后:
        * Windows .exe: exe 同级目录
        * macOS .app: .app bundle 外面 (Contents/MacOS 的上 3 层)
        * 其他冻结: 可执行文件同级
    用户可在该目录直接编辑 config.json / 增删 image/。
    """
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        # macOS .app: .../THB.app/Contents/MacOS/THB → 跳到 .app 同级
        if ".app/Contents/MacOS" in exe_dir.replace("\\", "/"):
            return os.path.abspath(os.path.join(exe_dir, "..", "..", ".."))
        return exe_dir
    return os.path.dirname(os.path.abspath(__file__))


PROJECT_DIR = _user_data_dir()
IMAGE_DIR = os.path.join(PROJECT_DIR, "image")
DEBUG_DIR = os.path.join(PROJECT_DIR, "debug")
CONFIG_PATH = os.path.join(PROJECT_DIR, "config.json")

IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

pyautogui.FAILSAFE = True


# ============ 配置结构 ============
@dataclass
class Config:
    steps: list[dict] = field(default_factory=lambda: [
        {"image": "1.png", "duration": 10, "max_clicks": 0},
    ])
    inner_loops: int = 1
    outer_loops: int = 1
    inter_step_sleep: float = 0.0
    inter_inner_sleep: float = 0.0
    inter_outer_sleep: float = 0.0
    interval: float = 1.0
    match_threshold: float = 0.7
    scales: list[float] = field(default_factory=lambda: [0.5, 0.75, 1.0, 1.25, 1.5, 2.0])
    debug: bool = False
    scan_all_monitors: bool = True
    warn_not_found_rounds: int = 6
    warn_same_pos_clicks: int = 5
    same_pos_tol_px: int = 5
    click_pause: float = 0.1

    def validate(self) -> list[str]:
        """返回错误列表;为空则有效。"""
        errs = []
        if not self.steps:
            errs.append("steps 不能为空")
        for i, s in enumerate(self.steps):
            if not isinstance(s, dict) or "image" not in s or "duration" not in s:
                errs.append(f"steps[{i}] 缺字段 image/duration")
                continue
            try:
                d = float(s["duration"])
                if d <= 0 or not np.isfinite(d):
                    errs.append(f"steps[{i}].duration 必须 > 0")
            except (TypeError, ValueError):
                errs.append(f"steps[{i}].duration 不是数字")
            if not s.get("image"):
                errs.append(f"steps[{i}].image 为空")
            # max_clicks: 缺省/0 = 不限; 存在则需 int >= 0
            if "max_clicks" in s:
                try:
                    m = int(s["max_clicks"])
                    if m < 0:
                        errs.append(f"steps[{i}].max_clicks 必须 >=0 (0=不限)")
                except (TypeError, ValueError):
                    errs.append(f"steps[{i}].max_clicks 不是整数")
        for k in ("inner_loops", "outer_loops"):
            v = getattr(self, k)
            min_v = 0 if k == "outer_loops" else 1  # outer_loops=0 表示无限循环
            if not isinstance(v, int) or isinstance(v, bool) or v < min_v:
                errs.append(f"{k} 必须是 >={min_v} 的整数")
        if self.interval <= 0:
            errs.append("interval 必须 > 0")
        if not (0.0 < self.match_threshold <= 1.0):
            errs.append("match_threshold 必须在 (0, 1] 之间")
        if not self.scales:
            errs.append("scales 不能为空")
        return errs


def load_config(path: str = CONFIG_PATH) -> Config:
    """从 JSON 加载;缺失/损坏则返回默认 Config 并打印警告。"""
    if not os.path.isfile(path):
        return Config()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"[警告] 读取 {path} 失败({e}), 使用默认配置", file=sys.stderr)
        return Config()
    cfg = Config()
    known_keys = {f.name for f in fields(cfg)}
    for k, v in data.items():
        if k in known_keys:
            # 类型安全转换
            try:
                if k == "steps":
                    if isinstance(v, list):
                        for s in v:
                            if isinstance(s, dict):
                                s.setdefault("max_clicks", 0)
                    else:
                        print(f"[警告] 配置中 steps 应为列表，已忽略当前值", file=sys.stderr)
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
                        print(f"[警告] 配置中 scales 应为数字列表，已忽略当前值", file=sys.stderr)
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
                print(f"[警告] 配置键 '{k}' 类型转换失败 ({e})，已忽略", file=sys.stderr)
                continue
            setattr(cfg, k, v)
        else:
            print(f"[警告] 配置中存在未知键 '{k}'，已忽略", file=sys.stderr)
    # 兼容: 旧版可能在 step 里塞过 warn_same_pos_clicks (per-step); 移除并升回全局
    for s in cfg.steps:
        if isinstance(s, dict) and "warn_same_pos_clicks" in s:
            s.pop("warn_same_pos_clicks", None)
        if isinstance(s, dict) and "max_clicks" not in s:
            s["max_clicks"] = 0  # 0 = 不限
    return cfg


def save_config(cfg: Config, path: str = CONFIG_PATH) -> None:
    """落盘 config.json (UTF-8, 缩进 2)。"""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(asdict(cfg), f, ensure_ascii=False, indent=2)


# ============ 日志 ============
LogSink = Callable[[str], None]


def _stdout_sink(msg: str) -> None:
    print(msg, flush=True)


def make_logger(sink: LogSink = _stdout_sink) -> LogSink:
    def _log(msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        sink(f"[{ts}] {msg}")
    return _log


# ============ 平台/IO 工具 ============
def enable_windows_dpi_awareness(log: LogSink) -> None:
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            log("[警告] 无法设置 DPI 感知，高 DPI 屏幕可能定位偏差")


def imread_unicode(path: str, log: LogSink) -> Optional[np.ndarray]:
    try:
        data = np.fromfile(path, dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except (OSError, ValueError) as e:
        log(f"[错误] 读取图片失败 {path}: {e}")
        return None


def imwrite_unicode(path: str, img: np.ndarray, log: LogSink) -> bool:
    try:
        ext = os.path.splitext(path)[1] or ".png"
        ok, buf = cv2.imencode(ext, img)
        if not ok:
            return False
        buf.tofile(path)
        return True
    except (OSError, ValueError) as e:
        log(f"[警告] 保存调试图失败 {path}: {e}")
        return False


# ============ 截屏 / 匹配 ============
def get_monitors(sct: MSS, scan_all: bool) -> list[dict]:
    monitors = sct.monitors[1:]
    if not monitors:
        return [sct.monitors[0]]
    return monitors if scan_all else [monitors[0]]


def grab_monitor(sct: MSS, monitor: dict, log: LogSink) -> Optional[tuple[np.ndarray, float]]:
    try:
        shot = sct.grab(monitor)
    except Exception as e:
        log(f"[错误] 截屏失败 (可能锁屏/权限不足): {e}")
        return None
    img = np.array(shot)
    if img.size == 0 or img.shape[0] < 2 or img.shape[1] < 2:
        return None
    img_bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    scale = img_bgr.shape[1] / monitor["width"] if monitor["width"] else 1.0
    return img_bgr, scale


def multi_scale_match(screen_gray: np.ndarray, scaled_templates: list[tuple[float, np.ndarray]],
                      log: LogSink) -> tuple[float, tuple[int, int], float]:
    """在 screen_gray 上用预缩放模板逐一匹配，返回 (score, (cx, cy), scale)。"""
    best = (-1.0, (0, 0), 1.0)
    sh, sw = screen_gray.shape
    for s, resized in scaled_templates:
        th, tw = resized.shape[:2]
        if tw >= sw or th >= sh:
            continue
        try:
            result = cv2.matchTemplate(screen_gray, resized, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)
        except cv2.error as e:
            log(f"[警告] 匹配失败 scale={s}: {e}")
            continue
        if max_val > best[0]:
            cx = max_loc[0] + tw // 2
            cy = max_loc[1] + th // 2
            best = (float(max_val), (cx, cy), s)
    return best


def save_debug(screen_bgr: np.ndarray, center_px: tuple[int, int], scale_used: float,
               template_shape: tuple[int, int], score: float, tag: str, log: LogSink) -> Optional[str]:
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
    except OSError as e:
        log(f"[警告] 创建调试目录失败: {e}")
        return None
    vis = screen_bgr.copy()
    th0, tw0 = template_shape
    tw = int(tw0 * scale_used)
    th = int(th0 * scale_used)
    cx, cy = center_px
    cv2.rectangle(vis, (cx - tw // 2, cy - th // 2), (cx + tw // 2, cy + th // 2), (0, 255, 0), 3)
    cv2.putText(vis, f"score={score:.3f} scale={scale_used}", (cx - tw // 2, max(cy - th // 2 - 10, 20)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    path = os.path.join(DEBUG_DIR, f"match_{tag}.png")
    return path if imwrite_unicode(path, vis, log) else None


def click_safe(x: int, y: int, log: LogSink) -> bool:
    try:
        pyautogui.click(x, y)
        return True
    except pyautogui.FailSafeException:
        raise
    except Exception as e:
        log(f"[错误] 点击 ({x},{y}) 失败: {e}")
        return False


class StepState:
    def __init__(self) -> None:
        self.not_found_streak = 0
        self.last_click_pos: Optional[tuple[int, int]] = None
        self.same_pos_streak = 0
        self.click_count = 0
        self.scan_count = 0


def scan_and_click_once(scaled_templates: list[tuple[float, np.ndarray]], template_shape: tuple[int, int],
                        sct: MSS, state: StepState, tag: str, cfg: Config, log: LogSink) -> None:
    state.scan_count += 1
    monitors = get_monitors(sct, cfg.scan_all_monitors)
    best = None

    for mon_idx, mon in enumerate(monitors, start=1):
        grab = grab_monitor(sct, mon, log)
        if grab is None:
            continue
        screen_bgr, dpi_scale = grab
        screen_gray = cv2.cvtColor(screen_bgr, cv2.COLOR_BGR2GRAY)
        score, (cx_px, cy_px), used_scale = multi_scale_match(screen_gray, scaled_templates, log)
        gx = int(mon["left"] + cx_px / dpi_scale)
        gy = int(mon["top"] + cy_px / dpi_scale)
        if best is None or score > best[0]:
            best = (score, (gx, gy), (cx_px, cy_px), mon_idx, used_scale, screen_bgr)

    if best is None:
        state.not_found_streak += 1
        log("[未找到] 无可用显示器画面")
        return

    score, (gx, gy), (cx_px, cy_px), mon_idx, used_scale, screen_bgr = best
    if cfg.debug:
        save_debug(screen_bgr, (cx_px, cy_px), used_scale, template_shape, score, f"{tag}_s{state.scan_count:03d}", log)

    if score < cfg.match_threshold:
        state.not_found_streak += 1
        log(f"[未找到] 分数 {score:.3f} (mon={mon_idx}, scale={used_scale}) < {cfg.match_threshold}")
        if state.not_found_streak == cfg.warn_not_found_rounds:
            log(f"[提示] 本步骤已连续 {cfg.warn_not_found_rounds} 轮未命中。"
                f"检查目标是否在屏幕上 / 模板尺寸 / 阈值")
        return

    state.not_found_streak = 0
    if state.last_click_pos is not None:
        dx = abs(gx - state.last_click_pos[0])
        dy = abs(gy - state.last_click_pos[1])
        state.same_pos_streak = (
            state.same_pos_streak + 1 if dx <= cfg.same_pos_tol_px and dy <= cfg.same_pos_tol_px else 1
        )
    else:
        state.same_pos_streak = 1
    state.last_click_pos = (gx, gy)

    log(f"[找到] 分数 {score:.3f} mon={mon_idx} scale={used_scale} 点击 ({gx}, {gy})")
    if click_safe(gx, gy, log):
        state.click_count += 1
    if state.same_pos_streak == cfg.warn_same_pos_clicks:
        log(f"[提示] 已连续 {cfg.warn_same_pos_clicks} 次点击同位置 ({gx},{gy})")


def run_step(step_idx: int, total_steps: int, step: dict, templates: dict,
             sct: MSS, stop_flag: list[bool], tag: str, cfg: Config, log: LogSink) -> None:
    image_name = step["image"]
    duration = float(step["duration"])
    max_clicks = int(step.get("max_clicks", 0))  # 0 = 不限
    scaled_templates, template_shape = templates[image_name]
    limit_desc = f"最多 {max_clicks} 次" if max_clicks > 0 else "无次数上限"
    log(f"--- 步骤 {step_idx}/{total_steps}: {image_name} ({duration}s, {limit_desc}) ---")
    state = StepState()
    deadline = time.monotonic() + duration

    while not stop_flag[0]:
        if deadline - time.monotonic() <= 0:
            break
        if max_clicks > 0 and state.click_count >= max_clicks:
            log(f"[完成] 已点击 {state.click_count}/{max_clicks} 次, 提前结束")
            break
        try:
            scan_and_click_once(scaled_templates, template_shape, sct, state, tag, cfg, log)
        except pyautogui.FailSafeException:
            raise
        except Exception as e:
            log(f"[警告] 扫描异常 (该步继续): {e}")
            if cfg.debug:
                traceback.print_exc()
        # 提前退出: 别在最后睡 interval
        if max_clicks > 0 and state.click_count >= max_clicks:
            continue
        sleep_for = min(cfg.interval, max(0.0, deadline - time.monotonic()))
        slept = 0.0
        while slept < sleep_for and not stop_flag[0]:
            chunk = min(0.2, sleep_for - slept)
            time.sleep(chunk)
            slept += chunk
    log(f"--- 步骤 {step_idx}/{total_steps} 结束: 扫描 {state.scan_count} 次, 点击 {state.click_count} 次 ---")


def interruptible_sleep(seconds: float, stop_flag: list[bool]) -> None:
    if seconds <= 0:
        return
    end = time.monotonic() + seconds
    while not stop_flag[0]:
        rem = end - time.monotonic()
        if rem <= 0:
            return
        time.sleep(min(0.2, rem))


def load_templates(steps: list[dict], scales: list[float], log: LogSink) -> dict[str, tuple[list[tuple[float, np.ndarray]], tuple[int, int]]]:
    """加载所有步骤模板，并预计算所有尺度的灰度图。
    返回 {name: ([(scale, resized_gray), ...], (h_orig, w_orig))}
    任一失败 → 抛 ValueError (GUI 可捕获)。"""
    out: dict[str, tuple[list[tuple[float, np.ndarray]], tuple[int, int]]] = {}
    seen = set()
    for i, step in enumerate(steps, start=1):
        name = step["image"]
        if name in seen:
            continue
        seen.add(name)
        path = name if os.path.isabs(name) else os.path.join(IMAGE_DIR, name)
        if not os.path.isfile(path):
            raise ValueError(f"模板图不存在: {path}")
        tpl_color = imread_unicode(path, log)
        if tpl_color is None:
            raise ValueError(f"无法解码模板图: {path}")
        if tpl_color.shape[0] < 8 or tpl_color.shape[1] < 8:
            raise ValueError(f"模板图太小 {tpl_color.shape}: {path}")
        tpl_gray = cv2.cvtColor(tpl_color, cv2.COLOR_BGR2GRAY)
        th0, tw0 = tpl_gray.shape[:2]
        # 预计算所有尺度的模板
        scaled: list[tuple[float, np.ndarray]] = []
        for s in scales:
            tw = max(8, int(tw0 * s))
            th = max(8, int(th0 * s))
            scaled.append((s, cv2.resize(tpl_gray, (tw, th), interpolation=cv2.INTER_AREA)))
        out[name] = (scaled, (tpl_color.shape[0], tpl_color.shape[1]))
        log(f"模板加载: {name} 尺寸={tw0}x{th0} | 预缩放 {len(scaled)} 级 ({', '.join(f'{s:.2f}' for s in scales)})")
    return out


def install_signal_handlers(stop_flag: list[bool], log: LogSink) -> None:
    if threading.current_thread() is not threading.main_thread():
        log("[提示] 非主线程, 跳过 signal 注册 (GUI 模式由 F8/停止按钮接管)")
        return
    def handler(signum, _frame):
        log(f"[信号] 收到 {signal.Signals(signum).name}, 退出中...")
        stop_flag[0] = True
    try:
        signal.signal(signal.SIGINT, handler)
    except (ValueError, OSError):
        pass
    if not IS_WINDOWS:
        try:
            signal.signal(signal.SIGTERM, handler)
        except (ValueError, OSError):
            pass


def install_emergency_hotkey(stop_flag: list[bool], log: LogSink, key: str = "f8"):
    """全局注册 F8 紧急停止. 返回取消函数 (None 表示注册失败)。"""
    if _keyboard is None:
        log(f"[警告] 未安装 keyboard 库, F8 紧急停止不可用")
        return None
    def on_press():
        if not stop_flag[0]:
            log(f"[紧急] 检测到 {key.upper()}, 停止信号已发送")
            stop_flag[0] = True
    try:
        handle = _keyboard.add_hotkey(key, on_press, suppress=False, trigger_on_release=False)
        log(f"[热键] 已注册 {key.upper()} 全局紧急停止")
        def _cancel():
            try:
                _keyboard.remove_hotkey(handle)
            except (KeyError, ValueError):
                pass
        return _cancel
    except Exception as e:  # 权限/平台/库内部异常
        log(f"[警告] 注册 {key.upper()} 失败: {e} (Linux 可能需要 root)")
        return None


def run_flow(cfg: Config, stop_flag: list[bool], log: LogSink) -> int:
    """执行整套流程。GUI 和 CLI 共用入口。
    返回 0=正常结束, 1=配置错误, 2=运行时崩溃。"""
    errs = cfg.validate()
    if errs:
        for e in errs:
            log(f"[致命] 配置错误: {e}")
        return 1
    pyautogui.PAUSE = cfg.click_pause
    log(f"平台: {platform.system()} {platform.release()} | Python {platform.python_version()}")
    enable_windows_dpi_awareness(log)
    cancel_hotkey = install_emergency_hotkey(stop_flag, log)
    try:
        templates = load_templates(cfg.steps, cfg.scales, log)
    except ValueError as e:
        log(f"[致命] {e}")
        if cancel_hotkey:
            cancel_hotkey()
        return 1
    infinite_outer = cfg.outer_loops == 0
    if infinite_outer:
        total_desc = "外循环=无限"
    else:
        total_duration = sum(float(s["duration"]) for s in cfg.steps) * cfg.inner_loops * cfg.outer_loops
        total_desc = f"≈ 至少 {total_duration:.0f}s (不含间歇)"
    outer_desc = "∞" if infinite_outer else str(cfg.outer_loops)
    log(f"流程: {len(cfg.steps)} 步 × 内循环 {cfg.inner_loops} × 外循环 {outer_desc} {total_desc}")
    log(f"扫描配置: interval={cfg.interval}s threshold={cfg.match_threshold} scales={cfg.scales} "
        f"debug={cfg.debug} scan_all={cfg.scan_all_monitors}")
    log("退出: Ctrl+C / 鼠标甩到屏幕左上角 / GUI 停止按钮 / F8 紧急停止")
    started = time.monotonic()
    try:
        with MSS() as sct:
            mons = get_monitors(sct, cfg.scan_all_monitors)
            log(f"检测到 {len(mons)} 个目标显示器: " +
                ", ".join(f"#{i+1}({m['width']}x{m['height']}@{m['left']},{m['top']})"
                          for i, m in enumerate(mons)))
            outer = 0
            while True:
                if stop_flag[0]:
                    break
                outer += 1
                if not infinite_outer and outer > cfg.outer_loops:
                    break
                log(f"===== 外循环 {outer}/{outer_desc} 开始 =====")
                for inner in range(1, cfg.inner_loops + 1):
                    if stop_flag[0]:
                        break
                    log(f"--- 内循环 {inner}/{cfg.inner_loops} 开始 ---")
                    for step_idx, step in enumerate(cfg.steps, start=1):
                        if stop_flag[0]:
                            break
                        tag = f"o{outer}_i{inner}_s{step_idx}"
                        try:
                            run_step(step_idx, len(cfg.steps), step, templates, sct, stop_flag, tag, cfg, log)
                        except pyautogui.FailSafeException:
                            log("[退出] 鼠标移至屏幕角落，触发 failsafe")
                            stop_flag[0] = True
                            break
                        if step_idx < len(cfg.steps):
                            interruptible_sleep(cfg.inter_step_sleep, stop_flag)
                    log(f"--- 内循环 {inner}/{cfg.inner_loops} 结束 ---")
                    if inner < cfg.inner_loops:
                        interruptible_sleep(cfg.inter_inner_sleep, stop_flag)
                log(f"===== 外循环 {outer}/{outer_desc} 结束 =====")
                if infinite_outer or outer < cfg.outer_loops:
                    interruptible_sleep(cfg.inter_outer_sleep, stop_flag)
    except KeyboardInterrupt:
        log("[退出] 用户中断 (Ctrl+C)")
    except Exception as e:
        log(f"[致命] 主循环崩溃: {e}")
        traceback.print_exc()
        if cancel_hotkey:
            cancel_hotkey()
        return 2
    if cancel_hotkey:
        cancel_hotkey()
    elapsed = time.monotonic() - started
    log(f"全部流程结束 (耗时 {elapsed:.1f}s)")
    return 0


def main() -> None:
    log = make_logger()
    cfg = load_config()
    stop_flag = [False]
    install_signal_handlers(stop_flag, log)
    sys.exit(run_flow(cfg, stop_flag, log))


if __name__ == "__main__":
    main()
