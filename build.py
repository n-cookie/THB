"""跨平台打包脚本 — 把 GUI 打成 Windows .exe / macOS .app / .dmg。

用法:
  uv run python build.py make-exe   # 当前平台是 Windows 时,生成 .exe
  uv run python build.py make-app   # 当前平台是 macOS 时,生成 .app
  uv run python build.py make-dmg   # macOS 上把 .app 包成 .dmg
  uv run python build.py make-all   # 当前平台能做啥就做啥 (exe / app+dmg)
  uv run python build.py clean      # 清理 build/ dist/ *.spec

注意:
  - PyInstaller 必须在目标平台上运行 (Windows 上才能出 .exe, Mac 上才能出 .app/.dmg)
  - 打包产物在 dist/ 目录
  - 用户数据 (config.json / image/) 不打包,运行时放在可执行文件同级目录
  - macOS .dmg 用系统自带 hdiutil 生成,不需额外工具
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
APP_NAME = "THB"  # 输出可执行文件/App 名
ENTRY = ROOT / "gui.py"  # 双击启动 GUI

IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"


def run(cmd: list[str], cwd: Path | None = None) -> None:
    """跑子进程,失败抛 SystemExit。"""
    print(f"\n$ {' '.join(cmd)}", flush=True)
    result = subprocess.run(cmd, cwd=cwd or ROOT)
    if result.returncode != 0:
        sys.exit(f"[失败] 命令退出码 {result.returncode}")


def pyinstaller_base_args(onefile: bool, windowed: bool) -> list[str]:
    """通用 PyInstaller 参数。

    onefile=True: 单文件; False: 文件夹模式 (启动更快, macOS .app 推荐)
    windowed=True: 不弹控制台 (GUI 程序)
    """
    args = [
        sys.executable, "-m", "PyInstaller",
        "--name", APP_NAME,
        "--noconfirm",
        "--clean",
        # 隐式依赖
        "--hidden-import", "pyautogui",
        "--hidden-import", "mss",
        "--hidden-import", "webview",
        "--collect-all", "webview",
        "--collect-submodules", "pyautogui",
        # 把 gui.html 打包进 exe (PyInstaller 解压到 _MEIPASS)
        "--add-data", f"gui.html{os.pathsep}.",
    ]
    if onefile:
        args.append("--onefile")
    else:
        args.append("--onedir")
    if windowed:
        args.append("--windowed")
    return args


def make_exe() -> None:
    """Windows: 单文件 .exe (GUI 模式,无控制台)。"""
    if not IS_WINDOWS:
        print(f"[跳过] 当前是 {platform.system()},.exe 必须在 Windows 上打包")
        return
    print("=== 打包 Windows .exe ===")
    args = pyinstaller_base_args(onefile=True, windowed=True)
    args.append(str(ENTRY))
    run(args)
    exe_path = DIST / f"{APP_NAME}.exe"
    if exe_path.exists():
        size_mb = exe_path.stat().st_size / 1024 / 1024
        print(f"\n[成功] {exe_path} ({size_mb:.1f} MB)")
        print(f"[提示] 首次运行时,可执行文件同级目录会生成 config.json / image/ / debug/")
    else:
        sys.exit("[失败] dist/ 下未生成 .exe")


def make_app() -> None:
    """macOS: .app bundle (文件夹模式,启动更快)。"""
    if not IS_MACOS:
        print(f"[跳过] 当前是 {platform.system()},.app 必须在 macOS 上打包")
        return
    print("=== 打包 macOS .app ===")
    args = pyinstaller_base_args(onefile=False, windowed=True)
    # macOS 标识 + 让相机/屏幕录制权限弹窗带 app 名字
    args += [
        "--osx-bundle-identifier", "com.thb.screenclicker",
    ]
    args.append(str(ENTRY))
    run(args)
    app_path = DIST / f"{APP_NAME}.app"
    if app_path.exists():
        print(f"\n[成功] {app_path}")
        print(f"[提示] 首次启动会被 macOS 询问'屏幕录制'+'辅助功能'权限,需到系统设置授予")
        print(f"[提示] 未签名 .app 双击若提示'已损坏',右键->打开 或: xattr -cr '{app_path}'")
    else:
        sys.exit("[失败] dist/ 下未生成 .app")


def make_dmg() -> None:
    """macOS: 把 .app 包成 .dmg (拖拽安装格式)。"""
    if not IS_MACOS:
        print(f"[跳过] 当前是 {platform.system()},.dmg 只能在 macOS 上生成")
        return
    app_path = DIST / f"{APP_NAME}.app"
    if not app_path.exists():
        print(f"[警告] {app_path} 不存在,先跑 make-app")
        make_app()
    dmg_path = DIST / f"{APP_NAME}.dmg"
    if dmg_path.exists():
        dmg_path.unlink()
    print(f"\n=== 用 hdiutil 生成 .dmg ===")
    # 临时阶段目录: 放 .app + Applications 软链 (方便用户拖拽)
    stage = BUILD / "dmg_stage"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    # 复制 .app 进暂存
    run(["cp", "-R", str(app_path), str(stage)])
    # 软链 /Applications 方便拖拽
    try:
        os.symlink("/Applications", stage / "Applications")
    except OSError:
        pass
    # 生成 dmg
    run([
        "hdiutil", "create",
        "-volname", APP_NAME,
        "-srcfolder", str(stage),
        "-ov", "-format", "UDZO",
        str(dmg_path),
    ])
    shutil.rmtree(stage, ignore_errors=True)
    if dmg_path.exists():
        size_mb = dmg_path.stat().st_size / 1024 / 1024
        print(f"\n[成功] {dmg_path} ({size_mb:.1f} MB)")
    else:
        sys.exit("[失败] 未生成 .dmg")


def make_all() -> None:
    """当前平台能产什么就产什么。"""
    if IS_WINDOWS:
        make_exe()
    elif IS_MACOS:
        make_app()
        make_dmg()
    else:
        print(f"[跳过] 平台 {platform.system()} 暂不支持")


def clean() -> None:
    """删 build/ dist/ *.spec。"""
    for p in [BUILD, DIST]:
        if p.exists():
            print(f"删除 {p}")
            shutil.rmtree(p)
    for spec in ROOT.glob("*.spec"):
        print(f"删除 {spec}")
        spec.unlink()
    print("已清理")


def main() -> None:
    parser = argparse.ArgumentParser(description="THB 打包脚本")
    parser.add_argument("cmd", choices=["make-exe", "make-app", "make-dmg", "make-all", "clean"])
    args = parser.parse_args()
    print(f"平台: {platform.system()} {platform.machine()} | Python {platform.python_version()}")
    {
        "make-exe": make_exe,
        "make-app": make_app,
        "make-dmg": make_dmg,
        "make-all": make_all,
        "clean": clean,
    }[args.cmd]()


if __name__ == "__main__":
    main()
