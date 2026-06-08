# THB — 屏幕图像识别点击工具

跨平台 (macOS / Windows / Linux) 的桌面自动化工具。基于 OpenCV 模板匹配在屏幕上查找指定图片，找到后自动点击。支持多步骤流程编排、双层循环（含无限外循环）、每步点击次数上限、F8 全局热键紧急停止、可视化 GUI 配置、打包为 .exe / .app / .dmg。

---

## 功能特性

### 核心能力
- **图像识别点击**: OpenCV 模板匹配 (TM_CCOEFF_NORMED)，找到目标图标自动 click
- **多尺度匹配**: 自动适配多级缩放系数 (默认 0.5×~2.0×)，应对 Retina / 高 DPI 屏幕差异
- **灰度匹配**: 降低颜色/亮度差异敏感度
- **跨平台 DPI 适配**: macOS Retina 自动识别，Windows 启用 per-monitor DPI 感知
- **多显示器支持**: 扫描所有屏幕，自动换算全局逻辑坐标

### 流程编排
- **多步骤流程**: 按顺序执行 N 步，每步绑定不同图片 + 持续秒数 + **最大点击数**
- **双层循环**: 小循环 (内) × 大循环 (外) × 步骤；**外循环可设为 0 = 无限运行**
- **每步点击上限**: `max_clicks` 控制每步最多点几次，达到即提前切下一步（不限时长耗尽）
- **可配间歇**: 步骤之间 / 内循环之间 / 外循环之间各自独立暂停

### 紧急停止（多层保障）
| 方式 | 适用场景 |
|------|----------|
| **F8 全局热键** | GUI 运行时最快停止方式，无需切窗口 |
| GUI **停止按钮** | 窗口可见时直接点击 |
| **Ctrl+C** | CLI 模式或终端运行 |
| **鼠标甩左上角** | pyautogui FAILSAFE，任何模式通杀 |

### 可视化 GUI
- 基于 pywebview，调用系统原生 webview (macOS WebKit / Windows WebView2)
- `gui.html` 独立前端：现代化 UI，CSS 变量设计系统，响应式布局
- 步骤表格：**缩略图预览**、图片下拉选择、时长、最大点击数、上下移动/删除
- 图片放大预览 (点击缩略图弹出 overlay)
- 文件选择器从外部添加模板图
- 实时日志面板 (暗色终端风格 + 等宽字体)
- Toast 通知提示操作结果
- 状态徽章 (运行中绿色脉冲动画 / 未运行灰色 / 已结束)
- 配置持久化到 `config.json`

### 打包发布
- 一条命令出 Windows `.exe` / macOS `.app` / `.dmg`
- 打包后用户数据 (`config.json` / `image/`) 在可执行文件同级，可外部编辑
- `gui.html` 自动打入包内 (PyInstaller `--add-data`)

### 健壮性
- 中文/Unicode 路径兼容 (Windows `np.fromfile + cv2.imdecode`)
- 单轮扫描异常不中断流程
- 连续未命中自动提示
- 同位置反复点击警告
- 多重退出机制 (见上表)

---

## 环境要求

