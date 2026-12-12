// ICARUS MFFU / NinjaTrader Desktop read-only bridge.
// MFFU credentials stay inside the official NinjaTrader "My NinjaTrader"
// Simulation connection. The command executor requires an explicitly
// authorized, qualified response; the current bridge never issues one.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using NinjaTrader.Cbi;
using NinjaTrader.NinjaScript;

namespace NinjaTrader.NinjaScript.AddOns
{
    [DataContract]
    internal sealed class MffuPairResponse
    {
        [DataMember(Name="bridge_token")] public string BridgeToken { get; set; }
        [DataMember(Name="readback_binding_id")] public string ReadbackBindingId { get; set; }
    }

    [DataContract]
    internal sealed class MffuCommandEnvelope
    {
        [DataMember(Name="commands")] public List<MffuSimulationCommand> Commands { get; set; }
        [DataMember(Name="execution_authorized")] public bool ExecutionAuthorized { get; set; }
    }

    [DataContract]
    internal sealed class MffuSimulationCommand
    {
        [DataMember(Name="command_id")] public string CommandId { get; set; }
        [DataMember(Name="operation")] public string Operation { get; set; }
        [DataMember(Name="instrument")] public string Instrument { get; set; }
        [DataMember(Name="action")] public string Action { get; set; }
        [DataMember(Name="order_type")] public string OrderType { get; set; }
        [DataMember(Name="quantity")] public int Quantity { get; set; }
        [DataMember(Name="limit_price")] public double LimitPrice { get; set; }
        [DataMember(Name="stop_price")] public double StopPrice { get; set; }
        [DataMember(Name="order_id")] public string OrderId { get; set; }
        [DataMember(Name="name")] public string Name { get; set; }
    }

    public class IcarusMffuBridge : AddOnBase
    {
        private Thread worker;
        private volatile bool stopping;
        private string baseUrl, pairingCode, accountName, bridgeToken, lastErrorMessage;
        private readonly object lifecycleLock = new object();
        private readonly object lifecycleOwnerLock = new object();
        private MffuLifecycleSpool lifecycleSpool;
        private MffuLifecycleSpool.OwnerLease lifecycleOwnerLease;
        private readonly HashSet<string> processedCommandIds = new HashSet<string>(StringComparer.Ordinal);
        private readonly Queue<string> processedCommandOrder = new Queue<string>();
        private const int MaxNinjaTraderOrderNameLength = 50;
        private const string CommandNameTagPrefix = "ICARUS-CMD-";
        private const bool SimulationCommandDispatchEnabled = false;
        private Account subscribedAccount;
        private bool lifecycleReadbackFault;
        private bool commandDispatchFault;
        // Worker-thread only. Losing this in-memory binding leaves the durable
        // attempt unresolved. Never reconstruct it from a matching order name.
        private sealed class PendingOperation
        {
            public Account Account;
            public MffuSimulationCommand Command;
            public string DispatchEventId;
            public Dictionary<string,Order> Targets;
            public DateTime ReturnedUtc;
        }
        private PendingOperation pendingOperation;

        protected override void OnStateChange()
        {
            if (State == State.SetDefaults) Name = "ICARUS MFFU Bridge";
            else if (State == State.Active)
            {
                stopping = false;
                worker = new Thread(Run) { IsBackground = true, Name = "ICARUS MFFU bridge" };
                worker.Start();
            }
            else if (State == State.Terminated)
            {
                stopping = true;
                SetSubscribedAccount(null);
                if (worker != null && worker.IsAlive) worker.Join(1500);
                bool workerExited = worker == null || !worker.IsAlive;
                worker = null; bridgeToken = null;
                if (workerExited) ReleaseLifecycleResources();
            }
        }

        private string ConfigPath { get { return Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
            "NinjaTrader 8", "bin", "Custom", "IcarusMffuBridge.txt"); } }

        private void LoadConfig()
        {
            var values = new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            foreach (var line in File.ReadAllLines(ConfigPath))
            {
                string s=line.Trim(); if(s.Length==0||s.StartsWith("#",StringComparison.Ordinal)) continue;
                int i=s.IndexOf('='); if(i>0) values[s.Substring(0,i).Trim()]=s.Substring(i+1).Trim();
            }
            string configuredUrl;
            values.TryGetValue("server_url",out configuredUrl);
            values.TryGetValue("pairing_code",out pairingCode);
            values.TryGetValue("account_name",out accountName);
            if(String.IsNullOrWhiteSpace(configuredUrl)||String.IsNullOrWhiteSpace(pairingCode)||String.IsNullOrWhiteSpace(accountName))
                throw new InvalidDataException("Set server_url, pairing_code and account_name in IcarusMffuBridge.txt.");
            baseUrl=ValidateLoopbackBaseUrl(configuredUrl);
        }

        private static string ValidateLoopbackBaseUrl(string value)
        {
            Uri uri;
            if(!Uri.TryCreate(value,UriKind.Absolute,out uri) ||
               !String.Equals(uri.Scheme,Uri.UriSchemeHttp,StringComparison.OrdinalIgnoreCase) ||
               !uri.IsLoopback ||
               (!String.Equals(uri.Host,"127.0.0.1",StringComparison.OrdinalIgnoreCase) &&
                !String.Equals(uri.Host,"localhost",StringComparison.OrdinalIgnoreCase)) ||
               !String.IsNullOrEmpty(uri.UserInfo) || uri.AbsolutePath!="/" ||
               !String.IsNullOrEmpty(uri.Query) || !String.IsNullOrEmpty(uri.Fragment) ||
               uri.Port<1 || uri.Port>65535)
                throw new InvalidDataException("Only a plain HTTP ICARUS loopback origin is allowed.");
            return uri.GetLeftPart(UriPartial.Authority);
        }

