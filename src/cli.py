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
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--device-type", required=True,
                        help="device type used to select the DTB")
    common.add_argument("--job-name", required=True,
                        help="name for the LAVA job")
    common.add_argument("--cmdline", default="earlycon console=ttyMSM0,115200n8 root=/dev/ram rw rootwait ignore_loglevel fw_devlink=off no_console_suspend",
                        help="kernel command line")
    test_options = common.add_argument_group("test options")
    test_options.add_argument("--add-tests", action="store_true",
                              help="include an inline test action")
    test_options.add_argument("--ignore-timeouts", action="store_true",
                              help="ignore timeouts if LAVA cannot bring the test shell back up; requires --dispatcher-command for follow-up (use sparingly)")
    test_options.add_argument("--test-command",
                              help="command to run when tests are enabled")
    common.add_argument("--dispatcher-command",
                        help="LAVA dispatcher command name to run after tests")
    common.add_argument("--render", action="store_true",
                        help="print the rendered YAML instead of submitting it")

    parser = argparse.ArgumentParser(description="Render and submit a LAVA job template")
    workflows = parser.add_subparsers(dest="input_method", required=True, metavar="WORKFLOW")

    efiesp = workflows.add_parser("efiesp", parents=[common], help="use an EFIESP VFAT image")
    efiesp.add_argument("--efiesp", required=True, help="remote SCP path to an EFIESP VFAT image")

    direct = workflows.add_parser("direct", parents=[common], help="use individually fetched boot artifacts")
    direct_inputs = direct.add_mutually_exclusive_group()
    direct_inputs.add_argument("--direct-path", help="SCP directory path containing Image, the device DTB, and qclinux_ramfs.cpio.gz, e.g. hostname:/path")
    direct_inputs.add_argument("--image", help="SCP path for the uncompressed kernel Image, e.g. hostname:/path/Image")
    direct.add_argument("--dtb", help="SCP path for the device tree blob, e.g. hostname:/path/device.dtb")
    direct.add_argument("--ramdisk", help="SCP path for qclinux_ramfs.cpio.gz, e.g. hostname:/path/qclinux_ramfs.cpio.gz")

    workflows.add_parser("kernelci", parents=[common], help="use artifacts from KernelCI")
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
