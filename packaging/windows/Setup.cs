using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class Setup {
    [STAThread] static void Main() {
        Application.EnableVisualStyles();
        var f = new Form { Text = "Rack Live Agent", Width = 600, Height = 355, StartPosition = FormStartPosition.CenterScreen };
        var help = new Label { Left = 18, Top = 15, Width = 550, Height = 32, Text = "Ссылка приглашения от доверенного оператора" };
        var input = new TextBox { Left = 18, Top = 48, Width = 530, UseSystemPasswordChar = true };
        var address = new Label { Left = 18, Top = 80, Width = 550, Height = 30, Text = "Сервер: проверьте ссылку" };
        var consent = new CheckBox { Left = 18, Top = 112, Width = 540, Height = 65, Text = "Я разрешаю оператору видеть экран и управлять компьютером. Агент будет автоматически запускаться после входа." };
        var status = new Label { Left = 18, Top = 235, Width = 550, Height = 65, Text = "Подтвердите доступ для установки." };
        var button = new Button { Left = 18, Top = 183, Width = 180, Height = 34, Text = "Подключить", Enabled = false };
        Func<Uri> parse = delegate {
            Uri uri;
            if (!Uri.TryCreate(input.Text.Trim(), UriKind.Absolute, out uri) || uri.Scheme != Uri.UriSchemeHttps || uri.UserInfo.Length != 0 || uri.Fragment.Length != 0 || uri.AbsolutePath != "/api/rdagent/join" || !System.Text.RegularExpressions.Regex.IsMatch(uri.Query, @"^\?code=[A-Za-z0-9_-]{16,128}$")) return null;
            return uri;
        };
        Action update = delegate { var u = parse(); address.Text = u == null ? "Сервер: проверьте ссылку" : "Сервер: " + u.GetLeftPart(UriPartial.Authority); button.Enabled = u != null && consent.Checked; };
        input.TextChanged += delegate { consent.Checked = false; update(); };
        consent.CheckedChanged += delegate { update(); };
        try {
            string invitePath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "racklive-invite.json");
            if (File.Exists(invitePath) && new FileInfo(invitePath).Length <= 8192) {
                var json = new JavaScriptSerializer().Deserialize<System.Collections.Generic.Dictionary<string, object>>(File.ReadAllText(invitePath, Encoding.UTF8));
                object value;
                if (json.TryGetValue("url", out value) && value is string) input.Text = (string)value;
            }
        } catch { status.Text = "Не удалось прочитать приглашение. Вставьте ссылку вручную."; }
        button.Click += delegate {
            Uri uri = parse();
            if (uri == null || !consent.Checked) return;
            string baseUri = uri.GetLeftPart(UriPartial.Authority);
            button.Enabled = false; input.Enabled = false; consent.Enabled = false; status.Text = "Загрузка установщика…";
            Task.Run(delegate {
                string result = Install(uri, baseUri, delegate(string message) { if (!f.IsDisposed) try { f.BeginInvoke((Action)delegate { status.Text = message; }); } catch (InvalidOperationException) { } });
                if (!f.IsDisposed) try { f.BeginInvoke((Action)delegate { status.Text = result; input.Enabled = true; consent.Enabled = true; update(); }); } catch (InvalidOperationException) { }
            });
        };
        f.Controls.AddRange(new Control[] { help, input, address, consent, button, status });
        Application.Run(f);
    }
    static string Install(Uri uri, string baseUri, Action<string> progress) {
        string dir = Path.Combine(Path.GetTempPath(), "RackLiveSetup-" + Guid.NewGuid().ToString("N"));
        string step = "", errors = "";
        try {
            Directory.CreateDirectory(dir);
            string path = Path.Combine(dir, "install.ps1");
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            try {
                var request = (HttpWebRequest)WebRequest.Create(baseUri + "/api/rdagent/install.ps1" + uri.Query);
                request.AllowAutoRedirect = false; request.Timeout = 30000;
                using (var response = (HttpWebResponse)request.GetResponse()) {
                    if ((int)response.StatusCode >= 300) return "Сервер перенаправил загрузку. Проверьте ссылку и адрес сервера.";
                    using (var source = response.GetResponseStream()) using (var target = File.Create(path)) source.CopyTo(target);
                }
            } catch (WebException e) {
                var response = e.Response as HttpWebResponse;
                if (response != null && response.StatusCode == HttpStatusCode.Forbidden) return "Приглашение истекло или уже использовано. Запросите новую ссылку.";
                if (response != null && response.StatusCode == HttpStatusCode.NotFound) return "Установщик не найден на сервере. Проверьте ссылку.";
                return "Не удалось загрузить установщик. Проверьте сеть и доступность сервера.";
            }
            var start = new ProcessStartInfo { FileName = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), @"WindowsPowerShell\v1.0\powershell.exe"), Arguments = "-NoProfile -File \"" + path + "\" -ConfirmedServer \"" + baseUri + "\"", UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true };
            using (var proc = new Process { StartInfo = start }) {
                proc.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) {
                    string s = e.Data;
                    if (s == null || !s.StartsWith("RL_STEP:")) return;
                    step = s.Substring(8).Trim();
                    string message = step == "download" ? "Загрузка агента…" : step == "runtime" ? "Подготовка Python…" : step == "ffmpeg" ? "Подготовка видео…" : step == "enroll" ? "Привязка компьютера…" : step == "autostart" ? "Настройка автозапуска…" : step == "done" ? "Завершение установки…" : null;
                    if (message != null) progress(message);
                };
                proc.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null && errors.Length < 16000) errors += e.Data + "\n"; };
                proc.Start(); proc.BeginOutputReadLine(); proc.BeginErrorReadLine(); proc.WaitForExit();
                if (proc.ExitCode == 0 && step == "done") return "Установка завершена. Проверьте статус в Rack Live.";
                if (errors.IndexOf("PSSecurityException", StringComparison.OrdinalIgnoreCase) >= 0 || errors.IndexOf("UnauthorizedAccess", StringComparison.OrdinalIgnoreCase) >= 0 || errors.IndexOf("running scripts is disabled", StringComparison.OrdinalIgnoreCase) >= 0) return "Политика Windows запретила запуск скрипта. Обратитесь к администратору компьютера.";
                if (errors.Contains("403")) return "Приглашение истекло или уже использовано. Запросите новую ссылку.";
                if (errors.Contains("404")) return "Компонент установки не найден на сервере.";
                if (errors.IndexOf("WebException", StringComparison.OrdinalIgnoreCase) >= 0 || errors.IndexOf("Unable to connect", StringComparison.OrdinalIgnoreCase) >= 0 || errors.IndexOf("resolve the remote name", StringComparison.OrdinalIgnoreCase) >= 0) return "Ошибка сети на этапе «" + StepName(step) + "». Проверьте подключение.";
                return "Не завершён этап «" + StepName(step) + "». Проверьте приглашение и настройки Windows.";
            }
        } catch (Exception) { return "Не удалось запустить установщик. Проверьте доступность PowerShell."; }
        finally { try { Directory.Delete(dir, true); } catch { } }
    }
    static string StepName(string step) {
        switch (step) { case "download": return "загрузка агента"; case "runtime": return "подготовка Python"; case "ffmpeg": return "подготовка видео"; case "enroll": return "привязка"; case "autostart": return "автозапуск"; default: return "запуск"; }
    }
}
