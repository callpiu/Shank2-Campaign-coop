"""Add chord capture to both versions of the existing settings editor."""


def extend(raw, lang):
    script = raw.decode('utf-8-sig').replace('\r\n', '\n')

    def edit(old, new, count=1):
        nonlocal script
        assert script.count(old) == count, old
        script = script.replace(old, new)

    def tr(english, chinese):
        return f"T '{english}' '{chinese if lang == 'chs' else english}'"

    edit('$script:keys = $defaults.Clone()', '''function Test-KeyCode([int]$Code) {
    $primary = $Code -band 255
    return ($Code -ge 1 -and $Code -le 2046 -and $primary -ge 1 -and $primary -le 254)
}
function Test-BindingConflict([int]$First,[int]$Second) {
    return ($First -eq $Second -or
        (($First -band 255) -eq ($Second -band 255) -and ($First -le 254 -or $Second -le 254)))
}
$script:keys = $defaults.Clone()''')
    edit('$values[$i] -lt 1 -or $values[$i] -gt 254', '!(Test-KeyCode $values[$i])', count=2)
    start = script.index('    protected override bool ProcessCmdKey')
    end = script.index('\n}\n"@', start)
    script = script[:start] + '''    private int pendingModifier;
    private bool multipleModifiers;
    private static bool IsModifier(int code) {
        return (code >= 0x10 && code <= 0x12) || (code >= 0xa0 && code <= 0xa5);
    }
    public static int Encode(Keys keyData) {
        int code = (int)(keyData & Keys.KeyCode);
        if (code < 1 || code > 254 || IsModifier(code)) return 0;
        if ((keyData & Keys.Control) != 0) code |= 0x100;
        if ((keyData & Keys.Shift) != 0) code |= 0x200;
        if ((keyData & Keys.Alt) != 0) code |= 0x400;
        return code;
    }
    private bool CaptureBinding(Keys keyData) {
        int code = (int)(keyData & Keys.KeyCode);
        if (IsModifier(code)) {
            if (pendingModifier != 0 && pendingModifier != code) multipleModifiers = true;
            pendingModifier = code;
            return true;
        }
        int value = Encode(keyData);
        if (value == 0) return false;
        KeyCode = value;
        DialogResult = DialogResult.OK;
        return true;
    }
    protected override bool ProcessCmdKey(ref Message m, Keys keyData) {
        return CaptureBinding(keyData) || base.ProcessCmdKey(ref m, keyData);
    }
    protected override void OnKeyDown(KeyEventArgs e) {
        if (CaptureBinding(e.KeyData)) e.Handled = true;
        else base.OnKeyDown(e);
    }
    protected override void OnKeyUp(KeyEventArgs e) {
        int code = (int)e.KeyCode;
        if (IsModifier(code)) {
            if (pendingModifier == code && !multipleModifiers) {
                KeyCode = code;
                DialogResult = DialogResult.OK;
            }
            if ((e.KeyData & Keys.Modifiers) == Keys.None) {
                pendingModifier = 0;
                multipleModifiers = false;
            }
        }
        base.OnKeyUp(e);
    }''' + script[end:]
    edit('function Key-Name([int]$Code) {', '''function Key-Name([int]$Code) {
    if ($Code -gt 254) {
        $parts = @()
        if ($Code -band 256) { $parts += 'Ctrl' }
        if ($Code -band 512) { $parts += 'Shift' }
        if ($Code -band 1024) { $parts += 'Alt' }
        $parts += (Key-Name ($Code -band 255))
        return ($parts -join '+')
    }''')
    start = script.index('        $msg.Text = T ')
    end = script.index('\n', start)
    script = script[:start] + '        $msg.Text = ' + tr(
        'Press a key, or hold Ctrl, Shift or Alt and press a key. Close this window to cancel.',
        '按一个键，或按住 Ctrl、Shift、Alt 后再按一个主键。关闭窗口可取消。') + script[end:]
    edit('$script:keys[$j] -eq $new', '(Test-BindingConflict $script:keys[$j] $new)')
    edit('$buttons[$Index].Text=Key-Name $new', '''$buttons[$Index].Text=Key-Name $new
        $tips.SetToolTip($buttons[$Index],$buttons[$Index].Text)''')
    edit('$buttons=@{}', "$buttons=@{}\n$tips=[Windows.Forms.ToolTip]::new()")
    edit('$buttons[$j].Text=Key-Name $script:keys[$j]', '''$buttons[$j].Text=Key-Name $script:keys[$j]
        $tips.SetToolTip($buttons[$j],$buttons[$j].Text)''')
    edit('$buttons[$i].Tag=$i', '$buttons[$i].AutoEllipsis=$true\n    $buttons[$i].Tag=$i')
    edit('        $roundTrip=Read-Keys', '''        $chords=$defaults.Clone()
        $chords[5]=[ShankKeyCapture]::Encode([Windows.Forms.Keys]'Control, Shift, J')
        $chords[27]=[ShankKeyCapture]::Encode([Windows.Forms.Keys]'Alt, Z')
        if ($chords[5] -ne 0x34a -or (Key-Name $chords[5]) -ne 'Ctrl+Shift+J' -or
            $chords[27] -ne 0x45a -or (Test-KeyCode 0x100) -or (Test-KeyCode 0x84a)) {
            throw 'Chord capture, labels or validation failed.'
        }
        if ((Read-Keys (Encode-Keys 0 $chords)).Keys[5] -ne 0x34a -or
            (Read-Dodge (Encode-Dodge $chords))[0] -ne 0x45a) {
            throw 'Chord serialization failed.'
        }
        if (!(Test-BindingConflict 0x4a 0x14a) -or (Test-BindingConflict 0x14a 0x24a)) {
            throw 'Chord conflict detection failed.'
        }
        $roundTrip=Read-Keys''')
    edit('} finally { $form.Dispose() }', '} finally { $tips.Dispose(); $form.Dispose() }')
    return script.encode('utf-8-sig')