        private void Run()
        {
            try { RunLoop(); }
            finally
            {
                if (StopLifecycleCapture()) ReleaseLifecycleResources();
            }
        }

        private bool StopLifecycleCapture()
        {
            lock (lifecycleLock)
            {
                stopping = true;
                lifecycleReadbackFault = true;
                try { SetSubscribedAccount(null); }
                catch { return false; }
                return subscribedAccount == null;
            }
        }

        private void ReleaseLifecycleResources()
        {
            lock (lifecycleOwnerLock)
            {
                if (lifecycleSpool != null) { lifecycleSpool.Dispose(); lifecycleSpool = null; }
                if (lifecycleOwnerLease != null) { lifecycleOwnerLease.Dispose(); lifecycleOwnerLease = null; }
            }
        }

        private void RunLoop()
        {
            while(!stopping)
            {
                try
                {
                    if(baseUrl==null) LoadConfig();
                    if(bridgeToken==null)
                    {
                        if(lifecycleOwnerLease==null)
                            lifecycleOwnerLease=MffuLifecycleSpool.AcquireOwnerLease(MffuLifecycleSpool.DefaultDirectory);
                        string reply=Call("POST",baseUrl+"/api/mffu-bridge/pair",
                            "{\"pairing_code\":"+Quote(pairingCode)+"}",null);
                        var serializer=new DataContractJsonSerializer(typeof(MffuPairResponse));
                        MffuPairResponse paired;
                        using(var stream=new MemoryStream(Encoding.UTF8.GetBytes(reply)))
                            paired=(MffuPairResponse)serializer.ReadObject(stream);
                        if(paired==null||String.IsNullOrWhiteSpace(paired.BridgeToken))
                            throw new InvalidDataException("Pairing response omitted the bridge token.");
                        bridgeToken=paired.BridgeToken;
                        if(String.IsNullOrWhiteSpace(paired.ReadbackBindingId))
                        {
                            lifecycleReadbackFault=true;
                            stopping=true;
                            throw new InvalidDataException("Pairing response omitted the durable readback binding.");
                        }
                        try
                        {
                            lifecycleSpool=MffuLifecycleSpool.CreateAfterPairing(MffuLifecycleSpool.DefaultDirectory,
                                baseUrl,paired.ReadbackBindingId,lifecycleOwnerLease,ConsumePairCode);
                            lifecycleOwnerLease=null;
                            pairingCode=null;
                        }
                        catch
                        {
                            lifecycleOwnerLease=null; // The spool constructor releases a transferred lease on failure.
                            lifecycleReadbackFault=true;
                            stopping=true;
                            bridgeToken=null;
                            throw;
                        }
                    }
                    if(bridgeToken!=null&&lifecycleSpool==null)
                    {
                        lifecycleReadbackFault=true;
                        stopping=true;
                        throw new InvalidDataException("Paired MFFU AddOn has no ready durable lifecycle spool; account subscription is blocked.");
                    }
                    Account account=null;
                    lock(Account.All)
                    {
                        var candidates=Account.All.Where(a=>a!=null&&a.Name==accountName&&a.Connection!=null&&
                            a.Connection.Options!=null&&a.Connection.Options.Mode==Mode.Simulation&&String.Equals(a.Connection.Options.Name,"My NinjaTrader",StringComparison.OrdinalIgnoreCase)).ToList();
                        if(candidates.Count==1) account=candidates[0];
                    }
                    SetSubscribedAccount(account);
                    bool snapshotConnected=false;
                    if(account!=null) snapshotConnected=SendSnapshot(account);
                    if(HasLifecycleReadbackFault())
                    {
                        stopping=true; SetSubscribedAccount(null);
                        NinjaTrader.Code.Output.Process("ICARUS MFFU bridge: order/execution readback encountered a gap or queue overflow; reload only after reviewing the account session and pairing a fresh code.",PrintTo.OutputTab1);
                        break;
                    }
                    if(pendingOperation!=null)
                    {
                        if(!snapshotConnected||!Object.ReferenceEquals(pendingOperation.Account,account)||
                           DateTime.UtcNow-pendingOperation.ReturnedUtc>TimeSpan.FromMinutes(1))
                        {
                            commandDispatchFault=true;
                            pendingOperation=null;
                        }
                        else ObservePendingOperation(account);
                    }
                    if(snapshotConnected) FlushLifecycleEvents();
                    if(pendingOperation!=null)
                    {
                        Thread.Sleep(1000);
                        continue;
                    }
                    if(commandDispatchFault)
                    {
                        if(snapshotConnected) { stopping=true; SetSubscribedAccount(null); }
                    }
                    else ProcessCommands(account,Call("GET",baseUrl+"/api/mffu-bridge/commands",null,bridgeToken));
                    lastErrorMessage=null;
                }
                catch(Exception ex)
                {
                    if(IsUnauthorized(ex))
                    {
                        stopping=true;
                        lifecycleReadbackFault=true;
                        bridgeToken=null;
                        NinjaTrader.Code.Output.Process("ICARUS MFFU bridge: session expired or was superseded; create a new one-use pair code and reload the AddOn.",PrintTo.OutputTab1);
                    }
                    else if(IsPermanentClientError(ex))
                    {
                        stopping=true; SetSubscribedAccount(null);
                        NinjaTrader.Code.Output.Process("ICARUS MFFU bridge: the local server permanently rejected a request; review the MFFU setup and pair a fresh code before reloading.",PrintTo.OutputTab1);
                    }
                    else if(!String.Equals(lastErrorMessage,ex.Message,StringComparison.Ordinal))
                    {
                        lastErrorMessage=ex.Message;
                        NinjaTrader.Code.Output.Process("ICARUS MFFU bridge: transient connection error; retrying with the current session. "+ex.Message,PrintTo.OutputTab1);
                    }
                }
                Thread.Sleep(1000);
            }
        }

