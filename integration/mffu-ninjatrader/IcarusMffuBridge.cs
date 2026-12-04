// ICARUS MFFU / NinjaTrader Desktop read-only bridge.
// MFFU credentials stay inside the official NinjaTrader "My NinjaTrader"
// Simulation connection. This AddOn sends local account telemetry only;
// it intentionally has no order, cancel, change or flatten implementation.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using NinjaTrader.Cbi;
using NinjaTrader.NinjaScript;

namespace NinjaTrader.NinjaScript.AddOns
{
    public class IcarusMffuBridge : AddOnBase
    {
        private Thread worker;
        private volatile bool stopping;
        private string baseUrl, pairingCode, accountName, bridgeToken, lastErrorMessage;
        private readonly object lifecycleLock = new object();
        private readonly Queue<string> lifecycleEvents = new Queue<string>();
        private const int MaxLifecycleEvents = 512;
        private Account subscribedAccount;
        private bool lifecycleReadbackFault;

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
                worker = null; bridgeToken = null;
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
            while(!stopping)
            {
                try
                {
                    if(baseUrl==null) LoadConfig();
                    if(bridgeToken==null)
                    {
                        string reply=Call("POST",baseUrl+"/api/mffu-bridge/pair",
                            "{\"pairing_code\":"+Quote(pairingCode)+"}",null);
                        var match=Regex.Match(reply,"\"bridge_token\"\\s*:\\s*\"(?<t>[A-Za-z0-9_-]+)\"");
                        if(!match.Success) throw new InvalidDataException("Pairing response omitted bridge token.");
                        bridgeToken=match.Groups["t"].Value; pairingCode=null; ConsumePairCode();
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
                    if(snapshotConnected) FlushLifecycleEvents();
                    Call("GET",baseUrl+"/api/mffu-bridge/commands",null,bridgeToken); // always returns no orders
                    lastErrorMessage=null;
                }
                catch(Exception ex)
                {
                    if(IsUnauthorized(ex))
                    {
                        stopping=true;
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
                if(lifecycleEvents.Count>=MaxLifecycleEvents)
                {
                    lifecycleReadbackFault=true;
                    return;
                }
                lifecycleEvents.Enqueue(json);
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
            string json="{\"schema_version\":\"icarus.mffu-ninjatrader-event/1\",\"event_id\":"+Quote(Guid.NewGuid().ToString("N"))+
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
            string json="{\"schema_version\":\"icarus.mffu-ninjatrader-event/1\",\"event_id\":"+Quote(Guid.NewGuid().ToString("N"))+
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
                string json;
                lock(lifecycleLock)
                {
                    if(lifecycleReadbackFault) throw new InvalidDataException("Order/execution readback queue is no longer trustworthy.");
                    if(lifecycleEvents.Count==0) return;
                    json=lifecycleEvents.Peek();
                }
                string reply=Call("POST",baseUrl+"/api/mffu-bridge/event",json,bridgeToken);
                bool authorizedFalse=Regex.IsMatch(reply,"\\\"execution_authorized\\\"\\s*:\\s*false");
                bool accepted=Regex.IsMatch(reply,"\\\"accepted\\\"\\s*:\\s*true");
                bool duplicate=Regex.IsMatch(reply,"\\\"duplicate\\\"\\s*:\\s*true");
                if(!authorizedFalse||(!accepted&&!duplicate))
                    throw new InvalidDataException("NinjaTrader lifecycle event was not acknowledged as readback-only.");
                lock(lifecycleLock)
                {
                    if(lifecycleEvents.Count==0||lifecycleEvents.Peek()!=json)
                    {
                        lifecycleReadbackFault=true;
                        throw new InvalidDataException("Order/execution readback queue order changed unexpectedly.");
                    }
                    lifecycleEvents.Dequeue();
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
