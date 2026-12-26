# Shank 2 Campaign Co-op v0.10.10 | Steam | Original game

## Install

1. Close Shank 2. Extract the entire ZIP to a folder outside the Steam game. Keep this installer for updates and removal.
2. Run **Install.cmd**. Confirm the original Shank 2 folder containing bin, data and data-pc. Click **Install** and then **Verify**.
3. Start **Shank 2** from your Steam library. No separate launcher, Python installation, or Steam launch option is required.

If you previously configured Steam to open the separate R38 edition, remove **only** its old pythonw.exe / R38.pyw launch command in Properties → General. Keep any unrelated options. This installation uses the game's native saves, display settings and controls. Previous separate copies and their saves remain separate.

The previous original-game MOD can be upgraded in place. To switch between the original and Chinese editions, remove the previous edition first. Keep the .shank2-patch backups. After Steam verifies game files, run Install again if necessary.

## LAN play with friends

Install v0.10.10 on both PCs. Use a different Steam account on each. The original and Simplified Chinese MOD editions can play together.

1. On the same LAN, go straight to step 2. For friends in different locations we recommend [Radmin VPN](https://www.radmin-vpn.com/). The host clicks **Create network** and sets a name and password. The guest clicks **Join network** and enters the same details. Check that both computers are online in that network.
2. In **Campaign Mode → LAN Co-op**, the host chooses **Create Room** and **Normal** or **Hard**. The guest chooses **Join Room**. Click the host's address. If discovery finds no room, paste the host's Radmin VPN IPv4 address into the address box after about three seconds.
3. The host selects a chapter. Both players choose a character and equipment, then ready up. The host selects **Begin**.

This version fixes missing character and Ready updates and processes delayed inputs in order. During a short interruption, an active LAN match can wait up to 12 seconds for input. Real-world Radmin VPN play still needs confirmation.

## Play

- **Campaign Mode → Local Co-op** supports a shared keyboard, two controllers, or keyboard and mouse plus a controller. Close the game to change the local bindings and HUD layout with Coop-Key-Settings.cmd in the game folder.
- Use F6 to regroup in LAN co-op. Interact to revive your teammate. If both players fall, the host decides whether to retry. Both players confirm the next chapter.
- Discovery uses UDP 42142 and gameplay uses TCP 42142.
- Single Player and Survival Mode remain available.

## Remove

Close Shank 2 and run **Uninstall.cmd** from this package. Select the Steam game directory. Original files are restored from .shank2-patch. Save files and personal bindings are left alone.

## Files

Steam opens the supplied entry program in bin/shank2.exe. It starts the campaign service under CampaignCoop and waits for the game. The installer builds bin/shank2-story-coop.exe from your verified original game executable. The entry source is in source/SteamEntry385.cs. The package contains no original game executable or Steam DLLs.

Project  https://github.com/callpiu/Shank2-Campaign-coop