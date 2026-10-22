"""Resolve KernelCI artifact URLs without downloading build artifacts."""

import json
import logging
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from kcidev import KciDevError, KernelCIClient

LOGGER = logging.getLogger(__name__)
KERNELCI_RAMDISK = "https://storage.kernelci.org/images/rootfs/debian/trixie/20260922.0/arm64/rootfs.cpio.gz"
KERNELCI_REPOSITORY = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git"
KERNELCI_BRANCH = "master"
KERNELCI_COMPILER = "gcc-14"
KERNELCI_CONFIG = "defconfig+arm64-chromebook+kselftest"
DTB_NAMES = {"glymur-crd.dtb", "mahua-crd.dtb", "x1e80100-crd.dtb", "x1p42100-crd.dtb"}


class KernelCIError(RuntimeError):
    """Raised when KernelCI URLs cannot be resolved."""


class KernelCIUrlResolver:
    def __init__(self, client_factory=KernelCIClient):
        self.client_factory = client_factory

    def resolve(self, dtb_name):
        if dtb_name not in DTB_NAMES:
            raise KernelCIError(f"unsupported KernelCI DTB: {dtb_name}")
        try:
            client = self.client_factory()
            tree = self._latest_tree(client)
            build = self._build_with_image(client, tree)
            detail = client.get_build(build["id"])
            outputs = detail.get("output_files") or []
            image = self._kernel_url(outputs)
            if not image:
                raise KernelCIError("selected KernelCI build has no Image URL")
            dtb = self._dtb_url(self._metadata_url(outputs), dtb_name)
            LOGGER.info("KernelCI URLs resolved from build %s", build["id"])
            LOGGER.info("KernelCI Image URL: %s", image)
            LOGGER.info("KernelCI DTB URL: %s", dtb)
            return {"image": image, "dtb": dtb, "ramdisk": KERNELCI_RAMDISK}
        except KernelCIError:
            raise
        except (KciDevError, KeyError, OSError, TypeError, ValueError) as exc:
            raise KernelCIError(f"KernelCI URL lookup failed: {exc}") from exc

    @staticmethod
    def _latest_tree(client):
        trees = client.get_tree_list("maestro", 7)
        candidates = [t for t in trees if t.get("tree_name") == "next" and t.get("git_repository_url") == KERNELCI_REPOSITORY and t.get("git_repository_branch") == KERNELCI_BRANCH]
        if not candidates:
            raise KernelCIError("no current linux-next tree was returned by kci-dev")
        return max(candidates, key=lambda t: t.get("start_time", ""))

    @classmethod
    def _build_with_image(cls, client, tree):
        response = client.get_builds("maestro", KERNELCI_REPOSITORY, KERNELCI_BRANCH, tree["git_commit_hash"], "arm64", None, None, None)
        builds = response.get("builds", response) if isinstance(response, dict) else response
        candidates = [b for b in builds if b.get("status") == "PASS" and b.get("architecture") == "arm64" and b.get("compiler") == KERNELCI_COMPILER and str(b.get("config_name", "")).startswith(KERNELCI_CONFIG)]
        for build in sorted(candidates, key=lambda b: b.get("start_time", ""), reverse=True):
            detail = client.get_build(build["id"])
            if cls._kernel_url(detail.get("output_files") or []):
                return build
        raise KernelCIError("no passing gcc-14 arm64-chromebook+kselftest build with Image.gz was returned")

    @staticmethod
    def _kernel_url(outputs):
        for output in outputs:
            url = str(output.get("url", ""))
            if urlsplit(url).path.endswith("/Image"):
                return url
            if urlsplit(url).path.endswith("/Image.gz"):
                return url
        return None

    @staticmethod
    def _metadata_url(outputs):
        for output in outputs:
            if output.get("name") == "metadata" and output.get("url"):
                return str(output["url"])
        raise KernelCIError("selected KernelCI build has no metadata URL")

    @staticmethod
    def _dtb_url(metadata_url, dtb_name):
        LOGGER.info("Fetching KernelCI metadata for DTB URL: %s", metadata_url)
        with urllib.request.urlopen(metadata_url, timeout=60) as response:
            metadata = json.loads(response.read())
        for artifact_name, artifact_url in metadata.get("artifacts", {}).items():
            if Path(str(artifact_name)).name == dtb_name and artifact_url:
                return str(artifact_url)
        raise KernelCIError(f"KernelCI metadata has no URL for {dtb_name}")
