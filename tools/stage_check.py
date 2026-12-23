"""Replay labeled lists of PINE inputs. Preview unless --apply is supplied."""
import argparse
import re
import time
from debug import BUTTONS, Pine
from build import VERSION


def run(lines, apply):
    plan = []
    for line in lines:
        label, *steps = line.split()
        if not re.fullmatch(r"[a-z0-9_]+", label):
            raise ValueError(label)
        inputs = []
        for step in steps:
            if re.fullmatch(r"\d+(\.\d+)?", step):
                inputs.append(float(step))
                continue
            key, _, count = step.partition("*")
            if key not in BUTTONS or not 1 <= int(count or 1) <= 200:
                raise ValueError(step)
            inputs.extend([key] * int(count or 1))
        plan.append((label, inputs))
        print(line, flush=True)
    if not apply:
        return
    c = Pine()
    for label, inputs in plan:
        for step in inputs:
            if isinstance(step, float):
                time.sleep(step)
            else:
                c.press(step)
                time.sleep(.14)
        time.sleep(.65)
        c.capture("qa" + VERSION.replace(".", "") + "_" + label, False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lines", nargs="+", help='e.g. "stats triangle 2" "items r1"')
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    run(args.lines, args.apply)

