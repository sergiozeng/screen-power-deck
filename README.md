# 屏幕与待机小助手（Screen Power Deck）

Windows 桌面小工具，集中控制笔记本屏幕熄屏、保持亮屏与系统待机。核心功能基于 Python 标准库（Tkinter + ctypes），仅媒体音频检测可选依赖 `comtypes`。

![主界面](assets/preview_full.png)

## 功能

- **马上熄屏**：向系统广播 `SC_MONITORPOWER` 关闭显示器
- **保持亮屏**：10 分钟 / 30 分钟 / 自定义时长（1~1440 分钟），可选"到时立即熄屏"
- **马上待机**：调用 `SetSuspendState` 进入睡眠
- **媒体保活**：检测到音频播放或全屏媒体时自动保持亮屏，避免看视频/听歌时被自动熄屏
- **空闲状态显示**：读取 Windows 电源计划的空闲熄屏与待机超时，界面实时显示状态与倒计时
- **窗口选项**：置顶、开机自启（写入 `HKCU\...\Run`）、迷你条模式
- 单实例互斥、DPI 感知、深色标题栏

![迷你模式](assets/preview_mini.png)

## 目录结构

```
.
├── start_tool.cmd          # Windows 启动脚本（自动定位 pythonw）
├── screen_power_tool.pyw   # 主程序
├── assets/                 # 界面预览图
├── LICENSE                 # MIT 许可证
└── .gitignore
```

## 环境要求

- Windows 10/11
- Python 3.8+（核心功能无需 `pip install`）
- 可选：`python -m pip install comtypes`，启用 WASAPI 音频检测（未安装时音频保活自动跳过，全屏媒体检测仍有效）

## 使用

双击 `start_tool.cmd` 即可无黑框启动；也可直接运行：

```bat
pythonw screen_power_tool.pyw
```

命令行参数：

| 参数 | 作用 |
|---|---|
| `--mini` | 以迷你条模式启动 |
| `--minimized` | 启动后最小化窗口 |

自启开关在窗口底部；关闭程序不会删除已开启的自启项，需再次点击开关关闭。

## 实现说明

通过 Windows API 实现，不修改系统电源计划：

- `kernel32.SetThreadExecutionState`：保活（阻止系统/显示器休眠）
- `user32.SendNotifyMessageW` + `WM_SYSCOMMAND / SC_MONITORPOWER`：立即熄屏
- `powrprof.SetSuspendState`：立即待机
- 通过 `powercfg /q SCHEME_CURRENT` 读取当前电源计划的空闲熄屏与待机超时

## 许可证

MIT，详见 [LICENSE](LICENSE)。
