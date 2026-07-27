"""CLI 入口: python -m validation <input.json>"""

import sys
import json
from validation import validate


def main():
    if len(sys.argv) < 2:
        print("Usage: python -m validation <input.json>", file=sys.stderr)
        sys.exit(1)

    with open(sys.argv[1], encoding="utf-8") as f:
        input_data = json.load(f)

    result = validate(input_data)
    print(json.dumps(result.to_summary_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
