"""Offline entry point for the paired-runner executor process."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import cast

from ...adapters.paired_runner.executor import main as executor_main
from ...adapters.platform.runtime.paths import InstancePaths
from . import CommandPlugin


def paired_runner_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--config", type=Path, required=True, help="Executor JSON configuration")
    command.add_argument(
        "--check",
        action="store_true",
        help="Validate the configuration and print the declared capabilities without serving",
    )


def run_paired_runner(arguments: argparse.Namespace, _paths: InstancePaths) -> int:
    options = ["--config", str(cast(Path, arguments.config))]
    if arguments.check:
        options.append("--check")
    return executor_main(options)


PAIRED_EXECUTOR = CommandPlugin(
    "paired-executor",
    run_paired_runner,
    help="Serve one owner-paired remote engineering executor",
    configure=paired_runner_arguments,
)

__all__ = ["PAIRED_EXECUTOR", "run_paired_runner"]
