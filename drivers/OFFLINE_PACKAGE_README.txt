定向按键控制器离线分发包

内容：
1. GameControl.exe：必须通过 Windows UAC 管理员授权后启动。
2. drivers\packages\FakerInput_Setup_0.1.1_x64.msi：FakerInput v0.1.1 x64 官方安装包。
3. drivers\packages\Interception.zip：Interception v1.0.1 官方发布包。

建议直接运行 GameControl.exe：
- 选择 FakerInput 或 Interception 发送模式。
- 当程序提示缺少驱动时，确认安装。
- 程序会校验内置离线包，并启动对应的厂商安装程序。
- Interception 安装后，程序会把 x64 interception.dll 保存到当前用户的 AppData\Local\GameControl 目录。

驱动安装会修改 Windows 系统环境，可能要求重启。请只在获得目标系统授权时安装并使用。
