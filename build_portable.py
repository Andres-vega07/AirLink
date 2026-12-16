"""Build the Windows executable using the virtual environment selected by build-exe.cmd."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import zipfile

project = Path(__file__).resolve().parent
runtime = Path(sys.base_prefix)
site = Path(sys.prefix) / "Lib/site-packages"
build = Path(os.environ.get("OPENAIRPLAY_BUILD_DIR") or project.parent / "portable-build").resolve()

# Only package the application, never the whole checkout (pairings, logs, tests).
scripts = ("ap2-receiver.py", "receiver_ui.py", "player_ui.py", "app_lifecycle.py",
           "now_playing.py", "fp_decrypt.py", "language.py")
ui_types = {".qml", ".js", ".mjs", ".svg", ".png", ".jpg", ".jpeg", ".webp",
            ".ico", ".ttf", ".otf", ".qsb", ".rcc"}
# PySide imports QtOpenGL and QtNetwork from the QtQuick bindings. Keep those
# bindings even though the player doesn't import either one directly.
qt_modules = ("Core", "Gui", "Widgets", "Network", "OpenGL", "Qml", "Quick",
              "QuickWidgets", "Svg")
qt_dlls = (*qt_modules, "QmlMeta", "QmlModels", "QmlWorkerScript",
           "QuickEffects", "QuickLayouts")
qt_files = {
    *(f"Qt{module}.pyd" for module in qt_modules),
    *(f"Qt6{module}.dll" for module in qt_dlls),
    "__init__.py", "pyside6.abi3.dll", "pyside6qml.abi3.dll",
    "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
    "plugins/platforms/qwindows.dll", "plugins/imageformats/qjpeg.dll",
    "plugins/imageformats/qico.dll", "plugins/iconengines/qsvgicon.dll",
    "qml/QtQml/qmlplugin.dll", "qml/QtQuick/qtquick2plugin.dll",
    "qml/QtQml/Models/modelsplugin.dll", "qml/QtQml/WorkerScript/workerscriptplugin.dll",
    "qml/QtQuick/Effects/effectsplugin.dll",
}
qml_modules = {"QML", "QtQml", "QtQml/Models", "QtQml/WorkerScript",
               "QtQuick", "QtQuick/Window", "QtQuick/Effects", "QtQuick/Layouts"}


def qt_runtime(rel):
    """Ship only the Qt modules, QML imports and plugins used by the player."""
    if rel.as_posix() in qt_files:
        return True
    if rel.parts[0] == "qml":
        return (rel.parent.relative_to("qml").as_posix() in qml_modules
                and (rel.name == "qmldir" or rel.suffix in {".dll", ".qml", ".js"}))
    if rel.parts[0] == "plugins":
        return rel.name in {"qsvg.dll", "qwebp.dll", "qmodernwindowsstyle.dll"}
    if len(rel.parts) == 1:
        return rel.suffix == ".py" or rel.name.startswith(("vcruntime", "concrt", "msvcp"))
    return rel.parts[0] == "support" and rel.suffix == ".py"


def files(root, skip=()):
    """Iterate without descending into caches, development tools or symlinks."""
    excluded = {"__pycache__", "test", "tests", "SelfTest", "pairings"}
    for directory, folders, names in root.walk():
        folders[:] = sorted(name for name in folders if not name.startswith(".")
                            and name not in excluded and not (directory == root and name in skip))
        for name in sorted(names):
            path = directory / name
            if name.startswith(".") or name == "direct_url.json" or path.is_symlink():
                continue
            if path.suffix.lower() not in {".pyc", ".pyo", ".log", ".key", ".pfx", ".p12", ".env"}:
                yield path


def payload_files():
    for name in ("python.exe", "pythonw.exe", "LICENSE.txt"):
        yield runtime / name, name
    for path in sorted(runtime.glob("*.dll")):
        yield path, path.name
    for path in files(runtime / "DLLs"):
        if path.name in {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "python.cat"}:
            continue
        yield path, path.relative_to(runtime).as_posix()
    for path in files(runtime / "Lib", ("site-packages", "ensurepip", "idlelib", "tkinter", "turtledemo")):
        yield path, path.relative_to(runtime).as_posix()
    build_tools = ("pip", "PyInstaller", "_pyinstaller_hooks_contrib", "setuptools",
                   "_distutils_hack", "distutils-precedence.pth", "altgraph",
                   "pefile.py", "peutils.py", "ordlookup", "win32ctypes")
    for path in files(site, build_tools):
        rel = path.relative_to(site)
        if rel.parts[0] in build_tools:
            continue
        if rel.parts[0] == "PySide6" and not qt_runtime(rel.relative_to("PySide6")):
            continue
        if rel.parts[0] == "comtypes" and rel.parts[1] == "gen" and path.name != "__init__.py":
            # Generated COM wrappers are specific to the development PC.
            continue
        yield path, "Lib/site-packages/" + rel.as_posix()
    for name in scripts:
        yield project / name, name
    for catalog in sorted((project / "translations").glob("*.json")):
        if catalog.stem.isalpha() and len(catalog.stem) in (2, 3):
            yield catalog, "translations/" + catalog.name
    for folder, types in (("ap2", {".py"}), ("ui", ui_types)):
        for path in files(project / folder):
            if path.name.startswith("test_"):
                continue
            if path.suffix.lower() in types or path.name == "qmldir":
                yield path, path.relative_to(project).as_posix()


def main():
    if runtime == Path(sys.prefix):
        raise SystemExit("Usa el entorno virtual del proyecto para compilar OpenAirPlay.")
    entries = list(payload_files())
    names = {name for _, name in entries}
    for path, _ in entries:
        if not path.is_file():
            raise SystemExit(f"Falta un archivo de la aplicación: {path}")
    for name in qt_files:
        if "Lib/site-packages/PySide6/" + name not in names:
            raise SystemExit(f"Falta un componente de PySide6: {name}")
    for asset in ("translations/en.json", "translations/es.json",
                  "ui/Wave.js", "ui/Main.qml", "ui/OpenAirPlay.ico", "ui/logo-white.png", "ui/logo-black.png"):
        if asset not in names:
            raise SystemExit(f"Falta el recurso {asset}")

    build.mkdir(parents=True, exist_ok=True)
    payload = build / "app.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        for path, name in entries:
            archive.write(path, name)
    with payload.open("rb") as stream:
        build_id = hashlib.file_digest(stream, "sha256").hexdigest()[:20]
    template = (project / "portable-launcher.cs").read_text(encoding="utf-8-sig")
    (build / "Launcher.cs").write_text(template.replace("BUILD_ID", build_id), encoding="utf-8-sig")
    exe_name = "OpenAirPlay.exe"
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([
        str(csc), "/nologo", "/target:winexe", "/platform:x64", "/r:System.IO.Compression.dll",
        "/r:System.IO.Compression.FileSystem.dll", "/r:System.Windows.Forms.dll",
        "/win32icon:" + str(project / "ui/OpenAirPlay.ico"),
        "/resource:app.zip,app.zip", "/out:" + exe_name, "Launcher.cs",
    ], cwd=build, check=True)
    print(build / exe_name)


if __name__ == "__main__":
    main()
