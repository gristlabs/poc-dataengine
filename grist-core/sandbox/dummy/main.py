#!/usr/bin/env python3
"""Entry point. Swap DummyEngine for your own Engine subclass."""
from plumbing.boot import boot
from dummy import DummyEngine

boot(DummyEngine())
