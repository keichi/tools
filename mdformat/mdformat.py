#!/usr/bin/env python3
"""Transform Markdown files in a directory.

1. Remove leading H1 heading
2. Convert indented code blocks to fenced code blocks
"""
import argparse
import difflib
import re
import sys
from pathlib import Path

H1_RE = re.compile(r'^ {0,3}#(?!#)(?: .+| *)$')
FENCE_OPEN_RE = re.compile(r'^( {0,3})((?:`{3,})|(?:~{3,}))(.*)')
LIST_ITEM_RE = re.compile(r'^[-*+] |^\d+[.)]\s')


def _check_indent(line: str) -> tuple[bool, str]:
    if line.startswith('\t'):
        return True, line[1:]
    if line.startswith('    '):
        return True, line[4:]
    return False, line


def strip_leading_h1(lines: list[str]) -> list[str]:
    i = 0
    while i < len(lines) and lines[i].strip() == '':
        i += 1
    if i >= len(lines) or not H1_RE.match(lines[i]):
        return lines
    result = lines[i + 1:]
    if result and result[0].strip() == '':
        result = result[1:]
    return result


def convert_indented_to_fenced(lines: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    in_fenced = False
    fence_close_re: re.Pattern | None = None

    while i < len(lines):
        line = lines[i]

        if in_fenced:
            out.append(line)
            if fence_close_re is not None and fence_close_re.match(line):
                in_fenced = False
                fence_close_re = None
            i += 1
            continue

        m = FENCE_OPEN_RE.match(line)
        if m:
            fc = m.group(2)[0]
            flen = len(m.group(2))
            fence_close_re = re.compile(
                rf'^ {{0,3}}{re.escape(fc)}{{{flen},}}[ \t]*$'
            )
            in_fenced = True
            out.append(line)
            i += 1
            continue

        is_indented, dedented = _check_indent(line)
        if is_indented and not LIST_ITEM_RE.match(dedented):
            block: list[str] = []
            while i < len(lines):
                cur = lines[i]
                ci, cd = _check_indent(cur)
                if ci and not LIST_ITEM_RE.match(cd):
                    block.append(cd)
                    i += 1
                elif cur.strip() == '':
                    block.append('')
                    i += 1
                else:
                    break

            trailing = 0
            while block and block[-1] == '':
                block.pop()
                trailing += 1

            out.append('```')
            out.extend(block)
            out.append('```')
            for _ in range(trailing):
                out.append('')
            continue

        out.append(line)
        i += 1

    return out


def transform(text: str) -> str:
    lines = text.split('\n')
    lines = strip_leading_h1(lines)
    lines = convert_indented_to_fenced(lines)
    return '\n'.join(lines)


def process_file(path: Path, dry_run: bool) -> bool:
    original = path.read_text(encoding='utf-8')
    transformed = transform(original)
    if original == transformed:
        return False
    if dry_run:
        orig_lines = original.splitlines(keepends=True)
        new_lines = transformed.splitlines(keepends=True)
        diff = difflib.unified_diff(
            orig_lines, new_lines,
            fromfile=str(path),
            tofile=str(path),
        )
        sys.stdout.writelines(diff)
    else:
        path.write_text(transformed, encoding='utf-8')
    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            'Transform Markdown files: remove leading H1 and convert '
            'indented code blocks to fenced code blocks.'
        ),
    )
    parser.add_argument('path', type=Path, help='Directory (or file) to process')
    parser.add_argument(
        '-r', '--recursive', action='store_true', default=True,
        help='Process subdirectories recursively (default: on)',
    )
    parser.add_argument(
        '--no-recursive', dest='recursive', action='store_false',
        help='Process only top-level .md files',
    )
    parser.add_argument(
        '-n', '--dry-run', action='store_true',
        help='Show unified diff without modifying files',
    )
    args = parser.parse_args()

    root = args.path
    if root.is_file():
        process_file(root, args.dry_run)
        return

    if not root.is_dir():
        parser.error(f'{root} is not a directory or file')

    pattern = '**/*.md' if args.recursive else '*.md'
    files = sorted(root.glob(pattern))
    if not files:
        print('No .md files found.')
        return

    changed = 0
    for f in files:
        if process_file(f, args.dry_run):
            changed += 1
            if not args.dry_run:
                print(f'Updated: {f}')

    action = 'Would update' if args.dry_run else 'Updated'
    print(f'\n{action} {changed}/{len(files)} file(s).')


if __name__ == '__main__':
    main()
