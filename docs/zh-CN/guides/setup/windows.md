# Windows 安装与启动

[English](../../../guides/setup/windows.md)

[安装与接入](../getting-started.md) · [用户文档](../../index.md)

## 便携版本

以下步骤适用于 v0.5.0 及后续版本。

自动安装 ComfyUI + Anima 需要 **8 GB 独立显存、16 GB 内存**。首次资源下载约 **7.8 GB**，包含 ComfyUI、生图模型、词库和推荐模型。引导会在下载前检查硬件及磁盘空间，并显示下载和启动进度。NVIDIA 安装与出图已验证。

1. 解压便携包，双击 `Pictide.exe`。
2. 首次启动时确认数据保存位置，按引导准备生图服务。还没有服务？选择安装 **ComfyUI + Anima Turbo v1.1** 即可。
3. 等待准备完成，浏览器会自动打开。跟随应用内引导，开始漫游。

使用 ↑/↓ 选择，Enter 确认，Esc 返回。目录路径可在同一界面输入和编辑；下载与服务启动会刷新当前画面，详细日志仍可从托盘菜单查看。

安装推荐模型后，生图服务和工作流会自动配置好。使用已有服务时，见[生图服务接入说明](../getting-started.md)。

关闭网页后，Pictide 会继续在系统托盘运行。右键托盘图标可重新打开、查看日志或退出；退出也会停止由 Pictide 启动的 ComfyUI。

<details>
<summary>本地安装要求与数据位置</summary>

引导会在下载前展示模型许可。硬件不满足或无法检测时，可[连接已有生图服务](../getting-started.md)。AMD、Intel 和 CPU 尚未实测。

图片、偏好及下载的生图资源保存在首次启动时选择的目录，默认是程序旁的 `data/`。选择程序目录之外的位置，删除程序时也能保留这些数据。

</details>

<details>
<summary>重新准备与终端启动</summary>

保留 `Pictide.exe` 与 `_internal/` 在同一目录。在便携包目录打开 PowerShell：

- 重新打开准备引导：先退出 Pictide，再运行 `.\Pictide.exe --setup`。更换目录后，旧数据留在原处，不会自动迁移。
- 使用终端运行：`.\Pictide.exe --cli`，按 Ctrl+C 停止。

`--cli` 与 `--no-browser` 默认跳过准备引导，需要时加上 `--setup`。

</details>

## 局域网访问

程序运行后，可通过 localhost 网页在「设置 → 通用」中开启「局域网访问」，手机扫描显示的二维码即可。详见[局域网访问](../access.md)。

希望启动时直接开放时，在便携包目录打开 PowerShell，运行以下命令。

```powershell
.\Pictide.exe --lan
```

手机连接同一个局域网，打开启动日志中的局域网地址；通过托盘菜单「查看日志」可以找到日志。Windows 网络需设为可信的「专用网络」。连接被防火墙拦截时，在管理员 PowerShell 放行：

```powershell
New-NetFirewallRule -Name 'Pictide-LAN-8189' -DisplayName 'Pictide LAN (8189)' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8189 -Profile Private -RemoteAddress LocalSubnet
```

使用其他端口时同步修改规则。手机主屏幕安装见[局域网与主屏幕应用](../access.md)。

## 端口与数据目录

需要换端口或把数据放到其他磁盘时，在便携包目录运行：

```powershell
.\Pictide.exe --port 8191 --data-dir 'E:\PictideData'
```

## 从源码准备

先按[Windows 源码准备](../../dev/setup/windows.md#从源码准备)安装环境并构建前端，再在项目目录运行 `.\start.cmd`。

源码启动器的参数使用 `-Lan`、`-Port` 和 `-DataDir`，例如 `.\start.cmd -Lan -Port 8191 -DataDir 'E:\PictideData'`；加 `-Cli` 保留终端。构建发行包见[开发文档](../../dev/setup/windows.md#构建便携包)。

## 更新

在解压后的便携包目录运行。`--check-updates` 只检查；`--update` 显式请求兼容版本的下载、安装与重启，不会自动更新。

```shell
Pictide.exe --check-updates
Pictide.exe --update
```

请先保存编辑并等待生图任务结束。无法直接安装时，通过 [GitHub Releases](https://github.com/Lykr/pictide/releases) 手动更新；应用内操作见[通用设置](../settings.md#通用设置)。