        private static bool IsUnauthorized(Exception ex)
        {
            var web=ex as WebException;
            var response=web==null?null:web.Response as HttpWebResponse;
            return response!=null&&response.StatusCode==HttpStatusCode.Unauthorized;
        }

        private static bool IsPermanentClientError(Exception ex)
        {
            var web=ex as WebException;
            var response=web==null?null:web.Response as HttpWebResponse;
            if(response==null) return false;
            int code=(int)response.StatusCode;
            return code>=400&&code<500&&code!=(int)HttpStatusCode.Unauthorized;
        }

        private void ConsumePairCode()
        {
            var lines=File.ReadAllLines(ConfigPath);
            for(int i=0;i<lines.Length;i++) if(lines[i].TrimStart().StartsWith("pairing_code=",StringComparison.OrdinalIgnoreCase))
                lines[i]="pairing_code=";
            File.WriteAllLines(ConfigPath,lines);
        }

        private static bool IsSimulationMode(Account a)
        {
            try { return a!=null&&a.Connection!=null&&a.Connection.Options!=null&&a.Connection.Options.Mode==Mode.Simulation; }
            catch { return false; }
        }

        private void SetSubscribedAccount(Account next)
        {
            lock(lifecycleLock)
            {
                if(Object.ReferenceEquals(subscribedAccount,next)) return;
                if(subscribedAccount!=null)
                {
                    subscribedAccount.OrderUpdate -= OnOrderUpdate;
                    subscribedAccount.ExecutionUpdate -= OnExecutionUpdate;
                    if(!stopping) lifecycleReadbackFault=true;
                }
                subscribedAccount=next;
                if(subscribedAccount!=null)
                {
                    subscribedAccount.OrderUpdate += OnOrderUpdate;
                    subscribedAccount.ExecutionUpdate += OnExecutionUpdate;
                }
            }
        }

        private bool HasLifecycleReadbackFault()
        {
            lock(lifecycleLock) return lifecycleReadbackFault;
        }

        private void MarkLifecycleReadbackFault()
        {
            lock(lifecycleLock) lifecycleReadbackFault=true;
        }

        private void EnqueueLifecycleEvent(Account source,string json)
        {
            lock(lifecycleLock)
            {
                if(!Object.ReferenceEquals(source,subscribedAccount) || lifecycleReadbackFault) return;
                if(lifecycleSpool==null)
                {
                    lifecycleReadbackFault=true;
                    return;
                }
                try { lifecycleSpool.Enqueue(json); }
                catch
                {
                    // Do not throw through NinjaTrader's callback. The worker will stop readback.
                    lifecycleReadbackFault=true;
                }
            }
        }

        private void OnOrderUpdate(object sender,OrderEventArgs e)
        {
            Account source=sender as Account;
            if(source==null||e==null||e.Order==null) return;
            if(!IsSimulationMode(source)) { MarkLifecycleReadbackFault(); return; }
            Order o=e.Order;
            if(o.Instrument==null) { MarkLifecycleReadbackFault(); return; }
            int quantity=e.Quantity, filled=o.Filled;
            if(quantity<=0||filled<0||filled>quantity) { MarkLifecycleReadbackFault(); return; }
            string json="{\"schema_version\":\"icarus.mffu-ninjatrader-event/2\",\"event_id\":"+Quote(Guid.NewGuid().ToString("N"))+
                ",\"command_id\":"+OptionalQuote(CommandIdFromName(o.Name))+",\"name_tag\":"+OptionalQuote(o.Name)+
                ",\"kind\":\"ORDER_UPDATE\",\"account_name\":"+Quote(source.Name)+",\"instrument\":"+Quote(o.Instrument.FullName)+
                ",\"order_id\":"+OptionalQuote(o.OrderId)+",\"execution_id\":null,\"observed_at_utc\":"+
                Quote(DateTime.UtcNow.ToString("o",CultureInfo.InvariantCulture))+",\"order_state\":"+OptionalQuote(e.OrderState.ToString())+
                ",\"action\":"+OptionalQuote(o.OrderAction.ToString())+",\"order_type\":"+OptionalQuote(o.OrderType.ToString())+
                ",\"quantity\":"+quantity.ToString(CultureInfo.InvariantCulture)+",\"filled\":"+filled.ToString(CultureInfo.InvariantCulture)+
                ",\"execution_quantity\":null,\"execution_operation\":null,\"price\":null,\"average_fill_price\":"+Num(e.AverageFillPrice)+
                ",\"limit_price\":"+Num(o.LimitPrice)+",\"stop_price\":"+Num(o.StopPrice)+"}";
            EnqueueLifecycleEvent(source,json);
        }

