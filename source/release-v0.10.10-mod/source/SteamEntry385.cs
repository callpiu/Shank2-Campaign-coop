// Windows entry for the Steam App 102840 campaign mod. No shell or configuration edits.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Shank 2 Campaign Co-op")]
[assembly: AssemblyDescription("Starts the local and LAN campaign runtime for Shank 2")]
[assembly: AssemblyVersion("38.5.0.0")]

internal static class SteamEntry {
    // Windows command-line quoting for the Python child (including trailing backslashes).
    static string Quote(string arg) {
        var b = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in arg) {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') b.Append('\\', 2 * slashes + 1);
            else b.Append('\\', slashes);
            b.Append(c);
            slashes = 0;
        }
        return b.Append('\\', 2 * slashes).Append('"').ToString();
    }

    [STAThread]
    static int Main(string[] args) {
        bool verify = args.Length == 1 && args[0] == "--coop-verify";
        try {
            string bin = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            string home = Path.Combine(Directory.GetParent(bin).FullName, "CampaignCoop");
            string python = Path.Combine(home, "runtime", "pythonw.exe");
            string main = Path.Combine(home, "Steam.pyw");
            if (!File.Exists(python) || !File.Exists(main))
                throw new FileNotFoundException("CampaignCoop is incomplete. Run the MOD installer again.");
            var line = new StringBuilder("-I -B -X utf8 ").Append(Quote(main));
            if (verify) line.Append(" --verify");
            else {
                line.Append(" --steam");
                foreach (string arg in args) line.Append(" ").Append(Quote(arg));
            }
            var start = new ProcessStartInfo(python, line.ToString());
            start.UseShellExecute = false;
            start.WorkingDirectory = bin;
            using (var runtime = Process.Start(start)) {
                runtime.WaitForExit();
                return runtime.ExitCode;
            }
        } catch (Exception e) {
            if (!verify) MessageBox.Show(e.Message, "Shank 2 Campaign Co-op", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
