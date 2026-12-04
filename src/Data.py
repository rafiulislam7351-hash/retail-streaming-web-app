"""
Data.py
Command-line wrapper around generator.py.

Examples:
    python Data.py                          # 10 records to stdout
    python Data.py --count 100 --seed 7     # reproducible events
    python Data.py --count 1000 --output events.jsonl
"""

import argparse
import json
import sys

from generator import RetailDataGenerator

_default_generator = None


def _get_default_generator():
    global _default_generator
    if _default_generator is None:
        _default_generator = RetailDataGenerator()
    return _default_generator


# Backwards-compatible helpers (same names as the original Data.py)
def generate_retail_supply_chain_record():
    return _get_default_generator().generate_record()


def generate_retail_supply_chain_data(count=10):
    return _get_default_generator().generate_batch(count)


def main():
    parser = argparse.ArgumentParser(description="Generate retail supply chain events.")
    parser.add_argument("--count", type=int, default=10, help="number of records (default 10)")
    parser.add_argument("--seed", type=int, default=None, help="seed for reproducible events")
    parser.add_argument("--output", help="write to a file; .jsonl = one JSON object per line")
    args = parser.parse_args()

    if args.count < 1:
        parser.error("--count must be at least 1")

    data = RetailDataGenerator(seed=args.seed).generate_batch(args.count)

    if args.output and args.output.lower().endswith(".jsonl"):
        with open(args.output, "w", encoding="utf-8") as f:
            for record in data:
                f.write(json.dumps(record, default=str) + "\n")
    elif args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, default=str)
    else:
        print(json.dumps(data, indent=4, default=str))

    print(f"Total records generated: {len(data)}", file=sys.stderr)


if __name__ == "__main__":
    main()