# 第三方许可与源码

Chandler's Calendar 自有源码以 MIT 许可分发。以下组件按各自的许可使用。

| 随包组件 | 对应来源 |
| --- | --- |
| Qt 6.8.3 | [官方对应源码归档](https://download.qt.io/archive/qt/6.8/6.8.3/single/) |
| PySide6 Essentials 和 Shiboken 6.8.3 | [Qt for Python 官方对应源码](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.8.3-src/) |
| lunar-python 1.4.9 | [PyPI 版本和源码分发](https://pypi.org/project/lunar-python/1.4.9/) |
| Python 3.12 | [Python 源码与许可](https://www.python.org/downloads/source/)；随包附 Python 许可副本 |
| PyInstaller 6.22.3 启动器 | [对应版本源码与启动器许可](https://github.com/pyinstaller/pyinstaller/tree/v6.22.3) |

随包的 Qt、PySide6 与 Shiboken 使用开源 LGPLv3 许可选项，版权属于各自的贡献者。安装目录包含 LGPLv3 与 GPLv3 许可文本。运行库以独立文件放在 `_internal`，可以在退出程序后替换为接口兼容的修改版本。项目许可证对为调试这类库的修改而进行的逆向工程没有额外限制。 [Qt LGPL 分发说明](https://www.qt.io/development/open-source-lgpl-obligations)
