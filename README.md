# Chandler's Calendar

Windows 11 桌面月历。右键日期添加日程、待办或 Markdown 笔记，左侧跟踪未完成待办和截止日期。月历支持农历、节气、多日事项、标签与归档。在已验证的 Windows 11 桌面环境中，Wallpaper Engine 播放时可用 `Win + D` 返回桌面并操作月历。

## 安装和使用

在 [GitHub Releases](https://github.com/rookiehcb/chandlers-calendar/releases) 下载 Windows 11 x64 Setup。首次安装可以选择目录，默认使用 `%LocalAppData%\Programs\ChandlersCalendar`。安装包包含运行时。该版本安装包未使用 Authenticode 签名。

- 默认用 `Ctrl + Alt + L` 将月历带到前台。可在设置中改绑，也可关闭登录自启动。
- 右键日期添加事项。笔记由 Windows 的 Markdown 默认应用打开。
- 点击主窗口关闭按钮可收起到托盘。双击托盘图标恢复，从托盘菜单选择「退出」可结束程序。
- 事项和设置保存在安装目录的 `data`，每日备份默认位于同目录的 `Backups`。卸载保留这两个目录。
- 从原型迁移时，打开「设置 → 管理备份与迁移 → 迁移旧数据」，选旧程序目录或其 `data` 文件夹。当前数据在替换前会先备份，来源文件保留原样。
- 内置中国大陆节假日和调休表覆盖 2026–2027 年。

## 从源码运行或打包

在 Windows 11 x64 上安装 64 位 Python 3.12。从仓库目录执行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

安装 Inno Setup 后可构建 Setup。将 `-Compiler` 指向本机的 `ISCC.exe`：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\build.ps1 -Python .\.venv\Scripts\python.exe -Compiler 'C:\Program Files\Inno Setup 7\ISCC.exe'
```

产物写入 `dist`。测试专用身份可通过 `-TestBuild` 使用，避免与发布版共用安装和自启动标识。

## 许可证与后续计划

项目源码采用 [MIT](LICENSE)。安装包中的依赖许可和对应源码见 [第三方声明](THIRD-PARTY-NOTICES.md)。[后续计划](ROADMAP.md) 记述从当前版本范围中推迟的功能。
