"""Shared job input model for the CLI and web frontend."""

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

    image: str
    device_type: str
    job_name: str
    ramdisk: str
    cmdline: str = (
        "earlycon console=ttyMSM0,115200n8 root=/dev/ram rw rootwait "
        "ignore_loglevel clk_ignore_unused pd_ignore_unused fw_devlink=off no_console_suspend"
    )

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "JobParameters":
        """Build parameters from CLI or HTML form values."""
        required = ("image", "device_type", "job_name", "ramdisk")
        missing = [name for name in required if not str(values.get(name, "")).strip()]
        if missing:
            raise ValueError("missing required values: " + ", ".join(missing))
        device_type = str(values["device_type"])
        if device_type not in DEVICE_DTB_MAP:
            raise ValueError("unsupported device type: " + device_type)

        return cls(
            image=str(values["image"]),
            device_type=device_type,
            job_name=str(values["job_name"]),
            ramdisk=str(values["ramdisk"]),
            cmdline=str(values.get("cmdline") or cls.cmdline),
        )

    @property
    def dtb_name(self) -> str:
        return DEVICE_DTB_MAP[self.device_type]

    @property
    def dtb(self) -> str:
        parsed = urlsplit(self.image)
        directory = parsed.path.rsplit("/", 1)[0]
        dtb_path = directory + "/" + self.dtb_name if directory else self.dtb_name
        if parsed.scheme or parsed.netloc:
            return urlunsplit((parsed.scheme, parsed.netloc, dtb_path, "", ""))
        return dtb_path

    def render(self) -> tuple[str, dict[str, Any]]:
        """Render the bundled template."""
        return render_template(
            TEMPLATE_PATH,
            image=self.image,
            dtb=self.dtb,
            dtb_name=self.dtb_name,
            device_type=self.device_type,
            job_name=self.job_name,
            cmdline=self.cmdline,
            ramdisk=self.ramdisk,
        )
