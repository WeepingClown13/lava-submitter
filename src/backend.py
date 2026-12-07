"""Shared job input model for the CLI and web frontend."""

import atexit
import enum
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit

from template import render_template
from kernelci import KernelCIUrlResolver


TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "template.jinja2"
DEVICE_DTB_MAP = {
    "glymur-crd": "glymur-crd.dtb",
    "mahua-crd": "mahua-crd.dtb",
    "hamoa-crd": "x1e80100-crd.dtb",
    "purwa-crd": "x1p42100-crd.dtb",
}
KERNELCI_URLS = KernelCIUrlResolver()


class Visibility(enum.StrEnum):
    '''
    Visibility for the lava job. This can also be group names, but that is not
    relevant for this enum usecase. In fact, anything not part of this enum is
    taken as setting group visibility.
    '''

    PRIVATE = enum.auto()
    PUBLIC = enum.auto()


@dataclass
class PreparedJob:
    """Rendered job and optional temporary artifacts kept for submission."""

    rendered: str
    job: dict[str, Any]
    artifact_dir: Path | None = None
    cleanup_artifact_dir: bool = True

    def cleanup(self) -> None:
        if self.artifact_dir is not None and self.cleanup_artifact_dir:
            shutil.rmtree(self.artifact_dir, ignore_errors=True)
            self.artifact_dir = None


