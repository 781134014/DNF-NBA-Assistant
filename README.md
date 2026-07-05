# DNF NBA 图色助手

DNF「NBA 投篮」小游戏的图色识别 + 自动按键辅助工具。

通过屏幕截图实时识别进度条上的**白色竖线**与**绿色区域**，
当白线扫入绿色区域的瞬间自动按下空格，实现「完美投篮」。

> 🙏 本项目 **Fork / 改自** [PhysicalWorldDo/DNF-NBA-Assistant](https://github.com/PhysicalWorldDo/DNF-NBA-Assistant)，
> 在原项目基础上重写了图色识别与命中判定逻辑。感谢原作者的开源工作。

> ⚠️ 本项目仅供个人学习与技术研究使用。使用任何游戏辅助工具都可能违反游戏用户协议，
> 存在封号风险，请自行承担后果。请勿用于任何商业或作弊牟利用途。


## 功能特性

- 🎯 实时图色识别：每帧定位绿色区域的列范围与白线所在列
- ⚡ 高频检测：适配白线「越来越快」的多轮玩法
- 🖱️ 自动框选检测区域（F11）
- 🟢 界面实时显示 W / G / SPC 三个状态指示灯，便于调试
- ⏱️ 命中冷却，避免连按误触

## 环境要求

- Windows 10 / 11
- Python 3.8+
- 依赖库：

```bash
pip install numpy mss pillow
```

> `pillow` 仅 `debug_colors.py` 需要，主程序只需 `numpy` 和 `mss`。

## 使用方法

1. **以管理员身份**运行（DNF 反作弊会拦截非管理员的按键注入，程序会自动请求提权）：

   ```bash
   python dnfnba.py
   ```

2. 按 **F11** 框选进度条检测区域（框住整条白线轨道 + 绿色区域）。
3. 按 **F9** 开始 / 停止；**F10** 暂停 / 恢复。
4. 运行时观察界面指示灯：
   - `W` 亮 = 检测到白线
   - `G` 亮 = 检测到绿色区域
   - `SPC` 闪 = 已发送空格

## 参数调节

所有可调参数集中在 `dnfnba.py` 顶部的配置区，可按需微调：

| 参数 | 说明 |
|------|------|
| `WHITE_MIN` / `WHITE_MAX_DIFF` | 白色竖线识别阈值 |
| `GREEN_R_MIN` ~ `GREEN_B_MAX` | 绿色区域识别阈值 |
| `LEAD_COLS` | 提前量（补偿延迟；按早了调小，按晚了调大） |
| `HIT_COOLDOWN_MS` | 命中后冷却时间（毫秒） |
| `MIN_GREEN_PIXELS` / `MIN_WHITE_PIXELS` | 防噪最小像素数 |

不同分辨率 / 缩放下颜色可能有差异，可运行 `debug_colors.py` 采样当前区域颜色再校准阈值：

```bash
python debug_colors.py
```

## 文件说明

| 文件 | 说明 |
|------|------|
| `dnfnba.py` | 主程序（GUI + 检测引擎） |
| `debug_colors.py` | 颜色采样调试工具 |
| `settings.json` | 本地框选坐标（每台机器不同，已被 .gitignore 忽略） |

## 致谢 / Credits

- 原项目：[PhysicalWorldDo/DNF-NBA-Assistant](https://github.com/PhysicalWorldDo/DNF-NBA-Assistant)
- 本仓库在其基础上重写了图色识别与命中判定逻辑。

## License

[MIT](./LICENSE)

> 注：本项目的许可证以原项目为准。若原项目已声明许可证，请遵循其条款；
> 本仓库对**修改部分**采用 MIT 授权，并保留对原作者的署名。

