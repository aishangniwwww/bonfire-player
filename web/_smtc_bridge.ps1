param(
  [string]$StateUrl = 'http://127.0.0.1:8777/msstate',
  [int]$SleepMs = 900,
  [int]$OwnerPid = 0
)
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$MediaPlayerT = [Windows.Media.Playback.MediaPlayer, Windows, ContentType = WindowsRuntime]
$MediaSourceT = [Windows.Media.Core.MediaSource, Windows, ContentType = WindowsRuntime]

$mp = $MediaPlayerT::new()
$mp.Volume = 0
$mp.AudioCategory = 'Media'
$smtc = $mp.SystemMediaTransportControls
$smtc.IsEnabled = $true
$CmdUrl = $StateUrl -replace 'msstate', 'mscmd'
$btnAction = {
  param($sender, $ev)
  try {
    $cmd = ''
    $name = [string]$ev.Button
    if ($name -eq 'Play') { $cmd = 'play' }
    elseif ($name -eq 'Pause') { $cmd = 'pause' }
    elseif ($name -eq 'PlayPause' -or $name -eq 'Toggle') { $cmd = 'toggle' }
    elseif ($name -eq 'Next') { $cmd = 'next' }
    elseif ($name -eq 'Previous') { $cmd = 'prev' }
    elseif ($name -eq 'Stop') { $cmd = 'stop' }
    if ($cmd -ne '') {
      $body = @{ cmd = $cmd } | ConvertTo-Json
      Invoke-RestMethod -Uri $script:CmdUrl -Method Post -ContentType 'application/json' -Body $body -TimeoutSec 2 | Out-Null
    }
  } catch {}
}

$curSrc = ''
$curTitle = ''
$logPath = Join-Path $env:LOCALAPPDATA 'FilmMusicWindow\bridge.log'
function Log($m) {
  try { "$((Get-Date).ToString('HH:mm:ss')) $m" | Out-File -FilePath $script:logPath -Append -Encoding utf8 } catch {}
}
# 订阅岛仔/系统送来的播放键，转给 Bonfire（页面侧 /mscmd 轮询执行）
try { $smtc.add_ButtonPressed($btnAction); Log 'btn hooked' } catch { Log ('btn hook fail: ' + $_.Exception.Message) }
$lastTs = 0
$tick = 0
while ($true) {
  $st = $null
  try { $st = Invoke-RestMethod -Uri $StateUrl -TimeoutSec 3 } catch { $st = $null }
  if (-not $st) {
    Start-Sleep -Milliseconds $SleepMs
    continue
  }
  try {
    if ($st.ts) { $lastTs = [double]$st.ts } else { $lastTs = [DateTimeOffset]::Now.ToUnixTimeSeconds() }
  } catch { $lastTs = 0 }
  # 后台没有新状态超过 45 秒，说明 Bonfire 已经退出，自己也退出，别留幽灵会话
  if ($lastTs -gt 0 -and (([DateTimeOffset]::Now.ToUnixTimeSeconds()) - $lastTs) -gt 45) { break }
  # 不是本次 Bonfire 实例的状态（比如换了实例/端口），说明自己已经过时，退出，
  # 免得两条桥进程各发一份「正在播放」，岛仔那边闪成两条
  if ($OwnerPid -gt 0 -and $st.owner -and [int]$st.owner -ne $OwnerPid) { break }
  $on = [int]$st.on
  if ($on -ne 1) {
    if ($curSrc -ne '') {
      try {
        $mp.Pause()
        $mp.Source = $null
      } catch {}
      $curSrc = ''; $curTitle = ''
      try { $du = $smtc.DisplayUpdater; $props = $du.MusicProperties; $du.Type = [Windows.Media.MediaPlaybackType, Windows, ContentType = WindowsRuntime]::Music; $props.Title=''; $props.Artist=''; $props.AlbumTitle=''; $du.Update() } catch {}
    }
    Start-Sleep -Milliseconds $SleepMs
    continue
  }
  $src = [string]$st.src
  $posn = [double]$st.pos
  $playing = [int]$st.playing -eq 1
  if ($src -ne '' -and $src -ne $curSrc) {
    try {
      $uri = [Uri]$src
      $mp.Source = $MediaSourceT::CreateFromUri($uri)
      $curSrc = $src
      $mp.Play()
      Start-Sleep -Milliseconds 300
      try { $mp.PlaybackSession.Position = [TimeSpan]::FromSeconds([math]::Max(0, $posn)) } catch {}
    } catch {
      $curSrc = ''
    }
  }
  $title = [string]$st.title
  # MediaPlayer 打开新媒体时会用文件/URI 自带的信息（多数为空）覆盖 DisplayUpdater，
  # 只在歌名变化时写一次会被覆盖掉，所以必须定时重申，否则岛仔看到空歌名而隐藏。
  $tick++
  if ($title -ne $curTitle -or ($tick % 5) -eq 0) {
    $curTitle = $title
    try {
      $du = $smtc.DisplayUpdater; $props = $du.MusicProperties
      $du.Type = [Windows.Media.MediaPlaybackType, Windows, ContentType = WindowsRuntime]::Music
      $props.Title = [string]$title
      $props.Artist = [string]$st.artist
      $props.AlbumTitle = [string]$st.album
      $du.Update()
      Log "meta -> $title / $($st.artist) / $($st.album)"
    } catch {
      Log ("meta fail: " + $_.Exception.Message)
    }
  }
  if ($playing) { $mp.Play() } else { $mp.Pause() }
  if ($playing -and $src -ne '') {
    try {
      $drift = [math]::Abs($mp.PlaybackSession.Position.TotalSeconds - $posn)
      if ($drift -gt 1.5) { $mp.PlaybackSession.Position = [TimeSpan]::FromSeconds([math]::Max(0, $posn)) }
    } catch {}
  }
  Start-Sleep -Milliseconds $SleepMs
}