@dataclass(frozen=True)
class JobParameters:
    """Values accepted by the LAVA template."""

    input_method: str
    device_type: str
    job_name: str
    direct_path: str = ""
    image: str = ""
    dtb: str = ""
    ramdisk: str = ""
    efiesp: str = ""
    cmdline: str = (
        "earlycon console=ttyMSM0,115200n8 root=/dev/ram rw rootwait "
        "ignore_loglevel fw_devlink=off no_console_suspend"
    )
    add_tests: bool = False
    ignore_timeouts: bool = False
    test_command: str = ""
    dispatcher_command: str = ""
    visibility: str | list = "public"

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "JobParameters":
        """Build parameters from CLI or HTML form values."""
        input_method = str(values.get("input_method") or "efiesp")
        if input_method not in {"efiesp", "direct", "kernelci"}:
            raise ValueError("unsupported input method: " + input_method)

        required = ("device_type", "job_name")
        missing = [name for name in required if not str(values.get(name, "")).strip()]
        if input_method == "efiesp":
            if not str(values.get("efiesp", "")).strip():
                missing.append("efiesp")
        elif input_method == "direct":
            direct_path = str(values.get("direct_path") or "").strip()
            if direct_path:
                cls._validate_direct_path("direct_path", direct_path)
            else:
                for name in ("image", "dtb", "ramdisk"):
                    value = str(values.get(name, "")).strip()
                    if not value:
                        missing.append(name)
                    else:
                        cls._validate_direct_path(name, value)
        if missing:
            raise ValueError("missing required values: " + ", ".join(missing))

        device_type = str(values["device_type"])
        if device_type not in DEVICE_DTB_MAP:
            raise ValueError("unsupported device type: " + device_type)

        add_tests = str(values.get("add_tests", "")).lower() in {"1", "true", "yes", "on"}
        ignore_timeouts = str(values.get("ignore_timeouts", "")).lower() in {"1", "true", "yes", "on"}
        test_command = str(values.get("test_command") or "").strip()
        if add_tests and not test_command:
            raise ValueError("test_command is required when tests are enabled")
        dispatcher_command = str(values.get("dispatcher_command") or "").strip()
        add_dispatcher_command = str(values.get("add_dispatcher_command", "")).lower() in {"1", "true", "yes", "on"}
        if ignore_timeouts:
            if not add_dispatcher_command:
                raise ValueError("--ignore-timeouts should only be used in conjunction with --dispatcher-command")
        if add_dispatcher_command and not dispatcher_command:
            raise ValueError("dispatcher_command is required when dispatcher commands are enabled")
        if dispatcher_command and not add_dispatcher_command:
            add_dispatcher_command = True
        visibility = os.getenv('LAVA_JOB_VISIBILITY', 'public')

        if visibility not in Visibility:
            visibility = visibility.strip().split(',')

        return cls(
            input_method=input_method,
            device_type=device_type,
            job_name=str(values["job_name"]),
            direct_path=str(values.get("direct_path", "")).strip(),
            image=str(values.get("image", "")),
            dtb=str(values.get("dtb", "")),
            ramdisk=str(values.get("ramdisk", "")),
            efiesp=str(values.get("efiesp", "")),
            cmdline=str(values.get("cmdline") or cls.cmdline),
            add_tests=add_tests,
            ignore_timeouts=ignore_timeouts,
            test_command=test_command,
            dispatcher_command=dispatcher_command if add_dispatcher_command else "",
            visibility=visibility or "public",
        )

    @property
    def dtb_name(self) -> str:
        return DEVICE_DTB_MAP[self.device_type]

    @staticmethod
    def _validate_direct_path(name: str, value: str) -> None:
        """Direct artifacts must be reachable using an SCP-style path."""
        if "://" in value or ":" not in value:
            raise ValueError(f"{name} must be an SCP path such as hostname:/path/to/file")
        hostname, path = value.split(":", 1)
        if not hostname or not path:
            raise ValueError(f"{name} must be an SCP path such as hostname:/path/to/file")

    def _direct_inputs(self) -> tuple[str, str, str]:
        if not self.direct_path:
            return self.image, self.dtb, self.ramdisk
        base = self.direct_path.rstrip("/")
        return (
            base + "/Image",
            base + "/" + self.dtb_name,
            base + "/qclinux_ramfs.cpio.gz",
        )

    def _efiesp_inputs(self) -> dict[str, str]:
        if shutil.which("scp") is None:
            raise ValueError("scp is required to fetch the EFIESP image")
        if shutil.which("mcopy") is None:
            raise ValueError("mtools is required: mcopy was not found")
        if ":" not in self.efiesp or "://" in self.efiesp or "@" in self.efiesp:
            raise ValueError("EFIESP must be an accessible SCP path such as hostname:/path/efiesp.bin")

        workdir = Path(tempfile.mkdtemp(prefix="lava-efiesp-"))
        atexit.register(shutil.rmtree, workdir, ignore_errors=True)
        source = workdir / "efiesp.bin"
        files = {
            "image": ("/EFI/qclinux/Image", workdir / "Image"),
            "dtb": ("/dtb/default-dtcfg.dtb", workdir / self.dtb_name),
            "ramdisk": ("/EFI/qclinux/qclinux_ramfs.cpio.gz", workdir / "qclinux_ramfs.cpio.gz"),
        }

        try:
            self._fetch_efiesp(source)
            for name, (source_path, destination) in files.items():
                self._mcopy(source, source_path, destination)
        except FileNotFoundError as exc:
            shutil.rmtree(workdir, ignore_errors=True)
            raise ValueError("could not fetch EFIESP with scp: " + str(exc)) from exc
        except subprocess.TimeoutExpired as exc:
            shutil.rmtree(workdir, ignore_errors=True)
            raise ValueError("timed out fetching EFIESP with scp") from exc
        except subprocess.CalledProcessError as exc:
            shutil.rmtree(workdir, ignore_errors=True)
            detail = (exc.stderr or "").strip()
            raise ValueError("could not fetch or extract EFIESP" + (": " + detail if detail else "")) from exc
        except ValueError:
            shutil.rmtree(workdir, ignore_errors=True)
            raise
        return {name: str(destination) for name, (_, destination) in files.items()}

    def _fetch_efiesp(self, destination: Path) -> None:
        subprocess.run(
            ["scp", "--", self.efiesp, str(destination)],
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
        )

    def _fetch_direct_inputs(self) -> dict[str, str]:
        if shutil.which("scp") is None:
            raise ValueError("scp is required to fetch direct inputs")

        workdir = Path(tempfile.mkdtemp(prefix="lava-direct-"))
        atexit.register(shutil.rmtree, workdir, ignore_errors=True)
        sources = self._direct_inputs()
        files = {
            "image": (sources[0], workdir / "Image"),
            "dtb": (sources[1], workdir / self.dtb_name),
            "ramdisk": (sources[2], workdir / "qclinux_ramfs.cpio.gz"),
        }

        try:
            for source, destination in files.values():
                subprocess.run(
                    ["scp", "--", source, str(destination)],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
        except FileNotFoundError as exc:
            shutil.rmtree(workdir, ignore_errors=True)
            raise ValueError("could not fetch direct inputs with scp: " + str(exc)) from exc
        except subprocess.TimeoutExpired as exc:
            shutil.rmtree(workdir, ignore_errors=True)
            raise ValueError("timed out fetching direct inputs with scp") from exc
        except subprocess.CalledProcessError as exc:
            shutil.rmtree(workdir, ignore_errors=True)
            detail = (exc.stderr or "").strip()
            raise ValueError("could not fetch direct inputs" + (": " + detail if detail else "")) from exc

        return {name: str(destination) for name, (_, destination) in files.items()}

    @staticmethod
    def _mcopy(image: Path, member: str, destination: Path) -> None:
        subprocess.run(
            ["mcopy", "-i", str(image), "::" + member, str(destination)],
            check=True,
            capture_output=True,
            text=True,
        )

    def prepare(self, artifact_base_url: str | None = None) -> PreparedJob:
        """Prepare inputs and render the bundled template.

        When ``artifact_base_url`` is provided, EFIESP files are referenced by
        HTTP URLs so a remote LAVA server can download them.
        """
        artifact_dir = None
        if self.input_method == "efiesp":
            inputs = self._efiesp_inputs()
            image = inputs["image"]
            dtb = inputs["dtb"]
            ramdisk = inputs["ramdisk"]
            artifact_dir = Path(image).parent
            if artifact_base_url:
                base = artifact_base_url.rstrip("/")
                image = base + "/Image"
                dtb = base + "/" + self.dtb_name
                ramdisk = base + "/qclinux_ramfs.cpio.gz"
        elif self.input_method == "direct":
            inputs = self._fetch_direct_inputs()
            image = inputs["image"]
            dtb = inputs["dtb"]
            ramdisk = inputs["ramdisk"]
            artifact_dir = Path(image).parent
            if artifact_base_url:
                base = artifact_base_url.rstrip("/")
                image = base + "/Image"
                dtb = base + "/" + self.dtb_name
                ramdisk = base + "/qclinux_ramfs.cpio.gz"
        else:
            urls = KERNELCI_URLS.resolve(self.dtb_name)
            image = urls["image"]
            dtb = urls["dtb"]
            ramdisk = urls["ramdisk"]

        ramdisk_name = urlsplit(ramdisk).path.rsplit("/", 1)[-1]
        if not ramdisk_name:
            raise ValueError("could not determine ramdisk filename: " + ramdisk)
        image_name = urlsplit(image).path.rsplit("/", 1)[-1]
        image_is_gzipped = image_name.lower().endswith(".gz")
        test_commands = [line.strip() for line in self.test_command.splitlines() if line.strip()]

        rendered, job = render_template(
            TEMPLATE_PATH,
            image=image,
            dtb=dtb,
            dtb_name=self.dtb_name,
            device_type=self.device_type,
            job_name=self.job_name,
            cmdline=self.cmdline,
            ramdisk=ramdisk,
            ramdisk_name=ramdisk_name,
            add_tests=self.add_tests,
            ignore_timeouts=self.ignore_timeouts,
            test_command=self.test_command,
            test_commands=test_commands,
            dispatcher_command=self.dispatcher_command,
            image_name=image_name,
            image_is_gzipped=image_is_gzipped,
            visibility=self.visibility,
        )
        return PreparedJob(rendered, job, artifact_dir, self.input_method != "kernelci")

    def render(self) -> tuple[str, dict[str, Any]]:
        """Render the bundled template without a public artifact URL."""
        prepared = self.prepare()
        return prepared.rendered, prepared.job

