# Echo: the text of the document in the foreground window (a browser page, a PDF,
# a Word document) through UI Automation, the way a screen reader gets it.
param([int]$Max = 400000)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type @"
using System; using System.Runtime.InteropServices;
public static class EchoFG { [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow(); }
"@
$A = [System.Windows.Automation.AutomationElement]
$win = $A::FromHandle([EchoFG]::GetForegroundWindow())
$cond = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::Document)
$doc = $win.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $cond)
"TITLE: " + $win.Current.Name
if (-not $doc) { "NO_DOCUMENT"; exit 0 }
$tp = $null
if ($doc.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$tp)) {
  $text = $tp.DocumentRange.GetText($Max)
  $text
  # The words beside a radio button or a tick box belong to the control, not to the page's text: a quiz page read as
  # its question alone (2026-12-22). What the fields hold is told too; a password field never.
  if ($text.Length -lt 40000) {
    $CT = [System.Windows.Automation.ControlType]
    $kinds = @($CT::RadioButton, $CT::CheckBox, $CT::Edit, $CT::ComboBox, $CT::Spinner, $CT::Slider | ForEach-Object { New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, $_) })
    $or = New-Object System.Windows.Automation.OrCondition($kinds + (New-Object System.Windows.Automation.PropertyCondition($A::IsTogglePatternAvailableProperty, $true)))
    $RanP = [System.Windows.Automation.RangeValuePattern]
    $c = New-Object System.Windows.Automation.CacheRequest
    $ValP = [System.Windows.Automation.ValuePattern]; $TogP = [System.Windows.Automation.TogglePattern]; $SelP = [System.Windows.Automation.SelectionItemPattern]
    foreach ($x in $A::NameProperty, $A::ControlTypeProperty, $A::IsPasswordProperty, $A::IsOffscreenProperty, $ValP::ValueProperty, $TogP::ToggleStateProperty, $RanP::ValueProperty, $SelP::IsSelectedProperty) { $c.Add($x) }
    $scope = $c.Activate()
    $all = $doc.FindAll([System.Windows.Automation.TreeScope]::Descendants, $or)
    $scope.Dispose()
    if ($all.Count) { "FORM_FIELDS" }
    $n = 0
    foreach ($e in $all) {
      if ($n++ -ge 80) { "and more fields"; break }
      $name = ($e.Cached.Name -replace "\s+", " ").Trim(); $type = $e.Cached.ControlType
      if ($name.Length -gt 120) { $name = $name.Substring(0, 120) }
      if ($type -eq $CT::RadioButton) { "choice: $name" + $(if ($e.GetCachedPropertyValue($SelP::IsSelectedProperty) -eq $true) { " (chosen)" }) }
      elseif ($type -eq $CT::Spinner -or $type -eq $CT::Slider) { "field: $name = $($e.GetCachedPropertyValue($RanP::ValueProperty))" }
      elseif ($type -eq $CT::Button) { "switch: $name" + $(if ("$($e.GetCachedPropertyValue($TogP::ToggleStateProperty))" -eq "On") { " (on)" } else { " (off)" }) }
      elseif ($type -eq $CT::CheckBox) { "tick box: $name" + $(if ("$($e.GetCachedPropertyValue($TogP::ToggleStateProperty))" -eq "On") { " (ticked)" } else { " (not ticked)" }) }
      elseif ($e.Cached.IsPassword) { "field: $name (password)" }
      else { $v = "$($e.GetCachedPropertyValue($ValP::ValueProperty))" -replace "\s+", " "; if ($v.Length -gt 120) { $v = $v.Substring(0, 120) }; "field: $name = " + $(if ($v) { $v } else { "(empty)" }) }
    }
  }
} else { "NO_TEXT" }
