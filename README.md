# Shank 2 Campaign Co-op

[简体中文](#中文说明) · [Download v0.10.10](https://github.com/callpiu/Shank2-Campaign-coop/releases/tag/v0.10.10) · [Local co-op video](https://www.youtube.com/watch?v=dzQFujrUBms)

Play the campaign together on one screen or on two Windows PCs. Both **Local Co-op** and **LAN Co-op** are in **Campaign Mode**. Single Player and Survival Mode keep their own menus.

## Downloads

Choose **one** ZIP per PC. The two MOD editions can play together. For a Chinese co-op installation, use MOD-CHS on its own.

| Download | What you get | Installer |
| --- | --- | --- |
| [Shank2-v0.10.10-MOD.zip](https://github.com/callpiu/Shank2-Campaign-coop/releases/download/v0.10.10/Shank2-v0.10.10-MOD.zip) | Local and LAN campaign co-op for the original game | `Install.cmd` |
| [Shank2-v0.10.10-MOD-CHS.zip](https://github.com/callpiu/Shank2-Campaign-coop/releases/download/v0.10.10/Shank2-v0.10.10-MOD-CHS.zip) | Both co-op modes with optimized Simplified Chinese localization | `安装.cmd` |
| [Shank2-v0.10.10-CHS.zip](https://github.com/callpiu/Shank2-Campaign-coop/releases/download/v0.10.10/Shank2-v0.10.10-CHS.zip) | Simplified Chinese text, UI and subtitled cutscenes only | `安装.cmd` |

## Installation

1. Install the Steam version of Shank 2 on Windows. Close the game. In Steam, right-click the game and choose **Manage → Browse local files**. Keep the folder containing `bin`, `data` and `data-pc` open.
2. Extract the **entire ZIP** to a separate folder outside the game. Keep `patch` next to the installer. Run the installer listed above.
3. Paste or browse to the Steam game folder from step 1. Select **Install**, then **Verify**. The installer updates that game folder in place and backs up the originals under `.shank2-patch`.
4. Press **Play** in Steam. No extra launch command or separate Python installation is needed. The MOD uses your Steam game's saves, display settings and controls.

**Upgrade or uninstall.** Close the game. To update the same edition, run its new installer and choose Install. To change editions, remove the old one first with its manager or `Uninstall.cmd` / `卸载.cmd`. Keep the backup folder. Users of the earlier standalone test copy should clear only the old `pythonw.exe … R38.pyw` launch command. Saves from that copy stay separate.

## LAN co-op

Each player needs a Steam copy on a separate PC, a different Steam account and one of the two MOD packages. Update **both PCs** to v0.10.10. If you are on the same LAN, go straight to step 2.

1. **Playing from different locations?** We recommend [Radmin VPN](https://www.radmin-vpn.com/). Install it on both PCs. The host selects **Create network**, sets a network name and password, and shares those details privately. The guest selects **Join network** and enters them. Confirm that both PCs appear online. [Official setup guide](https://www.radmin-vpn.com/help/)
2. **Host** — In Shank 2, open **Campaign Mode → LAN Co-op → Create Room**. Choose **Normal** or **Hard**. The host controls 1P. To change difficulty, create a new room.
3. **Guest** — Open **Campaign Mode → LAN Co-op → Join Room**. Select the host's room. If no room appears after about three seconds, paste the **host's IPv4 address** into the address box and choose **Join Room**. When using Radmin VPN, copy the address displayed beside the host's computer in Radmin VPN. The guest controls 2P.
4. The host selects a chapter. Both players choose a character and equipment and ready up. The host presses **Begin**. At the results screen, both players confirm to continue.

**If you cannot find a room**, check the network name, version and host address. Connect the VPN before opening the room browser. Discovery uses UDP 42142 and the session uses TCP 42142. Use a trusted network. If prompted by Windows Firewall, allow the game and its bundled networking component on the network you trust. The LAN menu supports local IPv4 and detected Radmin VPN adapters. There is no need to invite through Steam.

## Playing together

- **Local Co-op** supports a shared keyboard, two XInput controllers, or keyboard and mouse for 1P with a controller for 2P. F6 recalls 2P to 1P. F7 toggles the shared camera zoom.
- **LAN Co-op** gives each player their own camera and supports switching between keyboard/mouse and controller. F6 regroups the players. When a scripted scene locks the camera, a player left behind can be brought forward.
- Choose from 17 characters. Check their health and damage modifiers on the selection screen. Use **Change Loadout** in the pause menu to change equipment. A character change restarts the checkpoint.
- Approach a downed teammate and interact to revive them. A terrain death can bring them back within reach. In LAN play the host confirms the retry if both players fall. Either player can use **Restart Checkpoint** from the pause menu.

### Local keyboard defaults

Close the game and run `Coop-Key-Settings.cmd` in the game folder to set the input mode, HUD layout and bindings. Hold Ctrl, Shift or Alt with a main key to bind a chord. Save, then launch through Steam. Single Player keeps its native controls and directional dodge.

| Action | 1P | 2P · NumLock on |
| --- | --- | --- |
| Move | W A S D | Arrow keys |
| Jump | Space | Numpad 0 |
| Light / heavy | J / K | Numpad 1 / 2 |
| Ranged / interact | L | Numpad 3 |
| Grapple | O | Numpad 6 |
| Dodge left / right | Z / C | Numpad 8 / 9 |

## Changes in v0.10.10

- Added LAN play alongside local co-op with eight selectable campaign chapters, two difficulties, synchronized host cutscene skips and checkpoint retries.
- Fixed character and Ready updates getting stuck. Retrying preserves scores and collected Rebel Intel and refills each player's throwables to three.
- Delayed LAN inputs are processed in order. A connected match can wait up to 12 seconds for input. This helps with short interruptions during in-game scenes.
- Updated both Chinese packages to restore the Rebel Intel pickup banner and medal panels on campaign and Survival results screens. The standalone translation now uses the same version as the MOD.

**Testing status.** Room selection, cross-language play and delayed packets were checked locally. Radmin VPN adapter tests used simulated interfaces. The latest bridge-scene timeout change and remote Radmin VPN play still need two-PC confirmation. If a problem occurs, save `%LOCALAPPDATA%\Shank2-Campaign-Coop\logs\last-start.txt` before restarting. Redact personal information before sharing.

## Build the MOD for the original game

With Python 3.12, run the following in the repository root against a supported, unmodified Steam copy.

```powershell
py -3.12 build.py --game-dir "C:\SteamLibrary\steamapps\common\Shank 2"
```

The build verifies the game files, reconstructs the patched executable in memory, checks its SHA-256 and writes `dist/Shank2-v0.10.10-MOD.zip`. It leaves the game folder unchanged. Use `--out` with a fresh directory for another build. To package the tracked inputs without checking an installation, run `py -3.12 build.py --package-only`. See [source and build notes](source/README.md) for the scope and reference checksum.

The Chinese translation and subtitles are based on the 3DM patches. Cutscene audio was remixed with TIGER-DnR to emphasize dialogue. Results vary by scene.

---

# 中文说明

[下载 v0.10.10](https://github.com/callpiu/Shank2-Campaign-coop/releases/tag/v0.10.10) · [本地双人演示](https://www.youtube.com/watch?v=dzQFujrUBms)

《闪克 2》战役双人 MOD 支持一台电脑同屏合作，也支持两台电脑各自操作。在「战役模式」里选择「本地双人」或「LAN 双人」。单人战役和生存模式保留原有入口。

## 选择下载包

每台电脑**三选一**。原版 MOD 与汉化整合版可以互联。想用中文玩双人战役，直接选整合包即可。

| 下载文件 | 内容 | 安装程序 |
| --- | --- | --- |
| [Shank2-v0.10.10-MOD.zip](https://github.com/callpiu/Shank2-Campaign-coop/releases/download/v0.10.10/Shank2-v0.10.10-MOD.zip) | 原版战役双人 MOD，含本地和局域网双人 | `Install.cmd` |
| [Shank2-v0.10.10-MOD-CHS.zip](https://github.com/callpiu/Shank2-Campaign-coop/releases/download/v0.10.10/Shank2-v0.10.10-MOD-CHS.zip) | 战役双人 MOD 与优化简体中文汉化整合包 | `安装.cmd` |
| [Shank2-v0.10.10-CHS.zip](https://github.com/callpiu/Shank2-Campaign-coop/releases/download/v0.10.10/Shank2-v0.10.10-CHS.zip) | 纯汉化包，含中文文本、界面和字幕过场，无双人功能 | `安装.cmd` |

## 安装与升级

1. 在 Windows 上安装 Steam 版《闪克 2》并退出游戏。在 Steam 库右键游戏，选择「管理 → 浏览本地文件」，找到包含 `bin`、`data` 和 `data-pc` 的游戏根目录。
2. 将一个 ZIP **完整解压到游戏目录以外的新文件夹**。保留安装程序旁边的 `patch` 文件夹，双击表中对应的安装程序。
3. 在管理器里粘贴或浏览选择第 1 步的游戏根目录，点「安装」，完成后点「校验」。安装器会直接更新 Steam 原游戏目录，并将原件备份到 `.shank2-patch`。
4. 在 Steam 库点「开始游戏」。无需额外安装 Python 或填写启动参数。游戏沿用原存档、分辨率、全屏和键位设置。

**同类型升级**时退出游戏，用新安装包直接安装即可。纯汉化 v0.10.6 用户也可以直接升级。**切换包类型**时先用旧版管理器卸载，或运行旧包里的 `Uninstall.cmd` 或 `卸载.cmd`。请保留游戏目录内的备份。以前用过独立测试副本的玩家，请在 Steam 启动选项中只移除旧的 `pythonw.exe … R38.pyw` 命令。独立副本的存档不会自动导入。

## 局域网双人

两台电脑分别登录不同的 Steam 账号，各自安装游戏和任一双人 MOD 包。建议双方都更新到 **v0.10.10**。同一个路由器下的玩家可以直接从第 2 步开始。

1. **异地联机推荐使用 [Radmin VPN](https://www.radmin-vpn.com/)**。两边安装并打开软件。房主点「创建网络」，设置网络名和密码，私下发给好友。好友点「加入网络」，输入相同的网络名和密码。确认双方在同一网络里显示在线。[官方设置指南](https://www.radmin-vpn.com/help/)
2. **房主**进入「战役模式 → LAN 双人 → 建立房间」，选择「普通」或「困难」。建房者为 1P。要改难度时请重新建房。
3. **客机**进入「战役模式 → LAN 双人 → 加入房间」，点击搜到的房主地址。如果约 3 秒后还没搜到，就在弹出的地址框中粘贴**房主的 IPv4 地址**，再点「加入房间」。使用 Radmin VPN 时，复制软件里房主电脑旁显示的地址。加入者为 2P。
4. 房主选关，双方各自选人、配装并就绪，最后由房主点「开始」。结算页双方确认后进入下一关。

**搜不到房间时**，先确认两边网络名称、游戏版本和房主地址。先连好虚拟局域网，再进入游戏建房或搜房。搜房使用 UDP 42142，联机使用 TCP 42142。若 Windows 防火墙弹出提示，请只在可信网络上允许游戏及其内置联机组件。支持内网 IPv4 和系统识别到的 Radmin VPN 虚拟网卡，无需发送 Steam 邀请。

## 双人玩法

- **本地双人**支持共用键盘、两个 XInput 手柄，或 1P 键鼠加 2P 手柄。F6 将 2P 召回 1P 身边，F7 切换双人镜头缩放。
- **局域网双人**各自跟随自己的角色，可随时切换键鼠和手柄。F6 快速集合。剧情锁定镜头时，落后的队友可以自动跟上。
- 可选 17 名角色，选人页显示生命值、伤害等属性变化。暂停时可以更换装备，确认更换角色后会从检查点重试。
- 队友倒地后，靠近并按互动键救援。地形致死时，倒地角色会移到方便救援的位置。局域网双方都倒地时由房主确认重试。平时任一方都可在暂停菜单选择「从检查点重试」。

### 本地共用键盘默认键位

退出游戏，在游戏根目录运行 `Coop-Key-Settings.cmd`，可设置输入模式、血条横排或竖排和键位。绑定组合键时按住 Ctrl、Shift 或 Alt 再按主键。保存后从 Steam 重新启动。单人战役沿用原游戏键位，闪避方向由移动方向决定。

| 操作 | 1P | 2P（开启 NumLock） |
| --- | --- | --- |
| 移动 | W A S D | 方向键 |
| 跳跃 | 空格 | 小键盘 0 |
| 轻攻击 / 重武器 | J / K | 小键盘 1 / 2 |
| 远程攻击 / 互动 | L | 小键盘 3 |
| 抓取 | O | 小键盘 6 |
| 左闪避 / 右闪避 | Z / C | 小键盘 8 / 9 |

## v0.10.10 更新说明

- 在本地双人基础上新增局域网战役，支持八关选关、两种难度、房主跳过过场时客机同步跳过，以及双方同步重试。
- 修复双方有时只能看到自己换人和就绪的问题。重试保留分数和已收集情报，两人的投掷物各补至 3 枚。
- 延迟到达的联机输入按顺序处理。连接仍在时最多等待 12 秒，减少即时演算剧情期间因短暂延迟掉线的情况。
- 汉化整合包和纯汉化包均恢复叛军情报拾取提示及战役、生存结算奖章栏。纯汉化包版本号同步到 v0.10.10。

**测试范围**包括本机双开选人、原版与汉化版互联、模拟延迟和 Radmin VPN 网卡模拟测试。新版第一关桥边燃气管剧情、Radmin VPN 异地双机仍待实测。反馈问题时请在重启前保留 `%LOCALAPPDATA%\Shank2-Campaign-Coop\logs\last-start.txt`，分享前遮住个人信息。

## 构建原版 MOD

安装 Python 3.12，在仓库根目录运行以下命令。路径指向未修改的 Steam 游戏目录。

```powershell
py -3.12 build.py --game-dir "C:\SteamLibrary\steamapps\common\Shank 2"
```

脚本会校验游戏文件，在内存中重建并核对程序，输出 `dist/Shank2-v0.10.10-MOD.zip`，不会改动游戏目录。再次构建可用 `--out` 指定新目录。只打包已提交的资源时可运行 `py -3.12 build.py --package-only`。详见[源码与构建说明](source/README.md)。

汉化文本和过场字幕基于 3DM 汉化补丁。过场音频使用 TIGER-DnR 分离后重新混音以突出对白，效果因场景而异。
