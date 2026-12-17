using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Management;
using System.Net;
using System.Net.NetworkInformation;
using System.Threading;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("Workflow Runner")]
[assembly: System.Reflection.AssemblyProduct("Workflow Runner")]

internal static class Launcher
{
    const string Title = "Workflow Runner";
    const string Url = "http://127.0.0.1:8501/";
    static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Python = Path.Combine(Root, @".venv\Scripts\python.exe");

    static bool Listening()
    {
        foreach (var endpoint in IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners())
            if (endpoint.Port == 8501 && (endpoint.Address.Equals(IPAddress.Loopback)
                || endpoint.Address.Equals(IPAddress.Any))) return true;
        return false;
    }

    static bool ExistingRunner()
    {
        using (var search = new ManagementObjectSearcher(
            "SELECT ExecutablePath, CommandLine FROM Win32_Process WHERE Name='python.exe'"))
        using (var results = search.Get())
        {
            foreach (ManagementObject item in results)
            {
                string cmd = Convert.ToString(item["CommandLine"]);
                if (String.Equals(Python, Convert.ToString(item["ExecutablePath"]),
                                  StringComparison.OrdinalIgnoreCase)
                    && cmd.Contains("streamlit run app.py") && cmd.Contains("--server.port 8501"))
                    return true;
            }
        }
        return false;
    }

    static bool Ready()
    {
        try {
            var request = (HttpWebRequest)WebRequest.Create(Url + "_stcore/health");
            request.Proxy = null;
            request.AllowAutoRedirect = false;
            request.Timeout = 700;
            request.ReadWriteTimeout = 700;
            using (var response = (HttpWebResponse)request.GetResponse())
            using (var reader = new StreamReader(response.GetResponseStream()))
                return response.StatusCode == HttpStatusCode.OK && reader.ReadToEnd().Trim() == "ok";
        } catch (WebException) { return false; }
    }

    static void Open()
    {
        try {
            Process.Start(new ProcessStartInfo(Url) { UseShellExecute = true });
        } catch {
            MessageBox.Show("เปิดเบราว์เซอร์แล้วไปที่ " + Url, Title);
        }
    }

    static void Stop(Process server)
    {
        if (server == null || server.HasExited) return;
        var stop = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "taskkill.exe"),
                                       "/PID " + server.Id + " /T /F")
            { UseShellExecute = false, CreateNoWindow = true };
        using (var p = Process.Start(stop)) p.WaitForExit(5000);
        if (!server.WaitForExit(2000)) throw new Exception("ปิดเซิร์ฟเวอร์ไม่สำเร็จ");
    }

    static void Tray(Process server)
    {
        using (var menu = new ContextMenuStrip())
        using (var icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath))
        using (var tray = new NotifyIcon())
        using (var timer = new System.Windows.Forms.Timer())
        {
            menu.Items.Add("เปิด Workflow Runner", null, delegate { Open(); });
            menu.Items.Add("ปิดเซิร์ฟเวอร์", null, delegate {
                if (MessageBox.Show("งานที่กำลังรันจะหยุดลง ต้องการปิดเซิร์ฟเวอร์หรือไม่?",
                    Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question,
                    MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
                try { Stop(server); Application.ExitThread(); }
                catch (Exception ex) { MessageBox.Show(ex.Message, Title); }
            });
            tray.Text = Title;
            tray.Icon = icon;
            tray.ContextMenuStrip = menu;
            tray.DoubleClick += delegate { Open(); };
            tray.Visible = true;
            timer.Interval = 1500;
            timer.Tick += delegate { if (server.HasExited) Application.ExitThread(); };
            timer.Start();
            Open();
            Application.Run();
            tray.Visible = false;
        }
    }

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Process server = null;
        try {
            using (var gate = new Mutex(false, @"Local\WorkflowRunner_8501_Start"))
            {
                try { if (!gate.WaitOne(0)) return; }
                catch (AbandonedMutexException) { }
                try {
                    if (!File.Exists(Python) || !File.Exists(Path.Combine(Root, "app.py")))
                        throw new Exception("โปรดเปิดจากโฟลเดอร์โปรเจกต์ที่มี app.py และ .venv");
                    if (Listening()) {
                        if (!ExistingRunner())
                            throw new Exception("มีโปรแกรมอื่นใช้พอร์ต 8501 กรุณาตรวจสอบก่อนเปิดแอป");
                    } else {
                        var info = new ProcessStartInfo(Python,
                            "-m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 " +
                            "--server.headless true --browser.gatherUsageStats false --server.fileWatcherType none")
                            { WorkingDirectory = Root, UseShellExecute = false, CreateNoWindow = true };
                        server = Process.Start(info);
                    }
                    var clock = Stopwatch.StartNew();
                    while (!Ready()) {
                        if ((server != null && server.HasExited) || clock.Elapsed.TotalSeconds > 35)
                            throw new Exception("เริ่มแอปไม่สำเร็จ ลองเปิด Start.cmd เพื่อดูข้อความผิดพลาด");
                        Thread.Sleep(250);
                    }
                } finally { gate.ReleaseMutex(); }
            }
            if (server == null) Open();
            else Tray(server);
        } catch (Exception ex) {
            if (server != null && !server.HasExited) {
                try { Stop(server); } catch { }
            }
            MessageBox.Show(ex.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
        } finally { if (server != null) server.Dispose(); }
    }
}
