"""Extract the instructor-contract NVDA snapshot from the supplied local file."""

import argparse

from src.data import extract_nvda


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="data/source/all_stocks_5yr.csv")
    parser.add_argument("--output", default="data/nvda.csv")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    count = extract_nvda(args.source, args.output, args.limit)
    print(f"Wrote {count} validated NVDA bars to {args.output}")


if __name__ == "__main__":
    main()
