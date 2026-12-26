using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Jarvis")]
[assembly: AssemblyDescription("Jarvis desktop assistant")]
[assembly: AssemblyProduct("Jarvis")]

internal static class Launcher
{
    [STAThread]
    private static int Main()
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        string interpreter = Path.Combine(folder, @".venv\Scripts\pythonw.exe");
        string application = Path.Combine(folder, "app.pyw");

        try
        {
            if (!File.Exists(interpreter) || !File.Exists(application))
            {
                throw new FileNotFoundException(
                    "Проверьте, что Jarvis.exe находится в папке Джарвиса рядом с app.pyw и .venv.");
            }

            var start = new ProcessStartInfo
            {
                FileName = interpreter,
                Arguments = "\"" + application + "\" --autostart-service",
                WorkingDirectory = folder,
                UseShellExecute = false,
                CreateNoWindow = true,
            };

            using (Process applicationProcess = Process.Start(start))
            {
                if (applicationProcess == null)
                {
                    throw new InvalidOperationException("Не удалось открыть окно приложения.");
                }
            }

            return 0;
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "Запуск Jarvis", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
