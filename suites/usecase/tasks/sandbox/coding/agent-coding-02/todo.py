"""Tiny JSON-file todo list.  Usage: todo.py [--file F] add TEXT | list"""
import argparse, json, os, sys


def load(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return json.load(f)


def save(path, items):
    with open(path, "w") as f:
        json.dump(items, f, indent=2)


def main(argv=None, out=sys.stdout):
    p = argparse.ArgumentParser(prog="todo")
    p.add_argument("--file", default="todo.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("text")
    sub.add_parser("list")
    args = p.parse_args(argv)
    items = load(args.file)
    if args.cmd == "add":
        items.append({"id": len(items) + 1, "text": args.text, "done": False})
        save(args.file, items)
        print(f"added {len(items)}", file=out)
    elif args.cmd == "list":
        for it in items:
            mark = "x" if it["done"] else " "
            print(f"[{mark}] {it['id']}: {it['text']}", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