        private void OnExecutionUpdate(object sender,ExecutionEventArgs e)
        {
            Account source=sender as Account;
            if(source==null||e==null||e.Execution==null) return;
            if(!IsSimulationMode(source)) { MarkLifecycleReadbackFault(); return; }
            Execution x=e.Execution;
            if(x.Instrument==null||String.IsNullOrWhiteSpace(x.ExecutionId))
            { MarkLifecycleReadbackFault(); return; }
            string operation=null;
            try
            {
                var operationProperty=e.GetType().GetProperty("Operation");
                if(operationProperty!=null)
                    operation=Convert.ToString(operationProperty.GetValue(e,null),CultureInfo.InvariantCulture);
            }
            catch
            {
                MarkLifecycleReadbackFault();
                return;
            }
            if(String.IsNullOrEmpty(operation) ||
               (operation!="Add"&&operation!="Update"&&operation!="Remove"))
            { MarkLifecycleReadbackFault(); return; }
            if(e.Quantity<0||(operation!="Remove"&&
               (e.Quantity<=0||Double.IsNaN(e.Price)||Double.IsInfinity(e.Price))))
            { MarkLifecycleReadbackFault(); return; }
            Order o=x.Order;
            int quantity=o==null?0:o.Quantity;
            int filled=o==null?0:o.Filled;
            if(o!=null&&(quantity<=0||filled<0||filled>quantity)) { MarkLifecycleReadbackFault(); return; }
            string quantityJson=o==null?"null":quantity.ToString(CultureInfo.InvariantCulture);
            string filledJson=o==null?"null":filled.ToString(CultureInfo.InvariantCulture);
            string orderId=!String.IsNullOrWhiteSpace(x.OrderId)?x.OrderId:(o==null?null:o.OrderId);
            string json="{\"schema_version\":\"icarus.mffu-ninjatrader-event/2\",\"event_id\":"+Quote(Guid.NewGuid().ToString("N"))+
                ",\"command_id\":"+OptionalQuote(CommandIdFromName(o==null?null:o.Name))+",\"name_tag\":"+OptionalQuote(o==null?null:o.Name)+
                ",\"kind\":\"EXECUTION_UPDATE\",\"account_name\":"+Quote(source.Name)+",\"instrument\":"+Quote(x.Instrument.FullName)+
                ",\"order_id\":"+OptionalQuote(orderId)+",\"execution_id\":"+Quote(x.ExecutionId)+",\"observed_at_utc\":"+
                Quote(DateTime.UtcNow.ToString("o",CultureInfo.InvariantCulture))+",\"order_state\":"+
                OptionalQuote(o==null?null:o.OrderState.ToString())+",\"action\":"+OptionalQuote(o==null?null:o.OrderAction.ToString())+
                ",\"order_type\":"+OptionalQuote(o==null?null:o.OrderType.ToString())+
                ",\"quantity\":"+quantityJson+",\"filled\":"+filledJson+
                ",\"execution_quantity\":"+e.Quantity.ToString(CultureInfo.InvariantCulture)+",\"execution_operation\":"+Quote(operation)+
                ",\"price\":"+Num(e.Price)+",\"average_fill_price\":"+Num(o==null?e.Price:o.AverageFillPrice)+
                ",\"limit_price\":"+Num(o==null?Double.NaN:o.LimitPrice)+",\"stop_price\":"+Num(o==null?Double.NaN:o.StopPrice)+"}";
            EnqueueLifecycleEvent(source,json);
        }

        private void FlushLifecycleEvents()
        {
            while(true)
            {
                MffuLifecycleSpool.PendingEvent pending;
                lock(lifecycleLock)
                {
                    if(lifecycleReadbackFault) throw new InvalidDataException("Order/execution readback spool is no longer trustworthy.");
                    if(lifecycleSpool==null) throw new InvalidDataException("Durable MFFU lifecycle spool is unavailable.");
                    pending=lifecycleSpool.Peek();
                    if(pending==null) return;
                }
                string reply=Call("POST",baseUrl+"/api/mffu-bridge/event",pending.Json,bridgeToken);
                try { lock(lifecycleLock) lifecycleSpool.Acknowledge(pending.EventId,reply); }
                catch
                {
                    MarkLifecycleReadbackFault();
                    throw;
                }
            }
        }

