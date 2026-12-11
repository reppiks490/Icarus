# NinjaTrader Sim101 practice ticket

Open NinjaTrader Desktop on the Windows computer with your local **Sim101** practice account. Connect to the data source you use for practice. Enable the Automated Trading Interface (ATI) on its default port, 36973, in NinjaTrader settings. ICARUS calls the signed NinjaTrader client locally. This ticket is independent of the MFFU readback AddOn.

From an ICARUS checkout, run the following in PowerShell with Python 3.10 or newer and Tkinter installed.

```powershell
.\scripts\Open-IcarusPracticeTicket.ps1
```

An installed ICARUS package also provides `icarus-sim101-ticket` and the terminal command `icarus-sim101 --help`.

1. Click **Check connection**. A successful check confirms local ATI connectivity. Confirm your practice market data and the contract expiry in NinjaTrader.
2. Enter an explicit quarterly **MES** or **MNQ** contract, choose **BUY** or **SELL**, and enter a positive limit price on a 0.25 tick. **Review order** shows the account, contract, price, side, quantity, time in force, and request ID. Confirm to send one DAY limit order to Sim101.
3. Copy the **ticket request ID**. **Check order status** requests the broker's observed state and filled quantity. **Check contract position** reads the signed market position for that contract. A sent receipt alone leaves the fill unconfirmed.
4. To cancel, enter the original ID in **Look up request ID**, choose **Review cancellation**, and confirm. Use **Check order status** to observe the resulting state.
5. Reuse the same ID when reconciling a failed or interrupted attempt. You can paste an earlier ID after reopening the ticket. **New ticket** generates a separate ID for a separate order. Closing ICARUS leaves outstanding orders under NinjaTrader's control.

The terminal interface accepts the same operations. `preflight`, `status`, and `position` are read-only with respect to NinjaTrader. The account is fixed to Sim101. The ICARUS local request journal is stored in `%LOCALAPPDATA%\ICARUS\NinjaTrader\sim101.sqlite3`. Keep this journal to preserve request and order identity across restarts.
