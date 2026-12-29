using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class Probe
{
    [STAThread]
    static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        using var form = new Form { ClientSize = new Size(840, 640) };
        using var web = new WebView2 { Dock = DockStyle.Fill };
        form.Controls.Add(web);
        const string host = "tauri.localhost";
        string url = "https://" + host + "/index.html#" + args[1] + ":" +
            Convert.ToBase64String(File.ReadAllBytes(Path.Combine(args[0], "input")));
        var code = 1;
        form.Shown += async (_, _) =>
        {
            var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(args[0], "profile"));
            await web.EnsureCoreWebView2Async(env);
            var core = web.CoreWebView2;
            Console.WriteLine("WebView2 {0} host {1}", env.BrowserVersionString, Environment.ProcessId);
            core.SetVirtualHostNameToFolderMapping(host, Path.GetFullPath("bridge/assets"),
                CoreWebView2HostResourceAccessKind.DenyCors);
            core.NavigationStarting += (_, e) => e.Cancel = e.Uri != url;
            core.WebMessageReceived += (_, e) =>
            {
                string msg = e.TryGetWebMessageAsString();
                if (e.Source.StartsWith("https://" + host + "/index.html") && msg.StartsWith("ok:"))
                {
                    File.WriteAllText(Path.Combine(args[0], args[1]), msg[3..]);
                    code = 0;
                }
                else Console.Error.WriteLine(msg);
                form.BeginInvoke(new Action(form.Close));
            };
            web.Focus();
            core.Navigate(url);
        };
        Application.Run(form);
        return code;
    }
}
