param(
    [string]$GamePath = (Split-Path -Parent $PSScriptRoot),
    [switch]$SmokeTest
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$game = [IO.Path]::GetFullPath($GamePath)
$bin = Join-Path $game 'bin'
if (!(Test-Path -LiteralPath (Join-Path $bin 'shank2.exe') -PathType Leaf)) {
    throw "Shank 2 directory not found: $game"
}
$keyPath = Join-Path $bin 'Shank2-Coop-Keys.dat'
$dodgePath = Join-Path $bin 'Shank2-Coop-Dodge.dat'
$languagePath = Join-Path $game 'patch\launcher-settings.json'
$magic = [Text.Encoding]::ASCII.GetBytes('S2K1')
$defaults = [int[]]@(0x41,0x44,0x57,0x53,0x20,0x4a,0x4b,0x4c,0x55,0x49,0x0d,0x51,0x4f,
                    0x25,0x27,0x26,0x28,0x60,0x61,0x62,0x63,0x64,0x65,0x67,0x66,0x75,0x76,
                    0x5a,0x43,0x68,0x69)
function Test-KeyCode([int]$Code) {
    $primary = $Code -band 255
    return ($Code -ge 1 -and $Code -le 2046 -and $primary -ge 1 -and $primary -le 254)
}
function Test-BindingConflict([int]$First,[int]$Second) {
    return ($First -eq $Second -or
        (($First -band 255) -eq ($Second -band 255) -and ($First -le 254 -or $Second -le 254)))
}
$script:keys = $defaults.Clone()
$script:inputMode = 0
$script:hudLayout = 0
$script:language = 'en'
if (Test-Path -LiteralPath $languagePath -PathType Leaf) {
    try {
        $old = Get-Content -LiteralPath $languagePath -Raw | ConvertFrom-Json
        if ($old.language -eq 'zh' -or $old.language -eq 'chs') { $script:language = 'zh' }
    } catch {}
}
function Write-Atomic([string]$Path, [byte[]]$Bytes) {
    $temp = $Path + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
    try {
        [IO.File]::WriteAllBytes($temp,$Bytes)
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temp,$Path,[NullString]::Value) }
        else { [IO.File]::Move($temp,$Path) }
    } finally {
        if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    }
}
function Read-Keys([byte[]]$Raw) {
    if ($Raw.Length -ne 116 -or [Text.Encoding]::ASCII.GetString($Raw,0,4) -cne 'S2K1') { return }
    $mode = [BitConverter]::ToInt32($Raw,4)
    if ($mode -notin 0,1,2,4,5,6) { return }
    $values = [int[]]::new(27)
    for ($i=0; $i -lt $values.Length; $i++) {
        $values[$i] = [BitConverter]::ToInt32($Raw,8+4*$i)
        if (!(Test-KeyCode $values[$i])) { return }
    }
    return @{ Keys=$values; Mode=($mode -band 3); Layout=($mode -shr 2) }
}
function Encode-Keys([int]$Mode,[int[]]$Values,[int]$Layout=0) {
    if ($Mode -notin 0,1,2 -or $Layout -notin 0,1) { throw 'Invalid co-op settings.' }
    $buffer = [byte[]]::new(116)
    $magic.CopyTo($buffer,0)
    [BitConverter]::GetBytes([int]($Mode -bor ($Layout -shl 2))).CopyTo($buffer,4)
    for ($i=0; $i -lt 27; $i++) {
        [BitConverter]::GetBytes($Values[$i]).CopyTo($buffer,8+4*$i)
    }
    return ,$buffer
}
function Read-Dodge([byte[]]$Raw) {
    if ($Raw.Length -ne 20 -or [Text.Encoding]::ASCII.GetString($Raw,0,4) -cne 'S2D1') { return }
    $values = [int[]]::new(4)
    for ($i=0; $i -lt 4; $i++) {
        $values[$i] = [BitConverter]::ToInt32($Raw,4+4*$i)
        if (!(Test-KeyCode $values[$i])) { return }
    }
    return ,$values
}
function Encode-Dodge([int[]]$Values) {
    $buffer = [byte[]]::new(20)
    [Text.Encoding]::ASCII.GetBytes('S2D1').CopyTo($buffer,0)
    for ($i=0; $i -lt 4; $i++) {
        [BitConverter]::GetBytes($Values[27+$i]).CopyTo($buffer,4+4*$i)
    }
    return ,$buffer
}
function Save-Keys([int]$Mode,[int[]]$Values,[int]$Layout=0) {
    $before = if ([IO.File]::Exists($dodgePath)) { [IO.File]::ReadAllBytes($dodgePath) } else { $null }
    Write-Atomic $dodgePath (Encode-Dodge $Values)
    try { Write-Atomic $keyPath (Encode-Keys $Mode $Values $Layout) }
    catch {
        if ($null -eq $before) { [IO.File]::Delete($dodgePath) }
        else { Write-Atomic $dodgePath $before }
        throw
    }
}
if (Test-Path -LiteralPath $keyPath -PathType Leaf) {
    $saved = Read-Keys ([IO.File]::ReadAllBytes($keyPath))
    if ($saved) {
        for ($i=0; $i -lt 27; $i++) { $script:keys[$i]=$saved.Keys[$i] }
        $script:inputMode=$saved.Mode
        $script:hudLayout=$saved.Layout
    }
}
if (Test-Path -LiteralPath $dodgePath -PathType Leaf) {
    $savedDodge = Read-Dodge ([IO.File]::ReadAllBytes($dodgePath))
    if ($savedDodge) { for ($i=0; $i -lt 4; $i++) { $script:keys[27+$i]=$savedDodge[$i] } }
}
Add-Type -ReferencedAssemblies 'System.Windows.Forms.dll','System.Drawing.dll' -TypeDefinition @"
using System.Windows.Forms;
public sealed class ShankKeyCapture : Form {
    public int KeyCode { get; private set; }
    public void AssignMouse(int code) {
        KeyCode = code;
        DialogResult = DialogResult.OK;
    }
    private int pendingModifier;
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
    }
}
"@
$en = @('Move left','Move right','Move up','Move down','Jump / Confirm (A)',
        'Light attack (X)','Heavy weapon (Y)','Ranged / Interact (B)','Right bumper (RB)',
        'Left bumper (LB)','Pause / Confirm','Left trigger (LT)','Grapple (RT)',
        'Recall 2P','Toggle co-op camera','Dodge left (right stick)','Dodge right (right stick)')
