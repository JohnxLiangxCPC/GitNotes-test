using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed class Probe : Form
{
    private const string Host = "tauri.localhost";
    private const string Origin = "https://" + Host + "/";
    private readonly WebView2 web = new() { Dock = DockStyle.Fill };
    private readonly List<string> events = new();
    private readonly string folder, mode, report;
    private uint browserPid;

    private Probe(string folder, string mode, string report)
    {
        this.folder = folder;
        this.mode = mode;
        this.report = report;
        ClientSize = new Size(840, 640);
        Controls.Add(web);
        Shown += async (_, _) =>
        {
            try { await StartAsync(); }
            catch (Exception e)
            {
                Console.Error.WriteLine(e.GetType().Name);
                Mark("failed-start");
            }
        };
    }

    private void Mark(string step)
    {
        if (events.Count >= 32 || step.Length > 128) throw new InvalidDataException();
        events.Add(step);
        var json = JsonSerializer.Serialize(new { pid = Environment.ProcessId, browserPid, mode, events });
        File.WriteAllText(report + ".tmp", json);
        // Windows may briefly lock the old receipt while the host reads it.
        for (int attempt = 0; ; attempt++)
        {
            try
            {
                File.Move(report + ".tmp", report, true);
                break;
            }
            catch (IOException e) when (attempt < 20 && (e.HResult & 0xffff) == 32)
            {
                Thread.Sleep(10);
            }
        }
    }

    // Restrict input to fixed test strings in this isolated WebView. No
    // keyboard installation, system-wide input or remote debugging port.
    private async Task ComposeAsync(CoreWebView2 core, string step)
    {
        if (mode is not ("ime" or "ime-cancel" or "ime-stop" or "ime-history")) return;
        if (mode == "ime-history")
        {
            if (step is "restored-selection" or "typed") await ShortcutAsync(core, "Z");
            if (step == "undone") await ShortcutAsync(core, "Y");
            if (step == "redone")
                await core.CallDevToolsProtocolMethodAsync("Input.insertText",
                    JsonSerializer.Serialize(new { text = "b" }));
        }
        if (step == "held-candidate" && mode == "ime")
        {
            await core.CallDevToolsProtocolMethodAsync("Input.insertText",
                JsonSerializer.Serialize(new { text = "妳📝" }));
            return;
        }
        string? text = step switch
        {
            "saved-1" => "ni",
            "held-phonetic" => "你",
            "held-candidate" when mode is "ime-cancel" or "ime-history" => "",
            _ => null
        };
        if (text is null) return;
        await core.CallDevToolsProtocolMethodAsync("Input.imeSetComposition",
            JsonSerializer.Serialize(new { text, selectionStart = text.Length, selectionEnd = text.Length }));
    }

    // Exercise WebView2's own edit commands, without sending global keystrokes.
    private static async Task ClipboardAsync(CoreWebView2 core, string step)
    {
        var key = step switch
        {
            "saved-1" => "X",
            "cut" => "Z",
            "undone" => "Y",
            "redone" => "V",
            _ => null
        };
        if (key is not null) await ShortcutAsync(core, key);
    }

    private static async Task ShortcutAsync(CoreWebView2 core, string key)
    {
        foreach (var type in new[] { "rawKeyDown", "keyUp" })
        {
            await core.CallDevToolsProtocolMethodAsync("Input.dispatchKeyEvent",
                JsonSerializer.Serialize(new { type, modifiers = 2, key = key.ToLowerInvariant(),
                    code = "Key" + key, windowsVirtualKeyCode = (int)key[0] }));
        }
    }

    private async Task StartAsync()
    {
        Mark("windows");
        var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(folder, "profile"));
        await web.EnsureCoreWebView2Async(env);
        var core = web.CoreWebView2;
        browserPid = core.BrowserProcessId;
        var version = core.Environment.BrowserVersionString;
        File.WriteAllText(report + ".version", version);
        core.SetVirtualHostNameToFolderMapping(Host, Path.Combine(folder, "assets"),
                                                CoreWebView2HostResourceAccessKind.DenyCors);
        core.NavigationStarting += (_, e) => e.Cancel = !e.Uri.StartsWith(Origin + "index.html#");
        core.NavigationCompleted += (_, e) => { if (!e.IsSuccess) Mark("failed-navigation"); };
        core.ProcessFailed += (_, _) => Mark("failed-process");
        core.WebMessageReceived += async (_, e) =>
        {
            if (!e.Source.StartsWith(Origin + "index.html")) throw new InvalidDataException();
            var step = e.TryGetWebMessageAsString();
            Mark(step);
            try
            {
                if (mode.StartsWith("hidden-"))
                {
                    if (step is "undo" or "blocked") await ShortcutAsync(core, "Z");
                    if (step is "redo" or "undone") await ShortcutAsync(core, "Y");
                }
                else if (mode == "clipboard") await ClipboardAsync(core, step);
                else await ComposeAsync(core, step);
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine(ex.GetType().Name);
                Mark(mode == "clipboard" ? "failed-clipboard" : "failed-composition");
            }
        };
        var driver = File.ReadAllText(Path.Combine(folder, "driver.js"));
        await core.AddScriptToExecuteOnDocumentCreatedAsync(
            "const retryQuota = " + (mode == "retry" ? "true" : "false") + ";\n" + driver);
        Activate();
        web.Focus();
        var scenario = mode switch { "retry" => "quota", "ime-history" => "ime-cancel", _ => mode };
        core.Navigate(Origin + "index.html#" + scenario);
    }

    [STAThread]
    public static void Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        Application.Run(new Probe(args[0], args[1], args[2]));
    }
}
