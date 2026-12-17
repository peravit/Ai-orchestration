var shell = new ActiveXObject("WScript.Shell");
var fs = new ActiveXObject("Scripting.FileSystemObject");
var root = fs.GetParentFolderName(fs.GetParentFolderName(WScript.ScriptFullName));
var exe = fs.BuildPath(root, "WorkflowRunner.exe");
if (!fs.FileExists(exe)) throw new Error("Build WorkflowRunner.exe first.");
var desktop = shell.SpecialFolders("Desktop");
var path = fs.BuildPath(desktop, "Workflow Runner.lnk");
if (fs.FileExists(path) && shell.CreateShortcut(path).TargetPath.toLowerCase() !== exe.toLowerCase()) {
    path = fs.BuildPath(desktop, "AI Workflow Runner.lnk");
    if (fs.FileExists(path)) throw new Error("A different shortcut already exists.");
}
var shortcut = shell.CreateShortcut(path);
shortcut.TargetPath = exe;
shortcut.WorkingDirectory = root;
shortcut.Description = "Open local GPT and Claude workflows";
shortcut.IconLocation = exe + ",0";
shortcut.Save();
WScript.Echo(path);
