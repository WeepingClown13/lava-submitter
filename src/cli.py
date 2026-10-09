"""Command-line interface for lava-submit."""

import argparse
import pathlib
import sys

import yaml

from client import LavaClient, LavaError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Submit a YAML job to LAVA")
    parser.add_argument("job_file", type=pathlib.Path, help="LAVA job YAML file")

    return parser


def submit() -> int:
    args = build_parser().parse_args()
    try:
        with args.job_file.open(encoding="utf-8") as file:
            job = yaml.safe_load(file)

        if not isinstance(job, dict):
            raise LavaError("job file must contain a YAML mapping")

        client = LavaClient.from_environment()
        job_id = client.submit(job)

        print(job_id)
    except (OSError, yaml.YAMLError, LavaError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    submit()