        private bool SendSnapshot(Account a)
        {
            if(!IsSimulationMode(a)) return false;
            bool connected=a.Connection.Status==ConnectionStatus.Connected;
            int executionCount; lock(a.Executions) executionCount=a.Executions.Count;
            var positions=new List<string>(); lock(a.Positions) foreach(Position p in a.Positions)
                if(p!=null&&p.Instrument!=null&&p.Quantity!=0)
                    positions.Add("{\"instrument\":"+Quote(p.Instrument.FullName)+",\"quantity\":"+p.Quantity.ToString(CultureInfo.InvariantCulture)+
                        ",\"average_price\":"+Num(p.AveragePrice)+",\"market_position\":"+Quote(p.MarketPosition.ToString())+"}");
            var orders=new List<string>(); lock(a.Orders) foreach(Order o in a.Orders)
                if(o!=null&&o.Instrument!=null&&o.OrderState!=OrderState.Filled&&o.OrderState!=OrderState.Cancelled&&o.OrderState!=OrderState.Rejected)
                    orders.Add("{\"instrument\":"+Quote(o.Instrument.FullName)+",\"name\":"+Quote(String.IsNullOrWhiteSpace(o.Name)?"order":o.Name)+
                        ",\"state\":"+Quote(o.OrderState.ToString())+",\"quantity\":"+o.Quantity.ToString(CultureInfo.InvariantCulture)+"}");
            var json="{\"schema_version\":\"icarus.mffu-ninjatrader/1\",\"platform\":\"NinjaTrader\",\"connection_name\":"+
                Quote(a.Connection.Options.Name)+",\"connection_mode\":"+Quote(a.Connection.Options.Mode.ToString())+
                ",\"connected\":"+(connected?"true":"false")+
                ",\"account_name\":"+Quote(a.Name)+",\"account_type\":"+Quote(a.Connection.Options.Mode.ToString())+
                ",\"currency\":\"USD\",\"execution_count\":"+executionCount.ToString(CultureInfo.InvariantCulture)+",\"cash\":"+
                Item(a,AccountItem.CashValue)+",\"net_liquidation\":"+Item(a,AccountItem.NetLiquidation)+",\"unrealized_pnl\":"+
                Item(a,AccountItem.UnrealizedProfitLoss)+",\"realized_pnl\":"+Item(a,AccountItem.RealizedProfitLoss)+",\"gross_realized_pnl\":"+Item(a,AccountItem.GrossRealizedProfitLoss)+",\"buying_power\":"+Item(a,AccountItem.BuyingPower)+",\"initial_margin\":"+Item(a,AccountItem.InitialMargin)+
                ",\"maintenance_margin\":"+Item(a,AccountItem.MaintenanceMargin)+",\"intraday_margin\":"+Item(a,AccountItem.IntradayMargin)+
                ",\"excess_initial_margin\":"+Item(a,AccountItem.ExcessInitialMargin)+",\"excess_maintenance_margin\":"+Item(a,AccountItem.ExcessMaintenanceMargin)+
                ",\"excess_intraday_margin\":"+Item(a,AccountItem.ExcessIntradayMargin)+",\"positions\":["+String.Join(",",positions)+"],\"open_orders\":["+String.Join(",",orders)+"]}";
            Call("POST",baseUrl+"/api/mffu-bridge/snapshot",json,bridgeToken);
            return connected;
        }

        private void ProcessCommands(Account account,string json)
        {
            var serializer=new DataContractJsonSerializer(typeof(MffuCommandEnvelope));
            MffuCommandEnvelope envelope;
            using(var stream=new MemoryStream(Encoding.UTF8.GetBytes(json)))
                envelope=(MffuCommandEnvelope)serializer.ReadObject(stream);
            if(envelope==null||envelope.Commands==null) throw new InvalidDataException("Invalid MFFU command response.");
            if(!envelope.ExecutionAuthorized||!SimulationCommandDispatchEnabled)
            {
                if(envelope.Commands.Count!=0) throw new InvalidDataException("Blocked MFFU response contained commands.");
                return;
            }
            if(envelope.Commands.Count>16||!IsSimulationMode(account)||account.Connection.Status!=ConnectionStatus.Connected)
                throw new InvalidDataException("MFFU command session is not a connected NinjaTrader Simulation account.");
            if(pendingOperation!=null||(envelope.Commands.Count>1&&envelope.Commands.Any(c=>c==null||c.Operation!="submit")))
                throw new InvalidDataException("Targeted operations require a single outstanding command.");
            foreach(var command in envelope.Commands)
            {
                if(commandDispatchFault||HasLifecycleReadbackFault()||!IsSimulationMode(account)||
                   account.Connection.Status!=ConnectionStatus.Connected||!Object.ReferenceEquals(account,subscribedAccount)||
                   !String.Equals(account.Name,accountName,StringComparison.Ordinal))
                    throw new InvalidDataException("NinjaTrader account changed before command dispatch.");
                if(command==null||String.IsNullOrWhiteSpace(command.CommandId)||command.CommandId.Length>128)
                    throw new InvalidDataException("Invalid MFFU command identity.");
                ValidateReceiptLabel(command.CommandId);
                ValidateReceiptLabel(command.Operation);
                ValidateReceiptLabel(command.Instrument);
                ValidateReceiptLabel(account.Name);
                if(processedCommandIds.Contains(command.CommandId)) continue;
                // Claim before every possible side effect; exceptions must never replay this ID.
                processedCommandIds.Add(command.CommandId);
                processedCommandOrder.Enqueue(command.CommandId);
                while(processedCommandOrder.Count>256) processedCommandIds.Remove(processedCommandOrder.Dequeue());
                var targetOrderIds=new List<string>();
                Dictionary<string,Order> targets;
                DateTime? dispatchStartedAtUtc=null;
                try
                {
                    DispatchSimulationCommand(account,command,out targetOrderIds,out dispatchStartedAtUtc,out targets);
                }
                catch
                {
                    commandDispatchFault=true;
                    EnqueueLifecycleEvent(account,BuildCommandDispatchResult(account.Name,command,targetOrderIds,
                        dispatchStartedAtUtc.HasValue?"OUTCOME_UNKNOWN":"REJECTED_BEFORE_CALL",dispatchStartedAtUtc,DateTime.UtcNow));
                    throw new InvalidDataException("MFFU command dispatch stopped; reconcile the dispatch receipt before reloading.");
                }
                string dispatchEventId=Guid.NewGuid().ToString("N");
                EnqueueLifecycleEvent(account,BuildCommandDispatchResult(account.Name,command,targetOrderIds,
                    "CALL_RETURNED",dispatchStartedAtUtc,DateTime.UtcNow,dispatchEventId));
                if(command.Operation!="submit")
                    pendingOperation=new PendingOperation { Account=account, Command=command, Targets=targets,
                        DispatchEventId=dispatchEventId, ReturnedUtc=DateTime.UtcNow };
            }
        }

