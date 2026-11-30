# Single-player input isolation

The v0.10.8 global XInput adapters only checked the selected campaign mode on the keyboard/mouse plus controller path. Shared-keyboard mode fell through to its synthetic XInput state and directional right-stick dodge mapper in Single Player too. Selecting Single Player already clears the mode flag, so the input adapters now use that flag for all configurations. The four XInput entry points retain the game's original API targets outside Local Co-op.

The x86 fixture reproduced an absent port being reported as a connected pad by the original v0.10.8 patch, then verified all four patched calls, native argument and stack behavior, synthetic input in Local Co-op, and native calls again after leaving Local Co-op. The existing modifier-chord and dodge fixtures passed on both rebuilt v0.10.9 candidate executables. No key settings migration is needed. Both candidate archives retain the Dirty Docks and water rescue changes.
