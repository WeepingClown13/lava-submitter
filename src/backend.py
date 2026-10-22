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
from kernelci import KernelCIUrlResolver


TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "template.jinja2"
DEVICE_DTB_MAP = {
    "glymur-crd": "glymur-crd.dtb",
    "mahua-crd": "mahua-crd.dtb",
    "purwa-crd": "x1e80100-crd.dtb",
    "hamoa-crd": "x1p42100-crd.dtb",
}
KERNELCI_URLS = KernelCIUrlResolver()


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
    image: str = ""
    ramdisk: str = ""
    efiesp: str = ""
    cmdline: str = (
        "earlycon console=ttyMSM0,115200n8 root=/dev/ram rw rootwait "
        "ignore_loglevel clk_ignore_unused pd_ignore_unused fw_devlink=off no_console_suspend"
    )
    add_tests: bool = False
    test_command: str = ""
    dispatcher_command: str = ""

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
            for name in ("image", "ramdisk"):
                if not str(values.get(name, "")).strip():
                    missing.append(name)
        if missing:
            raise ValueError("missing required values: " + ", ".join(missing))

        device_type = str(values["device_type"])
        if device_type not in DEVICE_DTB_MAP:
            raise ValueError("unsupported device type: " + device_type)

        add_tests = str(values.get("add_tests", "")).lower() in {"1", "true", "yes", "on"}
        test_command = str(values.get("test_command") or "").strip()
        if add_tests and not test_command:
            raise ValueError("test_command is required when tests are enabled")
        dispatcher_command = str(values.get("dispatcher_command") or "").strip()
        add_dispatcher_command = str(values.get("add_dispatcher_command", "")).lower() in {"1", "true", "yes", "on"}
        if add_dispatcher_command and not dispatcher_command:
            raise ValueError("dispatcher_command is required when dispatcher commands are enabled")
        if dispatcher_command and not add_dispatcher_command:
            add_dispatcher_command = True

        return cls(
            input_method=input_method,
            device_type=device_type,
            job_name=str(values["job_name"]),
            image=str(values.get("image", "")),
            ramdisk=str(values.get("ramdisk", "")),
            efiesp=str(values.get("efiesp", "")),
            cmdline=str(values.get("cmdline") or cls.cmdline),
            add_tests=add_tests,
            test_command=test_command,
            dispatcher_command=dispatcher_command if add_dispatcher_command else "",
        )

    @property
    def dtb_name(self) -> str:
        return DEVICE_DTB_MAP[self.device_type]

    def _direct_dtb(self) -> str:
        parsed = urlsplit(self.image)
        directory = parsed.path.rsplit("/", 1)[0]
        dtb_path = directory + "/" + DEVICE_DTB_MAP[self.device_type] if directory else DEVICE_DTB_MAP[self.device_type]
        if parsed.scheme or parsed.netloc:
            return urlunsplit((parsed.scheme, parsed.netloc, dtb_path, "", ""))
        return dtb_path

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
            image = self.image
            dtb = self._direct_dtb()
            ramdisk = self.ramdisk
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
            test_command=self.test_command,
            test_commands=test_commands,
            dispatcher_command=self.dispatcher_command,
            image_name=image_name,
            image_is_gzipped=image_is_gzipped,
        )
        return PreparedJob(rendered, job, artifact_dir, self.input_method != "kernelci")

    def render(self) -> tuple[str, dict[str, Any]]:
        """Render the bundled template without a public artifact URL."""
        prepared = self.prepare()
        return prepared.rendered, prepared.job