        // A later scan observes native state only. No account API exposes a
        // causal operation ID or an atomic order/position baseline here.
        private void ObservePendingOperation(Account account)
        {
            PendingOperation pending=pendingOperation;
            var command=pending.Command;
            bool change=command.Operation=="change";
            if(command.Operation!="cancel"&&!change) return;
            if(!IsSimulationMode(account)||account.Connection.Status!=ConnectionStatus.Connected||
               !Object.ReferenceEquals(account,subscribedAccount)||account.Name!=accountName) return;
            var seen=new SortedSet<string>(StringComparer.Ordinal);
            lock(account.Orders)
            {
                foreach(Order order in account.Orders)
                {
                    if(order==null||order.Instrument==null) return;
                    if(order.Instrument.FullName!=command.Instrument) continue;
                    string id=order.OrderId;
                    Order original;
                    if(!String.IsNullOrEmpty(id)&&pending.Targets.TryGetValue(id,out original))
                    {
                        if(!Object.ReferenceEquals(order,original)||!seen.Add(id)) return;
                        if(change)
                        {
                            if(order.OrderState!=OrderState.Working||order.Quantity!=command.Quantity||
                               order.LimitPrice!=command.LimitPrice||order.StopPrice!=command.StopPrice) return;
                        }
                        else if(order.OrderState!=OrderState.Cancelled) return;
                    }
                }
            }
            if(seen.Count!=pending.Targets.Count) return;
            if(!IsSimulationMode(account)||account.Connection.Status!=ConnectionStatus.Connected||
               !Object.ReferenceEquals(account,subscribedAccount)||HasLifecycleReadbackFault()) return;
            DateTime observed=DateTime.UtcNow;
            if(observed<=pending.ReturnedUtc) return;
            EnqueueLifecycleEvent(account,BuildOperationObservation(account.Name,command,pending.DispatchEventId,
                seen.ToList(),observed));
            pendingOperation=null;
        }

        private static void ValidateReceiptLabel(string value)
        {
            if(String.IsNullOrWhiteSpace(value)||value.Length>128||value!=value.Trim()||value.Any(Char.IsControl))
                throw new InvalidDataException("MFFU dispatch receipt identity is invalid.");
        }

        private static string BuildCommandDispatchResult(string sourceAccountName,MffuSimulationCommand command,
            List<string> targetOrderIds,string dispatchStatus,DateTime? dispatchStartedAtUtc,DateTime observedAtUtc,
            string dispatchEventId=null)
        {
            ValidateReceiptLabel(sourceAccountName);
            ValidateReceiptLabel(command.CommandId);
            ValidateReceiptLabel(command.Operation);
            ValidateReceiptLabel(command.Instrument);
            if(targetOrderIds==null||targetOrderIds.Count>128) throw new InvalidDataException("MFFU dispatch target count is invalid.");
            foreach(string id in targetOrderIds) ValidateReceiptLabel(id);
            if(!targetOrderIds.SequenceEqual(targetOrderIds.Distinct(StringComparer.Ordinal).OrderBy(id=>id,StringComparer.Ordinal)))
                throw new InvalidDataException("MFFU dispatch targets must be unique and sorted.");
            if((dispatchStatus!="CALL_RETURNED"&&dispatchStatus!="OUTCOME_UNKNOWN"&&dispatchStatus!="REJECTED_BEFORE_CALL")||
               (dispatchStatus=="REJECTED_BEFORE_CALL")==dispatchStartedAtUtc.HasValue||observedAtUtc.Kind!=DateTimeKind.Utc||
               (dispatchStartedAtUtc.HasValue&&(dispatchStartedAtUtc.Value.Kind!=DateTimeKind.Utc||dispatchStartedAtUtc.Value>observedAtUtc)))
                throw new InvalidDataException("MFFU dispatch receipt status or timestamp is invalid.");
            // CALL_RETURNED acknowledges only the API call, never a terminal order or account outcome.
            return "{\"schema_version\":\"icarus.mffu-command-result/1\",\"event_id\":"+Quote(dispatchEventId??Guid.NewGuid().ToString("N"))+
                ",\"kind\":\"COMMAND_DISPATCH_RESULT\",\"account_name\":"+Quote(sourceAccountName)+",\"connection_mode\":\"Simulation\""+
                ",\"command_id\":"+Quote(command.CommandId)+",\"operation\":"+Quote(command.Operation)+",\"instrument\":"+Quote(command.Instrument)+
                ",\"target_order_ids\":["+String.Join(",",targetOrderIds.Select(Quote))+"],\"dispatch_status\":"+Quote(dispatchStatus)+
                ",\"dispatch_started_at_utc\":"+(dispatchStartedAtUtc.HasValue?Quote(dispatchStartedAtUtc.Value.ToString("o",CultureInfo.InvariantCulture)):"null")+
                ",\"observed_at_utc\":"+Quote(observedAtUtc.ToString("o",CultureInfo.InvariantCulture))+"}";
        }

