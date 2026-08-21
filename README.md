# 定向按键控制器

一个仅依赖 Python 标准库的 Windows 可视化按键序列工具。它支持窗口消息、标准 Windows 前台输入、FakerInput 虚拟 HID 键盘，以及可选的 Interception 系统级输入。

## 环境

- Windows 10/11
- Python 3.10 或更高版本（安装时需要勾选 `tcl/tk and IDLE`）
- 可选：[FakerInput 驱动](https://github.com/Ryochan7/FakerInput/releases)，仅在使用“虚拟 HID”模式时需要
- 可选：[Interception 驱动与发布包](https://github.com/oblitum/Interception/releases)，仅在使用“Interception”模式时需要

## 启动

在项目目录执行：

```powershell
py -3 main.py
```

也可以使用：

```powershell
python main.py
```

通过 `build_exe.ps1` 生成的 `GameControl.exe` 使用 PyInstaller 的 `--uac-admin` 内嵌 Windows `requireAdministrator` 清单：启动时必须通过 UAC 管理员授权，取消授权则程序不会运行。源码方式启动仍取决于启动 Python 进程时的权限。

## 使用

1. 从窗口下拉列表选择目标，或点击“3 秒后捕获鼠标下窗口”，再把鼠标移动到目标窗口上。
2. 输入按键间隔、次数和间隔轮数，选择“单键”“组合键”或“随机按键组”，点击“添加”，再按提示采集键位。单键模式也支持独立的 `Ctrl`、`Shift`、`Alt`、`Win`；组合键模式需要先按住修饰键再按主键。随机按键组可连续采集多个候选键位；每次 `press` 都会从候选中独立等概率选择一个，允许连续重复。候选共享该组设置的次数、按键间隔和间隔轮数。采集完成后会自动加入表格，再次点击“取消采集”可以退出等待状态。次数填 `-1` 时，该键会持续触发直到手动停止；因此后续键位不会继续执行。
3. 在按键表格中按住鼠标左键拖动行即可调整顺序，也可以继续使用“上移/下移”。
4. 设置序列轮数和轮次间隔。轮数为 `-1` 时会持续执行，直到点击“停止”。“间隔轮数”决定某个按键动作在哪些轮次等待：填 `0` 表示每轮（1、2、3……），填 `1` 表示第 2、4、6……轮，填 `2` 表示第 3、6、9……轮；通用公式为 `round % (N + 1) == 0`。未命中间隔轮数的轮次不等待该动作的间隔。
5. 分别设置“窗口前置”和“焦点注入”，它们独立于发送模式；发送模式可选择普通模式、虚拟 HID 或 Interception。使用“虚拟 HID”前请单独安装 FakerInput 驱动并点击“检测虚拟 HID”；使用“Interception”前请在界面检测并选择要发送到的物理键盘。
6. 点击“开始执行”。有限轮数全部执行完成后会弹出完成提示；目标窗口关闭或句柄失效时，任务会自动停止。

支持的常用键位包括：

- 字母 `A-Z`、数字 `0-9`
- `F1-F24`
- `ENTER`、`SPACE`、`TAB`、`ESC`、`BACKSPACE`、`DELETE`
- `UP`、`DOWN`、`LEFT`、`RIGHT`、`HOME`、`END`、`PAGEUP`、`PAGEDOWN`
- 组合键，例如 `CTRL+1`、`SHIFT+SPACE`、`ALT+F4`
- 中文别名：`空格`、`回车`、`退格`、`删除`、`上`、`下`、`左`、`右`

程序关闭时会把按键序列保存到 `%APPDATA%\GameControl\config.json`，下次打开自动恢复。窗口句柄不会保存，因为 Windows 重启应用后句柄通常会变化。

## 发送模式与限制

- “窗口前置”和“焦点注入”是两个相互独立的开关，与发送模式正交。四种组合如下：

  | 窗口前置 | 焦点注入 | 行为 |
  | --- | --- | --- |
  | 关闭 | 关闭 | 不激活目标窗口，也不设置其键盘焦点 |
  | 开启 | 关闭 | 执行前激活/前置目标窗口，但不设置输入子控件焦点 |
  | 关闭 | 开启 | 不改变前台窗口；仅当目标本来就在前台时，尝试把焦点注入其输入子控件 |
  | 开启 | 开启 | 先激活/前置目标窗口，再把焦点注入其输入子控件 |

- “普通模式”会先按“窗口前置 / 焦点注入”设置完成窗口准备：目标窗口处于前台时使用 Windows `SendInput` 扫描码；不在前台时使用 `WM_KEYDOWN/WM_KEYUP` 定向发送。Windows 无法判断目标程序是否实际处理了窗口消息，因此不会在发送后自动切换传输方式。
- “虚拟 HID”会直接连接已安装的 FakerInput 控制端点，提交标准 HID 键盘报告。它是系统级输入而不是按窗口定向的；执行期间若目标窗口不再位于前台，程序会停止任务。退出、停止或任务完成时会提交全键释放报告，避免修饰键卡住。
- “Interception”通过 Interception 驱动向选定的物理键盘发送系统级输入，不是按窗口定向的；执行期间若目标窗口不再位于前台，程序会停止任务。停止、异常、任务完成或退出时都会释放按键，避免修饰键卡住。程序只使用 `create_context`、`get_hardware_id`、`send` 和 `destroy_context`，不设置过滤器。
- 选择 FakerInput 或 Interception 模式时，程序会先检测对应环境；缺失时才显示安装确认窗。确认后只使用 EXE 内置的官方安装包并启动厂商安装程序，不会联网下载或静默安装。两个安装包都会进行 SHA-256 校验，FakerInput MSI 还会进行签名校验；Interception 安装后会把官方 x64 `interception.dll` 保存到当前用户的 `AppData\\Local\\GameControl` 目录。安装程序提示需要重启时，应重启 Windows 后重新检测。
- 按键间隔和轮次间隔的每次实际等待均在 `max(0, 配置值 - 100)` 到 `配置值 + 100` 毫秒之间随机取值；配置值为毫秒。
- 虚拟 HID 模式支持当前界面中的常规键位、`F1-F12` 和组合键；FakerInput 当前键盘描述符不支持 `F13-F24`，选择这些键位时程序会在启动前提示。
- 普通模式不会隐藏输入来源、绕过反作弊检测或规避安全机制。受保护程序仍可能拒绝标准模拟输入，使用时应遵守目标程序的规则。
- 如果目标程序以管理员身份运行，本工具通常也需要以管理员身份运行，否则 Windows 完整性级别可能阻止消息发送。
- 程序启动时会检查当前是否为管理员身份；如果不是，会弹窗提示可能的权限限制，但仍允许继续运行。

## Interception 驱动与 DLL

Interception 驱动和 `interception.dll` 均随本 EXE 内置的官方 v1.0.1 发布包提供；可通过界面确认后离线安装，或手动安装。当前版本使用 x64 DLL；自动安装会把 DLL 保存到 `%LOCALAPPDATA%\\GameControl\\drivers\\Interception\\v1.0.1\\x64`。也可以通过 `GAMECONTROL_INTERCEPTION_DLL` 指定 DLL 的绝对路径，或将其放在 EXE 所在目录。官方文档见 [Interception README](https://github.com/oblitum/Interception/blob/master/README.md)。

官方 README 标明 Interception 的测试范围为 Windows XP 至 Windows 10；Windows 11、HVCI 及安全软件的兼容性需要在实际设备上验证。Interception 采用双重授权（非商业用途 LGPL、商业许可），商业用途请向作者取得商业许可。

## FakerInput 驱动

本 EXE 内置 [Ryochan7/FakerInput 官方发布页](https://github.com/Ryochan7/FakerInput/releases)的 v0.1.1 x64 MSI；只会在界面取得用户确认后启动，亦可手动安装。程序只使用 FakerInput 公开的 HID 设备协议，不捆绑 DS4Windows 或其 .NET 包装库。

## 测试

```powershell
py -3 -m unittest discover -v
```

## 生成独立 EXE

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

输出文件为 `dist\GameControl.exe`。它包含 Python 运行环境，其他 64 位 Windows 10/11 电脑无需另外安装 Python。
