# Freefall · Windows 中文预演

从 GitHub 下载的是源码，请先按下方的[构建步骤](#来源与构建)生成中文入口。已有便携版可直接打开目录中的 **FreefallPreview.exe**，保留「模拟桌面」，点击「开始预演」。右侧会列出移动指针、点击和输入的计划，以及 Windows 客户端返回的鼠标、按键和 Unicode 事件。这个入口只运行 `dry-run`，不会点击或输入，运行时不需要管理员权限、系统 Python 或 API 密钥。

## 怎么试

| 想验证什么 | 操作 | 能看到什么 |
| --- | --- | --- |
| 客户端是否正常 | 模拟桌面 → 演示流程 | 内置的 1280 × 800 测试图和三步固定计划 |
| Windows 键位和中文 | 选择「放大」或「中文输入」 | `control+=` 或 `unicode 10 chars`。也可以输入「缩小」「撤销」「向上滚动」「输入 你好」 |
| 指定应用的真实画面和控件 | 打开一个空白记事本，选择「指定应用」，填 `notepad`，选「放大」，开始预演后确认共享 | 目标画面的尺寸、返回的控件数量和按键计划。记事本不会真的放大 |
| 自由提问 | 可选。勾选 Ollama，填写已安装的本机视觉模型名，例如 `qwen3-vl:4b`，输入「描述画面并指出搜索框的位置」 | 右侧显示模型回复及其提出的计划。支持的快捷指令仍可由本地规则直接处理 |

离线演示使用固定脚本，快捷指令使用规则。只有选择视觉模型后才能让模型分析图片。Ollama 需自行安装并先准备好模型，本包不下载模型。运行前会检查本机服务和视觉能力，检查失败会在截屏前停止。可先用模拟图试模型。

**共享范围**　模拟桌面使用测试图片。指定应用按进程名选择最靠前的可见实例，可能包括这个实例的多个窗口。请先关闭含敏感内容的窗口。同一个应用有多个实例时，先把目标实例切到前面。使用过程中保持窗口可见，跨显示器移动后请重新预演。Windows Terminal 和 ApplicationFrameHost 不允许作为目标。

**数据和停止方式**　每次访问真实应用或使用 Ollama 前都会询问。拒绝即取消。预演只启动临时的本机服务，客户端验证服务身份，退出时清理临时授权。默认关闭麦克风、云服务和会话日志。选择 Ollama 后，画面、控件文字和指令可能发给本机 `127.0.0.1:11434`，请确认服务可信且不会向外转发。控件过滤无法遮住所有画面中的敏感文字，指令也会出现在客户端进程参数中。不要输入密钥或密码。可点「停止预演」，真实应用模式下还可连按两次 Esc。系统提权窗口可能阻止快捷键。

**入口区别**　目录内的 `freefall.cmd` 是上游的原始入口，有自己的模型配置和共享策略，默认捕获范围是主屏幕。要用这里的受限预演，请打开 `FreefallPreview.exe`。

## Windows 适配建议

沿用现有 Rust 客户端与 Python 服务。Rust 客户端已经使用 Windows.Graphics.Capture、UI Automation 和窗口消息。中文界面负责收集任务和确认范围，Python 通过原有的会话协议读取计划及客户端回执，保留上游安全检查。源码见 [Windows 客户端](https://github.com/walidboulanouar/freefall/tree/8fc22dd0255aebf05d1aa777dd2920ebdcdd472a/clients/windows) 和 [运行模式限制](https://github.com/walidboulanouar/freefall/blob/8fc22dd0255aebf05d1aa777dd2920ebdcdd472a/clients/core/src/runner.rs)。

1. 下一步优先做可视化选窗，显示实际绑定的进程、窗口范围和会话状态。随后增加逐项确认和停止按钮，再开放指定应用的后台操作。上游的无界面客户端会拒绝需要确认的操作。`type #N` 会把内容追加到已有值后，替换文本需要单独设计。
2. 语音可沿用现有协议和转写服务，给 Windows 客户端补上按住说话、麦克风状态、语音结束事件与回复播放。托盘和悬浮提示可以独立开发。
3. 保持 Drive 关闭。直接接管键鼠前还需明确授权、验证用户接管与按键释放，覆盖混合 DPI、多显示器、管理员窗口等情形。预演界面不提供真实输入开关。

## 已验证的边界

在 Windows x64 上，已用专用测试窗验证单应用截取、UI Automation 和后台执行。测试获得 469 × 267 的 JPEG 与 5 个可见控件，控件表未包含测试密码值。独立的上游客户端测试向普通输入框追加「你好 Windows」并触发测试按钮，测试程序核对了最终文本和按钮事件。测试只操作自建窗口。

中文入口已跑通模拟桌面、真实测试窗预演、停止和拒绝授权分支。Ollama 使用模拟服务验证了图片上传格式、流式回复和不可用模型的拦截。真实模型识别、任意第三方应用兼容性、语音、Drive 和完整的上游 CI 未验证。

若遇到 `0x80070005`，先在正常登录的 Windows 桌面直接启动预演。此次受限沙箱中的捕获能力查询返回拒绝访问，普通会话查询返回支持且实际截取成功。其他机器仍可能受系统策略或驱动影响。

## 来源与构建

基础文件来自 [上游 v0.3.0](https://github.com/walidboulanouar/freefall/releases/tag/v0.3.0) 的 `Freefall-windows-x64.msi`，保留原许可证。该 MSI 的 SHA-256 为 `3d8e58fe9de50db96f83176f8855cac56ed002b3a0c885660820832f03c96da9`。上游安装包和本地编译的预览程序都未签名。此中文预演是独立扩展，便携目录无需安装或更改 PATH。

源码在 `clients/windows/preview` 中。中文入口复用上游的客户端和内嵌 Python。先准备一个可写的运行目录，其中应包含 `bin\freefall-windows.exe` 和 `brain\python\python.exe`。若已安装上游 v0.3.0 且还没有便携副本，可在仓库根目录用 PowerShell 复制整个安装目录。已有便携目录可跳过复制步骤。

```powershell
if (-not (Test-Path -LiteralPath ..\Freefall-Windows)) {
    Copy-Item -LiteralPath "$env:ProgramFiles\Freefall" -Destination ..\Freefall-Windows -Recurse
}
```

在仓库根目录运行以下命令。编译使用 Windows 的 64 位 .NET Framework 编译器，只更新中文入口及其 Python 脚本。离线测试使用模拟桌面和本机模拟服务。

```powershell
.\clients\windows\preview\build.ps1 -Destination ..\Freefall-Windows
..\Freefall-Windows\brain\python\python.exe -I -B -X utf8 .\clients\windows\preview\smoke.py
```

也可在便携目录内运行 `.\brain\python\python.exe -I -B -X utf8 .\preview.py`，直接完成一次离线模拟。