        private static string BuildOperationObservation(string account,MffuSimulationCommand command,
            string dispatchEventId,List<string> targets,DateTime observed)
        {
            bool change=command.Operation=="change";
            if(!change&&command.Operation!="cancel")
                throw new InvalidDataException("Unsupported operation observation.");
            string state=targets.Count==0?"null":Quote(change?"Working":"Cancelled");
            return "{\"schema_version\":\"icarus.mffu-operation-observation/1\",\"event_id\":"+Quote(Guid.NewGuid().ToString("N"))+
                ",\"kind\":\"OPERATION_STATE_OBSERVED\",\"account_name\":"+Quote(account)+",\"connection_mode\":\"Simulation\""+
                ",\"command_id\":"+Quote(command.CommandId)+",\"operation\":"+Quote(command.Operation)+
                ",\"instrument\":"+Quote(command.Instrument)+",\"dispatch_event_id\":"+Quote(dispatchEventId)+
                ",\"observed_at_utc\":"+Quote(observed.ToString("o",CultureInfo.InvariantCulture))+
                ",\"target_order_ids\":["+String.Join(",",targets.Select(Quote))+"],\"target_order_state\":"+state+
                ",\"quantity\":"+(change?command.Quantity.ToString(CultureInfo.InvariantCulture):"null")+
                ",\"limit_price\":"+(change?command.LimitPrice.ToString("R",CultureInfo.InvariantCulture):"null")+
                ",\"stop_price\":"+(change?command.StopPrice.ToString("R",CultureInfo.InvariantCulture):"null")+"}";
        }

        private static string BuildCommandNameTag(string commandId)
        {
            if(String.IsNullOrWhiteSpace(commandId)||
               !Regex.IsMatch(commandId,@"\A[A-Za-z0-9._-]+\z",RegexOptions.CultureInvariant))
                throw new InvalidDataException("MFFU command ID cannot be represented in a NinjaTrader order name.");
            string nameTag=CommandNameTagPrefix+commandId;
            if(nameTag.Length>MaxNinjaTraderOrderNameLength)
                throw new InvalidDataException("MFFU command ID exceeds the NinjaTrader order-name correlation limit.");
            return nameTag;
        }

        private static string CommandIdFromName(string nameTag)
        {
            if(String.IsNullOrEmpty(nameTag)||!nameTag.StartsWith(CommandNameTagPrefix,StringComparison.Ordinal)) return null;
            string commandId=nameTag.Substring(CommandNameTagPrefix.Length);
            if(commandId.Length>MaxNinjaTraderOrderNameLength-CommandNameTagPrefix.Length||
               !Regex.IsMatch(commandId,@"\A[A-Za-z0-9._-]+\z",RegexOptions.CultureInvariant)) return null;
            return commandId;
        }

