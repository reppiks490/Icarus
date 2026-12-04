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
            values.TryGetValue("server_url",out baseUrl);
            values.TryGetValue("pairing_code",out pairingCode);
            values.TryGetValue("account_name",out accountName);
            if(String.IsNullOrWhiteSpace(baseUrl)||String.IsNullOrWhiteSpace(pairingCode)||String.IsNullOrWhiteSpace(accountName))
                throw new InvalidDataException("Set server_url, pairing_code and account_name in IcarusMffuBridge.txt.");
            if(!baseUrl.StartsWith("http://127.0.0.1:",StringComparison.OrdinalIgnoreCase) &&
               !baseUrl.StartsWith("http://localhost:",StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Only a loopback ICARUS URL is allowed.");
            baseUrl=baseUrl.TrimEnd('/');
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
                            a.Connection.Options!=null&&String.Equals(a.Connection.Options.Name,"My NinjaTrader",StringComparison.OrdinalIgnoreCase)).ToList();
                        if(candidates.Count==1) account=candidates[0];
                    }
                    if(account!=null) SendSnapshot(account);
                    Call("GET",baseUrl+"/api/mffu-bridge/commands",null,bridgeToken); // server remains order-blocked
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

        private void ConsumePairCode()
        {
            var lines=File.ReadAllLines(ConfigPath);
            for(int i=0;i<lines.Length;i++) if(lines[i].TrimStart().StartsWith("pairing_code=",StringComparison.OrdinalIgnoreCase))
                lines[i]="pairing_code=";
            File.WriteAllLines(ConfigPath,lines);
        }

        private void SendSnapshot(Account a)
        {
            bool connected=a.Connection!=null&&a.Connection.Status==ConnectionStatus.Connected;
            var positions=new List<string>(); lock(a.Positions) foreach(Position p in a.Positions)
                if(p!=null&&p.Instrument!=null&&p.Quantity!=0)
                    positions.Add("{\"instrument\":"+Quote(p.Instrument.FullName)+",\"quantity\":"+p.Quantity.ToString(CultureInfo.InvariantCulture)+
                        ",\"average_price\":"+Num(p.AveragePrice)+",\"market_position\":"+Quote(p.MarketPosition.ToString())+"}");
            var orders=new List<string>(); lock(a.Orders) foreach(Order o in a.Orders)
                if(o!=null&&o.Instrument!=null&&o.OrderState!=OrderState.Filled&&o.OrderState!=OrderState.Cancelled&&o.OrderState!=OrderState.Rejected)
                    orders.Add("{\"instrument\":"+Quote(o.Instrument.FullName)+",\"name\":"+Quote(String.IsNullOrWhiteSpace(o.Name)?"order":o.Name)+
                        ",\"state\":"+Quote(o.OrderState.ToString())+",\"quantity\":"+o.Quantity.ToString(CultureInfo.InvariantCulture)+"}");
            var json="{\"schema_version\":\"icarus.mffu-ninjatrader/1\",\"platform\":\"NinjaTrader\",\"connection_name\":"+
                Quote(a.Connection==null?"":a.Connection.Options.Name)+",\"connected\":"+(connected?"true":"false")+
                ",\"account_name\":"+Quote(a.Name)+",\"account_type\":\"Simulation\",\"currency\":\"USD\",\"cash\":"+
                Item(a,AccountItem.CashValue)+",\"net_liquidation\":"+Item(a,AccountItem.NetLiquidation)+",\"unrealized_pnl\":"+
                Item(a,AccountItem.UnrealizedProfitLoss)+",\"buying_power\":"+Item(a,AccountItem.BuyingPower)+",\"initial_margin\":"+Item(a,AccountItem.InitialMargin)+
                ",\"maintenance_margin\":"+Item(a,AccountItem.MaintenanceMargin)+",\"intraday_margin\":"+Item(a,AccountItem.IntradayMargin)+
                ",\"excess_initial_margin\":"+Item(a,AccountItem.ExcessInitialMargin)+",\"excess_maintenance_margin\":"+Item(a,AccountItem.ExcessMaintenanceMargin)+
                ",\"excess_intraday_margin\":"+Item(a,AccountItem.ExcessIntradayMargin)+",\"positions\":["+String.Join(",",positions)+"],\"open_orders\":["+String.Join(",",orders)+"]}";
            Call("POST",baseUrl+"/api/mffu-bridge/snapshot",json,bridgeToken);
        }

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
