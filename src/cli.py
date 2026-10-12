"""Command-line interface for lava-submit."""

import argparse
import sys
from pathlib import Path

import yaml

from client import LavaClient, LavaError
from template import TemplateError, render_template


TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "template.jinja2"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Render and submit a LAVA job template")
    parser.add_argument("--image", required=True,
                        help="URL or path for the kernel image")
    parser.add_argument("--dtb", required=True,
                        help="URL or path for the device tree blob")
    parser.add_argument("--job-name", required=True,
                        help="name for the LAVA job")
    parser.add_argument("--ramdisk", required=True,
                        help="URL or path for the ramdisk image")
    parser.add_argument("--cmdline", default="earlycon console=ttyMSM0,115200n8 root=/dev/ram rw rootwait ignore_loglevel clk_ignore_unused pd_ignore_unused fw_devlink=off no_console_suspend",
                        help="kernel command line")
    parser.add_argument("--render", action="store_true",
                        help="print the rendered YAML instead of submitting it")
    return parser


def submit() -> int:
    args = build_parser().parse_args()
    try:
        rendered, job = render_template(
            TEMPLATE_PATH,
            image=args.image,
            dtb=args.dtb,
            job_name=args.job_name,
            cmdline=args.cmdline,
            ramdisk=args.ramdisk,
        )

        if args.render:
            print(rendered, end="" if rendered.endswith("\n") else "\n")
            return 0

        client = LavaClient.from_environment()
        job_id = client.submit(job)
        print(job_id)
    except (OSError, yaml.YAMLError, LavaError, TemplateError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    submit()
