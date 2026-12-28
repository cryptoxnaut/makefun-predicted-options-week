#!/usr/bin/env python3
"""Sandbox entrypoint: hand the bind receipt to the scorer, byte for byte."""
import os
import shutil
import sys


def main():
    source = "/bot/PREDICTED.json"
    if not os.path.exists(source):
        source = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "PREDICTED.json")
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(source, "/output/PREDICTED.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
