param(
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'

function Find-FinancePython {
    if ($env:FINANCE_PYTHON) {
        if (-not (Test-Path -LiteralPath $env:FINANCE_PYTHON -PathType Leaf)) {
            throw 'FINANCE_PYTHON 指定的文件不存在，请将它设为 finance 环境的 python.exe 完整路径。'
        }
        return (Resolve-Path -LiteralPath $env:FINANCE_PYTHON).Path
    }

    $condaRegistry = Join-Path $env:USERPROFILE '.conda\environments.txt'
    $financeFolders = @()
    if ($env:CONDA_PREFIX -and $env:CONDA_DEFAULT_ENV -eq 'finance') {
        $financeFolders += $env:CONDA_PREFIX
    }
    if (Test-Path -LiteralPath $condaRegistry -PathType Leaf) {
        $financeFolders += Get-Content -LiteralPath $condaRegistry -Encoding UTF8 |
            Where-Object { $_ -and (Split-Path -Path $_ -Leaf) -eq 'finance' }
    }
    foreach ($financeFolder in $financeFolders) {
        $candidate = Join-Path $financeFolder 'python.exe'
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return $candidate
        }
    }
    throw '找不到 Conda finance 环境。请按 README 创建并安装依赖，或用 FINANCE_PYTHON 指定解释器。'
}

function Get-LedgerListeners {
    # TCP 监听行的远端端口为 0。保留监听地址和 PID，避免依赖系统语言。
    & netstat.exe -ano -p tcp | ForEach-Object {
        if ($_ -match '^\s*TCP\s+(\S+:5000)\s+0\.0\.0\.0:0\s+\S+\s+(\d+)\s*$') {
            [pscustomobject]@{ Address = $Matches[1]; ProcessId = [int]$Matches[2] }
        }
    }
}

$service = $null
try {
    if ($args.Count) {
        throw '此入口仅启动个人账本。演示账本请按 README 使用独立命令。'
    }
    $ledgerPath = Join-Path $PSScriptRoot 'instance\ledger.sqlite3'

    $listeners = @(Get-LedgerListeners)
    if ($listeners.Count) {
        $ownerIds = ($listeners.ProcessId | Sort-Object -Unique) -join ', '
        throw "5000 端口已被占用（PID $ownerIds）。请回到原服务窗口停止服务，再重试。"
    }

    $python = Find-FinancePython
    Write-Host "正在启动账本 $ledgerPath"
    $service = Start-Process -FilePath $python -ArgumentList '-u', 'app.py' `
        -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru
    $startupDeadline = [DateTime]::UtcNow.AddSeconds(20)
    do {
        if ($service.HasExited) {
            throw "服务提前退出（退出码 $($service.ExitCode)）。请查看上方报错；缺少依赖时按 README 安装。"
        }
        $ready = Get-LedgerListeners | Where-Object {
            $_.Address -eq '127.0.0.1:5000' -and $_.ProcessId -eq $service.Id
        }
        if ($ready) { break }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $startupDeadline)
    if (-not $ready) {
        throw '服务未能在 20 秒内启动。请检查上方的日志。'
    }

    $url = 'http://127.0.0.1:5000/'
    Write-Host "账本已就绪 $url"
    Write-Host '请保留此窗口。使用结束后按 Ctrl+C 停止服务。'
    if (-not $NoBrowser) {
        try {
            Start-Process -FilePath $url
        } catch {
            Write-Warning "无法打开默认浏览器，请手动访问 $url"
        }
    }
    $service.WaitForExit()
    exit $service.ExitCode
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    if ($service) {
        # 同一控制台中的 Python 也会收到 Ctrl+C，并先自行退出。
        if (-not $service.WaitForExit(2000)) {
            $service.Kill()
        }
        $service.Dispose()
    }
}
