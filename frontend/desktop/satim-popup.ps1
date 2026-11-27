# SATIM desktop pop-up: receives alerts from the dashboard on this PC and shows them near the clock.
# Keep this file in plain English characters. All displayed texts are sent by the website.
param(
    [int]$Port = 8765,
    # addresses of the dashboard that are allowed to show pop-ups (no slash at the end)
    [string[]]$Sites = @('http://localhost:5173', 'http://127.0.0.1:5173', 'http://localhost:4173')
)
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

$script:shown = New-Object System.Collections.ArrayList

$script:xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Width="396" SizeToContent="Height" WindowStyle="None" ResizeMode="NoResize" AllowsTransparency="True"
        Background="Transparent" Topmost="True" ShowInTaskbar="False" ShowActivated="False" FontFamily="Segoe UI">
  <Window.Resources>
    <Style x:Key="Flat" TargetType="Button">
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Foreground" Value="White"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="Face" Background="{TemplateBinding Background}" CornerRadius="15" Padding="{TemplateBinding Padding}">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="Face" Property="Opacity" Value="0.82"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
  </Window.Resources>
  <Border x:Name="Root" Margin="12" CornerRadius="14" Background="White">
    <Border.Effect><DropShadowEffect BlurRadius="18" ShadowDepth="4" Opacity="0.3"/></Border.Effect>
    <StackPanel>
      <Border CornerRadius="14,14,0,0" Padding="16,12">
        <Border.Background>
          <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
            <GradientStop Color="#DC1328" Offset="0"/>
            <GradientStop Color="#8F0C1C" Offset="1"/>
          </LinearGradientBrush>
        </Border.Background>
        <DockPanel>
          <Border DockPanel.Dock="Left" Width="30" Height="30" CornerRadius="8" Background="White">
            <TextBlock Text="S" Foreground="#DC1328" FontSize="20" FontWeight="Bold" HorizontalAlignment="Center" VerticalAlignment="Center"/>
          </Border>
          <Button x:Name="CloseBtn" DockPanel.Dock="Right" Style="{StaticResource Flat}" Background="#26FFFFFF"
                  Width="30" Height="30" Margin="10,0" Content="&#x2715;"/>
          <TextBlock x:Name="LevelText" DockPanel.Dock="Right" Foreground="White" FontSize="12" FontWeight="SemiBold" VerticalAlignment="Center"/>
          <TextBlock Text="SATIM" Foreground="White" FontSize="16" FontWeight="Bold" Margin="10,0" VerticalAlignment="Center"/>
        </DockPanel>
      </Border>
      <Border BorderBrush="#DC1328" BorderThickness="5,0,0,0" CornerRadius="0,0,0,14" Padding="16,14,16,16">
        <StackPanel>
          <TextBlock x:Name="TitleText" Foreground="#1F0D10" FontSize="16" FontWeight="Bold" TextWrapping="Wrap" MaxHeight="66" TextTrimming="CharacterEllipsis"/>
          <TextBlock x:Name="ImpactText" Foreground="#7A6367" FontSize="13" Margin="0,5,0,0"/>
          <Button x:Name="OpenBtn" Style="{StaticResource Flat}" Background="#DC1328" FontSize="13" FontWeight="SemiBold"
                  Padding="18,7" Margin="0,12,0,0" HorizontalAlignment="Left"/>
        </StackPanel>
      </Border>
    </StackPanel>
  </Border>
</Window>
'@

# stacks the pop-ups from the bottom corner, just above the clock
function Set-Positions {
    $area = [System.Windows.SystemParameters]::WorkArea
    $bottom = $area.Bottom
    for ($i = $script:shown.Count - 1; $i -ge 0; $i--) {
        $w = $script:shown[$i]
        $w.UpdateLayout()
        $w.Left = $area.Right - $w.ActualWidth
        $bottom -= $w.ActualHeight
        $w.Top = $bottom
    }
}

function Show-Alert($data) {
    $w = [System.Windows.Markup.XamlReader]::Parse($script:xaml)
    $w.FindName('LevelText').Text = [string]$data.level
    $w.FindName('TitleText').Text = [string]$data.title
    $w.FindName('ImpactText').Text = [string]$data.impact
    if ($data.rtl) { $w.FindName('Root').FlowDirection = 'RightToLeft' }

    $go = $w.FindName('OpenBtn')
    $go.Content = [string]$data.button
    # only links to the dashboard can be opened
    $url = [string]$data.url
    foreach ($site in $Sites) { if ($url.StartsWith("$site/")) { $go.Tag = $url } }
    $go.Add_Click({
        if ($this.Tag) { Start-Process ([string]$this.Tag) }
        [System.Windows.Window]::GetWindow($this).Close()
    })
    $w.FindName('CloseBtn').Add_Click({ [System.Windows.Window]::GetWindow($this).Close() })
    $w.Add_Closed({ $script:shown.Remove($this); Set-Positions })

    if ($script:shown.Count -ge 3) { $script:shown[0].Close() }
    [void]$script:shown.Add($w)
    $w.Show()
    Set-Positions
    [System.Media.SystemSounds]::Exclamation.Play()
}

$script:listener = New-Object System.Net.HttpListener
$script:listener.Prefixes.Add("http://localhost:$Port/")
try { $script:listener.Start() }
catch {
    Write-Host "Cannot use port $Port. The program may already be running."
    Write-Host $_.Exception.Message
    Read-Host 'Press Enter to close'
    exit 1
}
$script:pending = $script:listener.GetContextAsync()

function Receive-Request {
    if (-not $script:pending.IsCompleted) { return }
    $context = $script:pending.Result
    $script:pending = $script:listener.GetContextAsync()
    $request = $context.Request
    $response = $context.Response
    try {
        $origin = $request.Headers['Origin']
        if ($Sites -notcontains $origin) {
            $response.StatusCode = 403
            Write-Host "Refused: $origin"
            return
        }
        $response.AddHeader('Access-Control-Allow-Origin', $origin)
        $response.AddHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        $response.AddHeader('Access-Control-Allow-Headers', 'Content-Type')
        $response.AddHeader('Access-Control-Allow-Private-Network', 'true')
        if ($request.HttpMethod -eq 'POST' -and $request.Url.AbsolutePath -eq '/alert') {
            $reader = New-Object System.IO.StreamReader($request.InputStream, [System.Text.Encoding]::UTF8)
            Show-Alert ($reader.ReadToEnd() | ConvertFrom-Json)
            $reader.Close()
        }
        $response.StatusCode = 204
    }
    catch {
        $response.StatusCode = 400
        Write-Host $_
    }
    finally { $response.Close() }
}

$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(200)
$timer.Add_Tick({ Receive-Request })
$timer.Start()

Write-Host "SATIM alerts are ready on port $Port. Keep this window open."
[System.Windows.Threading.Dispatcher]::Run()