# Source and build notes · v0.10.10

[中文说明](#源码与构建说明) · [Installation and LAN setup](../README.md)

## Reproducing the original-game package

Run these commands in the repository root with Python 3.12. Use a clean, supported Steam game directory for the first command. The second command uses a new destination and only packages the committed inputs.

```powershell
py -3.12 build.py --game-dir "C:\SteamLibrary\steamapps\common\Shank 2"
py -3.12 build.py --package-only --out dist-repack
py -3.12 -B -m unittest discover -s tests
```

The first build checks the original game files and applies the patch recipe to a copy in memory. Both build modes check payload hashes, regenerate `patch/SHA256SUMS.txt` and write the original-game release ZIP. Neither changes the game folder. The offline tests exercise the virtual adapter policy, discovery, manual address entry and room selection with simulated network interfaces.

| Reference input or output | SHA-256 |
| --- | --- |
| Original Steam `bin/shank2.exe` | `3cd7aeb0d9f135dc82c4bba491463ecb85fec9aa33b9189ab2cee5160dd045d3` |
| Reconstructed gameplay executable | `35a546c4186a8b440440e5ac5cba28fed0140cdfd4dcc5729361bd607ce9daeb` |
| `Shank2-v0.10.10-MOD.zip` with Python 3.12.10 and zlib 1.3.1 | `400f7a494dcaa2b5399f19accf84454773d7b6b35f1d497f5dc14b9b7b766df4` |

## Layout

- [Release inputs](release-v0.10.10-mod/) contain the installer, uninstaller, archive guide, UI files, game data changes and executable patch recipe for the original-game MOD.
- [Steam launcher source](release-v0.10.10-mod/source/SteamEntry385.cs) corresponds to the packaged entry program. [Steam.pyw](release-v0.10.10-mod/patch/payload/CampaignCoop/Steam.pyw) checks the installed files and starts the campaign service.
- [LAN modules](release-v0.10.10-mod/patch/payload/CampaignCoop/patch/) handle room discovery, adapters, sessions, player state, cutscenes and checkpoint synchronization. The included Windows runtime runs them without a separate Python installation.
- [Earlier development scripts](history/) and older release folders document previous milestones. Some of those scripts use local tools and intermediate data.

The reproducible command uses the checked-in launcher, runtime, native patch recipe and UI assets as inputs. Recompiling each of these from scratch and building the Chinese packages are outside its scope. The installer creates the gameplay executable locally from the player's original Steam file. Original Steam executables, Steam DLLs, saves and gameplay test tools are excluded.

---

# 源码与构建说明

在仓库根目录使用 Python 3.12 运行上方命令。第一条需要未修改的 Steam 游戏目录，校验游戏文件后在内存中重建程序。第二条只使用仓库内的发行资源，写入新目录。两种方式都会校验资源、生成包内校验清单并输出原版 MOD 压缩包，均不会修改游戏目录。第三条使用模拟网卡测试房间发现、手动输入地址和连接逻辑。

- [当前版本](release-v0.10.10-mod/)包含安装工具、启动入口源码、联机代码、运行库、界面资源和程序补丁配方。
- [联机模块](release-v0.10.10-mod/patch/payload/CampaignCoop/patch/)包含建房、搜房、网卡识别、选人、剧情和检查点同步等逻辑。
- [历史脚本](history/)与旧版发行目录保留了之前的开发记录，部分脚本依赖本地工具和中间文件。

构建命令使用已提交的启动程序、运行库、程序补丁配方和界面资源，范围为复现原版 MOD 发行包。逐项从头编译上述输入及制作汉化包需要另外的流程。安装器使用玩家自己的 Steam 原件生成游戏程序。发行包不包含 Steam 原游戏程序、Steam DLL、个人存档或玩法测试辅助。参考环境与 SHA-256 见上表。
