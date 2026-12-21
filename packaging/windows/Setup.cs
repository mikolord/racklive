using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Windows.Forms;

internal static class Setup {
    [STAThread] static void Main() {
        Application.EnableVisualStyles();
        var f = new Form { Text = "Rack Live Agent", Width = 560, Height = 240, StartPosition = FormStartPosition.CenterScreen };
        var help = new Label { Left = 18, Top = 18, Width = 510, Height = 50, Text = "Вставьте одноразовую HTTPS-ссылку Rack Live от доверенного оператора." };
        var input = new TextBox { Left = 18, Top = 72, Width = 510 };
        var button = new Button { Left = 18, Top = 112, Width = 180, Height = 34, Text = "Подключить" };
        button.Click += delegate {
            Uri uri;
            if (!Uri.TryCreate(input.Text.Trim(), UriKind.Absolute, out uri) || uri.Scheme != Uri.UriSchemeHttps || uri.UserInfo.Length != 0 || uri.AbsolutePath != "/api/rdagent/join" || !System.Text.RegularExpressions.Regex.IsMatch(uri.Query, @"^\?code=[A-Za-z0-9_-]{16,128}$")) {
                MessageBox.Show("Нужна действующая HTTPS-ссылка приглашения."); return;
            }
            var baseUri = uri.GetLeftPart(UriPartial.Authority);
            if (MessageBox.Show("Установить агент с сервера " + baseUri + "? Оператор сможет видеть экран и управлять компьютером. Агент будет запускаться после входа.", "Rack Live", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
            var dir = Path.Combine(Path.GetTempPath(), "RackLiveSetup-" + Guid.NewGuid().ToString("N"));
            try {
                Directory.CreateDirectory(dir);
                var path = Path.Combine(dir, "install.ps1");
                ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
                using (var client = new WebClient()) client.DownloadFile(baseUri + "/api/rdagent/install.ps1" + uri.Query, path);
                var proc = Process.Start(new ProcessStartInfo { FileName = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), @"WindowsPowerShell\v1.0\powershell.exe"), Arguments = "-NoProfile -File \"" + path + "\"", UseShellExecute = false });
                proc.WaitForExit();
                MessageBox.Show(proc.ExitCode == 0 ? "Установка завершена. Проверьте статус в Rack Live." : "Установка не завершена. Проверьте срок ссылки и настройки запуска скриптов Windows.");
            } catch (Exception ex) { MessageBox.Show("Не удалось запустить установку. " + ex.Message); }
            finally { try { Directory.Delete(dir, true); } catch { } }
        };
        f.Controls.AddRange(new Control[] { help, input, button });
        Application.Run(f);
    }
}
