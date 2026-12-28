using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Jarvis Core Setup")]
[assembly: AssemblyCompany("tonnelbusiness & ibodullosafarovv")]
[assembly: AssemblyProduct("Jarvis Core")]
[assembly: AssemblyVersion("1.1.0.0")]

internal sealed class Setup : Form
{
    readonly FieldBox field = new FieldBox();
    readonly TextBox directory;
    readonly Toggle qwen = new Toggle(), shortcut = new Toggle(), python = new Toggle();
    readonly ProgressLine bar = new ProgressLine();
    readonly Orb orb = new Orb();
    readonly Label status, details;
    readonly Button choose, install;
    bool running, done;
    string target;
    volatile string reason;
    const string marker = ".jarvis-core-install";
    const string identity = "Jarvis Core Setup 1";
    readonly object logLock = new object();

    [STAThread]
    static int Main(string[] args)
    {
        try {
            if (args.Length == 2 && args[0] == "--verify-payload") {
                // Test the embedded archive without installing dependencies.
                if (Directory.Exists(args[1])) return 2;
                Extract(Path.GetFullPath(args[1]));
                return 0;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (args.Length == 1 && args[0] == "--uninstall") return Uninstall();
            if (args.Length == 2 && args[0] == "--remove") return Remove(args[1]);
            Application.Run(new Setup());
            return 0;
        } catch (Exception error) {
            if (args.Length == 0 || args[0] != "--verify-payload") Notice.Say(null,error.Message);
            return 1;
        }
    }

    Label TextAt(string value, int x, int y, int width, int height, Font font, Color color, ContentAlignment align = ContentAlignment.MiddleLeft)
    {
        var t = new Label { Text = value, ForeColor = color, Bounds = new Rectangle(x,y,width,height), Font = font,
            TextAlign = align, UseMnemonic = false };
        Controls.Add(t);
        return t;
    }

    Button ActionAt(string text, Rectangle place, bool primary)
    {
        var b = new RoundButton(primary) { Text = text, Bounds = place };
        Controls.Add(b);
        return b;
    }

    void Option(Toggle box, int y, string text)
    {
        box.Bounds = new Rectangle(384,y,348,36);
        box.Text = text;
        box.Checked = true;
        Controls.Add(box);
    }

    public Setup()
    {
        SuspendLayout(); // масштаб экрана применяется один раз, когда всё расставлено
        Text = "Установка Jarvis Core";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Font = Theme.Text(10);
        AutoScaleDimensions = new SizeF(96,96);
        AutoScaleMode = AutoScaleMode.Dpi;
        BackColor = Theme.Surface;
        ForeColor = Theme.Ink;
        ClientSize = new Size(760,480);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        Controls.Add(new Brand { Bounds = new Rectangle(28,22,26,26) });
        TextAt("Jarvis Core",58,17,134,34,Theme.Medium(16),Theme.Ink);
        Controls.Add(new Founders { Bounds = new Rectangle(384,16,348,38) });

        orb.Bounds = new Rectangle(28,66,316,292);
        Controls.Add(orb);
        status = TextAt("Готов к установке",28,364,316,34,Theme.Medium(14),Theme.Ink,ContentAlignment.MiddleCenter);
        details = TextAt("",28,398,316,44,Theme.Text(9),Theme.Muted,ContentAlignment.TopCenter);

        TextAt("Папка установки",381,70,348,24,Theme.Text(9.5f),Theme.Muted);
        directory = field.Input;
        directory.Text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","Jarvis Core");
        field.Bounds = new Rectangle(384,98,244,44);
        Controls.Add(field);
        choose = ActionAt("Обзор…",new Rectangle(638,98,94,44),false);
        choose.Click += delegate {
            using (var d = new FolderBrowserDialog {Description="Выберите папку. В ней будет создана папка Jarvis Core."})
                if (d.ShowDialog(this) == DialogResult.OK) directory.Text = Path.Combine(d.SelectedPath, "Jarvis Core");
        };
        Option(qwen,170,"Qwen 3.5 для диалога и пилота");
        Option(shortcut,218,"Ярлык на рабочем столе");
        Option(python,266,"Python 3.12, если его нет");
        qwen.CheckedChanged += delegate { Describe(); };
        Describe();
        install = ActionAt("Установить",new Rectangle(384,346,348,50),true);
        install.Click += delegate { StartInstall(); };
        AcceptButton = install;
        ActiveControl = install;
        bar.Bounds = new Rectangle(28,456,704,4);
        bar.Visible = false;
        Controls.Add(bar);
        FormClosing += delegate(object sender, FormClosingEventArgs e) {
            if (running && e.CloseReason == CloseReason.UserClosing) {
                e.Cancel = true;
                Notice.Say(this,"Установка ещё идёт. Дождитесь её завершения.");
            }
        };
        ResumeLayout(false);
        PerformLayout();
    }

    protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e); Theme.DarkTitle(this); }

    void Describe()
    {
        details.Text = "Компоненты скачаются из интернета.\n" +
            (qwen.Checked ? "Нужно около 15 ГБ на диске." : "Нужно около 6 ГБ на диске.");
    }

    const string uninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\JarvisCore";

    static bool IsOurs(string folder)
    {
        string stamp = Path.Combine(folder,marker);
        return File.Exists(stamp) && File.ReadAllText(stamp) == identity &&
            (File.GetAttributes(folder) & FileAttributes.ReparsePoint) == 0;
    }

    // Программы, запущенные из папки установки: их файлы нельзя ни заменить, ни удалить.
    static bool IsRunning(string folder)
    {
        string prefix = Path.GetFullPath(folder).TrimEnd('\\') + "\\";
        int self = Process.GetCurrentProcess().Id;
        foreach (var p in Process.GetProcesses()) using (p) {
            try {
                if (p.Id != self && p.MainModule.FileName.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)) return true;
            } catch (Exception) { } // системные процессы путь не показывают
        }
        return false;
    }

    // Запись в «Параметры → Приложения». Только для текущего пользователя, без прав администратора.
    static void Register(string folder)
    {
        string exe = Path.Combine(folder,"Uninstall.exe");
        if (!String.Equals(Application.ExecutablePath,exe,StringComparison.OrdinalIgnoreCase)) File.Copy(Application.ExecutablePath,exe,true);
        using (var key = Registry.CurrentUser.CreateSubKey(uninstallKey)) {
            key.SetValue("DisplayName","Jarvis Core");
            key.SetValue("DisplayVersion","1.1.0");
            key.SetValue("Publisher","tonnelbusiness & ibodullosafarovv");
            key.SetValue("DisplayIcon",Path.Combine(folder,"Jarvis.exe"));
            key.SetValue("InstallLocation",folder);
            key.SetValue("UninstallString","\"" + exe + "\" --uninstall");
            key.SetValue("NoModify",1,RegistryValueKind.DWord);
            key.SetValue("NoRepair",1,RegistryValueKind.DWord);
        }
    }

    static int Uninstall()
    {
        string folder = Path.GetDirectoryName(Application.ExecutablePath);
        if (!IsOurs(folder)) throw new IOException("Это не папка Jarvis Core.");
        if (!Notice.Ask("Удалить Jarvis Core вместе с моделями, задачами, настройками и голосовым профилем?\n\n" + folder +
                "\n\nОтменить удаление нельзя. Python останется на компьютере.","Удалить","Оставить")) return 1;
        // Файл не может удалить сам себя: заканчивает копия из временной папки.
        string copy = Path.Combine(Path.GetTempPath(),"Jarvis-Uninstall-" + Guid.NewGuid().ToString("N") + ".exe");
        File.Copy(Application.ExecutablePath,copy);
        Process.Start(new ProcessStartInfo(copy,"--remove \"" + folder + "\"") {UseShellExecute=false,WorkingDirectory=Path.GetTempPath()});
        return 0;
    }

    static int Remove(string folder)
    {
        folder = Path.GetFullPath(folder).TrimEnd('\\');
        if (folder.Length < 4 || !IsOurs(folder)) throw new IOException("Это не папка Jarvis Core.");
        for (int i = 0; i < 20 && IsRunning(folder); i++) Thread.Sleep(250);
        while (IsRunning(folder))
            if (!Notice.Ask("Закройте Jarvis: меню значка возле часов, затем «Выход».","Повторить","Отмена")) return 1;
        Notice.Wait("Удаляю Jarvis Core. Это займёт около минуты.",delegate { Delete(folder); });
        Notice.Say(null,"Jarvis Core удалён.");
        return 0;
    }

    static void Delete(string folder)
    {
        foreach (var place in new[] {Environment.SpecialFolder.DesktopDirectory,Environment.SpecialFolder.Programs}) {
            string link = Path.Combine(Environment.GetFolderPath(place),"Jarvis Core.lnk");
            if (File.Exists(link)) File.Delete(link);
        }
        // Метка удаляется последней: прерванное удаление можно повторить. Ссылки на другие папки не раскрываются.
        foreach (string dir in Directory.GetDirectories(folder)) Directory.Delete(dir,true);
        foreach (string file in Directory.GetFiles(folder))
            if (Path.GetFileName(file) != marker) { File.SetAttributes(file,FileAttributes.Normal); File.Delete(file); }
        File.Delete(Path.Combine(folder,marker));
        Directory.Delete(folder);
        Registry.CurrentUser.DeleteSubKeyTree(uninstallKey,false);
    }

    static void Extract(string folder)
    {
        string prefix = Path.GetFullPath(folder).TrimEnd('\\') + "\\";
        string stamp = Path.Combine(folder,marker);
        if (Directory.Exists(folder) && Directory.GetFileSystemEntries(folder).Length > 0 &&
            (!File.Exists(stamp) || File.ReadAllText(stamp) != identity))
            throw new IOException("Выберите пустую папку для Jarvis Core.");
        Directory.CreateDirectory(folder);
        if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Выберите обычную папку на диске.");
        File.WriteAllText(stamp,identity);
        using (Stream source = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
        using (var zip = new ZipArchive(source,ZipArchiveMode.Read)) {
            foreach (var entry in zip.Entries) {
                if (String.IsNullOrEmpty(entry.Name)) continue;
                string dest = Path.GetFullPath(Path.Combine(folder,entry.FullName));
                if (!dest.StartsWith(prefix,StringComparison.OrdinalIgnoreCase) || entry.FullName.Contains(":"))
                    throw new InvalidDataException("Ошибка архива.");
                string parent = Path.GetDirectoryName(dest);
                Directory.CreateDirectory(parent);
                if ((File.GetAttributes(parent) & FileAttributes.ReparsePoint) != 0 ||
                    (File.Exists(dest) && (File.GetAttributes(dest) & FileAttributes.ReparsePoint) != 0))
                    throw new InvalidDataException("Обнаружена ссылка. Выберите пустую папку.");
                using (Stream input = entry.Open())
                using (Stream output = File.Create(dest)) input.CopyTo(output);
            }
        }
    }

    void StartInstall()
    {
        if (running) return;
        if (done) {
            Process.Start(new ProcessStartInfo(Path.Combine(target,"Jarvis.exe")) { WorkingDirectory=target });
            Close();
            return;
        }
        try {
            string path = directory.Text.Trim();
            if (!Environment.Is64BitOperatingSystem || String.IsNullOrEmpty(path) || !Path.IsPathRooted(path)
                    || path.StartsWith("\\") || path.IndexOf('"') >= 0)
                throw new IOException("Нужна Windows x64 и локальная папка.");
            target = Path.GetFullPath(path).TrimEnd('\\');
            if (Directory.Exists(target) && IsRunning(target))
                throw new IOException("Jarvis сейчас работает. Закройте его через значок возле часов и повторите.");
            if (target.Length < 4 || target.Length > 125)
                throw new IOException("Выберите короткий путь к отдельной папке.");
            var drive = new DriveInfo(Path.GetPathRoot(target));
            if (drive.AvailableFreeSpace < (qwen.Checked ? 10L : 4L)*1024*1024*1024)
                throw new IOException("На диске мало свободного места.");
        } catch (Exception ex) {
            Notice.Say(this,ex.Message);
            return;
        }
        string options = (qwen.Checked ? " -WithQwen" : "") + (shortcut.Checked ? " -Shortcut" : "") +
            (python.Checked ? " -InstallPython" : "");
        running = true;
        reason = null;
        foreach (Control c in new Control[] {qwen,shortcut,python,install,field,choose}) c.Enabled=false;
        status.Text="Распаковка файлов…";
        bar.Value=3;
        bar.Visible=true;
        orb.Speed=1.15;
        install.Text="Устанавливаю";
        details.Text="Окно можно свернуть. Журнал пишется в install.log.";
        new Thread(delegate() {
            string error = null;
            try {
                Extract(target);
                string ps = Path.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe");
                var info = new ProcessStartInfo(ps,"-NoProfile -NonInteractive -ExecutionPolicy Bypass -File \""+
                    Path.Combine(target,"setup.ps1")+"\""+options) {
                    UseShellExecute=false, CreateNoWindow=true, WorkingDirectory=target,
                    RedirectStandardOutput=true, RedirectStandardError=true,
                    StandardOutputEncoding=Encoding.UTF8, StandardErrorEncoding=Encoding.UTF8 };
                using (var proc = new Process {StartInfo=info}) {
                    proc.OutputDataReceived += Report;
                    proc.ErrorDataReceived += Report;
                    proc.Start();
                    proc.BeginOutputReadLine();
                    proc.BeginErrorReadLine();
                    proc.WaitForExit();
                    if (proc.ExitCode != 0 || !File.Exists(Path.Combine(target,"Jarvis.exe")))
                        throw new IOException((reason ?? "Установка прервалась") + ".\n\nПодробности в файле install.log в папке программы. Нажмите «Повторить»: уже скачанное не загружается заново.");
                }
                Register(target);
            } catch (Exception ex) { error = ex.Message; }
            BeginInvoke((Action)delegate {
                running=false;
                orb.Speed=.3;
                done=error==null;
                install.Enabled=true;
                install.Text=done ? "Запустить Jarvis" : "Повторить";
                if (done) {
                    bar.Value=100;
                    status.Text="Jarvis Core установлен";
                    details.Text="При первом запуске загрузится модель распознавания речи.";
                } else {
                    status.Text="Установка прервана";
                    details.Text="Нажмите «Повторить», чтобы продолжить с этого места.";
                    field.Enabled=choose.Enabled=python.Enabled=shortcut.Enabled=qwen.Enabled=true;
                    Notice.Say(this,error);
                }
            });
        }) {IsBackground=true}.Start();
    }

    void Report(object sender,DataReceivedEventArgs args)
    {
        string line=args.Data;
        if (String.IsNullOrEmpty(line)) return;
        try { lock(logLock) File.AppendAllText(Path.Combine(target,"install.log"),line+Environment.NewLine); }
        catch (IOException) { }
        if (line.StartsWith("ERROR|")) reason = line.Substring(6).TrimEnd('.');
        if (!line.StartsWith("STEP|")) return;
        string[] parts=line.Split('|');
        int n;
        if (parts.Length!=3 || !int.TryParse(parts[1],out n)) return;
        int dot = parts[2].IndexOf(". ");
        BeginInvoke((Action)delegate {
            bar.Value = n;
            status.Text = (dot < 0 ? parts[2] : parts[2].Substring(0,dot))+"…";
            details.Text = dot < 0 ? "Окно можно свернуть. Журнал пишется в install.log." : parts[2].Substring(dot+2)+".";
        });
    }
}