        private static void DispatchSimulationCommand(Account account,MffuSimulationCommand command,
            out List<string> targetOrderIds,out DateTime? dispatchStartedAtUtc,out Dictionary<string,Order> targetOrders)
        {
            targetOrderIds=new List<string>();
            targetOrders=new Dictionary<string,Order>(StringComparer.Ordinal);
            dispatchStartedAtUtc=null;
            if(!IsSimulationMode(account)||account.Connection.Status!=ConnectionStatus.Connected)
                throw new InvalidDataException("NinjaTrader Simulation mode is required for every order command.");
            if(String.IsNullOrWhiteSpace(command.Instrument)||command.Instrument.Length>128)
                throw new InvalidDataException("MFFU command instrument is invalid.");
            Instrument instrument=Instrument.GetInstrument(command.Instrument);
            if(instrument==null||!String.Equals(instrument.FullName,command.Instrument,StringComparison.Ordinal))
                throw new InvalidDataException("MFFU command instrument did not resolve exactly.");
            switch(command.Operation)
            {
                case "submit":
                    string nameTag=BuildCommandNameTag(command.CommandId);
                    if(command.Quantity<1||command.Quantity>10||String.IsNullOrWhiteSpace(command.Action)||String.IsNullOrWhiteSpace(command.OrderType))
                        throw new InvalidDataException("MFFU submit command is invalid.");
                    if(!String.IsNullOrEmpty(command.Name)&&command.Name.Length>MaxNinjaTraderOrderNameLength)
                        throw new InvalidDataException("MFFU submit command name is too long.");
                    OrderAction action; OrderType type;
                    if(!Enum.TryParse<OrderAction>(command.Action,false,out action)||!Enum.TryParse<OrderType>(command.OrderType,false,out type))
                        throw new InvalidDataException("MFFU submit command action or type is invalid.");
                    if(Double.IsNaN(command.LimitPrice)||Double.IsInfinity(command.LimitPrice)||Double.IsNaN(command.StopPrice)||Double.IsInfinity(command.StopPrice))
                        throw new InvalidDataException("MFFU submit command price is invalid.");
                    var order=account.CreateOrder(instrument,action,type,OrderEntry.Automated,TimeInForce.Day,command.Quantity,
                        command.LimitPrice,command.StopPrice,String.Empty,nameTag,
                        Core.Globals.MaxDate,null);
                    if(order==null) throw new InvalidDataException("MFFU submit command did not create an order.");
                    if(!String.IsNullOrEmpty(order.OrderId)) { ValidateReceiptLabel(order.OrderId); targetOrderIds.Add(order.OrderId); }
                    dispatchStartedAtUtc=DateTime.UtcNow;
                    account.Submit(new[] { order });
                    return;
                case "cancel":
                    Order cancelled=FindWorkingOrder(account,command);
                    ValidateReceiptLabel(cancelled.OrderId);
                    targetOrderIds.Add(cancelled.OrderId);
                    if(targetOrderIds[0]!=command.OrderId)
                        throw new InvalidDataException("Cancel target identity changed.");
                    targetOrders.Add(targetOrderIds[0],cancelled);
                    dispatchStartedAtUtc=DateTime.UtcNow;
                    account.Cancel(new[] { cancelled });
                    return;
                case "change":
                    Order changed=FindWorkingOrder(account,command);
                    if(command.Quantity<1||command.Quantity>10||Double.IsNaN(command.LimitPrice)||Double.IsInfinity(command.LimitPrice)||Double.IsNaN(command.StopPrice)||Double.IsInfinity(command.StopPrice))
                        throw new InvalidDataException("MFFU change command is invalid.");
                    ValidateReceiptLabel(changed.OrderId);
                    targetOrderIds.Add(changed.OrderId);
                    if(targetOrderIds[0]!=command.OrderId)
                        throw new InvalidDataException("Change target identity changed.");
                    targetOrders.Add(targetOrderIds[0],changed);
                    // Subsequent callbacks still carry the original submit tag and
                    // must match its immutable quantity until replacements have a ledger.
                    if(changed.Quantity!=command.Quantity)
                        throw new InvalidDataException("Quantity replacement requires a reconciled order revision.");
                    if(changed.LimitPrice==command.LimitPrice&&changed.StopPrice==command.StopPrice)
                        throw new InvalidDataException("Change requires different order terms.");
                    changed.QuantityChanged=command.Quantity;
                    changed.LimitPriceChanged=command.LimitPrice;
                    changed.StopPriceChanged=command.StopPrice;
                    dispatchStartedAtUtc=DateTime.UtcNow;
                    account.Change(new[] { changed });
                    return;
                case "flatten":
                    throw new InvalidDataException("Instrument-wide flatten lacks an operation-specific broker observation.");
                default:
                    throw new InvalidDataException("Unsupported MFFU Simulation command.");
            }
        }

        private static Order FindWorkingOrder(Account account,MffuSimulationCommand command)
        {
            if(String.IsNullOrWhiteSpace(command.OrderId)||command.OrderId.Length>128)
                throw new InvalidDataException("MFFU command order identity is invalid.");
            lock(account.Orders)
            {
                var matches=account.Orders.Where(o=>o!=null&&o.OrderId==command.OrderId&&o.Instrument!=null&&
                    String.Equals(o.Instrument.FullName,command.Instrument,StringComparison.Ordinal)&&
                    o.OrderState!=OrderState.Filled&&o.OrderState!=OrderState.Cancelled&&o.OrderState!=OrderState.Rejected).ToList();
                if(matches.Count!=1) throw new InvalidDataException("MFFU command must resolve one working Simulation order.");
                return matches[0];
            }
        }

        private static string OptionalQuote(string value)
        { return String.IsNullOrWhiteSpace(value)?"null":Quote(value); }

        private static string Item(Account a,AccountItem item)
        {
            try { return Num(a.Get(item,Currency.UsDollar)); } catch { return "null"; }
        }
        private static string Num(double x)
        { return Double.IsNaN(x)||Double.IsInfinity(x)?"null":x.ToString("R",CultureInfo.InvariantCulture); }
        private static string Call(string method,string url,string body,string token)
        {
            var r=(HttpWebRequest)WebRequest.Create(url); r.Method=method; r.Timeout=4000;
            r.ReadWriteTimeout=4000; r.Proxy=null; r.AllowAutoRedirect=false; r.Accept="application/json";
            if(!String.IsNullOrEmpty(token)) r.Headers[HttpRequestHeader.Authorization]="Bearer "+token;
            if(body!=null){byte[] b=Encoding.UTF8.GetBytes(body);r.ContentType="application/json";r.ContentLength=b.Length;
                using(var s=r.GetRequestStream())s.Write(b,0,b.Length);}
            using(var response=(HttpWebResponse)r.GetResponse())
            using(var reader=new StreamReader(response.GetResponseStream()))return reader.ReadToEnd();
        }
        private static string Quote(string value)
        {
            if(value==null)return "null"; var b=new StringBuilder("\"");
            foreach(char c in value){switch(c){case '"':b.Append("\\\"");break;case '\\':b.Append("\\\\");break;
                case '\n':b.Append("\\n");break;case '\r':b.Append("\\r");break;case '\t':b.Append("\\t");break;
                default:if(c<32)b.Append("\\u").Append(((int)c).ToString("x4"));else b.Append(c);break;}}
            return b.Append('"').ToString();
        }
    }
}
