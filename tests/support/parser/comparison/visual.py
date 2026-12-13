import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import pymupdf
from PIL import Image, ImageChops


def render(source, folder, profile):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        raise FileNotFoundError("LibreOffice (soffice) отсутствует в PATH")
    folder.mkdir()
    subprocess.run(
        [
            exe,
            "-env:UserInstallation=" + profile.as_uri(),
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(folder),
            str(source.resolve()),
        ],
        check=True,
        timeout=600,
        capture_output=True,
    )
    return pymupdf.open(folder / (source.stem + ".pdf"))


def raster(page):
    pix = page.get_pixmap(dpi=96, colorspace=pymupdf.csRGB, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def compare_pages(src, dst, shots):
    result = {"pages": [], "differences": []}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        with (
            render(src, root / "a", root / "profile") as a,
            render(dst, root / "b", root / "profile") as b,
        ):
            result["count"] = [len(a), len(b)]
            if len(a) != len(b):
                result["differences"].append("Количество страниц")
            for i in range(max(len(a), len(b))):
                x = raster(a[i]) if i < len(a) else None
                y = raster(b[i]) if i < len(b) else None
                if x is None or y is None or x.size != y.size:
                    ratio = 1.0
                    delta = x if y is None else y
                else:
                    delta = ImageChops.difference(x, y)
                    ratio = float(np.any(np.asarray(delta) != 0, axis=2).mean())
                metric = {"page": i + 1, "changed_pixel_fraction": ratio}
                if ratio:
                    shots.mkdir(parents=True, exist_ok=True)
                    path = shots / f"page-{i + 1}.png"
                    delta.save(path)
                    metric["screenshot"] = str(path)
                    result["differences"].append(i + 1)
                result["pages"].append(metric)
    return result
