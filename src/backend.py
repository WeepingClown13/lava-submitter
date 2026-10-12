"""Shared job input model for the CLI and web frontend."""

import atexit
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit

from template import render_template


TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "template.jinja2"
DEVICE_DTB_MAP = {
    "glymur-crd": "glymur-crd.dtb",
    "mahua-crd": "mahua-crd.dtb",
    "purwa-crd": "x1e80100-crd.dtb",
    "hamoa-crd": "x1p42100-crd.dtb",
}


@dataclass(frozen=True)
class JobParameters:
    """Values accepted by the LAVA template."""

    input_method: str
    device_type: str
    job_name: str
    image: str = ""
    ramdisk: str = ""
    efiesp: str = ""
    cmdline: str = (
        "earlycon console=ttyMSM0,115200n8 root=/dev/ram rw rootwait "
        "ignore_loglevel clk_ignore_unused pd_ignore_unused fw_devlink=off no_console_suspend"
    )

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "JobParameters":
        """Build parameters from CLI or HTML form values."""
        input_method = str(values.get("input_method") or "efiesp")
        if input_method not in {"efiesp", "direct"}:
            raise ValueError("unsupported input method: " + input_method)

        required = ("device_type", "job_name")
        missing = [name for name in required if not str(values.get(name, "")).strip()]
        if input_method == "efiesp":
            if not str(values.get("efiesp", "")).strip():
                missing.append("efiesp")
        else:
            for name in ("image", "ramdisk"):
                if not str(values.get(name, "")).strip():
                    missing.append(name)
        if missing:
            raise ValueError("missing required values: " + ", ".join(missing))

        device_type = str(values["device_type"])
        if device_type not in DEVICE_DTB_MAP:
            raise ValueError("unsupported device type: " + device_type)

        return cls(
            input_method=input_method,
            device_type=device_type,
            job_name=str(values["job_name"]),
            image=str(values.get("image", "")),
            ramdisk=str(values.get("ramdisk", "")),
            efiesp=str(values.get("efiesp", "")),
            cmdline=str(values.get("cmdline") or cls.cmdline),
        )

    @property
    def dtb_name(self) -> str:
        if self.input_method == "efiesp":
            return "default-dtcfg.dtb"
        return DEVICE_DTB_MAP[self.device_type]

    def _direct_dtb(self) -> str:
        parsed = urlsplit(self.image)
        directory = parsed.path.rsplit("/", 1)[0]
        dtb_path = directory + "/" + DEVICE_DTB_MAP[self.device_type] if directory else DEVICE_DTB_MAP[self.device_type]
        if parsed.scheme or parsed.netloc:
            return urlunsplit((parsed.scheme, parsed.netloc, dtb_path, "", ""))
        return dtb_path

    def _efiesp_inputs(self) -> dict[str, str]:
        source = Path(self.efiesp).expanduser()
        if not source.is_file():
            raise ValueError("EFIESP file does not exist: " + str(source))
        if shutil.which("mcopy") is None:
            raise ValueError("mtools is required: mcopy was not found")

        workdir = Path(tempfile.mkdtemp(prefix="lava-efiesp-"))
        atexit.register(shutil.rmtree, workdir, ignore_errors=True)
        files = {
            "image": ("/EFI/qclinux/Image", workdir / "Image.gz"),
            "dtb": ("/dtb/default-dtcfg.dtb", workdir / self.dtb_name),
            "ramdisk": ("/EFI/qclinux/qclinux_ramfs.cpio.gz", workdir / "qclinux_ramfs.cpio.gz"),
        }

        try:
            for name, (source_path, destination) in files.items():
                self._mcopy(source, source_path, destination)
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or "").strip()
            raise ValueError("could not extract EFIESP file" + (": " + detail if detail else "")) from exc
        return {name: str(destination) for name, (_, destination) in files.items()}

    @staticmethod
    def _mcopy(image: Path, member: str, destination: Path) -> None:
        subprocess.run(
            ["mcopy", "-i", str(image), "::" + member, str(destination)],
            check=True,
            capture_output=True,
            text=True,
        )

    def render(self) -> tuple[str, dict[str, Any]]:
        """Prepare inputs and render the bundled template."""
        if self.input_method == "efiesp":
            inputs = self._efiesp_inputs()
            image = inputs["image"]
            dtb = inputs["dtb"]
            ramdisk = inputs["ramdisk"]
        else:
            image = self.image
            dtb = self._direct_dtb()
            ramdisk = self.ramdisk

        ramdisk_name = urlsplit(ramdisk).path.rsplit("/", 1)[-1]
        if not ramdisk_name:
            raise ValueError("could not determine ramdisk filename: " + ramdisk)

        return render_template(
            TEMPLATE_PATH,
            image=image,
            dtb=dtb,
            dtb_name=self.dtb_name,
            device_type=self.device_type,
            job_name=self.job_name,
            cmdline=self.cmdline,
            ramdisk=ramdisk,
            ramdisk_name=ramdisk_name,
        )
