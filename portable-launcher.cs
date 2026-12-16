using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.AccessControl;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyProduct("AirLink")]
[assembly: AssemblyTitle("AirLink")]
[assembly: AssemblyVersion("4.3.0.0")]
[assembly: AssemblyFileVersion("4.3.0.0")]
[assembly: AssemblyInformationalVersion("4.3.0")]

class AirLink {
    [STAThread]
    static int Main() {
        try {
            // A running receiver can show its panel without unpacking this copy
            // or starting another Python interpreter. Python handles race cases.
            EventWaitHandle active;
            if (EventWaitHandle.TryOpenExisting(@"Local\OpenAirPlay.Player.4",
                                               EventWaitHandleRights.Modify, out active)) {
                using (active) {
                    if (active.Set()) return 0;
                }
            }
            string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OpenAirPlay", "runtime");
            Directory.CreateDirectory(root);
            string app = Path.Combine(root, "BUILD_ID");
            if (!Directory.Exists(app)) {
                string staging = Path.Combine(root, Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(staging);
                try {
                    using (Stream resource = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))
                    using (var zip = new ZipArchive(resource, ZipArchiveMode.Read)) {
                        zip.ExtractToDirectory(staging);
                    }
                    try { Directory.Move(staging, app); }
                    catch (IOException) { if (!Directory.Exists(app)) throw; }
                } finally {
                    if (Directory.Exists(staging)) Directory.Delete(staging, true);
                }
            }
            var launch = new ProcessStartInfo(Path.Combine(app, "pythonw.exe"), "-E -s -u receiver_ui.py");
            launch.UseShellExecute = false;
            launch.WorkingDirectory = app;
            launch.EnvironmentVariables.Remove("PYTHONPATH");
            launch.EnvironmentVariables.Remove("PYTHONHOME");
            launch.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
            // Use this build's Qt modules even if a different Qt SDK is installed.
            string qt = Path.Combine(app, "Lib", "site-packages", "PySide6");
            launch.EnvironmentVariables["QT_PLUGIN_PATH"] = Path.Combine(qt, "plugins");
            launch.EnvironmentVariables["QT_QPA_PLATFORM_PLUGIN_PATH"] = Path.Combine(qt, "plugins", "platforms");
            launch.EnvironmentVariables["QML_IMPORT_PATH"] = Path.Combine(qt, "qml");
            launch.EnvironmentVariables.Remove("QML2_IMPORT_PATH");
            Process.Start(launch);
            return 0;
        } catch (Exception e) {
            MessageBox.Show(e.Message, "AirLink");
            return 1;
        }
    }
}
