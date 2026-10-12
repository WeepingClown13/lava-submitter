"""Shared job input model for the CLI and web frontend."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from template import render_template


TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "template.jinja2"


@dataclass(frozen=True)
class JobParameters:
    """Values accepted by the LAVA template."""

    image: str
    dtb: str
    job_name: str
    ramdisk: str
    cmdline: str = (
        "earlycon console=ttyMSM0,115200n8 root=/dev/ram rw rootwait "
        "ignore_loglevel clk_ignore_unused pd_ignore_unused fw_devlink=off no_console_suspend"
    )

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "JobParameters":
        """Build parameters from CLI or HTML form values."""
        required = ("image", "dtb", "job_name", "ramdisk")
        missing = [name for name in required if not str(values.get(name, "")).strip()]
        if missing:
            raise ValueError("missing required values: " + ", ".join(missing))

        return cls(
            image=str(values["image"]),
            dtb=str(values["dtb"]),
            job_name=str(values["job_name"]),
            ramdisk=str(values["ramdisk"]),
            cmdline=str(values.get("cmdline") or cls.cmdline),
        )

    def render(self) -> tuple[str, dict[str, Any]]:
        """Render the bundled template."""
        return render_template(
            TEMPLATE_PATH,
            image=self.image,
            dtb=self.dtb,
            job_name=self.job_name,
            cmdline=self.cmdline,
            ramdisk=self.ramdisk,
        )
