// Native Windows launcher. Compile with build.ps1 and the .NET Framework 4.x compiler.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;

internal sealed class Preview {
    internal readonly Window Window;
    static readonly string Root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
    readonly RadioButton fake;
    readonly CheckBox ollama;
    readonly TextBox task;
    readonly Button run;
    Process running;
    bool cancelled;
    T Find<T>(string name) where T : class { return (T)Window.FindName(name); }

    internal Preview() {
        var assembly = Assembly.GetExecutingAssembly();
        using (var xaml = assembly.GetManifestResourceStream("Preview.xaml"))
            Window = (Window)XamlReader.Load(xaml);
        using (var png = assembly.GetManifestResourceStream("Logo.png")) {
            var logo = new BitmapImage();
            logo.BeginInit();
            logo.CacheOption = BitmapCacheOption.OnLoad;
            logo.StreamSource = png;
            logo.EndInit();
            Find<Image>("Logo").Source = logo;
        }
        fake = Find<RadioButton>("Fake");
        ollama = Find<CheckBox>("Ollama");
        run = Find<Button>("Run");
        task = Find<TextBox>("TaskText");
        foreach (Button preset in Find<WrapPanel>("Presets").Children) {
            preset.Click += delegate {
                if ((string)preset.Tag == "演示流程") ollama.IsChecked = false;
                task.Text = (string)preset.Tag;
            };
        }
        fake.Checked += UpdateHints;
        fake.Unchecked += UpdateHints;
        ollama.Checked += UpdateHints;
        ollama.Unchecked += UpdateHints;
        run.Click += async delegate {
            if (running != null) { Stop(); return; }
            await Submit(Confirm);
        };
        Window.Closing += delegate { Stop(); };
    }

    void UpdateHints(object sender, RoutedEventArgs e) {
        Find<TextBlock>("ScopeHint").Text = fake.IsChecked == true
            ? "使用内置测试图，不读取你的屏幕。"
            : "填进程名。仅在你确认后读取该应用的窗口和控件。";
        bool useModel = ollama.IsChecked == true;
        Find<TextBlock>("ModelHint").Text = useModel
            ? "仅连接 127.0.0.1:11434。请使用可信的本机模型。"
            : "默认使用离线脚本和快捷指令，无需密钥。";
        if (useModel && task.Text == "演示流程") task.Text = "请描述画面里有哪些内容。";
        if (!useModel && task.Text == "请描述画面里有哪些内容。") task.Text = "演示流程";
    }

    void Status(string state, string message, string color) {
        Find<FrameworkElement>("Empty").Visibility = Visibility.Collapsed;
        var label = Find<TextBlock>("State");
        label.Foreground = (Brush)new BrushConverter().ConvertFromString(color);
        label.Text = state;
        Find<TextBlock>("Output").Text = message;
        Find<ScrollViewer>("Scroll").ScrollToTop();
    }

    void Stop() {
        if (running == null) return;
        cancelled = true;
        run.IsEnabled = false;
        try { running.StandardInput.Close(); } catch (InvalidOperationException) { }
    }

    bool Confirm(string notice) {
        return MessageBox.Show(Window, notice, "Freefall  ·  确认共享范围",
            MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) == MessageBoxResult.Yes;
    }

    internal async Task Submit(Func<string, bool> confirm) {
        string app = fake.IsChecked == true ? "" : Find<TextBox>("Target").Text.Trim();
        string model = ollama.IsChecked == true ? Find<TextBox>("Model").Text.Trim() : "";
        string instruction = task.Text.Trim();
        if ((fake.IsChecked != true && app == "") || (ollama.IsChecked == true && model == "") || instruction == "") {
            Status("信息不全", "请填写指令和已选功能需要的进程名或模型名。", "#FFA47E");
            return;
        }
        if (app != "" || model != "") {
            string notice = app == "" ? "本次使用模拟桌面。" :
                "本次只读取「" + app + "」最上层可见实例的所有可捕获窗口和控件文字，可能含敏感内容。";
            notice += model == "" ? "\n使用离线脚本，本次不联系模型服务。" :
                "\n画面、指令和控件文字可能发给 127.0.0.1:11434 上的 " + model +
                "。请确认这是你信任的本地服务，且不会转发数据。";
            notice += "\n\n只预演，不执行动作。是否同意本次共享？";
            if (!confirm(notice)) {
                Find<TextBlock>("Meta").Text = "Freefall  0.3.0    /    Windows x64";
                Status("已取消", "未启动客户端，未共享画面。", "#BCC3D0");
                return;
            }
        }
        var req = new { scope = app == "" ? "fake" : "app", app, model, task = instruction, approved = new [] {app, model} };
        byte[] input = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(req) + "\n");
        var start = new ProcessStartInfo {
            FileName = Path.Combine(Root, @"brain\python\python.exe"),
            WorkingDirectory = Root,
            Arguments = "-I -B -X utf8 preview.py --ui --watch",
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        start.EnvironmentVariables.Clear();
        foreach (string key in new [] { "SystemRoot", "WINDIR", "USERPROFILE", "TEMP", "TMP", "LOCALAPPDATA" }) {
            string value = Environment.GetEnvironmentVariable(key);
            if (!String.IsNullOrEmpty(value)) start.EnvironmentVariables[key] = value;
        }
        cancelled = false;
        Find<StackPanel>("Form").IsEnabled = false;
        run.Content = "停止预演";
        Find<TextBlock>("Meta").Text = (model == "" ? "离线预演" : "本机 Ollama") + "    /    " +
            (app == "" ? "模拟桌面" : app + "    /    连按两次 Esc 可停止");
        Status("预演中", "正在启动 Windows 客户端…", "#FFAC88");
        try {
            using (var child = Process.Start(start)) {
                running = child;
                var stdout = child.StandardOutput.ReadToEndAsync();
                var stderr = child.StandardError.ReadToEndAsync();
                child.StandardInput.BaseStream.Write(input, 0, input.Length);
                child.StandardInput.BaseStream.Flush();
                await Task.Run(() => child.WaitForExit());
                string result = (await stdout).Trim();
                await stderr;
                if (cancelled) Status("已停止", "你已停止本次预演。", "#BCC3D0");
                else if (child.ExitCode == 0 && result != "") Status("预演完成", result, "#91DFBF");
                else Status("未完成", result != "" ? result : "启动失败，请检查文件是否完整。", "#FFAC88");
            }
        } catch (Exception ex) {
            Status("未完成", "无法启动预演。请完整解压后重试。\n" + ex.GetType().Name, "#FFAC88");
        } finally {
            running = null;
            run.IsEnabled = true;
            run.Content = "开始预演";
            Find<StackPanel>("Form").IsEnabled = true;
        }
    }

    [STAThread] static void Main() {
        var app = new Application();
        app.Run(new Preview().Window);
    }
}
