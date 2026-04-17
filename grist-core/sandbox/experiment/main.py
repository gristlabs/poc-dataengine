#!/usr/bin/env python3
"""Entry point. Uses SQLite-backed experiment engine."""
from plumbing.boot import boot
from experiment import ExperimentEngine

boot(ExperimentEngine())
