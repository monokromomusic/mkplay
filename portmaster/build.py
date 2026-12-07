"""Arma el paquete de PortMaster de MKPLAY.

    python3 portmaster/build.py            -> dist/portmaster/mkplay/ y dist/mkplay.zip

pylib (aarch64, Python 3.11 del runtime python_3.11 de PortMaster):
  - pygame 2.6.1: la compilación del port angrydd de PortMaster-New (enlazada al SDL2 del sistema)
  - numpy 1.26.4, miniaudio, cffi, pycparser: wheels oficiales manylinux aarch64 cp311
"""
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(ROOT, "portmaster")
APP = os.path.join(ROOT, "brick", "mkplay")
OUT = os.path.join(ROOT, "dist", "portmaster", "mkplay")
WHEELS = ["numpy<2", "miniaudio", "cffi", "pycparser"]


def run(*a, **k):
    print("+", " ".join(a))
    subprocess.run(a, check=True, **k)


def pylib(dst, lic):
    tmp = tempfile.mkdtemp()
    run(sys.executable, "-m", "pip", "download", "--only-binary=:all:", "--platform", "manylinux2014_aarch64",
        "--python-version", "3.11", "--implementation", "cp", "--abi", "cp311", "-d", tmp, *WHEELS)
    for w in os.listdir(tmp):
        if w.endswith(".whl"):
            with zipfile.ZipFile(os.path.join(tmp, w)) as z:
                z.extractall(dst)
    # pygame compilado contra el SDL2 del sistema (port angrydd)
    pm = os.path.join(tmp, "pm")
    run("git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
        "https://github.com/PortsMaster/PortMaster-New", pm)
    run("git", "-C", pm, "sparse-checkout", "set", "ports/angrydd")
    with tarfile.open(os.path.join(pm, "ports/angrydd/angrydd/gamedata.tar.gz")) as t:
        t.extractall(tmp, members=[m for m in t.getmembers() if m.name.startswith("pylib/pygame")])
    shutil.copytree(os.path.join(tmp, "pylib/pygame"), os.path.join(dst, "pygame"))
    shutil.copy(os.path.join(pm, "ports/angrydd/angrydd/licenses/pygame-LGPL.txt"), lic)
    # licencias y limpieza
    for d in os.listdir(dst):
        p = os.path.join(dst, d)
        if d.endswith(".dist-info"):
            for r, _, fs in os.walk(p):
                for f in fs:
                    if f.upper().startswith(("LICENSE", "COPYING")):
                        shutil.copy(os.path.join(r, f), os.path.join(lic, d.replace(".dist-info", "") + "-" + f))
            shutil.rmtree(p)
    for r, ds, fs in os.walk(dst, topdown=False):
        for d in ds:
            if d in ("tests", "__pycache__") or (os.path.basename(r) == "numpy" and d in ("f2py", "distutils", "_pyinstaller")):
                shutil.rmtree(os.path.join(r, d), ignore_errors=True)
        for f in fs:
            if f.endswith(".pyi"):
                os.remove(os.path.join(r, f))


def main():
    shutil.rmtree(os.path.dirname(OUT), ignore_errors=True)
    os.makedirs(OUT)
    for f in ("mkplay.py", "analysis.py", "engine.py", "controls.py"):
        shutil.copy(os.path.join(APP, f), OUT)
    shutil.copytree(os.path.join(APP, "assets"), os.path.join(OUT, "assets"))
    lic = os.path.join(OUT, "licenses")
    os.makedirs(lic)
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(lic, "MKPLAY-LICENSE"))
    shutil.copy(os.path.join(APP, "assets", "OFL.txt"), os.path.join(lic, "Rubik-Righteous-OFL.txt"))
    os.makedirs(os.path.join(OUT, "music"))
    with open(os.path.join(OUT, "music", "PON TUS CANCIONES AQUI.txt"), "w") as f:
        f.write("Copia aquí tus canciones (MP3, FLAC, WAV u OGG). Puedes usar subcarpetas.\n")
    pylib(os.path.join(OUT, "pylib"), lic)
    for f in ("screenshot.jpg", "cover.jpg"):
        if os.path.exists(os.path.join(HERE, f)):
            shutil.copy(os.path.join(HERE, f), OUT)
    port = os.path.dirname(OUT)
    shutil.copy(os.path.join(HERE, "MKPLAY.sh"), port)
    for f in ("port.json", "gameinfo.xml", "README.md", "screenshot.jpg", "cover.jpg"):
        if os.path.exists(os.path.join(HERE, f)):
            shutil.copy(os.path.join(HERE, f), port)
    zp = os.path.join(ROOT, "dist", "mkplay.zip")
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(port, "MKPLAY.sh"), "MKPLAY.sh")
        for r, _, fs in os.walk(OUT):
            for f in fs:
                p = os.path.join(r, f)
                z.write(p, os.path.relpath(p, port))
    print("listo:", zp, round(os.path.getsize(zp) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
