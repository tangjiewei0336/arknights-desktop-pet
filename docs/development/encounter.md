# 面对面 · 3D 会客室

会客室由独立项目 Deskpet-Encounter 维护。桌宠仅检测组件并启动独立窗口。普通桌宠的安装、启动及打包都不依赖会客室源码、模型、摄像头或 Node.js。

## 安装与启动

- **Windows x64**　将完整的 `Encounter` 目录放在 `ArknightsDesktopPet.exe` 同级。保留 DLL、`scene` 和 `licenses`，也可以直接双击 `DeskpetEncounter.exe`。
- **macOS 14+**　将 `DeskpetEncounter.app` 放在桌宠应用旁、`~/Applications` 或 `/Applications`。解压后的 `EncounterData` 可以放在应用旁边，也可以在会客室首次运行时选择它。Mac 应用需要本地素材才能显示角色。
- 使用这个版本的桌宠，重新启动后可在右键或托盘菜单选择「3D 会客室」。关闭一个窗口不影响另一个。命令行可运行 `python pet.py --encounter` 或 `python pet.py --encounter --demo`。
- 按 `M` 开声、按 `5` 看双手演示。按 `D` 开启头部跟踪与手势，把一只手放在脸旁停半秒，换侧时自动校准。配对鼠标后按下滚轮锁定牵手，空手前伸摸头。`Esc` 退出手柄。

## 开发与构建

源码方式优先查找同级目录 `../Deskpet-Encounter/dist`，其次查找此仓库的 `dist` 和根目录。完整场景、平台宿主、测试和资源制作说明均在独立项目内。没有独立项目访问权限时，安装上述本地成品即可。

旧版 Windows 构建命令继续可用。将两个项目并排放置，或通过 `DESKPET_ENCOUNTER_PROJECT` 指定可信的独立项目目录。以下命令将本仓库的本地模型、语音及跟踪模型缓存路径传给独立构建器，复制生成的会客室，并额外构建一个带菜单的预览版。

```powershell
.venv\Scripts\python.exe packaging\build-encounter.py --with-pet
```

只构建会客室可省略 `--with-pet`。Mac 版本请在独立项目构建。模型、语音、渲染头像以及面容特征都不进入桌宠仓库。