- Python **3.13+**
- [uv](https://github.com/astral-sh/uv) (推荐) 或 pip
- 操作系统:
  - Windows 10+
  - macOS 11+
  - Linux (X11/Wayland, `keyboard` 库需 root 权限)

### 依赖

| 包 | 用途 |
|---|---|
| `opencv-python` | 模板匹配 |
| `numpy` | 数组运算 |
| `pyautogui` | 模拟鼠标点击 |
| `mss` | 跨平台高速截屏 |
| `pywebview` | GUI 框架 (系统原生 webview) |
| `keyboard` | F8 全局热键紧急停止 |
| `pyinstaller` (dev) | 打包为独立可执行文件 |

---

## 快速开始

### 1. 安装

```bash
git clone <repo>
cd THB
uv sync
```

### 2. 准备模板图

把要识别的目标图片放到 `image/` 目录:

```
image/
├── 1.png   # 第 1 步要点的图标
├── 2.png   # 第 2 步要点的图标
└── ...
```

**模板图获取建议**:
- 直接截取屏幕上目标元素的实际显示尺寸 (最准)
- 周围尽量少带背景，只保留可识别特征
- 大小至少 8×8 像素
- 支持格式: png / jpg / jpeg / bmp / webp

### 3. 启动 GUI (推荐)

```bash
uv run python gui.py
```

打开窗口后:
1. 表格里增删步骤，配置每步图片 + 持续秒数 + 最大点击数 (0=不限)
2. 设置 小循环 / 大循环 次数 (大循环=0 为无限)
3. 点 **▶ 启动流程** — 右侧实时看日志
4. 需要停止时按 **F8** 或点 **■ 停止** (或把鼠标甩到屏幕左上角)

### 4. 或用 CLI

```bash
uv run python main.py
```

CLI 直接读 `config.json` 跑。Ctrl+C 或 F8 退出。

---

## 配置详解

所有配置存在 `config.json`，GUI 编辑或手动编辑都行:

```json
{
  "steps": [
    {"image": "1.png", "duration": 10, "max_clicks": 0},
    {"image": "2.png", "duration": 5,  "max_clicks": 3}
  ],
  "inner_loops": 2,
  "outer_loops": 3,
  "inter_step_sleep": 0.0,
  "inter_inner_sleep": 0.0,
  "inter_outer_sleep": 0.0,
  "interval": 1.0,
  "match_threshold": 0.7,
  "scales": [0.5, 0.75, 1.0, 1.25, 1.5, 2.0],
  "debug": false,
  "scan_all_monitors": true,
  "warn_not_found_rounds": 6,
  "warn_same_pos_clicks": 5,
  "same_pos_tol_px": 5,
  "click_pause": 0.1
}
```

### 字段说明

**流程**:

| 字段 | 类型 | 说明 |
|---|---|---|
| `steps` | list | 步骤数组,每项 `{image, duration, max_clicks}` |
| `steps[].image` | str | `image/` 下文件名 |
| `steps[].duration` | float | 该步执行秒数 (≥0.1) |
| `steps[].max_clicks` | int | 该步最多点击几次；**0 = 不限** (跑满 duration)；>0 则达到后提前切步 |
| `inner_loops` | int | 小循环: 整套 steps 重复几次 (≥1) |
| `outer_loops` | int | 大循环: 整组重复几次；**0 = 无限循环** |
| `inter_step_sleep` | float | 步骤之间额外暂停(秒) |
| `inter_inner_sleep` | float | 小循环之间额外暂停(秒) |
| `inter_outer_sleep` | float | 大循环之间额外暂停(秒) |

**扫描/匹配**:

| 字段 | 类型 | 说明 |
|---|---|---|
| `interval` | float | 单步内每次扫描间隔(秒)；值越小扫描越密集 |
| `match_threshold` | float | 匹配置信度阈值 (0~1]，常用 0.7~0.85 |
| `scales` | list[float] | 多尺度缩放系数；影响匹配范围和性能 |
| `debug` | bool | 保存每轮匹配可视化截图到 `debug/` |
| `scan_all_monitors` | bool | true=扫所有屏；false=仅主屏 |
| `warn_not_found_rounds` | int | 连续 N 轮未命中则提示 |
| `warn_same_pos_clicks` | int | 连续 N 次点同位置则提示 |
| `same_pos_tol_px` | int | 判定"同位置"的容差(逻辑像素) |
| `click_pause` | float | pyautogui 每次点击后停顿(秒) |

### 执行语义

```
for outer in 1..outer_loops (outer_loops=0 → 无限):
    for inner in 1..inner_loops:
        for step in steps:
            在 step.duration 秒内反复 (每 interval 秒扫一次):
                找图 → 找到则点击
                如果 max_clicks>0 且已达上限 → 提前结束该步
            时间到 (或点击数达标) → 切下一步, 不中断流程
```

**总耗时** ≈ `Σ(step.duration) × inner_loops × outer_loops` + 各间歇 (outer_loops=0 时无限)

---

## 项目结构

```
THB/
├── main.py          # 核心引擎 + CLI 入口 (600 行)
├── gui.py           # webview GUI 入口 + JS Bridge API (300 行)
├── gui.html         # GUI 前端界面 (980 行 HTML/CSS/JS)
├── build.py         # 跨平台打包脚本 (190 行)
├── config.json      # 用户配置 (GUI 编辑或手改)
├── pyproject.toml   # 项目元数据 + 依赖声明
├── uv.lock          # 依赖锁文件
├── THB.spec         # PyInstaller 打包规格 (build.py 自动生成也可手动用)
├── .gitignore       # Git 忽略规则
├── image/           # 模板图片目录
│   ├── 1.png
│   └── ...
├── debug/           # debug=true 时存匹配可视化截图
├── dist/            # 打包产物 (build.py 生成)
│   └── THB.exe      # Windows 单文件可执行 (~63 MB)
├── .claude/         # Claude/WorkBuddy IDE 配置
└── README.md
```

### 模块职责

- **`main.py`** — 核心引擎。`Config` 数据类 (含 `validate()`)、`run_flow()` 流程执行、`load_templates()` 模板预加载与预缩放、`scan_and_click_once()` 单轮扫+点、`install_emergency_hotkey()` F8 全局热键、CLI `main()`。被 GUI 复用，不依赖 `gui.py`。
- **`gui.py`** — pywebview GUI 入口。`Api` 桥类暴露给前端 JS、`FlowRunner` 流程线程管理、日志队列中转。从 `gui.html` 加载界面。
- **`gui.html`** — 完整前端 UI。CSS 变量设计系统、响应式布局、步骤表格 (缩略图/图片下拉/时长/最大点击数)、图片放大 overlay、Toast 通知、日志轮询、状态刷新、pywebview JS API 调用。
- **`build.py`** — PyInstaller 封装，平台判断 + 参数拼装。支持 `make-exe`/`make-app`/`make-dmg`/`make-all`/`clean`。macOS dmg 用系统 `hdiutil` 生成。

### 设计原则
- **`main.py` 不依赖 `gui.py`** — CLI 可独立跑
- **`gui.py` import `main` 复用引擎** — 单一事实源
- **`Config` 数据类** 用 `@dataclass`，`validate()` 返回错误列表
- **`gui.html` 独立前端** — 与 Python 逻辑解耦，通过 `window.pywebview.api.*` 通信
- **日志可注入**: `make_logger(sink)` — CLI 用 stdout，GUI 用 queue
- **最大兼容**: `imread_unicode` / `imwrite_unicode` 处理中文路径

---

## GUI 界面说明

```
┌──────────────────────────────────────────────────────────────────────┐
│ 屏幕识别点击 — 流程配置  [未运行]  [重载] [仅保存] [▶启动] [■停止]  │
├────────────────────────────────────────┬─────────────────────────────┤
│ 步骤列表  [+新增] [📁从文件添加图片]   │ 实时日志             [清空] │
│ ┌──┬──────┬──────┬──────┬────────────┐ │ ┌─────────────────────────┐ │
│ │# │ 预览 │ 图片 │时长s │最多点击 ↑↓删│ │ │[01:25:52] 平台: Win...  │ │
│ │1 │ [缩] │1.png▼│ 10  │ 0        │ │ │[01:25:52] 模板加载...   │ │
│ │2 │ [缩] │2.png▼│  5  │ 3        │ │ │[01:25:52] [找到] ...    │ │
│ └──┴──────┴──────┴──────┴────────────┘ │ │ ...                     │ │
│                                        │ │                         │ │
│ 循环配置                                │ │  (暗色终端风格日志面板) │ │
│ [小循环] [大循环] [步间歇]              │ │                         │ │
│ [内间歇] [外间歇]                       │ │                         │ │
│                                        │ │                         │ │
│ (扫描/匹配参数通过 config.json 配置,    │ │                         │ │
│  GUI 中暂隐藏, 可手动编辑)              │ └─────────────────────────┘ │
└────────────────────────────────────────┴─────────────────────────────┘
```

**操作要点**:
- **图片下拉**: 列出 `image/` 下所有 png/jpg/jpeg/bmp/webp
- **缩略图预览**: 表格中显示模板图缩略图，点击可放大查看
- **📁 从文件添加图片**: 打开系统文件选择器，自动复制到 `image/` 并刷新下拉
- **最多点击**: 设 0 = 不限次数 (跑满时长)；设 N = 点击 N 次后提前切步
- **↑↓删**: 调整步骤顺序、删除步骤
- **仅保存**: 写 config.json，不启动流程
- **▶ 启动流程**: 先保存配置 → 后台线程跑流程 (GUI 不冻结)
- **■ 停止**: 设 stop flag，下一个步骤/循环边界生效
- **F8 全局热键**: 最快停止方式，无论当前焦点在哪个窗口
- **状态徽章**: 灰色"未运行" / 绿色脉冲"运行中" / 灰色"已结束(code=N)"

---

## 打包发布

`build.py` 一条命令出可分发的可执行文件。

### 命令

```bash
# 当前平台一把出
uv run python build.py make-all

# 单独控制
uv run python build.py make-exe    # Windows .exe (需在 Windows 上跑)
uv run python build.py make-app    # macOS .app  (需在 macOS 上跑)
uv run python build.py make-dmg    # macOS .dmg  (需先有 .app)

# 清理
uv run python build.py clean       # 删 build/ dist/ *.spec
```

### 产物

| 命令 | 输出 | 说明 |
|---|---|---|
| `make-exe` (Win) | `dist/THB.exe` | 单文件，约 63 MB |
| `make-app` (Mac) | `dist/THB.app` | App Bundle |
| `make-dmg` (Mac) | `dist/THB.dmg` | 压缩磁盘镜像，含 Applications 快捷方式 |

### 用户数据策略

`config.json` / `image/` / `debug/` 自动放在**可执行文件同级目录**:

- **Windows**: 双击 `THB.exe` 后，同目录生成 `config.json` / `image/` / `debug/`
- **macOS**: `THB.app` 旁边生成 (建议把 .app 放专用文件夹再用，不要直接扔 `/Applications`)
- **开发模式**: 项目源码目录

用户可随时编辑配置或替换模板图，无需重新打包。

### 打包步骤

**Windows**:
```cmd
git clone <repo>
cd THB
uv sync
uv run python build.py make-exe
:: 产物: dist\THB.exe
```

**macOS**:
```bash
git clone <repo>
cd THB
uv sync
uv run python build.py make-all
# 出 dist/THB.app + dist/THB.dmg
```

### 已知限制

| 问题 | 解决 |
|---|---|
| macOS 首次启动询问"屏幕录制"+"辅助功能"权限 | 系统设置 → 隐私与安全性 → 勾选 |
| 未签名 .app 提示"已损坏" | 终端跑 `xattr -cr /path/to/THB.app`，或右键 → 打开 |
| Windows .exe 被 Defender 误报 | 加入白名单；正式发布需买代码签名证书 |
| 跨平台必须各自打包 | Windows 上才能出 .exe，Mac 上才能出 .app |
| Linux `keyboard` 库需 root | `sudo uv run python gui.py` 或放弃 F8 热键 (其他停止方式仍可用) |

---

## 常见问题排查

### Q: 启动后一直"未找到"，置信度很低 (< 0.5)？

**1. 模板尺寸不对** — 最常见原因
- 模板图分辨率可能与屏幕实际显示不匹配
- 解决: 多尺度匹配已自动尝试多级缩放，看日志里 `scale=` 是哪个值命中
- 治本: 重截一张和实际显示同尺寸的图

**2. 目标根本不在屏幕上**
- 把 `debug` 改成 `true` → 跑一轮 → 看 `debug/match_xxx.png` 里绿框圈的是啥

**3. 阈值过严**
- `match_threshold` 调到 0.6 或更低
- 或调整 `scales` 缩放系数加/减级数

### Q: macOS 报"未授权辅助功能"？

系统设置 → 隐私与安全性 → 辅助功能 + 屏幕录制 → 勾选 终端 (开发态) 或 THB.app (打包后)

### Q: 多显示器时坐标偏了？

确认 `scan_all_monitors: true`。脚本会自动换算副屏 → 全局逻辑坐标。

### Q: F8 热键不生效？

- 确认已安装 `keyboard` 库 (`uv sync` 会自动装)
- **Linux**: `keyboard` 库需要 root 权限，启动日志会显示 `[警告] 注册 F8 失败`
- 仍可使用鼠标甩左上角 / Ctrl+C / GUI 停止按钮

### Q: 想跑无人值守 (没 GUI)？

直接用 CLI: `uv run python main.py`，读 `config.json`。

### Q: 怎么紧急停止？

任选其一 (推荐 F8):
- **按 F8** — 全局热键，最快
- GUI: 点 **■ 停止** 按钮
- CLI: Ctrl+C
- **任何模式**: 把鼠标快速甩到屏幕**左上角**，触发 pyautogui FAILSAFE 立即抛异常退出

### Q: 中文路径报错？

代码已用 `np.fromfile + cv2.imdecode` 兼容。如还报错，开 `debug: true` 看具体异常。

### Q: 怎么知道总共要跑多久？

启动时日志会算: `流程: N 步 × 内循环 M × 外循环 K ≈ 至少 XXXs (不含间歇)`。外循环=0 时显示 `外循环=无限`。

### Q: outer_loops 设 0 是什么效果？

无限循环，永不自动停止。只能通过 F8 / GUI 停止按钮 / Ctrl+C / 鼠标甩左上角手动停止。

### Q: max_clicks 怎么用？

设 0 (默认) = 不限次数，每步跑满 duration 秒。设正数 N = 该步点击 N 次后立即提前结束（不再等 duration 耗尽），适合"点到即止"的场景。

---

## 开发说明

### 模块设计

- **`main.py` 不依赖 `gui.py`** — CLI 可独立跑
- **`gui.py` import `main` 复用引擎** — 单一事实源
- **`gui.html` 独立前端** — 纯 HTML/CSS/JS，通过 `window.pywebview.api.*` 与 Python 桥接
- **`Config` 数据类** 用 `@dataclass`，`validate()` 返回错误列表
- **日志可注入**: `make_logger(sink)` — CLI 用 stdout，GUI 用 queue

### 添加新配置项

1. `main.py` 的 `Config` dataclass 加字段 + 默认值
2. (可选) `Config.validate()` 加校验规则
3. `gui.html` 的 JS 中 `applyConfig()` / `gatherConfig()` 加对应字段读写
4. `gui.py` 的 `Api.save_config()` 加类型安全转换

### 路径策略

`main.py` 的 `_user_data_dir()`:

- `sys.frozen` 假 → 开发: `__file__` 同级
- `sys.frozen` 真 → PyInstaller 打包态:
  - macOS `.app`: 跳出 `Contents/MacOS/` 到 .app **外面**
  - 其他: `sys.executable` 同级

### 测试

目前无自动化测试。手动:
```bash
# CLI 跑短流程 (改 config.json 让 duration=2)
uv run python main.py

# GUI 流程
uv run python gui.py

# 打包烟雾测试
uv run python build.py make-all
./dist/THB.app/Contents/MacOS/THB   # 看启动是否成功
```

---

## 许可证

MIT

---

## 致谢

- [OpenCV](https://opencv.org/) — 图像匹配
- [pyautogui](https://github.com/asweigart/pyautogui) — 跨平台鼠标模拟
- [mss](https://github.com/BoboTiG/python-mss) — 高速截屏
- [pywebview](https://pywebview.flowrl.com/) — 轻量 GUI 框架
- [keyboard](https://github.com/boppreh/keyboard) — 全局热键
- [PyInstaller](https://pyinstaller.org/) — 打包

---

## 联系/贡献

提 Issue / PR 欢迎。
