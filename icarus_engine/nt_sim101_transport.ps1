# Bridge one request to the managed NinjaTrader 8 ATI in a fresh .NET Framework process.
# Docs: https://static.ninjatrader.com/support/helpGuides/nt8/functions.htm
$ErrorActionPreference = 'Stop'
function New-Sim101AtiClient {
    # Use the OS known folder, not a PATH lookup or a user-supplied assembly.
    $bin = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'NinjaTrader 8\bin'
    $dll = Join-Path $bin 'NinjaTrader.Client.dll'
    $exe = Join-Path $bin 'NinjaTrader.exe'
    foreach ($file in @($dll,$exe)) {
        $sig = Get-AuthenticodeSignature -LiteralPath $file
        if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -cne 'NinjaTrader, LLC') {
            throw 'The installed NinjaTrader publisher signature could not be verified.'
        }
    }
    $port = 36973
    # ATI may bind the wildcard address. Only dial IPv4 loopback and verify who owns its listener.
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Where-Object { $_.LocalAddress -in @('127.0.0.1','0.0.0.0','::') })
    if ($listeners.Count -eq 0) { throw 'NinjaTrader ATI is not listening. Sign in to NinjaTrader Desktop and enable the Automated Trading Interface on port 36973.' }
    foreach ($listener in $listeners) {
        $peer = Get-Process -Id $listener.OwningProcess
        if ($peer.Path -ine $exe) { throw 'The ATI listener does not belong to the installed NinjaTrader executable.' }
    }
    [void][Reflection.Assembly]::LoadFrom($dll)
    New-Object NinjaTrader.Client.Client
}

function Invoke-Sim101Request($request) {
    $client = $null
    $attempted = $false
    try {
        $action = $request.action
        $account = 'Sim101'
        if ($action -cnotin @('preflight', 'place', 'status', 'cancel', 'position')) { throw 'Invalid action.' }
        if ($action -ne 'preflight' -and $request.instrument -cnotmatch '^(MES|MNQ) (03|06|09|12)-[0-9]{2}\z') { throw 'Invalid instrument.' }
        if ($action -in @('place','cancel','status') -and $request.order_id -cnotmatch '^IC[0-9a-f]{30}\z') { throw 'Invalid ICARUS order ID.' }
        if ($action -eq 'place') {
            if ($request.side -cnotin @('BUY','SELL') -or $request.limit_price -cnotmatch '^[0-9]{1,7}\.(00|25|50|75)\z') { throw 'Invalid limit order.' }
            $price = [double]::Parse($request.limit_price, [cultureinfo]::InvariantCulture)
            if ($price -le 0) { throw 'Invalid limit price.' }
        }

        $client = New-Sim101AtiClient
        if ($client.SetUp('127.0.0.1',36973) -ne 0) { throw 'NinjaTrader ATI setup failed.' }
        $deadline = [Diagnostics.Stopwatch]::StartNew()
        while ($client.Connected(0) -ne 0) {
            if ($deadline.Elapsed.TotalSeconds -ge 2) {
                throw 'The desktop is listening but ATI is unavailable. Check the Automated trading interface setting and the NinjaTrader log.'
            }
            Start-Sleep -Milliseconds 100
        }
        # The first account-bearing call fixes account name initialization. Never use a blank/default account.
        $orders = @($client.Orders($account) -split '\|')
        $result = [ordered]@{ok=$true;account=$account;action=$action;ati_connected=$true}
        if ($action -eq 'place') {
            if ($orders -ccontains $request.order_id -or $client.OrderStatus($request.order_id)) {
                return [ordered]@{ok=$false;account=$account;action=$action;attempted=$false;id_conflict=$true;error='The order ID was already in use. This ticket cannot manage that order.'}
            }
            $attempted = $true
            $rc = $client.Command('PLACE',$account,$request.instrument,$request.side,1,'LIMIT',$price,0,'DAY','',$request.order_id,'','')
            if ($rc -ne 0) { throw "NinjaTrader returned command code $rc. Check the order status and NinjaTrader log." }
        }
        if ($action -in @('status','cancel')) {
            $seen = $orders -ccontains $request.order_id
            $result.observed = $false
            $result.broker_state = $null
            $result.filled = $null
            $result.avg_fill_price = $null
            if ($seen) {
                $state = $client.OrderStatus($request.order_id)
                if ($state) {
                    $result.observed = $true
                    $result.broker_state = $state
                    $result.filled = $client.Filled($request.order_id)
                    $result.avg_fill_price = $client.AvgFillPrice($request.order_id)
                }
            }
            if ($action -eq 'cancel') {
                if (!$result.observed) { throw 'Order not found on Sim101. Check order status in NinjaTrader.' }
                if ($state -notin @('Accepted','Working','PartFilled','Submitted','TriggerPending')) { throw "Order state $state does not accept cancellation." }
                $attempted = $true
                $rc = $client.Command('CANCEL',$account,$request.instrument,'',0,'',0,0,'','',$request.order_id,'','')
                if ($rc -ne 0) { throw "NinjaTrader returned cancellation code $rc. Check order status." }
            }
        }
        if ($action -in @('position','status','cancel')) {
            $result.position = $client.MarketPosition($request.instrument,$account)
        }
        if ($client.Connected(0) -ne 0) { throw 'NinjaTrader disconnected during the request. Reconcile in NinjaTrader.' }
        return $result
    } catch {
        return [ordered]@{ok=$false;account='Sim101';action=$request.action;attempted=$attempted;error=$_.Exception.Message}
    } finally {
        if ($null -ne $client) {
            try { [void]$client.TearDown() } catch {}
            try { $client.Dispose() } catch {}
        }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $reply = Invoke-Sim101Request ([Console]::In.ReadToEnd() | ConvertFrom-Json)
    $reply | ConvertTo-Json -Compress
    if (!$reply.ok) { exit 2 }
}
