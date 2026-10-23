"""Command-line interface for lava-submit."""

import argparse
import logging
import sys
import yaml

from backend import JobParameters
from client import LavaClient, LavaError
from template import TemplateError
from kernelci import KernelCIError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Render and submit a LAVA job template")
    parser.add_argument("--input-method", choices=("efiesp", "direct", "kernelci"), default="efiesp",
                        help="input source type")
    parser.add_argument("--efiesp", help="remote SCP path to an EFIESP VFAT image")
    parser.add_argument("--image", help="SCP path for the uncompressed kernel Image, e.g. hostname:/path/Image")
    parser.add_argument("--dtb", help="SCP path for the device tree blob, e.g. hostname:/path/device.dtb")
    parser.add_argument("--direct-path", help="SCP directory path containing Image, the device DTB, and qclinux_ramfs.cpio.gz, e.g. hostname:/path")
    parser.add_argument("--device-type", required=True,
                        help="device type used to select the DTB")
    parser.add_argument("--job-name", required=True,
                        help="name for the LAVA job")
    parser.add_argument("--ramdisk", help="URL or path for the ramdisk image")
    parser.add_argument("--cmdline", default="earlycon console=ttyMSM0,115200n8 root=/dev/ram rw rootwait ignore_loglevel clk_ignore_unused pd_ignore_unused fw_devlink=off no_console_suspend",
                        help="kernel command line")
    parser.add_argument("--add-tests", action="store_true",
                        help="include an inline test action")
    parser.add_argument("--test-command",
                        help="command to run when tests are enabled")
    parser.add_argument("--dispatcher-command",
                        help="LAVA dispatcher command name to run after tests")
    parser.add_argument("--render", action="store_true",
                        help="print the rendered YAML instead of submitting it")
    return parser


def submit() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args()
    try:
        parameters = JobParameters.from_mapping(vars(args))
        rendered, job = parameters.render()

        if args.render:
            print(rendered, end="" if rendered.endswith("\n") else "\n")
            return 0

        client = LavaClient.from_environment()
        job_id = client.submit(job)
        print(job_id)
    except (OSError, KernelCIError, yaml.YAMLError, LavaError, TemplateError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    submit()
