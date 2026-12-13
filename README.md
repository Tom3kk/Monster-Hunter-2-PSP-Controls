# Monster Hunter Dos  — PSP Controls Patch

A controls-only modification for **Monster Hunter 2 (Dos)** (`SLPM_662.80`) designed to be patched on top of the **BREAK ARTS English Patch** ISO.

It ports only the PSP-style button/control remapping from [MH2Plus](https://github.com/GReinoso96/MH2Plus), with **all** non-control changes removed:
- **Included:** Weapon attack/combo remapping (`asm/controls/*.asm`), right-stick camera (`camera.asm`), chat/map button remapping (`ChatQuest.asm`), and helper functions (`ElfFuncs.asm`).
- **Excluded:** Motion value / skill rebalances (`plMV.asm`, `skillRebalance.asm`), MH2Plus English text patches (`asm/msg/eng/*`), and non-button QoL changes (including `Crouch Continuous Gathering`).

## Applying the Patch (Noob mode)

1. Obtain a Monster Hunter 2 ISO already patched with the **BREAK ARTS English Patch** (!!this mod has NOT been tested on unpatched versions!!).
2. Open **Delta Patcher** / **xdeltaUI** (or run `xdelta.exe`):
   - **Patch:** `MH2_BreakArts_ControlsOnly.xdelta`
   - **Source file:** `Your game.iso`
   - **Output file:** e.g. `Monster Hunter 2.iso`
   ```powershell
   xdelta.exe -d -s "Monster Hunter 2 (English).iso" "MH2_BreakArts_ControlsOnly.xdelta" "Monster Hunter 2 (English - Controls).iso"
   ```

## Building from Source (Review / Development)

No copyrighted game files are included in this repository.

1. Place your extracted Break Arts files (`SLPM_662.80` and `DATA.BIN`) in `../Unpacked MH2/` (relative to this folder, or pass `<input_dir> <output_dir>` to `patch_mh2.py`).
2. Run the standalone Python MIPS R5900 assembler & patcher:
   ```powershell
   python patch_mh2.py
   ```
   This assembles `asm/` and writes patched `SLPM_662.80` and `DATA.BIN` into `../Patched MH2/`.
3. To build an `.iso` `.xdelta` patch, place your Break Arts `.iso` as `../Monster Hunter 2 (English).iso` and `xdelta.exe` in `../`, then run:
   ```powershell
   python build_iso_xdelta.py
   ```

## Credits
- Original control remapping assembly patches by [GReinoso96/MH2Plus](https://github.com/GReinoso96/MH2Plus).
