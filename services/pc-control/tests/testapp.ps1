# A small window with known fields and buttons, for tests that need a real app.
param([string]$Focus = "text", [string]$Out = "")
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$form = New-Object Windows.Forms.Form -Property @{ Text = "Nano test app"; Width = 420; Height = 260; StartPosition = "CenterScreen" }
$text = New-Object Windows.Forms.TextBox -Property @{ AccessibleName = "ข้อความ"; Left = 20; Top = 20; Width = 360; Multiline = $true; Height = 50; AcceptsReturn = $true; AcceptsTab = $true }
$pass = New-Object Windows.Forms.TextBox -Property @{ AccessibleName = "รหัสผ่าน"; Left = 20; Top = 85; Width = 360; UseSystemPasswordChar = $true }
$send = New-Object Windows.Forms.Button -Property @{ Text = "ส่ง"; Left = 20; Top = 130 }
$delete = New-Object Windows.Forms.Button -Property @{ Text = "ลบ"; Left = 120; Top = 130 }
$icon = New-Object Windows.Forms.Button -Property @{ Text = ""; Left = 220; Top = 130; Width = 40 }
$form.Controls.AddRange(@($text, $pass, $send, $delete, $icon))
if ($Out) {
    $save = { [IO.File]::WriteAllText($Out, $text.Text + "`0" + $pass.Text, (New-Object Text.UTF8Encoding $false)) }
    $text.Add_TextChanged($save); $pass.Add_TextChanged($save)
}
$form.Add_Shown({ @{ text = $text; password = $pass; button = $send }[$Focus].Select() })
[Windows.Forms.Application]::Run($form)