$zh = $en
function T([string]$English,[string]$Chinese) {
    if ($script:language -eq 'zh') { return $Chinese }; return $English
}
function Key-Name([int]$Code) {
    if ($Code -gt 254) {
        $parts = @()
        if ($Code -band 256) { $parts += 'Ctrl' }
        if ($Code -band 512) { $parts += 'Shift' }
        if ($Code -band 1024) { $parts += 'Alt' }
        $parts += (Key-Name ($Code -band 255))
        return ($parts -join '+')
    }
    switch ($Code) {
        1 { return (T 'Left click' 'Left click') }
        2 { return (T 'Right click' 'Right click') }
        4 { return (T 'Middle click' 'Middle click') }
    }
    $name = [Enum]::GetName([Windows.Forms.Keys],$Code)
    if ($name -match '^D([0-9])$') { return $Matches[1] }
    if ($name -match '^NumPad([0-9])$') { return "Num $($Matches[1])" }
    if ($name) { return $name }; return ('0x{0:X2}' -f $Code)
}
$form = [Windows.Forms.Form]::new()
$form.StartPosition = 'CenterScreen'
$form.AutoScaleMode = 'Dpi'
$form.ClientSize = [Drawing.Size]::new(680,662)
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.Font = [Drawing.Font]::new('Segoe UI',9)
function Add-Control([string]$Class,[int]$X,[int]$Y,[int]$W,[int]$H) {
    $ctrl = New-Object ('Windows.Forms.'+$Class)
    $ctrl.SetBounds($X,$Y,$W,$H)
    $form.Controls.Add($ctrl)
    return $ctrl
}
$hint = Add-Control 'Label' 18 13 642 44
$inputLabel = Add-Control 'Label' 18 63 92 23
$modeBox = Add-Control 'ComboBox' 118 59 235 25
$modeBox.DropDownStyle = 'DropDownList'
$layoutLabel = Add-Control 'Label' 363 63 65 23
$layoutBox = Add-Control 'ComboBox' 434 59 145 25
$layoutBox.DropDownStyle = 'DropDownList'
$langBox = Add-Control 'ComboBox' 587 59 73 25
$langBox.DropDownStyle = 'DropDownList'
[void]$langBox.Items.AddRange(@('English','English'))
$script:language='en'
$langBox.SelectedIndex=0
$langBox.Visible=$false
$heads = @((Add-Control 'Label' 18 94 300 25),(Add-Control 'Label' 349 94 300 25))
$heads[0].Text='1P'
$heads[1].Text='2P'
$labels=@{}
$buttons=@{}
$tips=[Windows.Forms.ToolTip]::new()
function Edit-Key([int]$Index) {
    $dialog = [ShankKeyCapture]::new()
    try {
        $dialog.Text = T 'Press a key' 'Press a key'
        $dialog.StartPosition='CenterParent'
        $dialog.ClientSize=[Drawing.Size]::new(390,76)
        $dialog.KeyPreview=$true
        $dialog.MinimizeBox=$false
        $dialog.MaximizeBox=$false
        $msg=[Windows.Forms.Label]::new()
        $msg.SetBounds(18,17,355,47)
        $msg.Text = T 'Press a key, or hold Ctrl, Shift or Alt and press a key. Close this window to cancel.' 'Press a key, or hold Ctrl, Shift or Alt and press a key. Close this window to cancel.'
        $dialog.Controls.Add($msg)
        if ($Index -in 5,6,7,8,9,11,12) {
            $dialog.ClientSize=[Drawing.Size]::new(390,111)
            $mouseLabels=@((T 'Left click' 'Left click'),(T 'Right click' 'Right click'),(T 'Middle click' 'Middle click'))
            for ($i=0; $i -lt 3; $i++) {
                $mouse=[Windows.Forms.Button]::new()
                $mouse.SetBounds((18+118*$i),65,110,27)
                $mouse.Text=$mouseLabels[$i]
                $mouse.Tag=1 -shl $i
                $mouse.Add_Click({ param($sender,$eventArgs) $sender.FindForm().AssignMouse([int]$sender.Tag) })
                $dialog.Controls.Add($mouse)
            }
        }
        if ($dialog.ShowDialog($form) -ne 'OK') { return }
        $new=$dialog.KeyCode
        for ($j=0; $j -lt $script:keys.Length; $j++) {
            if ($j -ne $Index -and (Test-BindingConflict $script:keys[$j] $new)) {
                $status.Text = (T 'Key already in use: ' 'Key already in use: ') + (Key-Name $new) + ' / ' + $labels[$j].Text
                return
            }
        }
        $script:keys[$Index]=$new
        $buttons[$Index].Text=Key-Name $new
        $tips.SetToolTip($buttons[$Index],$buttons[$Index].Text)
        $status.Text=T 'Unsaved changes' 'Unsaved changes'
    } finally { $dialog.Dispose() }
}
for ($i=0; $i -lt 31; $i++) {
    if ($i -lt 13) { $x=18; $y=120+26*$i }
    elseif ($i -lt 25) {
        $row=$i-13
        if ($row -ge 10) { $row++ }
        $x=349; $y=120+26*$row
    } elseif ($i -lt 27) { $x=18+331*($i-25); $y=545 }
    else { $x=18+331*[int][Math]::Floor(($i-27)/2); $y=458+26*(($i-27)%2) }
    $labels[$i]=Add-Control 'Label' $x ($y+3) 205 22
    $buttons[$i]=Add-Control 'Button' ($x+208) $y 102 24
    $buttons[$i].AutoEllipsis=$true
    $buttons[$i].Tag=$i
    $buttons[$i].Add_Click({param($sender,$eventArgs) Edit-Key ([int]$sender.Tag)})
}
$common = Add-Control 'Label' 18 517 642 23
$status = Add-Control 'Label' 18 581 642 25
$reset = Add-Control 'Button' 18 614 170 31
$save = Add-Control 'Button' 508 614 152 31
function Update-Text {
    $form.Text=T 'Shank 2 Co-op Controls' 'Shank 2 Co-op Controls'
    $hint.Text=T 'Run shank2-story-coop.exe directly and choose Campaign Mode -> Local Co-op. Save changes here before opening the game.' 'Run shank2-story-coop.exe directly and choose Campaign Mode -> Local Co-op. Save changes here before opening the game.'
    $inputLabel.Text=T 'Input mode' 'Input mode'
    $common.Text=T 'Shared shortcuts (keyboard or controllers)' 'Shared shortcuts (keyboard or controllers)'
    $reset.Text=T 'Restore defaults' 'Restore defaults'
    $save.Text=T 'Save settings' 'Save settings'
    $picked=$modeBox.SelectedIndex
    if ($picked -lt 0) { $picked=$script:inputMode }
    $modeBox.Items.Clear()
    [void]$modeBox.Items.Add((T 'Shared keyboard' 'Shared keyboard'))
    [void]$modeBox.Items.Add((T 'Two XInput controllers' 'Two XInput controllers'))
    [void]$modeBox.Items.Add((T '1P keyboard / mouse + 2P controller' '1P keyboard / mouse + 2P controller'))
    $modeBox.SelectedIndex=$picked
    $layoutLabel.Text=T 'HUD layout' 'HUD layout'
    $layout=$layoutBox.SelectedIndex
    if ($layout -lt 0) { $layout=$script:hudLayout }
    $layoutBox.Items.Clear()
    [void]$layoutBox.Items.Add((T 'Side by side' 'Side by side'))
    [void]$layoutBox.Items.Add((T 'Stacked' 'Stacked'))
    $layoutBox.SelectedIndex=$layout
    $names=if ($script:language -eq 'zh') { $zh } else { $en }
    for ($j=0; $j -lt 31; $j++) {
        $row=if($j -lt 13){$j}elseif($j -lt 23){$j-13}elseif($j -lt 27){$j-12}else{15+(($j-27)%2)}
        $labels[$j].Text=$names[$row]
        $buttons[$j].Text=Key-Name $script:keys[$j]
        $tips.SetToolTip($buttons[$j],$buttons[$j].Text)
    }
}
function Update-Enabled {
    $shared=$modeBox.SelectedIndex -eq 0
    $mixed=$modeBox.SelectedIndex -eq 2
    for ($j=0; $j -lt 25; $j++) { $buttons[$j].Enabled=($shared -or ($mixed -and $j -lt 13)) }
    for ($j=27; $j -lt 31; $j++) { $buttons[$j].Enabled=($shared -or ($mixed -and $j -lt 29)) }
}
$modeBox.Add_SelectedIndexChanged({ Update-Enabled })
$langBox.Add_SelectedIndexChanged({
    $script:language=if ($langBox.SelectedIndex -eq 1) {'zh'} else {'en'}
    $status.Text=''
    Update-Text
    if (!$SmokeTest) {
        try {
            $value=@{format=1;language=$script:language} | ConvertTo-Json -Compress
            Write-Atomic $languagePath ([Text.Encoding]::UTF8.GetBytes($value))
        } catch { $status.Text=$_.Exception.Message }
    }
})
$reset.Add_Click({
    $script:keys=$defaults.Clone()
    Update-Text
    $layoutBox.SelectedIndex=0
    if ($modeBox.SelectedIndex -eq 2) {
        $script:keys[5]=1
        $script:keys[7]=2
        Update-Text
    }
    $status.Text=T 'Defaults restored; save to apply.' 'Defaults restored; save to apply.'
})
$save.Add_Click({
    try {
        if (@($script:keys | Sort-Object -Unique).Count -ne 31) {
            $status.Text=T 'Resolve duplicate keys before saving.' 'Resolve duplicate keys before saving.'
            return
        }
        Save-Keys $modeBox.SelectedIndex $script:keys $layoutBox.SelectedIndex
        $status.Text=T 'Saved. Settings apply the next time the game starts.' 'Saved. Settings apply the next time the game starts.'
    } catch { $status.Text=$_.Exception.Message }
})
Update-Text
Update-Enabled
try {
    if ($SmokeTest) {
        $chords=$defaults.Clone()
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
        $roundTrip=Read-Keys (Encode-Keys 1 $defaults)
        if ($roundTrip.Mode -ne 1 -or ($roundTrip.Keys -join ',') -cne ($defaults[0..26] -join ',')) { throw 'Key serialization failed.' }
        if ($roundTrip.Layout -ne 0) { throw 'Legacy layout default failed.' }
        $mixedKeys=$defaults.Clone()
        $mixedKeys[5]=1; $mixedKeys[7]=2
        $mixed=Read-Keys (Encode-Keys 2 $mixedKeys 1)
        if ($mixed.Mode -ne 2 -or $mixed.Layout -ne 1 -or $mixed.Keys[5] -ne 1 -or $mixed.Keys[7] -ne 2) {
            throw 'Mixed input and layout serialization failed.'
        }
        $dodgeRoundTrip=Read-Dodge (Encode-Dodge $defaults)
        if (($dodgeRoundTrip -join ',') -cne ($defaults[27..30] -join ',')) { throw 'Dodge serialization failed.' }
        $langBox.SelectedIndex=1
        if ($form.Text -notmatch 'Co-op Controls' -or $labels[26].Text -ne 'Toggle co-op camera') { throw 'Language update failed.' }
        if ($labels[27].Text -ne 'Dodge left (right stick)' -or $labels[30].Text -ne 'Dodge right (right stick)') { throw 'Dodge labels failed.' }
        $modeBox.SelectedIndex=1
        if ($buttons[0].Enabled -or $buttons[27].Enabled -or $buttons[30].Enabled -or !$buttons[26].Enabled) { throw 'Controller mode UI failed.' }
        $modeBox.SelectedIndex=2
        if (!$buttons[0].Enabled -or !$buttons[27].Enabled -or $buttons[13].Enabled -or $buttons[30].Enabled -or !$buttons[26].Enabled) {
            throw 'Mixed input binding visibility failed.'
        }
        $layoutBox.SelectedIndex=1
        Update-Text
        if ($layoutBox.SelectedIndex -ne 1 -or $layoutBox.Items.Count -ne 2) { throw 'HUD layout selection failed.' }
        foreach ($index in @(27,28,29,30)) {
            $measure=[Windows.Forms.TextRenderer]::MeasureText($labels[$index].Text,$form.Font)
            if ($measure.Width -gt $labels[$index].Width -or $buttons[$index].Bottom -gt $common.Top) { throw 'Dodge layout failed.' }
        }
        $fixture=Join-Path ([IO.Path]::GetTempPath()) ('Shank2-key-smoke-'+[Guid]::NewGuid().ToString('N')+'.dat')
        try {
            Write-Atomic $fixture (Encode-Keys 0 $defaults)
            $changed=[int[]]$defaults.Clone()
            $changed[0]=0x5a
            Write-Atomic $fixture (Encode-Keys 1 $changed)
            $saved=Read-Keys ([IO.File]::ReadAllBytes($fixture))
            if ($saved.Mode -ne 1 -or $saved.Keys[0] -ne 0x5a) { throw 'Atomic key update failed.' }
        } finally { if ([IO.File]::Exists($fixture)) { [IO.File]::Delete($fixture) } }
        $oldKeyPath=$keyPath; $oldDodgePath=$dodgePath
        $testFolder=Join-Path ([IO.Path]::GetTempPath()) ('Shank2-dodge-save-'+[Guid]::NewGuid().ToString('N'))
        [void][IO.Directory]::CreateDirectory($testFolder)
        try {
            $keyPath=Join-Path $testFolder 'keys.dat'; $dodgePath=Join-Path $testFolder 'dodge.dat'
            Save-Keys 0 $defaults
            $changed=[int[]]$defaults.Clone(); $changed[0]=0x54; $changed[27]=0x70; $changed[30]=0x73
            Save-Keys 1 $changed
            $saved=Read-Keys ([IO.File]::ReadAllBytes($keyPath))
            $savedDodge=Read-Dodge ([IO.File]::ReadAllBytes($dodgePath))
            if ($saved.Mode -ne 1 -or $saved.Keys[0] -ne 0x54 -or $savedDodge[0] -ne 0x70 -or $savedDodge[3] -ne 0x73) { throw 'Combined save failed.' }
            $beforeDodge=[IO.File]::ReadAllBytes($dodgePath)
            $lock=[IO.File]::Open($keyPath,'Open','ReadWrite','None')
            $rejected=$false
            try { try { Save-Keys 0 $defaults } catch { $rejected=$true } }
            finally { $lock.Dispose() }
            if (!$rejected -or ([Convert]::ToBase64String([IO.File]::ReadAllBytes($dodgePath)) -cne [Convert]::ToBase64String($beforeDodge))) { throw 'Combined save rollback failed.' }
            if ((Read-Keys ([IO.File]::ReadAllBytes($keyPath))).Keys[0] -ne 0x54) { throw 'Legacy key changed after failed save.' }
        } finally {
            $keyPath=$oldKeyPath; $dodgePath=$oldDodgePath
            if ([IO.File]::Exists((Join-Path $testFolder 'keys.dat'))) { [IO.File]::Delete((Join-Path $testFolder 'keys.dat')) }
            if ([IO.File]::Exists((Join-Path $testFolder 'dodge.dat'))) { [IO.File]::Delete((Join-Path $testFolder 'dodge.dat')) }
            [IO.Directory]::Delete($testFolder)
        }
        Write-Output 'Settings UI, legacy 27-key preservation and four dodge keys round trip passed.'
    } else { [void]$form.ShowDialog() }
} finally { $tips.Dispose(); $form.Dispose() }

