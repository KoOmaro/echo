# Echo: two things a screen reader can do in the window in front that a mouse does badly: select exact words, and bring an
# item into view that lies further down a page or list. Used by pagetext.ps1 -Serve (pageact.py asks). Nothing is pressed,
# typed or changed here. Each answer is one line: "ok|no", then fields with tabs between them.
$EP = [System.Windows.Automation.Text.TextPatternRangeEndpoint]
$CH = [System.Windows.Automation.Text.TextUnit]::Character
$DOWN = [System.Windows.Automation.TreeScope]::Descendants
$CTL = [System.Windows.Automation.ControlType]
$TextP = [System.Windows.Automation.TextPattern]::Pattern
function New-Cond($Prop, $Value) { New-Object System.Windows.Automation.PropertyCondition($Prop, $Value) }
function Get-TextOf($El) { $p = $null; if ($El -and $El.TryGetCurrentPattern($TextP, [ref]$p)) { $p } }

# The words in the box that has the keyboard first, then in the page or document, then in any other text box.
function Select-Words([IntPtr]$Front, $Ask) {
  $win = $A::FromHandle($Front)
  $places = @()
  $has = $A::FocusedElement
  if ($has -and $has.Current.ProcessId -eq $win.Current.ProcessId -and $has.Current.ControlType -ne $CTL::Document) { $places += $has }
  $places += @($win.FindAll($DOWN, (New-Cond $A::ControlTypeProperty $CTL::Document)) | Where-Object { -not $_.Current.IsOffscreen })
  $places += @($win.FindAll($DOWN, (New-Cond $A::ControlTypeProperty $CTL::Edit)) | Where-Object { -not $_.Current.IsOffscreen -and -not $_.Current.IsPassword } | Select-Object -First 20)
  $any = $false
  foreach ($how in 'None', 'IgnoreCase') {
    foreach ($el in $places) {
      if ($el.Current.IsPassword -or -not ($tp = Get-TextOf $el)) { continue }
      $any = $true
      $found = [regex]::Matches($tp.DocumentRange.GetText(400000), $Ask.find, $how)
      if ($found.Count -lt $Ask.nth) { continue }
      $m = $found[$Ask.nth - 1]
      # FindText is some letters off in Chromium, one for each line before the words: count them instead.
      $r = $tp.DocumentRange.Clone()
      $r.MoveEndpointByRange($EP::End, $r, $EP::Start)
      if ($m.Index) { [void]$r.Move($CH, $m.Index) }
      [void]$r.MoveEndpointByUnit($EP::End, $CH, $m.Length)
      $over = $r.GetText(-1).Length - $m.Length
      if ($over -gt 0) { [void]$r.MoveEndpointByUnit($EP::End, $CH, - $over) }
      # A text box inside the page needs the keyboard too, or the next key goes to the page.
      $walk = [System.Windows.Automation.TreeWalker]::ControlViewWalker
      for ($e = $r.GetEnclosingElement(); $e -and $e.Current.ControlType -ne $CTL::Document -and $e.Current.ControlType -ne $CTL::Window; $e = $walk.GetParent($e)) {
        if ($e.Current.IsKeyboardFocusable -and (Get-TextOf $e)) { if (-not $e.Current.HasKeyboardFocus) { $e.SetFocus() }; break }
      }
      $r.Select()
      try { $r.ScrollIntoView($true) } catch { }
      $got = ''
      foreach ($i in 1..8) {
        $got = (@($tp.GetSelection()) | ForEach-Object { $_.GetText(400000) }) -join ''
        if ($got -match '^\s*(?:' + $Ask.find + ')\s*$') { break }
        Start-Sleep -Milliseconds 40
      }
      $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($got))
      return "ok`t$($found.Count)`t$b64"
    }
  }
  if ($any) { "no`tmissing" } else { "no`tnotext" }
}

function Get-Scroller($El) {
  $walk = [System.Windows.Automation.TreeWalker]::ControlViewWalker
  for ($e = $El; $e; $e = $walk.GetParent($e)) {
    $p = $null
    if ($e.TryGetCurrentPattern([System.Windows.Automation.ScrollPattern]::Pattern, [ref]$p) -and $p.Current.VerticallyScrollable) { return $e }
  }
}

