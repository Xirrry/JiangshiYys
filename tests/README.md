# 启动器 Python 测试

在项目根目录用 Python 3.12 分别运行脚本。每条命令启动一个独立进程，避免多个脚本共用模拟对象和模块状态。

```powershell
python -B tests/test_desktop_api.py
python -B tests/test_launch_requests.py
python -B tests/test_minimized_arrangement.py
python -B tests/test_startup_placement.py
python -B tests/test_window_width_rounding.py
```

- 新测试通过 `from _project import ROOT` 定位项目根目录。测试数据放在 `ROOT / "test-results"` 下的独立目录或临时目录，避免读取正式账号配置。
- 部分脚本在导入时就执行测试，有的需要 Windows 桌面、额外组件或相邻的日常助手源码。按需单独执行。自动检查范围见 [Windows checks](../.github/workflows/checks.yml)。
- 前端测试仍在 `frontend/`，界面及发布工具测试仍在 `release_tools/`。构建步骤见 [BUILDING.md](../BUILDING.md)。