# "ok here" it is on screen already; "ok shown" it was brought into view; "no missing"; "no many N" which one is not clear.
function Show-Named([IntPtr]$Front, $Ask) {
  $win = $A::FromHandle($Front)
  $c = New-Object System.Windows.Automation.CacheRequest
  foreach ($x in $A::NameProperty, $A::ControlTypeProperty, $A::IsOffscreenProperty, $A::BoundingRectangleProperty) { $c.Add($x) }
  $scope = $c.Activate()
  $named = @($Ask.names | ForEach-Object { New-Object System.Windows.Automation.PropertyCondition($A::NameProperty, $_, [System.Windows.Automation.PropertyConditionFlags]::IgnoreCase) })
  $cond = if ($named.Count -gt 1) { New-Object System.Windows.Automation.OrCondition($named) } else { $named[0] }
  $all = @($win.FindAll($DOWN, $cond) | Where-Object { $_.Cached.BoundingRectangle.Width -gt 0 -and $_.Cached.BoundingRectangle.Height -gt 0 })
  $scope.Dispose()
  if (-not $all.Count) { return "no`tmissing" }
  if ($all | Where-Object { -not $_.Cached.IsOffscreen }) { return "ok`there" }
  # A link and the words in it are one thing.
  $first = $all[0].Cached.BoundingRectangle
  $else = @($all | Where-Object { $q = $_.Cached.BoundingRectangle; -not ($first.Contains($q) -or $q.Contains($first)) })
  if ($else.Count) { return "no`tmany`t$($else.Count + 1)" }
  $p = $null
  if (-not $all[0].TryGetCurrentPattern([System.Windows.Automation.ScrollItemPattern]::Pattern, [ref]$p)) { return "no`tfixed" }
  $p.ScrollIntoView()
  foreach ($i in 1..10) { if (-not $all[0].Current.IsOffscreen) { return "ok`tshown" }; Start-Sleep -Milliseconds 30 }
  "no`thidden"
}

# How many wheel notches the list around this item is high (a notch is 100 pixels at 100 %).
function Get-Notches([IntPtr]$Front, $Ask) {
  $win = $A::FromHandle($Front)
  $el = $win.FindFirst($DOWN, (New-Object System.Windows.Automation.AndCondition((New-Object System.Windows.Automation.PropertyCondition($A::NameProperty, $Ask.names[0], [System.Windows.Automation.PropertyConditionFlags]::IgnoreCase)), (New-Cond $A::IsOffscreenProperty $false))))
  $box = if ($el) { Get-Scroller $el }
  if (-not $box) { return "no`tmissing" }
  "ok`t$([math]::Round($box.Current.BoundingRectangle.Height / [EchoFG]::GetDpiForWindow($Front) * 0.96, 2).ToString([cultureinfo]::InvariantCulture))"
}

# Every part on screen that scrolls this way, a field each: left, top, right, bottom in ten-thousandths of the window, 1 for
# a page and 0 for a list or pane, how many pixels it can still go that way, how many it goes in all.
function Get-Areas([IntPtr]$Front, $Ask) {
  $win = $A::FromHandle($Front)
  $S = [System.Windows.Automation.ScrollPattern]
  $side = $Ask.way -in 'left', 'right'
  if ($side) { $can = $S::HorizontallyScrollableProperty; $at = $S::HorizontalScrollPercentProperty; $view = $S::HorizontalViewSizeProperty }
  else { $can = $S::VerticallyScrollableProperty; $at = $S::VerticalScrollPercentProperty; $view = $S::VerticalViewSizeProperty }
  $c = New-Object System.Windows.Automation.CacheRequest
  foreach ($x in $A::ControlTypeProperty, $A::IsOffscreenProperty, $A::BoundingRectangleProperty, $can, $at, $view) { $c.Add($x) }
  $box = $win.Current.BoundingRectangle
  $Rect = $box.GetType()
  $scope = $c.Activate()
  $all = $win.FindAll([System.Windows.Automation.TreeScope]::Subtree, (New-Cond $A::IsScrollPatternAvailableProperty $true))
  $scope.Dispose()
  $said = @('ok')
  foreach ($e in $all) {
    if ($e.Cached.IsOffscreen -or $e.GetCachedPropertyValue($can) -ne $true) { continue }
    $r = $e.Cached.BoundingRectangle
    $q = $Rect::Intersect($r, $box)
    if ($q.IsEmpty -or $q.Width -lt 1 -or $q.Height -lt 1) { continue }
    $p = [double]$e.GetCachedPropertyValue($at); $v = [double]$e.GetCachedPropertyValue($view)
    $long = if ($side) { $r.Width } else { $r.Height }
    # Without a size of the view only the ends are known.
    $whole = if ($v -gt 0 -and $v -lt 100) { $long * (100 / $v - 1) } else { 1000 }
    if ($p -lt 0) { $p = 0 }
    $left = $whole * $(if ($Ask.way -in 'down', 'right') { 100 - $p } else { $p }) / 100
    $n = @((($q.Left - $box.Left) / $box.Width), (($q.Top - $box.Top) / $box.Height), (($q.Right - $box.Left) / $box.Width), (($q.Bottom - $box.Top) / $box.Height)) | ForEach-Object { [int]($_ * 10000) }
    $said += "$($n -join ' ') $([int]($e.Cached.ControlType -eq $CTL::Document)) $([int][math]::Min($left, 1000000)) $([int][math]::Min($whole, 1000000))"
    if ($said.Count -gt 40) { break }
  }
  $said -join "`t"
}

function Invoke-Act([IntPtr]$Front, [string]$Asked) {
  try {
    $ask = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Asked)) | ConvertFrom-Json
    if ([long]$Front -ne [long]$ask.window) { return "no`twindow" }
    switch ($ask.do) {
      'select' { Select-Words $Front $ask }
      'show' { Show-Named $Front $ask }
      'notches' { Get-Notches $Front $ask }
      'areas' { Get-Areas $Front $ask }
    }
  } catch { "no`terror`t$($_.Exception.GetType().Name)" }
}
